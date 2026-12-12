import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from casc_online import CascOnline
c = CascOnline()
for t in sys.argv[1:]:
    p = f'db2/{t}.db2'
    if os.path.exists(p): print('have', t); continue
    d = c.read(f'dbfilesclient/{t}.db2')
    print(t, None if d is None else len(d), flush=True)
    if d: open(p, 'wb').write(d)
