"""Verify download hashes, read the DuckDB catalog and report release validation results."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import shutil
from tempfile import TemporaryDirectory

from us.build.export_database import HERE, RELEASE_LIMIT, SOURCE_FILES, lit, q, release_count, release_policy, sha
from us.build.privacy import COLUMN_NAMES, FR_DOCKET, PRINTED_LOCATORS, WITHHELD, locator_predicate
from us.build.resources import connect
from us.build.release_opinions import docket_locator, install_opinion_functions


def inventory(root):
    paths = {}
    for line in (root / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        if Path(name).name != name or name in paths:
            raise ValueError('Invalid or duplicate checksum entry')
        paths[name] = digest
    files = {path.name for path in root.iterdir() if path.name != 'SHA256SUMS'}
    if files != paths.keys():
        differences = []
        if extras := sorted(files - paths.keys()):
            differences.append('unexpected files: ' + ', '.join(extras))
        if missing := sorted(paths.keys() - files):
            differences.append('missing files: ' + ', '.join(missing))
        raise ValueError('Checksum inventory differs from the release folder (' + '. '.join(differences) + ')')
    for name, digest in paths.items():
        path = root / name
        if not path.is_file() or path.stat().st_size >= RELEASE_LIMIT or sha(path) != digest:
            raise ValueError(f'{name}: failed file, size or checksum check')
    return sorted(paths)


@contextmanager
def database_file(root, database, files, work):
    name = database + '.duckdb'
    parts = [path for path in files if path.startswith(name + '.zst.')]
    choices = sum((name in files, name + '.zst' in files, bool(parts)))
    if choices != 1:
        raise ValueError(f'{database}: expected one downloadable database')
    if name in files:
        yield root / name, {name}
        return
    work.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=work) as tmp:
        path = Path(tmp) / name
        if parts:
            if parts != [f'{name}.zst.{i:03}' for i in range(len(parts))]:
                raise ValueError(f'{database}: missing numbered archive parts')
            with path.open('wb') as output:
                with subprocess.Popen(['zstd', '-dqc'], stdin=subprocess.PIPE, stdout=output) as process:
                    for part in parts:
                        with (root / part).open('rb') as source:
                            shutil.copyfileobj(source, process.stdin)
                    process.stdin.close()
                    if process.wait():
                        raise ValueError(f'{database}: archive decompression failed')
        else:
            parts = [name + '.zst']
            subprocess.run(['zstd', '-dq', str(root / parts[0]), '-o', str(path)], check=True)
        yield path, set(parts)


def validate(root, work, metadata_dir=None):
    files = inventory(root)
    observed_files = set()
    source_rows = json.loads((HERE / 'source_policy.json').read_text())
    source_statuses = {row['source_id']: row['reuse_status'] for row in source_rows}
    allowed = {source for source, status in source_statuses.items()
               if status in {'public_may_republish', 'public_attribution_required'}}
    manifest = {}
    if metadata_dir:
        rows = json.loads((metadata_dir / 'manifest.json').read_text())
        manifest = {(r['database'], r['table']): r for r in rows}

    errors = []
    total = 0
    for db in SOURCE_FILES:
        with database_file(root, db, files, work / 'scratch') as (path, used), connect(str(path), read_only=True) as c:
            if db == 'federal_rules':
                rules_build = c.execute('SELECT max(build_number) FROM build_log').fetchone()[0]
                policy = release_policy(rules_build)
                if manifest and manifest.keys() != {(db, t) for db, tables in policy.items() for t in tables}:
                    raise ValueError('Projection metadata inventory differs from release policy')
            if db == "federal_enforcement":
                install_opinion_functions(c)
            observed_files.update(used)
            registry = {'build_log', 'sources', 'reads', 'loads', 'load_inputs', 'table_sources', 'column_sources'}
            if db == 'federal_rules':
                registry.add('source_editions')
            elif db == 'federal_enforcement':
                registry.update({'charge_records','agency_action_records'})
            if {row[0] for row in c.execute('SHOW TABLES').fetchall()} != policy[db].keys() | registry:
                errors.append(f'{db}:table_inventory')
                continue
            actual_sources = c.execute('SELECT source_id, reuse_status FROM sources').fetchall()
            if len(actual_sources) != len(source_statuses) or dict(actual_sources) != source_statuses:
                errors.append(f'{db}.sources:source_policy')
            if c.execute('SELECT count(*) FROM build_log WHERE row_counts IS NOT NULL').fetchone()[0] != 1:
                errors.append(f'{db}.build_log:release_entry')
            for name, rules in policy[db].items():
                relation = q(name)
                location = f'{db}.{name}'
                columns = [{'name': r[0], 'type': r[1]} for r in c.execute(f'DESCRIBE {relation}').fetchall()]
                renames = COLUMN_NAMES.get(location, {})
                recorded = [renames.get(col, col) for col in rules['columns']]
                actual_columns = [field['name'] for field in columns]
                optional = {'load_id', 'native_id', 'is_unverified'}
                additions = {
                    'agency_actions': {'source_record_locator','source_url_kind','report_page','action_number','enforcement_classification_id'},
                    'tiered_agency_actions': {'source_record_locator','source_url_kind','report_page'},
                    'enforcement_tier_rules': {'enforcement_classification_id'},
                    'opinions': {'opinion_locator', 'docket_printed'},
                    'opinion_links': {'evidence_kind'},
                    'dropped_opinion_links': {'evidence_kind'},
                    'fda_warning_letters': {'report_row'},
                    'fda_warning_letter_subjects': {'report_row'},
                    'fr_documents': {'lookup_evidence', 'lookup_reason_evidence', 'split_documents_evidence',
                                     'lsa_issues', 'lsa_years'},
                    'place_rules': {'source_url_kind'},
                    'place_rule_items': {'provenance_kind'},
                    'place_rule_readings': {'provenance_kind', 'matched_cfr_section'},
                }
                optional.update(additions.get(name,set()))
                if name != 'designation_lists' and set(actual_columns) - optional != set(recorded) - optional:
                    errors.append(location + ':schema')
                    continue
                recorded = actual_columns
                count = release_count(c, relation, name)
                total += count
                if manifest and (count != manifest[(db, name)]['rows'] or columns != manifest[(db, name)]['schema']):
                    errors.append(location + ':projection_metadata')
                if 'source_id' in recorded:
                    actual = {r[0] for r in c.execute(f'SELECT DISTINCT source_id FROM {relation}').fetchall()}
                    if actual - allowed:
                        errors.append(location + ':source_policy')
                for col in WITHHELD.get(location, set()).intersection(recorded):
                    if c.execute(f'SELECT count({q(col)}) FROM {relation}').fetchone()[0]:
                        errors.append(location + ':' + col + ':withheld_text')
                for col in PRINTED_LOCATORS.get(location, set()):
                    field = q(col)
                    locator = locator_predicate(field, 'source_id' if name == 'agency_actions' else None)
                    if name == 'document_cases':
                        locator = (f'({locator} OR ({docket_locator(field)}) IS NOT NULL OR '
                                   f'(EXISTS (SELECT 1 FROM opinions o WHERE o.document_id=document_cases.document_id) '
                                   f'AND public_opinion_docket({field}) IS NOT NULL))')
                    if c.execute(f'SELECT count(*) FROM {relation} WHERE {field} IS NOT NULL '
                                 f'AND NOT {locator}').fetchone()[0]:
                        errors.append(location + ':' + col + ':non_locator')
                if name == 'fr_documents':
                    if c.execute(f"SELECT count(*) FROM {relation} WHERE len(list_filter(docket_ids, "
                                 f"lambda entry: NOT regexp_full_match(trim(entry),{lit(FR_DOCKET)}))) > 0").fetchone()[0]:
                        errors.append(location + ':docket_ids:non_locator')
                for col in {'source_url', 'url', 'access_url'}.intersection(recorded):
                    if c.execute(f'SELECT count(*) FROM {relation} WHERE regexp_matches({q(col)}, '
                                 "'(?i)municode|civicplus')").fetchone()[0]:
                        errors.append(location + ':' + col + ':barred_publisher')
    if observed_files != set(files):
        errors.append('SHA256SUMS:unexpected_attachment')
    return errors, total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--export', type=Path, required=True)
    parser.add_argument('--metadata-dir', type=Path)
    args = parser.parse_args()
    root = Path(os.environ.get('RC_ROOT', Path.cwd())).resolve()
    errors, total = validate(args.export.resolve(), root, args.metadata_dir)
    for error in errors:
        print(error)
    print(json.dumps({'rows': total, 'errors': len(errors)}))
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
