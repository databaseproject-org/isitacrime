"""Look up classification records by source text and return matching results."""


from us.build.resources import required_path
try:
    from us.build.atomic import atomic_call
except ImportError:
    import os as _os
    import sys as _sys
    _sys.path.append(_os.environ.get('RC_REPO') or str(__import__('pathlib').Path(__file__).resolve().parents[3]))
    from us.build.atomic import atomic_call
import datetime
import hashlib
import json
from pathlib import Path

import pandas as pd

from us.build import lib
from . import fingerprints, paths

COLS = ['task', 'model', 'id', 'fingerprint', 'instructions_hash', 'context_fp', 'result_json', 'source', 'seeded_on']
KEY = ['task', 'model', 'fingerprint', 'instructions_hash', 'context_fp']
GEMINI_MODEL = 'gemini-3.1-flash-lite'


def file_hash(*files):
    h = hashlib.sha256()
    for f in files:
        h.update(Path(f).read_bytes())
    return h.hexdigest()[:16]


def effective_provisions(penalty_provisions, penalty_provisions_v8):

    s = penalty_provisions_v8 or penalty_provisions or ''
    out = []
    for c in s.split(';'):
        c = c.strip()
        if c:
            try:
                out.append(fingerprints.statute_id(c))
            except ValueError:
                pass
    return out


def context_fp(statute_ids, statute_fps):

    if not statute_ids:
        return ''
    return lib.fingerprint('|'.join(sorted(f'{s}={statute_fps.get(s, "")}' for s in set(statute_ids))))


class AICache:
    def __init__(self, df):
        self.df = df
        self._idx = {}
        self.dup_keys = 0
        for i, k in enumerate(zip(*(df[c].fillna('') for c in KEY))):
            if k in self._idx:
                self.dup_keys += 1
            else:
                self._idx[k] = i
        self._by_id = None

    @classmethod
    def load(cls, path=None):
        return cls(pd.read_parquet(path or paths.AI_CACHE))

    def lookup(self, task, model, fingerprint, instructions_hash, context=''):

        i = self._idx.get((task, model, fingerprint, instructions_hash, context or ''))
        return None if i is None else self.df.result_json.iat[i]

    def rows_for(self, node_id):
        if self._by_id is None:
            self._by_id = self.df.groupby('id').indices
        return self.df.iloc[self._by_id.get(node_id, [])]


def _today():
    return datetime.date.today().isoformat()


def seed(fp_df=None):


    inputs_file = required_path('RC_COLD_STAGE')
    if not inputs_file.is_file():
        raise SystemExit('Set RC_COLD_STAGE to a JSON file listing the cache inputs')
    inputs = json.loads(inputs_file.read_text(encoding='utf-8'))
    required = {'classification_instructions', 'regulation_reads', 'place_entries', 'place_instructions'}
    if not isinstance(inputs, dict) or required.difference(inputs):
        fields = ', '.join(sorted(required))
        raise SystemExit(f'The cache input list needs these fields: {fields}')

    def input_file(value):
        path = inputs_file.parent / value
        if not path.is_file():
            raise SystemExit(f'A cache input file is missing: {path.name}')
        return path

    if paths.MAIN_TABLE is None or not paths.MAIN_TABLE.is_file():
        raise SystemExit('Set RC_HISTORICAL_MAIN_TABLE to the matching historical CFR table')
    if fp_df is None:
        fp_df = pd.read_parquet(paths.FINGERPRINTS)
    fp = dict(zip(fp_df.id, fp_df.fingerprint))
    stat_fps = {i: f for i, k, f in zip(fp_df.id, fp_df.kind, fp_df.fingerprint) if k == 'statute'}
    today = _today()
    rows = []

    h_llm = file_hash(input_file(inputs['classification_instructions']))
    h_claude = hashlib.sha256(b'claude-ruling:no-instruction-file').hexdigest()[:16]

    m = pd.read_parquet(paths.MAIN_TABLE, columns=['cfr_cite', 'penalty_provisions', 'penalty_provisions_v8', 'llm_model',
                                                    'llm_verdict_json', 'triage_claude_conduct']).fillna('')
    ctx = {}
    for c, p, p8 in zip(m.cfr_cite, m.penalty_provisions, m.penalty_provisions_v8):
        ctx[c] = context_fp(effective_provisions(p, p8), stat_fps)

    def add(task, model, cite, ihash, result, source):
        sid = lib.cfr_id(cite)
        f = fp.get(sid)
        if not f:
            return
        rows.append((task, model, sid, f, ihash, ctx.get(cite, ''), result, source, today))

    for c, mod, v in zip(m.cfr_cite, m.llm_model, m.llm_verdict_json):
        if v:
            add('gemini_verdict', mod or GEMINI_MODEL, c, h_llm, v, 'historical CFR classification')
    for c, v in zip(m.cfr_cite, m.triage_claude_conduct):
        if v:
            add('triage_claude', 'claude', c, h_claude, json.dumps({'conduct_rule': v}), 'historical CFR duty classification')

    for run in inputs['regulation_reads']:
        instructions_hash = file_hash(*(input_file(name) for name in run['instruction_files']))
        for name in run['result_files']:
            records = json.loads(input_file(name).read_text(encoding='utf-8'))
            for record in records:
                body = {key: value for key, value in record.items() if key not in ('rid', 'cfr_cite')}
                result = json.dumps(body, ensure_ascii=False, sort_keys=True)
                add(run['task'], run['model'], record['cfr_cite'], instructions_hash, result, 'regulation read')

    place_hashes = {
        reader: file_hash(*(input_file(name) for name in names))
        for reader, names in inputs['place_instructions'].items()
    }
    entries = json.loads(input_file(inputs['place_entries']).read_text(encoding='utf-8'))
    for entry in entries:
        place_id = entry['id']
        fingerprint = fp.get(place_id) or lib.fingerprint(entry['text'])
        if not fingerprint:
            continue
        for reader, acts in entry['readers'].items():
            rows.append((
                'placetype_read', reader, place_id, fingerprint, place_hashes.get(reader, ''),
                '', json.dumps({'acts': acts}), 'place rule read', today,
            ))
    return pd.DataFrame(rows, columns=COLS)


def write(df, path=None):
    path = Path(path or paths.AI_CACHE)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_call(df.to_parquet, path, compression='zstd', index=False)
    return path


if __name__ == '__main__':
    df = seed()
    p = write(df)
    print(df.groupby(['task', 'model']).size().to_string())
    c = AICache(df)
    print('rows', len(df), 'duplicate keys', c.dup_keys)
    print('wrote', p)
