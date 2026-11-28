"""USD diorama and virtual sensor geometry. Geometry inputs are metres."""
import math
import random
from pxr import Gf, Sdf, UsdGeom, UsdLux, UsdShade, Vt

from model import ROOT, grid
from device import led_level

SLATE = (0.12, 0.18, 0.23)
CREAM = (0.79, 0.69, 0.55)
INK = (0.026, 0.037, 0.051)
PLASTIC = (0.70, 0.73, 0.75)
LED = ((0.10, 0.92, 0.44), (1, 0.68, 0.05), (1, 0.075, 0.055))
PALETTE = ((0.04, 0.36, 0.88), (0.20, 0.78, 0.94), (0.99, 0.73, 0.13), (0.98, 0.22, 0.07))
DIORAMA_ANGLE = -23


def xyz(x):
    return Gf.Vec3d(*x)


def move(obj, pos):
    obj.AddTranslateOp().Set(xyz(pos))


def color(obj, rgb):
    obj.CreateDisplayColorAttr([Gf.Vec3f(*rgb)])
    return obj


def box(stage, path, pos, size, rgb):
    b = UsdGeom.Cube.Define(stage, path)
    b.CreateSizeAttr(1.0)
    move(b, pos)
    b.AddScaleOp().Set(xyz(size))
    return color(b, rgb)


def ball(stage, path, pos, radii, rgb):
    s = UsdGeom.Sphere.Define(stage, path)
    s.CreateRadiusAttr(1.0)
    move(s, pos)
    s.AddScaleOp().Set(xyz(radii))
    return color(s, rgb)


def prism(stage, path, shape, x0, x1, rgb):
    """Extrude a CCW shape in YZ along the positive X-axis."""
    m = UsdGeom.Mesh.Define(stage, path)
    n = len(shape)
    m.CreatePointsAttr([Gf.Vec3f(x, y, z) for x in (x0, x1) for y, z in shape])
    counts = [n, n] + [4]*n
    inds = list(reversed(range(n))) + list(range(n, 2*n))
    for i in range(n):
        j = (i+1)%n
        inds.extend((i, j, j+n, i+n))
    m.CreateFaceVertexCountsAttr(counts)
    m.CreateFaceVertexIndicesAttr(inds)
    m.CreateSubdivisionSchemeAttr("none")
    return color(m, rgb)


def rounded(stage, path, width, height, radius, x0, x1, rgb):
    shape = []
    for sign_y, sign_z, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        yc, zc = sign_y*(width/2-radius), sign_z*(height/2-radius)
        for step in range(5):
            theta = math.radians(start+step*22.5)
            shape.append((yc+radius*math.cos(theta), zc+radius*math.sin(theta)))
    return prism(stage, path, shape, x0, x1, rgb)


def pill(stage, path, y, z, angle):
    shape = []
    for sign, start in ((1, -90), (-1, 90)):
        for step in range(6):
            theta = math.radians(start+step*36)
            a, b = sign*0.0032+0.0017*math.cos(theta), 0.0017*math.sin(theta)
            shape.append((y+a*math.cos(angle)-b*math.sin(angle), z+a*math.sin(angle)+b*math.cos(angle)))
    prism(stage, path, shape, 0.0161, 0.017, INK)


def sensor(stage, path, pos, size, has_led, yaw=0):
    height, width, depth = size
    transform = UsdGeom.Xform.Define(stage, path)
    move(transform, pos)
    if yaw:
        transform.AddRotateZOp().Set(yaw)
    rounded(stage, path+"/Shell", width, height, 0.008, -depth/2, depth/2-0.0015, PLASTIC)
    rounded(stage, path+"/Face", width-0.005, height-0.005, 0.007, depth/2-0.0015, depth/2, (0.83, 0.84, 0.84))
    for i, (y, z) in enumerate(((-1,-1), (-1,1), (1,-1), (1,1))):
        ball(stage, f"{path}/Screw{i}", (depth/2, 0.029*y, 0.044*z), (0.0012, 0.0025, 0.0025), (0.29,0.31,0.33))
    for i, (z, r) in enumerate(((0.030, 0.0038), (0.016, 0.005))):
        ball(stage, f"{path}/Hole{i}", (depth/2, -0.018, z), (0.001, r, r), INK)
    for row in range(6):
        for col in range(6):
            pill(stage, f"{path}/Vent{row}_{col}", (col-2.5)*0.0085, -0.036+0.0075*row,
                 (-1 if col%2 else 1)*math.pi/3.7)
    return [ball(stage, f"{path}/Lamp{i}", (depth/2+0.0003, 0.018, 0.034-i*0.010),
                 (0.002 if has_led else 0.001, 0.0027, 0.0027), INK)
            for i in range(3)]


