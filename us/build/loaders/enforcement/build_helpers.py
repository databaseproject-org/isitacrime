"""Open the working database and apply updates in batches."""
from pathlib import Path
from us.build.resources import configured_path, required_path
from us.build.loaders.enforcement.settings import working_root
import os as _os
_RC_ROOT = str(working_root())
import os as _os
import sys as _sys
from us.build.loaders.enforcement import database as duck
import shutil
import sys
import time
FLOOR_GB = float(_os.environ.get('RC_FREE_FLOOR_GB', '35.3'))
TMPDIR = str(working_root() / 'scratch')
WORK_DB = duck.ENFORCEMENT_DB

def free_gb(path=None):
    return shutil.disk_usage(path or working_root()).free / 2 ** 30

def guard():
    f = free_gb()
    if f < FLOOR_GB:
        print('STOP: free space %.1f GB under the %.0f GB floor (RC_FREE_FLOOR_GB)' % (f, FLOOR_GB), flush=True)
        sys.exit(75)

def connect(db=WORK_DB):
    c = duck.connect(db)
    c.execute("pragma temp_store_directory='%s'" % TMPDIR)
    c.execute('pragma journal_mode=wal')
    c.execute('pragma wal_autocheckpoint=4000')
    c.execute('pragma cache_size=-1000000')
    return c

def batched(c, sql, lo, hi, step=500000, label=''):
    t = time.time()
    a, n, i = (lo, 0, 0)
    while a <= hi:
        guard()
        cur = c.execute(sql.format(a=a, b=a + step - 1))
        n += cur.rowcount
        c.commit()
        c.execute('pragma wal_checkpoint(TRUNCATE)')
        a += step
        i += 1
        if i % 4 == 0:
            print(label, a, n, '%.0fs free %.1fG' % (time.time() - t, free_gb()), flush=True)
    return n

def done(c):
    c.commit()
    c.execute('pragma wal_checkpoint(TRUNCATE)')
