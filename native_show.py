"""Fullscreen native Isaac Sim viewport with one sensor HUD. Space: play/pause; Esc: exit."""
import argparse
import bisect
import csv
import ctypes
import math
import os
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true')
    args = parser.parse_args()
    from isaacsim import SimulationApp
    display = ctypes.windll.user32
    w, h = display.GetSystemMetrics(0), display.GetSystemMetrics(1)
    app = SimulationApp({'headless': False, 'hide_ui': True, 'width': w, 'height': h,
                         'window_width': w, 'window_height': h, 'renderer': 'RayTracedLighting', 'anti_aliasing': 2,
                         'extra_args': ['--/app/window/fullscreen=true', '--/app/window/noDecorations=true',
                                        '--/app/window/saveSizeOnExit=false', '--/app/viewport/grid/enabled=false']})
    try:
        run(app, args)
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close(wait_for_replicator=False, skip_cleanup=True)


def run(app, args):
    import carb
    import carb.input
    import numpy as np
    import omni.appwindow
    import omni.ui as ui
    from dataclasses import replace
    from omni.kit.viewport.utility import get_active_viewport_window
    from omni.kit.widget.viewport import ViewportWidget
    from PIL import Image, ImageDraw, ImageFont
    from pxr import Gf, UsdGeom, UsdLux
    from device import series
    from plume_image import Projection
    from render_scene import build
    from tracer_scale import UNIT, ALARM, signal

    window = omni.appwindow.get_default_app_window()
    window.set_fullscreen(True)
    carb.settings.get_settings().set('/app/window/hideUi', True)
    cam, machine, cfg, geom = build(app, live=True)
    stage = cam.GetPrim().GetStage()
    # Ground arrow: the same 1.5 m/s wind that carries the calculated plume.
    wx, wy = geom['wind_x'], geom['wind_y']; wind = math.hypot(wx, wy)
    dx, dy = wx/wind, wy/wind; nx, ny = -dy, dx
    cx, cy = 1.75, -2.70
    total, head, half, wing = 1.10, .36, .036, .14
    tail = (cx-dx*total/2, cy-dy*total/2)
    neck = (cx+dx*(total/2-head), cy+dy*(total/2-head))
    tip = (cx+dx*total/2, cy+dy*total/2)
    arrow = UsdGeom.Mesh.Define(stage, '/World/Set/WindArrow')
    arrow.CreatePointsAttr([Gf.Vec3f(x, y, .012) for x, y in (
        (tail[0]+nx*half, tail[1]+ny*half), (neck[0]+nx*half, neck[1]+ny*half),
        (neck[0]+nx*wing, neck[1]+ny*wing), tip,
        (neck[0]-nx*wing, neck[1]-ny*wing), (neck[0]-nx*half, neck[1]-ny*half),
        (tail[0]-nx*half, tail[1]-ny*half))])
    arrow.CreateFaceVertexCountsAttr([7]); arrow.CreateFaceVertexIndicesAttr(list(range(7)))
    arrow.CreateDoubleSidedAttr(True)
    UsdGeom.Gprim(arrow).CreateDisplayColorAttr([Gf.Vec3f(.20, .69, .88)])
    def flow_arrow(path, x, center, direction, total, head=.09, half=.013, wing=.045):
        length = math.hypot(*direction); dy, dz = direction[0]/length, direction[1]/length
        ny, nz = -dz, dy; cy, cz = center
        tail = (cy-dy*total/2, cz-dz*total/2)
        neck = (cy+dy*(total/2-head), cz+dz*(total/2-head))
        tip = (cy+dy*total/2, cz+dz*total/2)
        points = [(x, tail[0]+ny*half, tail[1]+nz*half), (x, neck[0]+ny*half, neck[1]+nz*half),
                  (x, neck[0]+ny*wing, neck[1]+nz*wing), (x, tip[0], tip[1]),
                  (x, neck[0]-ny*wing, neck[1]-nz*wing), (x, neck[0]-ny*half, neck[1]-nz*half),
                  (x, tail[0]-ny*half, tail[1]-nz*half)]
        mesh = UsdGeom.Mesh.Define(stage, path)
        mesh.CreatePointsAttr([Gf.Vec3f(*point) for point in points])
        mesh.CreateFaceVertexCountsAttr([7]); mesh.CreateFaceVertexIndicesAttr(list(range(7)))
        mesh.CreateDoubleSidedAttr(True)
        UsdGeom.Gprim(mesh).CreateDisplayColorAttr([Gf.Vec3f(.62, .90, .96)])
    flow_arrow('/World/Set/FlowNear', .62, (-1.30, .55), (.97, .24), .32)
    flow_arrow('/World/Set/FlowRise', .52, (-.86, 1.02), (.90, .44), .28)
    # Red LED illuminates the adjacent white plastic only when the alarm is active.
    bx, by, bz = geom['node_b']
    spill = UsdLux.SphereLight.Define(stage, '/World/AlarmSpill')
    spill.CreateRadiusAttr(.0025); spill.CreateColorAttr(Gf.Vec3f(1, .055, .025))
    spill.AddTranslateOp().Set(Gf.Vec3d(bx+.023, by+.018, bz+.014))
    spill_level = spill.CreateIntensityAttr(0.)
    host = get_active_viewport_window()
    host.viewport_api.updates_enabled = False
    overlay = host.get_frame('DYM fullscreen')
    fonts = Path(os.environ.get('WINDIR', r'C:\Windows'))/'Fonts'
    font = lambda size, bold=False: ImageFont.truetype(str(fonts/('segoeuib.ttf' if bold else 'segoeui.ttf')), size)

    def tag_picture(label, rgb):
        im = Image.new('RGBA', (158, 26)); d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, 157, 25), radius=13, fill=(20, 36, 45, 232), outline=(83, 108, 112, 255))
        d.ellipse((10, 10, 16, 16), fill=rgb)
        d.text((24, 13), label, font=font(12, True), fill=(235, 244, 242), anchor='lm')
        provider = ui.ByteImageProvider(); provider.set_bytes_data(list(im.tobytes()), [158, 26])
        return ui.ImageWithProvider(provider, width=158, height=26, opaque_for_mouse_events=False)

    with overlay:
        with ui.ZStack():
            vp = ViewportWidget(camera_path=str(cam.GetPrim().GetPath()), resolution='fill_frame')
            fog = ui.ByteImageProvider()
            fog_widget = ui.ImageWithProvider(fog, width=ui.Percent(100), height=ui.Percent(100),
                                              fill_policy=ui.IwpFillPolicy.IWP_STRETCH, opaque_for_mouse_events=False)
            tag_frame = ui.Frame(opaque_for_mouse_events=False)
            with tag_frame:
                with ui.ZStack():
                    tags = []
                    for label, rgb in (('А · На генераторі', (255, 183, 143)), ('Б · Біля дверей', (140, 213, 231))):
                        with ui.Placer(offset_x=0, offset_y=0) as placer:
                            tag_picture(label, rgb)
                        tags.append(placer)
            with ui.VStack():
                ui.Spacer()
                with ui.HStack(height=241):
                    ui.Spacer()
                    hud = ui.ByteImageProvider()
                    panel = ui.ImageWithProvider(hud, width=244, height=241, opaque_for_mouse_events=False)
                    ui.Spacer(width=18)
                ui.Spacer(height=24)

    with (ROOT/'near.csv').open() as stream:
        reader = csv.reader(stream); next(reader)
        frames = [dict(t=float(t), a=float(a), b=float(b)) for t, a, b in reader]
    # Raw probes, common fixed units. Never map a probe's own maximum to 100.
    rows = [replace(r, co_a=f['a']/UNIT, co_b=f['b']/UNIT, pm_b=f['b']/UNIT, led=signal(f['b']))
            for r, f in zip(series('near', frames, 1), frames)]
    rows = [r for r in rows if r.t <= 15]
    times = [r.t for r in rows]
    # Exactly the OpenFOAM tracer snapshots behind the sensor series.
    pack = np.load(ROOT/'field_near.npz')
    field_frames = [{'t': float(t), 'field': v} for t, v in zip(pack['times'], pack['values'])]
    peak = max(f['b'] for f in frames if f['t'] <= 15)
    vmax = max(float(np.max(f['field'])) for f in field_frames)
    cutoff = max(1e-8, min(vmax/620, peak/2))
    cloud = Projection([pack[k] for k in ('x', 'y', 'z')], field_frames, cutoff)
    small, normal, value, title = font(12), font(15), font(16, True), font(17, True)
    played = 0.; playing = False; exiting = False; prev = None; prev_plume = None; prev_led = None

    def event(e):
        nonlocal playing, played, exiting
        if e.type == carb.input.KeyboardEventType.KEY_PRESS:
            if e.input == carb.input.KeyboardInput.ESCAPE:
                exiting = True; return False
            if e.input == carb.input.KeyboardInput.SPACE:
                if played >= times[-1]: played = 0.
                playing = not playing; return False
        return True

    keyboard = window.get_keyboard(); inputs = carb.input.acquire_input_interface()
    sub = inputs.subscribe_to_keyboard_events(keyboard, event)

    def refresh():
        nonlocal prev, prev_plume, prev_led
        idx = max(0, bisect.bisect_right(times, played)-1); row = rows[idx]
        key = (idx, playing, int(played))
        if key != prev:
            prev = key
            im = Image.new('RGBA', (244, 241)); d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, 243, 240), radius=12, fill=(15, 26, 28, 231), outline=(174, 194, 182, 110))
            green = '#b5edcc'; amber = '#dec599'; muted = '#a7b9b4'; white = '#edf2ef'
            accent = (green, '#efd17a', '#ff9983')[row.led]
            def text(x, y, msg, face=normal, color=white, anchor='lm'): d.text((x, y), str(msg), font=face, fill=color, anchor=anchor)
            def line(y): d.line((14, y, 229, y), fill='#41504d')
            text(14, 20, 'Біля дверей', title); d.ellipse((143, 16, 151, 24), fill=accent)
            text(229, 20, ('Зелений', 'Жовтий', 'Червоний')[row.led], small, accent, 'rm'); line(39)
            def metric(y, label, n): text(15, y, label, normal, muted); text(229, y, n, value, white, 'rm')
            num = lambda n: (f'{n:,.0f}'.replace(',', ' ') if n >= 1000 else f'{n:.2f}'.replace('.', ','))
            metric(58, 'Б · CO', num(row.co_b)); metric(83, 'Б · PM2.5', num(row.pm_b)); line(100)
            metric(119, 'А · CO', num(row.co_a)); metric(144, 'А · Шум', f'{row.noise} / 100'); line(162)
            text(15, 179, 'Генератор', normal, muted)
            text(229, 179, 'Працює' if row.running else 'Запуск' if playing else 'Вимкнено', normal, amber, 'rm')
            text(15, 200, f'Трасер ×10⁶ · поріг {ALARM:g}', small, muted)
            text(229, 200, f'Замір: {row.t} с', small, muted, 'rm'); line(215)
            action = 'повтор' if played >= times[-1] else 'пауза' if playing else 'далі' if played else 'пуск'
            text(15, 228, 'Пробіл — '+action, small); text(229, 228, 'Esc — вихід', small, muted, 'rm')
            hud.set_bytes_data(list(im.tobytes()), list(im.size))
        bright = bool(playing and row.led and int(played*2) % 2 == 0)
        if (row.led, bright) != prev_led:
            machine.lamp(row.led, bright)
            spill_level.Set((980 if bright else 520) if row.led == 2 else 0.)
            prev_led = row.led, bright
        tick = round(played*8)
        if tick != prev_plume:
            prev_plume = tick; t = tick/8
            ww, hh = window.get_size()
            size = (960, max(270, round(960*hh/ww)))
            im = cloud.render(t, vp.viewport_api.world_to_ndc, 0, size)
            fog.set_bytes_data(list(im.tobytes()), list(im.size))
        matrix = vp.viewport_api.world_to_ndc
        tw, th = tag_frame.computed_width, tag_frame.computed_height
        if tw > 0:
            for placer, point in zip(tags, (geom['node_a'], geom['node_b'])):
                ux, uy, _ = matrix.Transform(Gf.Vec3d(point[0], point[1], point[2]+.16))
                placer.visible = -1 < ux < 1 and -1 < uy < 1
                placer.offset_x = (1+ux)/2*tw-79
                placer.offset_y = (1-uy)/2*th-44

    def advance(dt):
        nonlocal played, playing
        if playing:
            played = min(float(times[-1]), played+dt)
            if played >= times[-1]: playing = False

    def draw(n):
        for _ in range(n): refresh(); app.update()

    def key(k):
        for evt in (carb.input.KeyboardEventType.KEY_PRESS, carb.input.KeyboardEventType.KEY_RELEASE):
            carb.input.acquire_input_provider().buffer_keyboard_key_event(keyboard, evt, k, 0); draw(3)

    try:
        draw(20)
        if not window.is_fullscreen(): raise RuntimeError('Kit did not enter fullscreen')
        if args.smoke:
            from omni.kit.renderer_capture import acquire_renderer_capture_interface
            key(carb.input.KeyboardInput.SPACE); assert playing
            advance(6); draw(12); assert prev_led[0] == 2 and prev_plume == 48
            screen = ROOT/'captures'/'isaac-fullscreen.png'; screen.parent.mkdir(exist_ok=True); screen.unlink(missing_ok=True)
            cap = acquire_renderer_capture_interface(); cap.capture_next_frame_swapchain(str(screen), window); draw(6); cap.wait_async_capture(window)
            assert screen.is_file() and window.is_fullscreen()
            key(carb.input.KeyboardInput.SPACE); assert not playing
            advance(3); assert played == 6
            key(carb.input.KeyboardInput.SPACE); advance(15); draw(4); assert played == 15 and not playing
            key(carb.input.KeyboardInput.SPACE); draw(2); assert played == 0 and playing and prev_led[0] == 0
            key(carb.input.KeyboardInput.ESCAPE); assert exiting
            print('NATIVE_OK: fullscreen, CFD, red lamp, Space pause/replay, Esc', flush=True)
        else:
            last = time.monotonic()
            while app.is_running() and not exiting:
                now = time.monotonic(); advance(min(.20, now-last)); last = now; refresh(); app.update()
    finally:
        inputs.unsubscribe_to_keyboard_events(keyboard, sub)


if __name__ == '__main__': main()