def aim(camera, eye, focus):
    mat = Gf.Matrix4d().SetLookAt(xyz(eye), xyz(focus), xyz((0, 0, 1))).GetInverse()
    camera.MakeMatrixXform().Set(mat)


def light(stage):
    world = UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(world.GetPrim())
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    dome = UsdLux.DomeLight.Define(stage, "/World/Ambient")
    dome.CreateIntensityAttr(320)
    sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
    sun.CreateIntensityAttr(1250)
    sun.CreateAngleAttr(6.0)
    sun.AddRotateXYZOp().Set(Gf.Vec3f(26, -28, -28))
    fill = UsdLux.DistantLight.Define(stage, "/World/Fill")
    fill.CreateIntensityAttr(350)
    fill.AddRotateXYZOp().Set(Gf.Vec3f(12, 58, 4))
    background = box(stage, "/World/Background", (0,0,-0.35), (130,130,0.05), (0.028,0.044,0.065))
    return background


def make_camera(stage):
    camera = UsdGeom.Camera.Define(stage, "/World/CompareCamera")
    camera.CreateProjectionAttr("orthographic")
    camera.CreateClippingRangeAttr(Gf.Vec2f(0.015, 150))
    camera.CreateHorizontalApertureAttr(184)
    camera.CreateVerticalApertureAttr(122)
    overview(camera)
    return camera


def overview(camera):
    camera.GetHorizontalApertureAttr().Set(184)
    camera.GetVerticalApertureAttr().Set(122)
    aim(camera, (23,0,12), (2.65,0,-0.25))


def street_camera(camera):
    camera.GetProjectionAttr().Set("perspective")
    camera.GetHorizontalApertureAttr().Set(36)
    camera.GetVerticalApertureAttr().Set(24)
    camera.CreateFocalLengthAttr(24).Set(24)
    aim(camera, (5.7,6.3,2.25), (1.44,0.75,0.97))


def pipe(stage, path, pts, width, rgb):
    c = UsdGeom.BasisCurves.Define(stage, path)
    c.CreateTypeAttr("linear")
    c.CreateCurveVertexCountsAttr([len(pts)])
    c.CreatePointsAttr([Gf.Vec3f(*p) for p in pts])
    c.CreateWidthsAttr([width])
    c.SetWidthsInterpolation("constant")
    color(c, rgb)


def warm_material(stage):
    mat = UsdShade.Material.Define(stage, "/World/WindowWarm")
    sh = UsdShade.Shader.Define(stage, "/World/WindowWarm/Surface")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(.080,.047,.030))
    sh.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(.056,.027,.012))
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(.22)
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    return mat


