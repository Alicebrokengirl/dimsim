"""Cross-check the coarse production run against the refined-mesh verification run."""
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates
from model import read_config, scene, signature

ROOT = Path(__file__).resolve().parent
DYM = next((p for p in (ROOT/'simulation', ROOT.parent/'DYM') if (p/'results'/'near.json').exists()), None)
if DYM is None:
    raise SystemExit('Simulation results not found (simulation/ or ../DYM/)')
cfg = read_config(); geom = scene(cfg,'near')

def load(folder):
    near = json.loads((folder/'near.json').read_text(encoding='utf-8'))
    far = json.loads((folder/'far.json').read_text(encoding='utf-8'))
    for d in (near, far):
        assert d['config_sha256'] == signature(cfg) and d['geometry'] == scene(cfg, d['case']), folder
    return near, far

def node_field(data, point):
    grid = [np.asarray(data['grid'][k]) for k in ('x','y','z')]
    out = []
    for f in data['frames']:
        vals = np.asarray(f['field'], np.float64).reshape(len(grid[2]), len(grid[1]), len(grid[0]))
        coords = [(point[2]-grid[2][0])/(grid[2][1]-grid[2][0]),
                  (point[1]-grid[1][0])/(grid[1][1]-grid[1][0]),
                  (point[0]-grid[0][0])/(grid[0][1]-grid[0][0])]
        out.append(float(map_coordinates(vals, np.asarray(coords)[:,None], order=1, mode='nearest')[0]))
    return np.asarray(out)

def mean_b(data, lo=20., hi=40.):
    frames = data['frames']
    area = 0.
    for a,b in zip(frames,frames[1:]):
        l,r = max(lo,a['t']), min(hi,b['t'])
        if l < r:
            g = (b['b']-a['b'])/(b['t']-a['t'])
            area += (r-l)*(a['b']+g*((l+r)/2-a['t']))
    return area/(hi-lo)

rows = []
runs = [('coarse 0.31 m', DYM/'results')]
refined = DYM/'work/sequence-fine'
if (refined/'near.json').exists():
    runs.append(('refined 0.25 m', refined))
for name, folder in runs:
    near, far = load(folder)
    probes = np.asarray([f['b'] for f in near['frames']])
    field = node_field(near, geom['node_b'])
    budget = max(abs(b['residual_fraction'] or 0.) for b in near['budget'])
    rows.append(dict(name=name, cells=near['cells'], dx=near['max_cell_m'],
                     b=probes, field=field, budget=budget,
                     near_mean=mean_b(near), far_mean=mean_b(far),
                     change=100*(mean_b(far)-mean_b(near))/mean_b(near)))
for r in rows:
    print(f"{r['name']}: {r['cells']} cells, dx={r['dx']:.2f} m")
    print('  probe B  x1e6:', np.round(1e6*r['b'],3).tolist())
    print('  field  B x1e6:', np.round(1e6*r['field'],3).tolist())
    print(f"  max field/probe mismatch: {100*np.max(np.abs(r['field']-r['b'])/np.maximum(r['b'],1e-30)):.1f}%")
    print(f"  budget residual: {r['budget']:.2e}")
    print(f"  mean 20-40 s B: near {1e6*r['near_mean']:.3f}, far {1e6*r['far_mean']:.6f}, change {r['change']:+.2f}%")
if len(rows) == 2:
    a,b = rows
    print(f"mesh effect at B: {100*(b['near_mean']-a['near_mean'])/a['near_mean']:+.1f}% (refined vs coarse)")
    print('alarm 1.5 sits', 'inside' if min(a['near_mean'],b['near_mean']) < 1.5e-6 < max(a['near_mean'],b['near_mean']) else 'outside', 'the mesh band')
else:
    print('Refined run not present; only the production results were checked.')
