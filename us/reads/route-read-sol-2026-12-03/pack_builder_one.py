"""Read communications and energy laws and their citations. Write the excerpts and questions for the model."""
import argparse
import importlib.util
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--population', type=Path, required=True, help='prepared section records')
parser.add_argument('--formatter', type=Path, required=True, help='original compact packet formatter')
args = parser.parse_args()
if not args.formatter.is_file():
    parser.error('Supply the original compact packet formatter.')
spec = importlib.util.spec_from_file_location('packet_formatter', args.formatter)
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)
rows = json.loads(args.population.read_text())
kept, held = [], []
for r in rows:
 n=len(cp.compact('routes',[r]))
 if n>1000000:held.append({'section_id':r['section_id'],'cite':r['cite'],'characters':n,'reason':'The full section exceeds the model input limit.'})
 else:kept.append(r['cite'])
args.population.with_name('over_length_sections.json').write_text(json.dumps(held,indent=2));print('held',held,flush=True)
cp.m.write('routes','within_limit',kept)