def textured_material(stage, name, base, roughness, seed):
    """Generate a repeatable material using broad and fine surface variation."""
    from PIL import Image
    rng = random.Random(seed)
    n = 256
    levels = []
    for size, weight in ((5, .12), (18, .085), (64, .046), (256, .035)):
        noise = Image.new("L", (size, size))
        noise.putdata([rng.randrange(256) for _ in range(size*size)])
        levels.append((list(noise.resize((n,n), Image.Resampling.BICUBIC).getdata()), weight))
    img = Image.new("RGB", (n,n))
    img.putdata([tuple(max(0,min(255,round(v*(1+sum(w*(p[i]-128)/64 for p,w in levels))))) for v in base)
                 for i in range(n*n)])
    cache = ROOT/"work"/"lookdev"
    cache.mkdir(parents=True, exist_ok=True)
    file = cache/f"{name}.png"
    img.save(file)
    path = f"/World/{name}"
    material = UsdShade.Material.Define(stage, path)
    tex = UsdShade.Shader.Define(stage, path+"/Texture")
    tex.CreateIdAttr("UsdUVTexture")
    tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(file.as_posix())
    tex.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
    for coord in ("wrapS", "wrapT"):
        tex.CreateInput(coord, Sdf.ValueTypeNames.Token).Set("repeat")
    uv = UsdShade.Shader.Define(stage, path+"/Coordinates")
    uv.CreateIdAttr("UsdPrimvarReader_float2")
    uv.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
    uv.CreateOutput("result", Sdf.ValueTypeNames.Float2)
    tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(uv.ConnectableAPI(), "result")
    tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
    color_shader = UsdShade.Shader.Define(stage, path+"/Surface")
    color_shader.CreateIdAttr("UsdPreviewSurface")
    color_shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(tex.ConnectableAPI(), "rgb")
    color_shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(roughness)
    material.CreateSurfaceOutput().ConnectToSource(color_shader.ConnectableAPI(), "surface")
    return material


def tile_field(stage, path, tiles, material=None, vertical=False):
    """One mesh for the individually shaded masonry faces / paving stones."""
    m = UsdGeom.Mesh.Define(stage, path)
    positions, faces, hues = [], [], []
    for corners, rgb in tiles:
        faces.extend(range(len(positions), len(positions)+4))
        positions.extend(Gf.Vec3f(*p) for p in corners)
        hues.append(Gf.Vec3f(*rgb))
    m.CreatePointsAttr(positions)
    m.CreateFaceVertexCountsAttr([4]*len(hues))
    m.CreateFaceVertexIndicesAttr(faces)
    m.CreateSubdivisionSchemeAttr("none")
    m.CreateDoubleSidedAttr(True)
    UsdGeom.PrimvarsAPI(m).CreatePrimvar("displayColor", Sdf.ValueTypeNames.Color3fArray, "uniform").Set(hues)
    if material:
        uvs = [Gf.Vec2f((y if vertical else x)*1.5, (z if vertical else y)*1.5) for x,y,z in positions]
        UsdGeom.PrimvarsAPI(m).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, "vertex").Set(uvs)
        UsdShade.MaterialBindingAPI.Apply(m.GetPrim()).Bind(material)


