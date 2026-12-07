"""Reproduce the published recall sample and scores from the answer key. Print the selection and score checks."""

import argparse
import json
import random
from pathlib import Path

from us.build.recall_gates import wilson


def replay(folder):
    def load(name):
        return json.loads((folder / (name + '.json')).read_text())

    draw = load('draw')
    population = (folder / 'sampling_frame.txt').read_text().splitlines()
    if population != sorted(set(population)) or len(population) != draw['eligible_sections']:
        raise ValueError('Sampling frame size or order differs')
    selected = random.Random(draw['seed']).sample(population, draw['drawn'])
    citations = [section.removeprefix('us:cfr:').replace(':', ' CFR ', 1) for section in selected]
    if citations != draw['sections_in_draw_order']:
        raise ValueError('Draw order differs')

    rows = load('answers')
    answers = {row['section']: row for row in rows}
    settled = set(citations) - set(draw['undecided_sections'])
    if len(rows) != len(answers) or set(answers) != settled:
        raise ValueError('Settled answers differ from drawn sections')

    earlier = load('earlier_answers')
    for build, expected in load('results').items():
        overrides = {row['section']: row for row in earlier.get(build, [])}
        if not overrides.keys() <= answers.keys():
            raise ValueError(f'Unexpected earlier answer in build {build}')
        verdicts = list((answers | overrides).values())
        if any(row['penalty_reaches_section'] not in ('yes', 'no') or not row['basis'] for row in verdicts):
            raise ValueError(f'Incomplete settled answer in build {build}')
        n = len(verdicts)
        missed = sum(row['penalty_reaches_section'] == 'yes' for row in verdicts)
        percent = 100 * missed / n
        result = {
            'drawn': len(citations),
            'decided': n,
            'missed': missed,
            'miss_percent': round(percent, 2),
            'interval_95_percent': [round(100 * value, 2) for value in wilson(missed, n)],
            'limit_percent': expected['limit_percent'],
            'passed': percent <= expected['limit_percent'],
        }
        if result != expected:
            raise ValueError(f'Published score differs in build {build}')
        print(f'Build {build}: {missed}/{n} missed ({percent:.2f}%)')

    print(f'Draw matched in order: {len(citations)} of {len(population)} eligible sections')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    replay(parser.parse_args().folder)
