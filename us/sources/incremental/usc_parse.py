"""Parse section numbers, hierarchy and text from U.S. Code XML."""


import os
import sys

US = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for s in ('fetch', 'statutes', 'cites', 'join', 'classify', 'corrections'):
    sys.path.insert(0, os.path.join(US, s))
import usc

for t in sys.argv[1:]:
    usc.load_title(t, source='uslm')