def sidewalk_street(stage, path, cfg):
    rng = random.Random(74)
    stone = (0.48,.415,.346)
    brown = (.062,.043,.034)
    metal = (.42,.39,.33)
    mat = warm_material(stage)
    paving_mat = textured_material(stage, "StreetPaving", (134,130,124), .67, 52)
    limestone_mat = textured_material(stage, "FacadeLimestone", (174,158,135), .82, 123)
    lamps = UsdShade.Shader.Define(stage, "/World/Amber/Surface")
    amber = UsdShade.Material.Define(stage, "/World/Amber")
    lamps.CreateIdAttr("UsdPreviewSurface")
    lamps.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(.9,.42,.13))
    lamps.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(.30,.18,.06))
    amber.CreateSurfaceOutput().ConnectToSource(lamps.ConnectableAPI(), "surface")
    box(stage, path+"/Road", (12,-6,-.105), (12,49,.18), (.073,.078,.084))
    box(stage, path+"/WalkBed", (3,-6,-.055), (6.05,49,.10), (.16,.153,.144))
    fields = []
    for j in range(-75, 36):
        y = j*.44
        for i in range(14):
            x = i*.455 - (j%2)*.215
            if x < 0:
                continue
            a = .115+rng.random()*.095
            fields.append((((x,y,0),(x+.441,y,0),(x+.441,y+.426,0),(x,y+.426,0)),(a*1.07,a*1.025,a)))
    tile_field(stage, path+"/Paving", fields, paving_mat)
    for j in range(-18, 7):
        box(stage, f"{path}/Curb{j+18}", (6.03,j*1.35,.035), (.13,1.335,.13), (.34,.33,.32))
    box(stage, path+"/CafeMass", (-1.75,0,1.75), (3.5,5.6,3.5), stone)
    box(stage, path+"/UpperCafe", (-.97,0,4.35), (1.94,5.6,1.7), (.41,.35,.29))
    low, high = -2.8, 2.8
    masonry = []
    openings = ((-.71,.71),(-2.26,-1.03),(1.13,2.29))
    for row in range(13):
        z = row*.4
        for j in range(-6, 7):
            y0 = max(low, (j+.5*(row%2))*.47)
            y1 = min(high, (j+.5*(row%2))*.47+.459)
            if y1<=y0 or (z<2.6 and any(a<y1 and b>y0 for a,b in openings)):
                continue
            s = .79+rng.random()*.29
            fx = .013+rng.random()*.013
            masonry.append((((fx,y0,z),(fx,y1,z),(fx,y1,z+.389),(fx,y0,z+.389)), tuple(v*s for v in stone)))
    tile_field(stage, path+"/Limestone", masonry, limestone_mat, vertical=True)
    for i, z in enumerate((.31,2.56,3.50,4.95)):
        box(stage, f"{path}/Ledge{i}", (.035,0,z), (.14,5.68,.095), (.28,.233,.185))
    for i,(y,w,h,z) in enumerate(((0,1.35,2.27,1.16),(-1.66,1.15,1.53,1.53),(1.69,1.08,1.58,1.55))):
        box(stage, f"{path}/DarkFrame{i}", (.052,y,z), (.12,w+.10,h+.09), brown)
        warm = box(stage, f"{path}/WarmInterior{i}", (.116,y,z+.006), (.018,w-.045,h-.067), (.39,.205,.093))
        UsdShade.MaterialBindingAPI.Apply(warm.GetPrim()).Bind(mat)
        for j in range(2):
            zz = z-h*.36+j*h*.19
            box(stage, f"{path}/Shelf{i}_{j}", (.130,y,zz), (.022,w*.86,.028), (.16,.087,.042))
            for k in range(3+j):
                a = y-w*.29+k*w*.17+rng.uniform(-.05,.05)
                ball(stage, f"{path}/Cup{i}_{j}_{k}", (.144,a,zz+.042), (.009,.026,.037), (.52,.38,.22))
        for j, yy in enumerate((y-w/2,y,y+w/2)):
            box(stage, f"{path}/Mullion{i}_{j}", (.160, yy,z), (.036,.039,h), brown)
        for j, zz in enumerate((z+h/2,z-h/2,z+h*.20)):
            box(stage, f"{path}/Crossbar{i}_{j}", (.160,y,zz), (.036,w,.042), brown)
        for j in range(2):
            yy = y+(j-.5)*w*.58
            zz = z+h*(.37-.07*j)
            pipe(stage, f"{path}/LampCord{i}_{j}", ((.145,yy,z+h*.49),(.145,yy,zz)), .008, INK)
            glow = ball(stage, f"{path}/LampGlow{i}_{j}", (.152,yy,zz), (.013,.073,.022), (.93,.70,.36))
            UsdShade.MaterialBindingAPI.Apply(glow.GetPrim()).Bind(amber)
    pipe(stage, path+"/DoorHandle", ((.185,.49,1.31),(.256,.49,1.28),(.268,.49,1.0),(.256,.49,.87),(.184,.49,.83)), .031, metal)
    # Keep hospitality details close to the wall, outside the clear doorway.
    for j, yy in enumerate((-2.43, 2.48)):
        box(stage,f"{path}/Planter{j}",(.27,yy,.21),(.37,.34,.42),(.082,.108,.100))
        box(stage,f"{path}/PlanterLip{j}",(.27,yy,.414),(.39,.36,.033),(.121,.152,.139))
        for k in range(12):
            x,a,z = rng.uniform(.125,.41),yy+rng.uniform(-.13,.13),rng.uniform(.464,.623)
            tint = rng.choice(((.13,.21,.10),(.16,.24,.13),(.082,.15,.096)))
            ball(stage,f"{path}/LeafCanopy{j}_{k}",(x,a,z),(.050,.056,.059),tint)
    for i,y in enumerate((-1.65,0,1.66)):
        box(stage, f"{path}/UpperWindow{i}", (.025,y,4.22), (.06,.79,.98), brown)
        box(stage, f"{path}/UpperGlass{i}", (.061,y,4.24), (.014,.69,.86), (.071,.092,.105))
    # Background street furniture affects the rendered context only.
    for i in range(7):
        y = -4.6-i*3.46
        a = .30+i%3*.059
        box(stage, f"{path}/Townhouse{i}", (-1.83,y,2.85), (3.6,3.39,5.7 if i%2 else 6.2), (a,a*.86,a*.72))
        for k in range(3):
            zz = 1.17+k*1.75
            for j in (-1,1):
                suffix = f"{i}_{k}_{j+1}"
                box(stage, f"{path}/TownFrame{suffix}", (.02,y+j*.84,zz), (.06,1.02,1.34), (.52,.47,.40))
                box(stage, f"{path}/TownGlass{suffix}", (.061,y+j*.84,zz), (.018,.85,1.17), (.12,.146,.15))
    for i in range(5):
        y = -2.55-i*4.02
        pipe(stage, f"{path}/Trunk{i}", ((6.10,y,.05),(6.09,y,1.38),(5.94,y+.08,2.82),(6.03,y,4.72)), .160, brown)
        for j in range(7):
            s = rng.choice((-1,1)); rx, ry = rng.uniform(.3,1), rng.uniform(.35,1.28)
            zz=2.0+j*.34
            pipe(stage, f"{path}/Branch{i}_{j}", ((6.02,y,zz),(6.02+s*rx*.61,y+ry*.35,zz+.50),
                                                   (6.02+s*rx,y+ry,zz+1.1)), .054-j*.004, brown)
        box(stage, f"{path}/Bollard{i}", (6.04,y+1.1,.43), (.09,.09,.86), INK)
    for i in range(6):
        y = -7-i*5.65
        x = 7.75
        hue = ((.23,.28,.30),(.26,.07,.043),(.15,.18,.20))[i%3]
        box(stage,f"{path}/CarBody{i}",(x,y,.46),(1.69,3.7,.58),hue)
        box(stage,f"{path}/CarCabin{i}",(x,y-.12,.855),(1.48,1.81,.58),(.102,.13,.15))
        for j, (a,b) in enumerate(((-1,-1),(-1,1),(1,-1),(1,1))):
            ball(stage, f"{path}/Tire{i}_{j}",(x+a*.83,y+b*1.17,.275),(.145,.28,.28),INK)
    for i in range(19):
        y, x = rng.uniform(-15,4), rng.uniform(.1,3.7)
        ball(stage, f"{path}/Leaf{i}", (x,y,.006),(.028,.011,.004), (.28,.13,.043))


