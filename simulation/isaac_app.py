"""Three-scene Isaac Sim presentation for the DYM prototype."""
import argparse
import bisect
import os
from pathlib import Path
import time
import traceback

from device import series
from model import RESULTS, change_percent, grid, load_results, read_config, scene, time_average


class Playback:
    def __init__(self, duration):
        self.duration = duration
        self.step, self.t, self.running = 0, 0., False

    def advance(self):
        if self.running:
            return
        if self.step == 2:
            self.step, self.t = 0, 0.
        elif self.t >= self.duration:
            self.step += 1
            self.t = 0.
        else:
            self.running = True

    def tick(self, seconds):
        if self.running:
            self.t = min(self.duration, self.t + 3.5*seconds)
            self.running = self.t < self.duration


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--capture-device", type=Path)
    p.add_argument("--capture-far", type=Path)
    p.add_argument("--capture-ui", type=Path)
    p.add_argument("--results", type=Path, default=RESULTS)
    args = p.parse_args()
    cfg = read_config()
    data = load_results(cfg, args.results, cases=("near", "far"))
    if not all(c in data for c in ("near", "far")):
        p.error("Missing OpenFOAM exports: run run_cfd.cmd all first")
    from isaacsim import SimulationApp
    app = SimulationApp({"headless": False, "width": 1440, "height": 900, "hide_ui": False,
                         "renderer": "RayTracedLighting", "anti_aliasing": 2,
                         "extra_args": ["--/rtx/ecoMode/enabled=false", "--/app/viewport/grid/enabled=false"]})
    try:
        run(app, args, cfg, data)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close(wait_for_replicator=False, skip_cleanup=True)


