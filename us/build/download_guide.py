"""Read the download inventory and write the download links and checksums in the federal data guide."""

import argparse
from pathlib import Path
import re

from us.build.validate_export import inventory

RELEASE_BASE = 'https://github.com/databaseproject-org/isitacrime/releases/latest/download/'
DATABASES = (
    ('federal_rules', 'Rules', 'Statutes, regulations, prohibited acts and their penalty links.'),
    ('federal_reference', 'Reference', 'Agencies and places, with federal land restrictions and dated summaries of federal designation lists.'),
    ('federal_enforcement', 'Enforcement', 'Court cases and charges, with citations for published and unpublished opinions, plus agency actions.'),
)


def links(downloads):
    names = inventory(downloads)
    checksums = {name: digest for digest, name in
                 (line.split() for line in (downloads / 'SHA256SUMS').read_text().splitlines())}
    sections = []
    unpack = []
    guide_names = ('Rules table guide', 'Reference table descriptions', 'Enforcement schema')
    for (db, label, description), guide_name in zip(DATABASES, guide_names):
        raw = f'{db}.duckdb'
        archive = f'{raw}.zst'
        parts = [name for name in names if name.startswith(f'{archive}.')]
        assets = parts or [name for name in names if name in (raw, archive)]
        if not assets:
            raise ValueError(f'No attachment found for {db}')
        sections.append(f'### {label}\n\n{description} [{guide_name}](schema/{db}/README.md)\n')
        for f in assets:
            size = (downloads / f).stat().st_size
            title = f if len(assets) > 1 else label + ' database'
            sections.append(f'- [{title}]({RELEASE_BASE}{f}) ({size:,} bytes)\n'
                            f'  SHA-256 `{checksums[f]}`\n')
        if parts:
            unpack.append(f'cat {archive}.[0-9][0-9][0-9] | zstd -dc > {raw}')
        elif archive in assets:
            unpack.append(f'zstd -d {archive}')
    group = '\n'.join(sections)
    guide = (f'The [checksum list]({RELEASE_BASE}SHA256SUMS) covers the three database downloads. '
             'Verify the hashes from the download folder with `sha256sum -c SHA256SUMS`. '
             'On macOS, use `shasum -a 256 -c SHA256SUMS`. On Windows, run '
             '`certutil -hashfile <file> SHA256` for each archive and compare it with the checksum list.\n\n'
             'Unpack the verified archives in Bash. On Windows, use Git Bash '
             'or Windows Subsystem for Linux (WSL).\n')
    commands = ' &&\n'.join(unpack)
    return f'{group}\n{guide}\n```sh\n{commands}\n```\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--downloads', type=Path, required=True)
    args = parser.parse_args()
    readme = Path(__file__).resolve().parents[1] / 'README.md'
    original = readme.read_text()
    stub = r'(?s)(<!-- download-links -->\n).*?(\n<!-- end-download-links -->)'
    replaced, n = re.subn(stub, lambda match: f'{match[1]}{links(args.downloads)}{match[2]}', original)
    if n != 1:
        raise ValueError('Expected one download list in the federal data guide')
    readme.write_text(replaced)


if __name__ == '__main__':
    main()