def cafe(stage, path, cfg):
    (x0, x1), (y0, y1), (z0, z1) = cfg["building"]
    w = cfg["door"]["width"]
    h = cfg["door"]["height"]
    box(stage, path+"/Sidewalk", (1.65,0,-0.12), (10.8,5.9,0.20), SLATE)
    for j in range(7):
        box(stage, f"{path}/Paving{j}", (j*1.17,0,-0.014), (0.012,6,0.004), (0.080,0.12,0.15))
    box(stage, path+"/Building", ((x0+x1)/2, (y0+y1)/2, (z0+z1)/2), (x1-x0, y1-y0, z1-z0), CREAM)
    # Decorative panels are thin and don't cut into the solid CFD façade.
    box(stage, path+"/DoorFrame", (0.025,0,h/2), (0.055,w+0.14,h+0.11), INK)
    box(stage, path+"/DoorGlass", (0.058, 0, h/2), (0.022,w,h-0.04), (0.075,0.20,0.24))
    box(stage, path+"/DoorDivider", (0.077, 0, h/2), (0.014,0.038,h), INK)
    for side in (-1,1):
        y = side*1.76
        box(stage, f"{path}/WindowFrame_{'L' if side<0 else 'R'}", (0.025,y,1.54), (0.052,1.44,1.42), INK)
        box(stage, f"{path}/Glass_{'L' if side<0 else 'R'}", (0.058,y,1.54), (0.020,1.30,1.27), (0.16,0.31,0.32))
    box(stage, path+"/SignBand", (0.057,0,2.82), (0.095,5.64,0.61), (0.16,0.28,0.26))
    box(stage, path+"/RoofTrim", (0,0,3.49), (0.061,5.68,0.07), (0.15,0.17,0.18))


