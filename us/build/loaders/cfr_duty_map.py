"""Load classifications of duties and regulatory headings from supplied records."""


import argparse
from us.build.resources import connect
import json
from pathlib import Path

import duckdb

from us.build.lib import DUTY_LABELS, write_typed

CODE = {'D': DUTY_LABELS[0], 'P': DUTY_LABELS[1], 'G': DUTY_LABELS[2], 'X': DUTY_LABELS[3], 'E': DUTY_LABELS[4]}
LOAD_ID = 'cfr-duty-map-no-text-2026-11-18'


def labels(answers, packs):

    out, bad = {}, []
    for pid, secs in packs.items():
        r = answers.get(pid)
        got = (r.get('answer', {}).get('sections') or {}) if r and 'error' not in r else {}
        for i, s in enumerate(secs):
            v = str(got.get(s, got.get(str(i + 1))) or '').strip()[:1].upper()
            if v in CODE:
                out[s] = v
            else:
                bad.append(s)
    return out, bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--read-dir', required=True)
    ap.add_argument('--sections', required=True)
    ap.add_argument('--staging', required=True)
    ap.add_argument('--refuse-read', default=None, help='classified provisions to leave out of this import')
    a = ap.parse_args()
    rd = Path(a.read_dir)
    row = json.load(open(rd / 'reads_row.json', encoding='utf-8'))
    answers = json.load(open(rd / 'answers.json', encoding='utf-8'))
    packs = json.load(open(rd / 'pack_sections.json', encoding='utf-8'))
    lab, bad = labels(answers, packs)
    if bad:
        raise SystemExit(f'{len(bad)} sections the read was given have no label, e.g. {bad[:5]}')
    secs = connect().execute(f"select id, has_text from read_parquet('{a.sections}') order by id").fetchall()
    if a.refuse_read:
        read = {r[0] for r in connect().execute(f"select cfr_section_id from read_parquet('{a.refuse_read}')").fetchall()}
        secs = [x for x in secs if x[0] not in read]
        lab = {k: v for k, v in lab.items() if k not in read}
    rows, missing = [], []
    for sid, has_text in secs:
        if sid in lab:
            rows.append(dict(cfr_section_id=sid, duty_label=CODE[lab[sid]], provenance_kind='model read', read_id=row['read_id'], load_id=None))
        elif not has_text:
            rows.append(dict(cfr_section_id=sid, duty_label=CODE['E'], provenance_kind='script', read_id=None, load_id=LOAD_ID))
        else:
            missing.append(sid)
    if missing:
        raise SystemExit(f'{len(missing)} sections that print text have no label, e.g. {missing[:5]}')
    out = Path(a.staging) / 'cfr_duty_map'
    out.mkdir(parents=True, exist_ok=True)
    write_typed(rows, 'cfr_section_duties', out / 'cfr_section_duties.parquet')
    counts = {}
    for r in rows:
        counts[r['duty_label']] = counts.get(r['duty_label'], 0) + 1
    rep = {'read_id': row['read_id'], 'load_id': LOAD_ID, 'sections': len(rows), 'labelled by the read': len(lab),
           'empty by script (no text)': sum(r['provenance_kind'] == 'script' for r in rows), 'by label': counts}
    (out / 'load_report.json').write_text(json.dumps(rep, indent=1), encoding='utf-8')
    print(json.dumps(rep))


if __name__ == '__main__':
    main()