def run(app, args, cfg, data):
    import carb
    import carb.input
    import omni.appwindow
    import omni.ui as ui
    import omni.usd
    from omni.kit.viewport.utility import get_active_viewport_window, capture_viewport_to_buffer
    from omni.kit.widget.viewport import ViewportWidget
    from PIL import Image, ImageDraw, ImageFont
    from pxr import Gf, UsdGeom
    from scene_usd import Diorama, aim, light, move, sidewalk_street
    from plume_image import Projection

    settings = carb.settings.get_settings()
    settings.set("/app/window/hideUi", True)
    settings.set("/app/window/title", "ДИМ · Демонстрація")
    ctx = omni.usd.get_context()
    if not ctx.get_stage():
        ctx.new_stage()
    for _ in range(8):
        app.update()
    stage = ctx.get_stage()
    light(stage)
    host = get_active_viewport_window()
    host.viewport_api.updates_enabled = False
    for name in ("Stage", "Property", "Console", "Content", "Layer", "Layers", "Render Settings", "Variants"):
        win = ui.Workspace.get_window(name)
        if win:
            win.visible = False

    cases = ("near", "far")
    panels = []
    cam = UsdGeom.Camera.Define(stage,"/World/DemoCamera")
    cam.CreateFocalLengthAttr(34)
    cam.CreateProjectionAttr("perspective")
    cam.CreateHorizontalApertureAttr(36)
    cam.CreateVerticalApertureAttr(27)
    cam.CreateClippingRangeAttr(Gf.Vec2f(.02,46))

    def position_camera(i):
        shift = i*90
        aim(cam, (7.35,6.75+shift,3.28), (2.19,.84+shift,.74))

    for i, case in enumerate(cases):
        shift = i*90
        street = f"/World/Street{i}"
        move(UsdGeom.Xform.Define(stage,street), (0,shift,0))
        sidewalk_street(stage,street,cfg)
        panels.append(Diorama(stage, cfg, f"/World/Trial{i}", shift, scene(cfg,case), True))
    position_camera(0)

    timing = cfg["timing"]
    end = timing["duration"]
    player = Playback(end)
    frames = [data[c]["frames"] for c in cases]
    times = [f['t'] for f in frames[0]]
    peak = max(f["b"] for run in frames for f in run) or 1
    peak_a = max(f["a"] for run in frames for f in run) or 1
    vmax = max(v for run in frames for f in run for v in f['field'] if v is not None)
    # One visibility scale for both scenes, including diluted flow near the entry.
    cutoff = max(1e-8, min(vmax/620, peak/4))
    clouds = [Projection(grid(cfg), run,cutoff) for run in frames]
    telemetry = [series(c,f,peak,reference_a=peak_a) for c,f in zip(cases,frames)]
    averages = {key: [time_average(f,key,timing['average_from'],end) for f in frames] for key in ("a","b")}
    delta = change_percent(*averages['b'], floor=1e-12)
    fa = Path(os.environ.get("WINDIR", r"C:\Windows"))/"Fonts"
    fonts = {}

    def font(size, bold=False):
        key = size,bold
        if key not in fonts:
            fonts[key] = ImageFont.truetype(str(fa/("segoeuib.ttf" if bold else "segoeui.ttf")),size)
        return fonts[key]

    colors = dict(base="#101b24", panel="#14242d", rule="#2d424c", muted="#9cb6bf", white="#ebf4f2",
                  mint="#9ae7d0", orange="#ffb78f", sky="#8cd5e7", green="#7bdfaf", amber="#f1cb74", red="#ff8e7f")

    def layer(w,h):
        im = Image.new("RGBA",(w,h),(0,0,0,0))
        draw = ImageDraw.Draw(im)

        def text(x,y,msg,size=16,c='white',b=False,anchor=None):
            draw.text((x,y),str(msg),fill=colors.get(c,c),font=font(size,b),anchor=anchor)
        return im,draw,text

    class Picture:
        def __init__(self,w,h,stretch=False):
            self.w,self.h = w,h
            self.provider = ui.ByteImageProvider()
            if stretch:
                self.widget = ui.ImageWithProvider(self.provider, width=ui.Percent(100), height=ui.Percent(100),
                                     fill_policy=ui.IwpFillPolicy.IWP_STRETCH,opaque_for_mouse_events=False)
            else:
                self.widget = ui.ImageWithProvider(self.provider,width=w,height=h,opaque_for_mouse_events=False)

        def show(self, image):
            self.provider.set_bytes_data(list(image.tobytes()), [self.w,self.h])

    def legend_picture(picture, msg, accent):
        im,d,txt = layer(picture.w,picture.h)
        d.rounded_rectangle((0,0,picture.w-1,picture.h-1),radius=8,fill="#132630",outline="#536c70")
        txt(picture.w//2,picture.h//2,msg,14,accent,True,'mm')
        picture.show(im)

    viewport_frame = host.get_frame("DYM / Show")

    def build_labels():
        overlay = ui.Frame(opaque_for_mouse_events=False)
        tags = []
        with overlay:
            with ui.ZStack():
                for message, color in (("А · На генераторі","orange"), ("Б · Біля дверей","sky")):
                    with ui.Placer(offset_x=0,offset_y=0) as marker:
                        tag = Picture(148,28)
                    legend_picture(tag,message,color)
                    tags.append(marker)
        return overlay,tags

    with viewport_frame:
        with ui.ZStack():
            ui.Rectangle(style={"background_color": 0xff171410})
            with ui.VStack(spacing=0):
                with ui.HStack(height=73):
                    ui.Spacer(width=21)
                    header = Picture(800,73)
                    ui.Spacer()
                    steps = Picture(285,73)
                    ui.Spacer(width=21)
                with ui.HStack(spacing=11):
                    ui.Spacer(width=10)
                    with ui.ZStack():
                        viewport = ViewportWidget(camera_path=str(cam.GetPrim().GetPath()), resolution='fill_frame')
                        fog = Picture(510,356,stretch=True)
                        labels, tag_items = build_labels()
                        with ui.Placer(offset_x=0,offset_y=0) as led_halo:
                            light_hint = Picture(23,23)
                        overview = Picture(1050,735,stretch=True)
                    with ui.ZStack(width=328):
                        ui.Rectangle(style={"background_color": 0xff2d2418,"border_radius": 8})
                        with ui.VStack():
                            board = Picture(328,566)
                            ui.Spacer()
                    ui.Spacer(width=10)
                with ui.HStack(height=80):
                    ui.Spacer(width=21)
                    footer = Picture(940,80)
                    ui.Spacer()
                    timebox = Picture(270,80)
                    ui.Spacer(width=21)

    def deco(key, idx):
        step, t, running = key
        result = step == 2
        title = ("Генератор збоку від входу", "Генератор далі від входу", "Що змінилося біля дверей")[step]
        im,_,text = layer(header.w,header.h)
        text(0,24,"ДИМ",27,'mint',True)
        text(78,15,title,23,'white',True)
        angle = abs(cfg['air']['wind_angle_deg'])
        speed = f"{cfg['air']['wind_speed']:g}".replace('.', ',')
        text(80,46,f"Прохід вільний  ·  Однаковий вітер: {speed} м/с, {angle}° до нормалі фасаду",14,'muted')
        header.show(im)
        im,d,text = layer(steps.w,steps.h)
        for i,s in enumerate(("Ближче","Далі","Підсумок")):
            x = i*92
            d.rounded_rectangle((x,23,x+85,51),radius=7,fill="#235448" if i==step else "#24353e")
            text(x+42,37,f"{i+1}  {s}",13,'mint' if i==step else 'muted',i==step,'mm')
        steps.show(im)
        if result:
            command, tip = "Почати спочатку", "Середні покази за однакового вітру, з 20 до 40 с."
        elif running:
            command, tip = None, "Вимірювання триває. Спалах на вузлі Б означає новий замір."
        elif t >= end:
            command, tip = ("Друга сцена" if step == 0 else "Показати порівняння"), "Вимірювання завершено."
        else:
            command, tip = "Увімкнути генератор", "Біля дверей — вузол Б, на генераторі — вузол А."
        im,d,text = layer(footer.w,footer.h)
        if command:
            d.rounded_rectangle((0,22,81,59),radius=8,fill='#99dcc8')
            text(40,40,"ПРОБІЛ",14,'#143530',True,'mm')
            text(96,40,command,20,'white',True,'lm')
            text(356,41,tip,14,'muted',False,'lm')
        else:
            text(0,38,"Збір даних",21,'mint',True,'lm')
            text(140,39,tip,15,'muted',False,'lm')
        footer.show(im)
        im,d,text = layer(timebox.w,timebox.h)
        if not result:
            text(270,25,f"{int(t):02} / {end} с",15,'white',True,'ra')
            d.rounded_rectangle((0,56,269,60),radius=2,fill=colors['rule'])
            if t:
                d.rounded_rectangle((0,56,int(269*t/end),60),radius=2,fill=colors['mint'])
        timebox.show(im)

    def table(step, idx, running):
        comparison = step == 2
        im,d,text = layer(board.w,board.h)
        text(19,19,"ПОРІВНЯННЯ" if comparison else "ПОКАЗИ ДАТЧИКІВ",14,'mint',True)
        text(19,44,"Результат біля входу" if comparison else "ДИМ наживо",24,'white',True)
        d.line((19,83,309,83),fill=colors['rule'])

        def row(y,label,value,accent='white'):
            text(19,y,label,15,'muted')
            text(307,y,value,15,accent,True,'ra')
            d.line((19,y+30,309,y+30),fill=colors['rule'])

        def index(value):
            return '<0,1' if 0 < value < 0.05 else f'{value:.1f}'.replace('.', ',')

        if comparison:
            delta_text = 'Немає оцінки' if delta is None else 'Зросло' if delta > 0 else 'Зменшилось' if delta < 0 else 'Без змін'
            text(19,103,delta_text,37,'mint' if delta is not None and delta < 0 else 'orange',True)
            difference = 100*(averages['b'][1]-averages['b'][0])/peak
            text(20,158,f"{difference:+.1f} поділок індексу у вузлі Б".replace('.', ','),15,'muted')
            text(19,213,"Показник",13,'muted'); text(223,213,"Ближче",13,'orange',True,'ra'); text(307,213,"Далі",13,'mint',True,'ra')
            d.line((19,238,309,238),fill=colors['rule'])
            for q,(label,a,b) in enumerate((("Від фасаду","1 м","5 м"),("Ліворуч від дверей","1,8 м","1,8 м"),
                    ("Вузол А · CO", *(index(100*x/peak_a) for x in averages['a'])),
                    ("Вузол Б · CO", *(index(100*x/peak) for x in averages['b'])),
                    ("Вузол Б · PM2.5", *(index(100*x/peak) for x in averages['b'])))):
                y = 252+q*42
                text(19,y,label,14,'muted'); text(223,y,a,15,'white',True,'ra'); text(307,y,b,15,'white',True,'ra')
                d.line((19,y+29,309,y+29),fill=colors['rule'])
            text(19,482,"Індекси спільного CFD-трасера.",14,'muted')
            if delta is not None and delta < 0:
                text(19,508,"За цього вітру ближня позиція",14,'muted')
                text(19,529,"дала більше домішки біля входу.",14,'muted')
            else:
                text(19,508,"Більша відстань не гарантує",14,'muted')
                text(19,529,"меншого внеску за цього вітру.",14,'muted')
        else:
            s = telemetry[step][idx]
            hue, label = (('green','Зелений'),('amber','Жовтий'),('red','Червоний'))[s.led]
            text(19,105,"А  /  НА ГЕНЕРАТОРІ",13,'orange',True)
            status = "Працює" if s.running else "Запускається" if running else "Вимкнено"
            row(132,"Стан", status, 'orange' if s.running or running else 'muted')
            row(171,"Шум · умовна шкала", f'{s.noise}/100')
            row(210,"CO · відносний індекс", index(s.co_a))
            text(19,258,"Б  /  БІЛЯ ДВЕРЕЙ",13,'sky',True)
            row(284,"CO · відносний індекс", index(s.co_b))
            row(323,"PM2.5 · відносний індекс", index(s.pm_b))
            row(362,"Індикатор на корпусі", label,hue)
            row(414,"Передано пакетів Wi-Fi",s.delivered)
            text(19,470,"Один пакет від кожного вузла раз на 5 с.",13,'muted')
            text(19,495,"Блакитний шлейф — розраховане поле.",13,'muted')
            text(19,520,"Покази модельні, не у ppm чи мкг/м³.",13,'muted')
        board.show(im)

    previous, plume_key, layout = None,None,None
    last_fog = None
    last_halo = None
    stills = [None,None]
    scheduled = [False,False]

    def flashing(s,t,now,running):
        if not running or t < times[1]:
            return False
        return t-s.t < 1.5 or (s.led != 0 and int(now*5)%2 == 0)

    def compare_picture():
        im,d,txt = layer(overview.w,overview.h)
        d.rectangle((0,0,overview.w,overview.h),fill=colors['base'])
        for i,img in enumerate(stills):
            w=518
            x=i*532
            d.rounded_rectangle((x,67,x+w-1,653),radius=9,fill=colors['panel'])
            if img:
                new_h = int(w*img.height/img.width)
                im.paste(img.resize((w,new_h),Image.Resampling.LANCZOS),(x,(735-new_h)//2))
            else:
                txt(x+259,363,"Готуємо кадр…",17,'muted',False,'mm')
            txt(x+15,88,("01   Ближня позиція", "02   Дальня позиція")[i],23,('orange','mint')[i],True)
            txt(x+15,616,("1 м від фасаду", "5 м від фасаду")[i],19,'white',True)
        overview.show(im)

    def save_still(step):
        from omni.kit.renderer_capture import convert_raw_bytes_to_list
        img_fog = last_fog

        def received(buffer, length, width, height, pixel_format):
            if not width or not height or length < width*height*4:
                scheduled[step] = False
                return
            pixels = bytes(convert_raw_bytes_to_list(buffer,length,width,height,pixel_format))
            img = Image.frombytes('RGBA',(width,height),pixels)
            if img_fog is not None:
                img.alpha_composite(img_fog.resize(img.size,Image.Resampling.BILINEAR))
            stills[step] = img
            if player.step == 2:
                compare_picture()

        scheduled[step] = True
        capture_viewport_to_buffer(viewport.viewport_api,received)

    def refresh(now):
        nonlocal previous,plume_key,layout,last_fog,last_halo
        step,t,running = player.step,player.t,player.running
        if step != layout:
            labels.visible = step != 2
            led_halo.visible = step != 2
            fog.widget.visible = step != 2
            overview.widget.visible = step == 2
            if step == 2:
                compare_picture()
            else:
                position_camera(step)
                plume_key = None
                if step == 0:
                    stills[:] = [None,None]
                    scheduled[:] = [False,False]
            layout = step
        idx = max(0,bisect.bisect_right(times,t)-1)
        key = step,int(t),running
        if key != previous:
            deco(key,idx)
            if previous is None or step != previous[0] or table.last != (idx,running):
                table(step,idx,running)
                table.last = idx,running
            previous = key
        if step != 2:
            pkey = step,round(t*2)
            if pkey != plume_key:
                last_fog = clouds[step].render(t,viewport.viewport_api.world_to_ndc,panels[step].shift,(fog.w,fog.h))
                fog.show(last_fog)
                plume_key = pkey
            if t >= end and not scheduled[step]:
                save_still(step)
        for i,p in enumerate(panels):
            s = telemetry[i][-1 if step == 2 else idx if step == i else 0]
            blink = step == i and flashing(s,t,now,running)
            p.lamp(s.led,blink)
        if step != 2:
            w,h = labels.computed_width,labels.computed_height
            matrix = viewport.viewport_api.world_to_ndc
            s = telemetry[step][idx]
            blink = flashing(s,t,now,running)
            bx,by,bz = panels[step].world(panels[step].geom['node_b'])
            depth = cfg['node_size'][2]
            lx,ly,_ = matrix.Transform(Gf.Vec3d(bx+depth/2+.005,by+.018,bz+.034-s.led*.010))
            led_halo.offset_x,led_halo.offset_y = (1+lx)*w/2-11,(1-ly)*h/2-11
            led_halo.visible = w>0 and abs(lx)<1 and abs(ly)<1
            if (s.led,blink) != last_halo:
                im,dr,_ = layer(23,23)
                rgb = ((116,244,171),(255,211,93),(255,112,95))[s.led]
                for radius,alpha in ((10,28),(7,59),(5,90),(3,255)) if blink else ((5,45),(3,226)):
                    dr.ellipse((11-radius,11-radius,11+radius,11+radius),fill=(*rgb,alpha))
                light_hint.show(im)
                last_halo = s.led,blink
            for marker,name,lift in zip(tag_items,('node_a','node_b'),(.19,.14)):
                x,y,z = panels[step].world(panels[step].geom[name])
                xx,yy,_ = matrix.Transform(Gf.Vec3d(x,y,z+lift))
                px,py = (1+xx)*w/2-74,(1-yy)*h/2-14
                marker.visible = w>0 and 0<px<w-148 and 0<py<h-28
                if marker.visible:
                    marker.offset_x,marker.offset_y=px,py

    window = omni.appwindow.get_default_app_window()
    keyboard = window.get_keyboard()
    inputs = carb.input.acquire_input_interface()

    def on_key(event):
        if event.input != carb.input.KeyboardInput.SPACE:
            return True
        if event.type == carb.input.KeyboardEventType.KEY_PRESS:
            if player.step == 2 or player.t < end or stills[player.step] is not None:
                player.advance()
        return False

    sub = inputs.subscribe_to_keyboard_events(keyboard,on_key)

    def render(frames_count):
        for _ in range(frames_count):
            refresh(time.monotonic())
            app.update()

    def capture(path):
        if not path:
            return
        from omni.kit.renderer_capture import acquire_renderer_capture_interface
        path = path.resolve()
        path.parent.mkdir(parents=True,exist_ok=True)
        path.unlink(missing_ok=True)
        cp = acquire_renderer_capture_interface()
        cp.capture_next_frame_swapchain(str(path),window)
        render(5)
        cp.wait_async_capture(window)
        if not path.is_file():
            raise RuntimeError(f"Missing capture: {path}")

    try:
        if args.smoke:
            render(15)

            def space():
                provider = carb.input.acquire_input_provider()
                for kind in (carb.input.KeyboardEventType.KEY_PRESS, carb.input.KeyboardEventType.KEY_RELEASE):
                    provider.buffer_keyboard_key_event(keyboard,kind,carb.input.KeyboardInput.SPACE,0)
                    render(3)

            space(); assert player.step == 0 and player.running
            player.tick(60); render(30); assert stills[0] is not None
            capture(args.capture_device)
            space(); assert player.step == 1 and not player.running
            space(); assert player.step == 1 and player.running
            player.tick(60); render(30); assert stills[1] is not None
            capture(args.capture_far)
            space(); assert player.step == 2 and not player.running
            render(24); capture(args.capture_ui)
            space(); assert player.step == 0 and not player.running and player.t == 0
            print("DYM_SMOKE_OK: near -> far -> compare -> reset using Space",flush=True)
        else:
            last = time.monotonic()
            while app.is_running():
                now = time.monotonic()
                player.tick(min(.2,now-last))
                last = now
                refresh(now)
                app.update()
    finally:
        inputs.unsubscribe_to_keyboard_events(keyboard,sub)


if __name__ == "__main__":
    main()