def wind_arrow(stage, path, sign):
    y, z = -2.62, 0.085
    c = (0.20, 0.69, 0.88)
    box(stage, path+"/Shaft", (5.62,y,z), (1.48,0.063,0.03), c)
    head = UsdGeom.Mesh.Define(stage, path+"/Head")
    tail, tip = 5.62+sign*0.54, 5.62+sign*1.08
    head.CreatePointsAttr([Gf.Vec3f(tail, y-0.18, z), Gf.Vec3f(tip,y,z), Gf.Vec3f(tail, y+0.18,z)])
    head.CreateFaceVertexCountsAttr([3]); head.CreateFaceVertexIndicesAttr([0,1,2]); head.CreateDoubleSidedAttr(True)
    color(head, c)


def ramp(value, vmax):
    if vmax <= 0 or value <= 0:
        return None
    lo = vmax / 300
    if value < lo:
        return None
    u = min(1, math.log(value/lo)/math.log(300)) * (len(PALETTE)-1)
    j = min(len(PALETTE)-2, int(u))
    return tuple(a+(b-a)*(u-j) for a,b in zip(PALETTE[j], PALETTE[j+1]))


class Diorama:
    def __init__(self, stage, cfg, path, shift, geom, street=False):
        self.stage, self.path = stage, path
        self.shift, self.geom, self.street = shift, geom, street
        anchor = UsdGeom.Xform.Define(stage, path)
        move(anchor, (0,shift,0))
        anchor.AddRotateZOp().Set(0 if street else DIORAMA_ANGLE)
        if not street:
            cafe(stage, path, cfg)
        x, y, z = (sum(pair)/2 for pair in geom["box"])
        length, width, height = cfg["generator"]["size"]
        if not street:
            box(stage, path+"/Generator", (x,y,z), (length,width,height), (0.55,0.022,0.024))
            box(stage, path+"/Handle", (x,y,height-0.014), (length*0.66,0.055,0.037), INK)
        else:
            # Reference-style frame and tank inside the same approximate CFD envelope.
            for name, pos, size, rgb in (
                ("Tank", (x,y,height-.086), (length*.90,width*.92,.113), (.57,.022,.024)),
                ("TankTop", (x,y,height-.025), (length*.83,width*.86,.026), (.67,.035,.029)),
                ("Engine", (x+.034,y,.123), (.251,width*.79,.186), (.045,.049,.049)),
                ("Controller", (x-.133,y+.047,.179), (.143,width*.68,.191), (.046,.056,.059)),
                ("EngineCover", (x+.086,y+width*.42,.142), (.159,.029,.162), (.34,.024,.022)),
                ("MountBar", (x+.005,y+width*.51,.276), (.24,.028,.035), INK)):
                box(stage,path+"/"+name,pos,size,rgb)
            ball(stage,path+"/FuelCap",(x-.099,y+.023,height-.007),(.031,.031,.012),INK)
            ball(stage,path+"/Starter",(x+.086,y+width*.50,.142),(.052,.015,.054),(.48,.071,.061))
            ball(stage,path+"/EngineHub",(x+.086,y+width*.553,.142),(.014,.006,.015),(.077,.073,.069))
            for j in range(7):
                box(stage,f"{path}/EngineFin{j}",(x-.014+j*.016,y+width*.49,.101),(.007,.007,.078),(.18,.18,.17))
            for j in range(2):
                ball(stage,f"{path}/Outlet{j}",(x-.136+j*.059,y+width*.514,.171),(.019,.009,.021),(.090,.106,.110))
            for j in range(6):
                box(stage,f"{path}/WarningStripe{j}",(x-.172+j*.009,y+width*.463,.237),(.006,.002,.005),(.72,.58,.37))
        box(stage, path+"/GeneratorBase", (x,y,0.035), (length,width,0.068), INK)
        r = cfg["exhaust"]["port_width"]
        port = UsdGeom.Cylinder.Define(stage, path+"/Port")
        port.CreateAxisAttr("X"); port.CreateRadiusAttr(r*.44); port.CreateHeightAttr(.026)
        move(port, (geom["port_x"],y,cfg["exhaust"]["port_z"]))
        color(port, INK)
        if not street:
            wind_arrow(stage, path+"/Wind", geom["wind_sign"])
        if street:
            for i, side in enumerate((-1, 1)):
                yy = y+side*(width/2+.018)
                pipe(stage, f"{path}/FrameRail{i}", ((x-length/2-.027,yy,.043),(x-length/2-.027,yy,height+.027),
                    (x+length/2+.027,yy,height+.027),(x+length/2+.027,yy,.043),(x-length/2-.027,yy,.043)), .024, INK)
            for i in range(10):
                box(stage,f"{path}/Grille{i}",(x-.167+i*.032,y-width/2-.012,.12),(.015,.015,.11),(.093,.10,.102))
        for key, rgb in (("node_a", (0.91,0.55,0.11)), ("node_b", (0.09,0.72,0.82))):
            p = geom[key]
            suffix = key[-1].upper()
            a = key == "node_a"
            if a:
                box(stage, path+"/MountA", (p[0],y+.171,p[2]), (.089,.067,.075), (.21,.22,.22))
                pipe(stage, path+"/CableA", ((p[0],p[1],p[2]-.047),(p[0]+.014,p[1],.13),(p[0]+.083,y+.175,.099)), .007, INK)
            else:
                box(stage, path+"/MountB", (.054,p[1],p[2]), (.073,.084,.092), (.30,.29,.26))
                box(stage, path+"/PowerBank", (.087,p[1],1.26), (.042,.066,.126), INK)
                for j,zz in enumerate((1.228,1.292)):
                    box(stage,path+f"/PowerBand{j}",(.113,p[1],zz),(.012,.084,.010),PLASTIC)
                pipe(stage,path+"/CableB",((.116,p[1],1.454),(.126,p[1]+.01,1.414),(.126,p[1]-.013,1.387),(.108,p[1],1.327)), .007, INK)
            lamps = sensor(stage, path+f"/Node{suffix}", p, cfg["node_size"], not a, 90 if a else 0)
            if key == "node_b":
                self.lamps = lamps
        self.lamp_emission = []
        for i, lamp in enumerate(self.lamps):
            base = path+f"/LampLook{i}"
            material = UsdShade.Material.Define(stage, base)
            shader = UsdShade.Shader.Define(stage, base+"/Surface")
            shader.CreateIdAttr("UsdPreviewSurface")
            shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*(x*.19 for x in LED[i])))
            shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(.32)
            emission = shader.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f)
            emission.Set(Gf.Vec3f(0))
            material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
            UsdShade.MaterialBindingAPI.Apply(lamp.GetPrim()).Bind(material)
            self.lamp_emission.append(emission)
        self.led = None

    def world(self, point):
        if self.street:
            return point[0], point[1]+self.shift, point[2]
        x, y, z = point
        theta = math.radians(DIORAMA_ANGLE)
        return x*math.cos(theta)-y*math.sin(theta), self.shift+x*math.sin(theta)+y*math.cos(theta), z

    def lamp(self, state, flash=False):
        if self.led == (state, flash):
            return
        self.led = state, flash
        for i, emission in enumerate(self.lamp_emission):
            emission.Set(Gf.Vec3f(*(x*(5 if flash else 1.3) for x in LED[i])) if state == i else Gf.Vec3f(0))


