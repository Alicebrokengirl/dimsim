"""Render the product sequence's camera plates & anchors with local Isaac Sim 5.1."""
import csv
import json
import math
import os
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT/'assets'


def main():
    from isaacsim import SimulationApp
    app = SimulationApp({'headless':False,'width':1600,'height':1000,'hide_ui':True,
                         'renderer':'RayTracedLighting','anti_aliasing':2})
    try:
        build(app)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close(wait_for_replicator=False,skip_cleanup=True)


def build(app, *, live=False):
    import random
    import omni.usd
    from omni.kit.viewport.utility import get_active_viewport_window,capture_viewport_to_file
    from pxr import Gf, UsdGeom, UsdLux, UsdShade, Sdf
    from PIL import Image, ImageDraw, ImageFont
    from scene_usd import light, Diorama, aim, box, ball, pipe, textured_material, tile_field
    from model import read_config, scene

    ASSETS.mkdir(exist_ok=True)
    ctx=omni.usd.get_context()
    if not ctx.get_stage(): ctx.new_stage()
    for _ in range(12): app.update()
    s=ctx.get_stage(); light(s); cfg=read_config(); g=scene(cfg,'near')
    sun=UsdLux.DistantLight.Get(s,'/World/Sun'); sun.CreateAngleAttr(12); sun.CreateIntensityAttr(1650)
    sun.CreateColorAttr(Gf.Vec3f(1,.84,.67))
    UsdLux.DomeLight.Get(s,'/World/Ambient').CreateIntensityAttr(420)
    rng=random.Random(819)
    stone=textured_material(s,'Plaster',(172,160,138),.86,31)
    paving=textured_material(s,'Granite',(111,115,111),.75,9)
    def cube(n,p,sz,c): return box(s,'/World/Set/'+n,p,sz,c)
    def wire(n,ps,r,c): return pipe(s,'/World/Set/'+n,ps,r,c)
    def cyl(n,p,r,h,c):
        o=UsdGeom.Cylinder.Define(s,'/World/Set/'+n); o.CreateRadiusAttr(r); o.CreateHeightAttr(h)
        o.AddTranslateOp().Set(Gf.Vec3d(*p)); o.CreateDisplayColorAttr([Gf.Vec3f(*c)]); return o
    dark=(.039,.052,.051); brass=(.49,.318,.16); timber=(.21,.126,.075)
    # Recessed shop front: a real opening with counter, joinery and lit pendants behind it.
    for i,(ya,yb) in enumerate(((-8,-3.4),(-2.05,-.74),(.74,8))):
        cube(f'Wall{i}',(-.22,(ya+yb)/2,1.8),(.44,yb-ya,3.6),(.46,.39,.30))
    cube('Lintel',(-.16,0,3.0),(.36,16,1.1),(.43,.37,.28))
    tiles=[]
    for lo,hi,z0,z1 in ((-8,-3.4,0,3.05),(-2.05,-.74,0,3.05),(.74,8,0,3.05),(-3.4,-2.05,2.46,3.05),(-.74,.74,2.46,3.05)):
        for k in range(math.ceil((z1-z0)/.30)):
            a=z0+k*.30; b=min(z1,a+.295)
            y=lo-(k%2)*.28
            while y<hi:
                u,v=max(lo,y),min(hi,y+.565)
                if v>u:
                    tiles.append((((.004,u,a),(.004,v,a),(.004,v,b),(.004,u,b)),(.5,.45,.37)))
                y+=.57
    tile_field(s,'/World/Set/Stone',tiles,stone,vertical=True)
    cube('BackWall',(-1.9,-.9,1.55),(.18,9,3.1),(.19,.11,.068)); cube('IndoorFloor',(-1,-1,-.015),(2.3,12,.03),timber)
    for i in range(60): cube(f'Panel{i}',(-1.79,-6+i*.15,1.4),(.04,.068,2.8),(.12,.076,.043))
    cube('Bar',(-1.17,-1.15,.46),(.82,7,.9),(.17,.12,.075)); cube('Counter',(-1.17,-1.15,.93),(.87,7,.055),(.40,.33,.25))
    for i,(y,w) in enumerate(((0,1.48),(-2.73,1.35))):
        for k,yy in enumerate((y-w/2,y+w/2)):
            cube(f'Jamb{i}_{k}',(.045,yy,1.23),(.11,.061,2.46),dark)
        for k,z in enumerate((.065,1.98,2.43)):
            cube(f'Rail{i}_{k}',(.046,y,z),(.111,w,.058),dark)
        cube(f'Sill{i}',(-.055,y,.07),(.28,w,.10),(.19,.18,.15))
        # Cool-toned, lightly reflecting glazing over the warm interior.
        pane=cube(f'Pane{i}',(.006,y,1.25),(.008,w-.06,2.30),(.18,.23,.23))
        mat=UsdShade.Material.Define(s,f'/World/Glass{i}'); sh=UsdShade.Shader.Define(s,f'/World/Glass{i}/S')
        sh.CreateIdAttr('UsdPreviewSurface'); sh.CreateInput('opacity',Sdf.ValueTypeNames.Float).Set(.14)
        sh.CreateInput('roughness',Sdf.ValueTypeNames.Float).Set(.18)
        sh.CreateInput('diffuseColor',Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(.14,.23,.22))
        mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(),'surface'); UsdShade.MaterialBindingAPI.Apply(pane.GetPrim()).Bind(mat)
    wire('DoorPull',[(.09,-.56,1.23),(.177,-.56,1.23),(.189,-.56,1.18),(.189,-.56,.88),(.09,-.56,.86)],.026,brass)
    cube('Threshold',(.10,.0,.025),(.30,1.46,.05),(.29,.27,.22))
    for i,y in enumerate((-.30,-2.64)):
        wire(f'Cord{i}',[(-.61,y,2.50),(-.61,y,1.90)],.010,dark)
        cyl(f'Shade{i}',(-.61,y,1.90),.146,.085,brass)
        bulb=UsdLux.SphereLight.Define(s,f'/World/Set/Light{i}'); bulb.CreateRadiusAttr(.050); bulb.CreateIntensityAttr(4600)
        bulb.CreateColorAttr(Gf.Vec3f(1,.58,.29)); bulb.AddTranslateOp().Set(Gf.Vec3d(-.61,y,1.84))
    for i in range(16):
        y=-3.15+i*.247; cyl(f'Cup{i}',(-.82,y,1.007),.034,.082, (.65,.53,.40) if i%3 else (.26,.145,.079))
    cube('Espresso',(-1,-.12,1.12),(.33,.62,.28),(.25,.27,.26)); cube('EspressoTop',(-1,-.12,1.28),(.31,.64,.028),dark)
    cube('Asphalt',(1,0,-.042),(14,18,.075),(.14,.13,.12))
    pavers=[]
    for i in range(12):
        for j in range(-16,16):
            x=.55*i; y=.55*(j+.5*(i%2)); pavers.append((((x,y,0),(x+.544,y,0),(x+.544,y+.542,0),(x,y+.542,0)),(.4,.4,.4)))
    tile_field(s,'/World/Set/Pavers',pavers,paving)
    for i,y in enumerate((-3.78,.98)):
        cyl(f'Pot{i}',(.22,y,.145),.147,.29,(.105,.135,.123))
        for k in range(21):
            a=rng.random()*math.tau; r=rng.random()*.125; h=rng.uniform(.35,.65)
            tip=(.22+r*math.cos(a),y+r*math.sin(a),h); wire(f'Stem{i}_{k}',[(.22,y,.28),tip],.004,(.12,.18,.08))
            leaf=ball(s,f'/World/Set/Foliage{i}_{k}',tip,(.028,.041,.079),(.09+r*.65,.16+r*.49,.085)); leaf.AddRotateYOp().Set(float(k*11))
    machine=Diorama(s,cfg,'/World/Kit',0,g,street=True)
    # Lift the cast-metal faceplate and fuel cap details above the generator block.
    gx=g['distance']; gy=g['lateral']
    for j in range(4):
        cube(f'PlateScrew{j}',(gx-.19+(j%2)*.11,gy+.155,.145+(j//2)*.072),(.008,.005,.008),brass)
    for j in range(3): cube(f'FuelStamp{j}',(gx+.144,gy+.139,.354-j*.008),(.053,.004,.003),(.68,.59,.38))
    camera=UsdGeom.Camera.Define(s,'/World/ProductCamera'); camera.CreateHorizontalApertureAttr(36); camera.CreateVerticalApertureAttr(23)
    camera.CreateClippingRangeAttr(Gf.Vec2f(.02,60)); camera.CreateFocalLengthAttr(40)
    if live:
        aim(camera,(6.40,3.90,2.60),(.35,-1.15,.95)); camera.GetFocalLengthAttr().Set(35)
        return camera,machine,cfg,g
    viewport=get_active_viewport_window().viewport_api; viewport.camera_path=camera.GetPrim().GetPath(); viewport.resolution=(1600,1000)
    def shot(name,eye,focus,lens):
        aim(camera,eye,focus); camera.GetFocalLengthAttr().Set(lens)
        for _ in range(45): app.update()
        tmp=ASSETS/(name+'.png'); tmp.unlink(missing_ok=True)
        job=capture_viewport_to_file(viewport,str(tmp)); until=time.monotonic()+30
        while time.monotonic()<until and not tmp.exists(): app.update()
        for _ in range(5): app.update()
        im=Image.open(tmp).convert('RGB'); im.save(ASSETS/(name+'.webp'),quality=94,method=5); tmp.unlink()
    b=g['node_b']; led=(b[0]+.018,b[1]+.018,b[2]+.014); port=(g['port_x'],gy,cfg['exhaust']['port_z']); a=g['node_a']
    machine.lamp(0)
    shot('street',(2.90,1.05,1.55),(.50,-1.35,.88),37)
    mat=viewport.world_to_ndc
    def proj(p):
        u,v,_=mat.Transform(Gf.Vec3d(*p)); return [round((u+1)/2,6),round((1-v)/2,6)]
    anchors={k:proj(v) for k,v in {'port':port,'a':a,'b':b,'led':led,'grille':(b[0]+.02,b[1],b[2]-.018)}.items()}
    for state in (0,2):
        machine.lamp(state,state==2); shot(f'node-{state}',(.45,-.76,1.63),(.112,-.92,1.48),62)
    from device import series
    with (ROOT/'near.csv').open() as f:
        frames=[dict(t=float(t),a=float(a),b=float(b)) for t,a,b in list(csv.reader(f))[1:]]
    rows=series('near',frames,max(f['b'] for f in frames),reference_a=max(f['a'] for f in frames))
    data=dict(anchors=anchors, rows=[vars(s) for s in rows],source='OpenFOAM 14 · near · selected demonstration', size=[1600,1000])
    (ASSETS/'scene.js').write_text('window.DYM_SCENE='+json.dumps(data,ensure_ascii=False,separators=(',',':'))+';\n',encoding='utf-8')
    print('SHOWCASE_RENDER_OK',anchors,flush=True)


if __name__=='__main__': main()
