"""Bake camera-aligned tracer images from the near case used by this showcase."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates
from model import read_config, signature, scene
from tracer_scale import UNIT, ALARM

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'assets'
PACK = ROOT / 'field_near.npz'
EYE = np.array((2.90, 1.05, 1.55))
TARGET = np.array((.50, -1.35, .88))
SIZE = (640, 400)


def read_pack(source):
    if source:
        raw = source.read_bytes()
        data = json.loads(raw)
        assert data['config_sha256'] == signature(read_config()) and data['case'] == 'near'
        frames = [f for f in data['frames'] if f['t'] <= 15]
        with (ROOT/'near.csv').open() as f:
            sensor = list(csv.reader(f))[1:1+len(frames)]
        assert all(np.allclose([float(v) for v in row], [f['t'],f['a'],f['b']],rtol=1e-8,atol=0) for row,f in zip(sensor,frames))
        np.savez_compressed(PACK, **data['grid'], times=[f['t'] for f in frames],
                            values=np.nan_to_num(np.asarray([f['field'] for f in frames],np.float32)),
                            sha256=hashlib.sha256(raw).hexdigest())
    return np.load(PACK)


def camera(lens=37):
    w,h=SIZE
    forward = TARGET-EYE; forward /= np.linalg.norm(forward)
    side = np.cross(forward,[0,0,1]); side/=np.linalg.norm(side)
    up = np.cross(side,forward)
    xy=np.meshgrid((2*(np.arange(w)+.5)/w-1)*18/lens,(1-2*(np.arange(h)+.5)/h)*18/lens*h/w)
    rays = forward[None,None,:]+xy[0][:,:,None]*side+xy[1][:,:,None]*up
    rays /= np.linalg.norm(rays,axis=-1,keepdims=True)
    def project(p):
        d=np.asarray(p)-EYE
        return np.array([.5+np.dot(d,side)/np.dot(d,forward)*lens/36,.5-np.dot(d,up)/np.dot(d,forward)*lens/36*w/h])
    return rays,project


def hit_box(rays, bounds):
    bounds=np.array(bounds)
    a=(bounds[:,0]-EYE)/rays; b=(bounds[:,1]-EYE)/rays
    start=np.maximum(np.min([a,b],axis=0).max(axis=-1),0); end=np.max([a,b],axis=0).min(axis=-1)
    return np.where(end>start,start,np.inf),end


def bake(source=None,native=False):
    p=read_pack(source); cfg=read_config(); geom=scene(cfg,'near'); x,y,z=[p[k] for k in 'xyz']; rays,_=camera(25 if native else 37); _,project=camera()
    anchor_data=json.loads((ASSETS/'scene.js').read_text().split('=',1)[1].strip().rstrip(';'))
    # Verify the plate and volume share the same projection, to within two pixels.
    for key,point in [('a',geom['node_a']),('b',geom['node_b']),('port',(geom['port_x'],geom['port_y'],cfg['exhaust']['port_z']))]:
        assert np.max(np.abs((project(point)-anchor_data['anchors'][key])*[1600,1000])) < 2, key
    start,end=hit_box(rays,[(v[0],v[-1]) for v in (x,y,z)])
    b=np.array(geom['node_b']); hh,ww,dd=cfg['node_size']; half=np.array((dd,ww,hh))/2
    end=np.minimum.reduce([end,hit_box(rays,geom['box'])[0],hit_box(rays,cfg['building'])[0],hit_box(rays,np.stack((b-half,b+half),axis=1))[0]])
    length=np.maximum(0,end-start); start=np.where(np.isfinite(start),start,0.)
    step=.044; depth=np.zeros((*p['values'].shape[:1],SIZE[1],SIZE[0]), dtype=np.float32)
    vals=p['values'].reshape(len(depth),len(z),len(y),len(x))
    for dist in np.arange(0,np.max(length),step):
        active=length>dist
        pos=EYE+rays[active]*(start[active]+dist+np.minimum(length[active]-dist,step)*.5)[:,None]
        coords=np.asarray([(pos[:,axis]-v[0])/(v[1]-v[0]) for axis,v in [(2,z),(1,y),(0,x)]])
        for i in range(1,len(depth)):
            c=map_coordinates(vals[i],coords,order=1,mode='nearest',prefilter=False)
            # Apply sensitivity locally, *before* integration. Broad, dilute layers
            # near the wall would disappear if the much denser exhaust set the scale.
            optical=1.85*np.log1p(c/(ALARM*UNIT))
            depth[i,active]+=optical*np.minimum(step,length[active]-dist)
    manifest=[]
    for t,d in zip(p['times'],depth):
        weight=d/(d+1.55)
        alpha=np.rint(164*weight).astype(np.uint8)
        rgb=np.array([63,157,181])+weight[...,None]*np.array([137,65,44])
        im=Image.fromarray(rgb.astype(np.uint8)).convert('RGBA'); im.putalpha(Image.fromarray(alpha))
        file=f'{"native" if native else "field"}-{int(t):02d}.png'; im.save(ASSETS/file,optimize=True); manifest.append({'t':float(t),'src':'assets/'+file})
    wind=np.array([geom['wind_x'],geom['wind_y'],0.]); origin=np.array([geom['port_x'],geom['port_y'],.6]); vec=project(origin+.25*wind)-project(origin)
    meta=dict(frames=manifest,source_sha256=str(p['sha256']),windScreen=vec.tolist(),speed=cfg['air']['wind_speed'])
    if not native:
        (ASSETS/'field.js').write_text('window.DYM_FIELD='+json.dumps(meta,separators=(',',':'))+';\n',encoding='ascii')
    print('Verified camera alignment and exported',len(manifest),'OpenFOAM snapshots',SIZE)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path);parser.add_argument('--native',action='store_true');args=parser.parse_args();bake(args.source,args.native)