class Plume:
    """Stack of translucent scalar slices, backed by the actual OpenFOAM grid."""
    def __init__(self, stage, path, axes):
        import numpy as np
        self.np = np
        x,y,z = axes
        self.shape = (len(z), len(y), len(x))
        self.nx, self.nz, self.layers = len(x),len(z),len(y[::2])
        self.prefix = path.split('/')[-2]
        material = UsdShade.Material.Define(stage, path+"Look")
        shader = UsdShade.Shader.Define(stage, path+"Look/Surface")
        shader.CreateIdAttr("UsdPreviewSurface")
        uv = UsdShade.Shader.Define(stage, path+"Look/UV")
        uv.CreateIdAttr("UsdPrimvarReader_float2")
        uv.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
        uv.CreateOutput("result", Sdf.ValueTypeNames.Float2)
        tex = UsdShade.Shader.Define(stage, path+"Look/Texture")
        tex.CreateIdAttr("UsdUVTexture")
        self.file = tex.CreateInput("file", Sdf.ValueTypeNames.Asset)
        tex.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
        for axis in ("wrapS","wrapT"):
            tex.CreateInput(axis, Sdf.ValueTypeNames.Token).Set("clamp")
        tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(uv.ConnectableAPI(), "result")
        tex.CreateOutput("a", Sdf.ValueTypeNames.Float)
        tex.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
        shader.CreateInput("opacity", Sdf.ValueTypeNames.Float).ConnectToSource(tex.ConnectableAPI(), "a")
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(0))
        shader.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(tex.ConnectableAPI(), "rgb")
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(1)
        material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        self.mesh = UsdGeom.Mesh.Define(stage, path)
        pts, uvs = [], []
        stride = len(z)+2
        self.atlas_h = stride*self.layers
        for j,b in enumerate(y[::2]):
            low, high = 1-(j*stride+len(z)+.5)/self.atlas_h, 1-(j*stride+1.5)/self.atlas_h
            left,right = .5/len(x), 1-.5/len(x)
            pts.extend((Gf.Vec3f(x[0],b,z[0]),Gf.Vec3f(x[-1],b,z[0]),Gf.Vec3f(x[-1],b,z[-1]),Gf.Vec3f(x[0],b,z[-1])))
            uvs.extend((Gf.Vec2f(left,low),Gf.Vec2f(right,low),Gf.Vec2f(right,high),Gf.Vec2f(left,high)))
        self.mesh.CreatePointsAttr(pts)
        self.mesh.CreateFaceVertexCountsAttr([4]*self.layers)
        self.mesh.CreateFaceVertexIndicesAttr(list(range(len(pts))))
        self.mesh.CreateSubdivisionSchemeAttr("none")
        self.mesh.CreateDoubleSidedAttr(True)
        UsdGeom.PrimvarsAPI(self.mesh).CreatePrimvar("st",Sdf.ValueTypeNames.TexCoord2fArray,"vertex").Set(uvs)
        UsdShade.MaterialBindingAPI.Apply(self.mesh.GetPrim()).Bind(material)
        self.mesh.MakeInvisible()
        self.cached = {}
        self.files = {}

    def alpha(self, frame, vmax):
        key = id(frame)
        if key not in self.cached:
            np = self.np
            a = np.nan_to_num(np.asarray(frame["field"], dtype=np.float32)).reshape(self.shape)
            a = np.transpose(a[:,::2,:], (1,0,2))
            threshold = max(vmax/550, 1e-8)
            self.cached[key] = (np.clip(np.log1p(np.maximum(0,a-threshold)/threshold)/5,0,1)**1.22 * .48)
        return self.cached[key]

    def update(self, frames, t, vmax):
        if not frames or t <= 0:
            self.mesh.MakeInvisible()
            return
        from PIL import Image
        import bisect, hashlib
        key = round(t*2)
        if key not in self.files:
            at = key/2
            i = min(len(frames)-2,max(0,bisect.bisect_right([f["t"] for f in frames],at)-1))
            a,b = frames[i:i+2]
            f = min(1,(at-a["t"])/(b["t"]-a["t"]))
            alpha = self.alpha(a,vmax)*(1-f)+self.alpha(b,vmax)*f
            if not self.np.any(alpha):
                self.mesh.MakeInvisible()
                return
            rgba = self.np.zeros((self.atlas_h,self.nx,4),dtype=self.np.uint8)
            rgba[:,:,:3] = (112,213,222)
            for j,plane in enumerate(alpha):
                lo = j*(self.nz+2)+1
                rgba[lo:lo+self.nz,:,3] = (plane[::-1]*255).astype(self.np.uint8)
            path = ROOT/"work"/"lookdev"/f"{self.prefix}_{key}_{hashlib.sha1(rgba.tobytes()).hexdigest()[:10]}.png"
            if not path.exists():
                Image.fromarray(rgba).save(path)
            self.files[key] = path.as_posix()
        self.file.Set(self.files[key])
        self.mesh.MakeVisible()
