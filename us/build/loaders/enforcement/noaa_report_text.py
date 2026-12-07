"""Extract text from fisheries enforcement report PDFs."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import require_working_root
import os
import sys
import pymupdf

def main():
    src, dst = sys.argv[1:3]
    os.makedirs(dst, exist_ok=True)
    for f in sorted(os.listdir(src)):
        if f.lower().endswith('.pdf'):
            d = pymupdf.open(os.path.join(src, f))
            open(os.path.join(dst, f[:-4] + '.txt'), 'w').write('\n'.join((p.get_text() for p in d)))
    print('done')
if __name__ == '__main__':
    require_working_root()
    main()
