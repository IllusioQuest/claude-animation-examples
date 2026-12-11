"""Build the whole film 'AUSSCHUSS' into one .blend.

Usage:
    blender -b -P build.py -- [--out ausschuss.blend] [--only 1,2] [--final] [--quick]

--quick: for checking stills in a few minutes - no coat simulation, sound and events left as they are,
written to ausschuss_quick.blend (unless --out is given); the real file is not touched.

Scenes S1..S6 share one global timeline (frame numbers are absolute). Scene FILM
strings them together in the sequencer (plus the soundtrack if present).
"""
import sys
import os
import json
import math
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))
sys.path.insert(0, os.path.join(HERE, "seq"))
sys.path.insert(0, HERE)

import bpy
from mathutils import Vector
import core as C
import anim as A
import characters as CH
import props as P
import sets as S
import sets2 as S2
import rig as RG


def argv():
    a = sys.argv
    return a[a.index("--") + 1:] if "--" in a else []


class Ctx:
    pass


def make_decal(name, text, size, loc, rot, rig, bone, coll, color=(0.75, 0.03, 0.02)):
    ob = C.text(name, text, size=size, loc=loc, rot=rot, m=C.mat("stamp_red", color, rough=0.8, dirt=0.3, bump=0),
                coll=coll)
    frame = C.box(name + "_frame", (size * len(text) * 0.62, 0.002, size * 1.5), loc=loc, rot=rot,
                  m=C.mat("stamp_red"), bevel=0, coll=coll)
    frame.modifiers.new("wire", "WIREFRAME").thickness = size * 0.12
    RG.attach(ob, rig, bone)
    RG.attach(frame, rig, bone)
    return [ob, frame]


def build_characters(ctx):
    ch = ctx.chars
    C.set_coll(ch)
    ctx.hedda = CH.build_human("Hedda", ch)
    ctx.funke = CH.build_funke(ch)
    ctx.erf = CH.build_erfasser(ch)
    ctx.bello = CH.build_bello(ch)
    # villagers
    vill_specs = [
        ("Vendor", 1.0, 1.25, "man", {"coat": (0.45, 0.3, 0.2), "hat": (0.2, 0.2, 0.25)}),
        ("OldMan", 0.95, 1.1, "oldman", {"coat": (0.3, 0.32, 0.4), "hat": (0.55, 0.15, 0.1)}),
        ("Woman1", 0.95, 1.0, "woman", {"coat": (0.3, 0.38, 0.27), "coat2": (0.42, 0.18, 0.26),
                                         "scarf": (0.7, 0.5, 0.1)}),
        ("Woman2", 0.98, 1.15, "woman", {"coat": (0.3, 0.45, 0.4), "coat2": (0.5, 0.15, 0.1),
                                          "scarf": (0.2, 0.3, 0.6)}),
        ("Man2", 1.05, 0.95, "man", {"coat": (0.25, 0.3, 0.2), "hat": (0.4, 0.3, 0.2)}),
        ("Man3", 1.0, 1.1, "man", {"coat": (0.5, 0.45, 0.35), "hat": (0.15, 0.15, 0.15)}),
        ("Kid1", 0.62, 1.0, "kid", {"coat": (0.6, 0.2, 0.15), "trousers": (0.2, 0.25, 0.4)}),
        ("Kid2", 0.58, 1.0, "kid", {"coat": (0.2, 0.45, 0.6), "trousers": (0.3, 0.25, 0.2),
                                     "hair": (0.1, 0.07, 0.05)}),
        ("Woman3", 0.92, 1.05, "woman", {"coat": (0.45, 0.25, 0.3), "coat2": (0.2, 0.3, 0.25),
                                          "scarf": (0.6, 0.6, 0.55)}),
    ]
    ctx.vill = {}
    for i, (nm, h, g, st, pal) in enumerate(vill_specs):
        ctx.vill[nm] = CH.build_human(nm, ch, h=h, girth=g, style=st, palette=pal, seed=40 + i)
    ctx.actors = [ctx.hedda, ctx.funke, ctx.erf, ctx.bello] + list(ctx.vill.values())
    # decals (hidden until used)
    ctx.decal_bello = make_decal("decal_bello", "OBSOLETE", 0.045, (0.0, 0.0, 0.545), (0, 0, 0), ctx.bello.rig,
                                 "body", ch)
    ctx.decal_funke = make_decal("decal_funke", "OBSOLETE", 0.022, (0.0, -0.103, 0.215), (90, 0, 0),
                                 ctx.funke.rig, "body", ch)
    ctx.decal_hedda = make_decal("decal_hedda", "OBSOLETE", 0.03, (0.0, -0.165, 1.68), (80, 0, 0),
                                 ctx.hedda.rig, "head", ch)
    ctx.decal_erf = make_decal("decal_erf", "OBSOLETE", 0.04, (0.0, -0.145, 2.04), (90, 0, 0), ctx.erf.rig,
                               "head", ch)
    for d in ctx.decal_bello + ctx.decal_funke + ctx.decal_hedda + ctx.decal_erf:
        A.hide(d, 0, True)
    # Erfasser's red scanner beam (spot light on the head)
    beam = P.point_light("erf_beam", (0, -0.2, 1.95), 0, (1.0, 0.05, 0.02), 0.02, coll=ch, kind="SPOT", spot=25,
                         rot=(80, 0, 0))
    RG.attach(beam, ctx.erf.rig, "head")
    ctx.erf_beam = beam
    # Funke's eye light (small warm point light that makes the eye glow onto surroundings)
    fl = P.point_light("funke_eyelight", (0, -0.16, 0.462), 0, (1.0, 0.55, 0.15), 0.02, coll=ch)
    RG.attach(fl, ctx.funke.rig, "head")
    ctx.funke_light = fl


def offstage_all(ctx, F, keep=()):
    for a in ctx.actors:
        if a not in keep:
            a.offstage(F)


def new_seq_scene(ctx, idx, name, f0, f1, world, colls):
    sc = bpy.data.scenes.new(name)
    sc.frame_start = f0
    sc.frame_end = f1
    S.setup_render(sc, preview=not ctx.final)
    sc.world = world
    for c in colls:
        sc.collection.children.link(c)
    lights = C.collection(name + "_lights")
    sc.collection.children.link(lights)
    cams = C.collection(name + "_cams")
    sc.collection.children.link(cams)
    ctx.seq[idx] = {"scene": sc, "lights": lights, "cams": cams, "f0": f0, "f1": f1}
    return sc, lights, cams


def set_end(ctx, idx, f1):
    ctx.seq[idx]["f1"] = f1
    ctx.seq[idx]["scene"].frame_end = f1


def shot(ctx, idx, name, f0, keys, lens=35, dof=None):
    """keys: list of (frame, loc, target[, lens]). Adds marker binding at f0."""
    s = ctx.seq[idx]
    cam = A.camera(name, s["cams"], lens=lens)
    for k in keys:
        fr, loc, tgt = k[0], k[1], k[2]
        A.cam_key(cam, fr, loc, tgt, k[3] if len(k) > 3 else lens)
    mk = s["scene"].timeline_markers.new(name, frame=f0)
    mk.camera = cam
    if s["scene"].camera is None:
        s["scene"].camera = cam
    if dof:
        cam.data.dof.use_dof = True
        cam.data.dof.aperture_fstop = dof[1]
        cam.data.dof.focus_distance = dof[0]
    return cam


HANDHELD = {  # camera name -> (rotation noise in radians, frequency)
    "S1_c2_sneak": (0.004, 1.2), "S3_c5_dance": (0.006, 2.0), "S3_c5b_kids": (0.006, 2.0),
    "S4_c1_grab": (0.01, 2.5), "S4_c1b_mouth": (0.012, 2.5), "S4_c2_alley": (0.012, 2.5), "S4_c3_bolts": (0.01, 2.5),
    "S4_c5_scrap": (0.012, 2.5), "S4_c7_resolve": (0.004, 1.0), "S5_c6_uprising": (0.008, 2.0),
    "S5_c7_run": (0.012, 2.5), "S5_c8_out": (0.012, 2.5), "S5_c1b_sneak": (0.004, 1.2), "S5_c3a_ahead": (0.004, 1.2),
    "S5_c6a_burst": (0.008, 2.0), "S5_c6a_leap": (0.01, 2.2), "S5_c7b_runclose": (0.012, 2.5),
}


def handheld_pass(ctx):
    """Action shots get a hand-held camera: rotation noise restricted to the shot's range."""
    for i, s in ctx.seq.items():
        sc = s["scene"]
        mk = sorted(((m.frame, m.camera) for m in sc.timeline_markers if m.camera), key=lambda x: x[0])
        for j, (f0, cam) in enumerate(mk):
            spec = HANDHELD.get(cam.name)
            if not spec:
                continue
            f1 = mk[j + 1][0] - 1 if j + 1 < len(mk) else s["f1"]
            A.shake(cam, f0, f1, amp=spec[0], freq=spec[1], path="rotation_euler")


CLEAR = {  # camera name -> distance: static junk closer than this in the middle of the frame is hidden
    "S1_c7_hold": 1.8,
}


def check_glides():
    """Report objects that glide to or from 'offstage' (parked far below the ground) instead of switching
    hard: a smooth curve there makes things rise out of / sink into the floor in front of the camera."""
    n = 0
    for o in bpy.data.objects:
        ad = o.animation_data
        fc = ad.action.fcurves.find("location", index=2) if ad and ad.action else None
        if not fc:
            continue
        kp = list(fc.keyframe_points)
        for a, b in zip(kp, kp[1:]):
            if (a.co[1] <= -100) != (b.co[1] <= -100) and a.interpolation != "CONSTANT" and b.co[0] - a.co[0] > 1.5:
                print("WARNING glide to/from offstage:", o.name, round(a.co[0]), "->", round(b.co[0]))
                n += 1
    print("glide check:", n, "problems")


def clear_foreground(ctx):
    """Junk piles are random: hide pieces that end up right in front of the lens in close shots."""
    from mathutils import Vector
    for i, s in ctx.seq.items():
        sc = s["scene"]
        mk = sorted(((m.frame, m.camera) for m in sc.timeline_markers if m.camera), key=lambda x: x[0])
        for j, (f0, cam) in enumerate(mk):
            near = CLEAR.get(cam.name)
            if not near:
                continue
            f1 = mk[j + 1][0] - 1 if j + 1 < len(mk) else s["f1"]
            found = set()
            for f in range(f0, f1 + 1, 4):
                sc.frame_set(f)
                sc.view_layers[0].update()
                dg = sc.view_layers[0].depsgraph
                m = cam.evaluated_get(dg).matrix_world
                fr = cam.data.view_frame(scene=sc)
                for u in range(2, 9):
                    for v in range(1, 9):
                        p_ = fr[2].lerp(fr[1], u / 10).lerp(fr[3].lerp(fr[0], u / 10), v / 10)
                        o = m.translation
                        d = (m @ p_ - o).normalized()
                        hit, loc, n, k, ob, mat = sc.ray_cast(dg, o, d, distance=near)
                        if hit and ob.name.startswith(("scrap_", "junk")):
                            found.add(ob.name)
            for name in sorted(found):
                ob = bpy.data.objects[name]
                ad = ob.animation_data
                fh = ad.action.fcurves.find("hide_render") if ad and ad.action else None
                after = bool(fh.evaluate(f1 + 1) > 0.5) if fh else False
                keys = ((f0, True), (f1 + 1, after)) if fh else ((0, False), (f0, True), (f1 + 1, False))
                for fr_, hid in keys:
                    ob.hide_render = ob.hide_viewport = hid
                    ob.keyframe_insert("hide_render", frame=fr_)
                    ob.keyframe_insert("hide_viewport", frame=fr_)
                for fc in ob.animation_data.action.fcurves:
                    if fc.data_path.startswith("hide"):
                        for kp in fc.keyframe_points:
                            kp.interpolation = "CONSTANT"
            print("clear", cam.name, sorted(found))


def trim_overrun(f_end):
    """Keys a sequence set past its own end (walks that run on, sirens, loops) would play into the next
    sequence: hold the value at the last frame and drop everything later. The next sequence is not built yet,
    so every key beyond f_end belongs to an earlier one."""
    n = 0
    for act in bpy.data.actions:
        for fc in act.fcurves:
            kp = fc.keyframe_points
            late = [k for k in kp if k.co[0] > f_end + 0.5]
            if not late:
                # pin the value at the last frame: otherwise the next sequence's first key interpolates
                # backwards into this one (Hedda's legs straightening in the chair before the cut)
                if len(kp) and max(k.co[0] for k in kp) < f_end - 0.5 and not fc.modifiers:
                    kp.insert(f_end, fc.evaluate(f_end), options={"FAST"})
                    fc.update()
                continue
            if all(k.co[0] > f_end + 0.5 for k in kp):
                continue  # nothing of this curve plays inside the film so far
            v = fc.evaluate(f_end)
            for k in sorted(late, key=lambda k: -k.co[0]):
                kp.remove(k, fast=True)
            k = kp.insert(f_end, v, options={"FAST"})
            n += len(late)
            fc.update()
    return n


def main():
    args = argv()
    out = os.path.join(HERE, "ausschuss.blend")
    only = None
    final = "--final" in args
    quick = "--quick" in args
    if quick:
        out = os.path.join(HERE, "ausschuss_quick.blend")
    if "--out" in args:
        out = args[args.index("--out") + 1]
    if "--only" in args:
        only = [int(x) for x in args[args.index("--only") + 1].split(",")]
    t0 = time.time()
    C.reset()
    base = bpy.context.scene
    base.name = "_BUILD"
    ctx = Ctx()
    ctx.final = final
    ctx.seq = {}
    ctx.ground_skip = []  # (rig name, f0, f1): seated on something, feet may hang
    ctx.carry_ranges = []  # (actor, f0, f1): she carries Funke, arms cradle him (applied after all sequences)
    ctx.lib = C.collection("Lib")
    base.collection.children.link(ctx.lib)
    P.mats()
    P.scrap_library(ctx.lib)
    ctx.chars = C.collection("Characters")
    base.collection.children.link(ctx.chars)
    build_characters(ctx)
    print("characters", round(time.time() - t0, 1))
    ctx.c_scrap = C.collection("Scrapyard"); base.collection.children.link(ctx.c_scrap)
    ctx.scrap = S.build_scrapyard(ctx.c_scrap, ctx.lib)
    ctx.c_city = ctx.scrap["city"]
    base.collection.children.link(ctx.c_city)
    ctx.c_ws = C.collection("Workshop"); base.collection.children.link(ctx.c_ws)
    ctx.ws = S2.build_workshop(ctx.c_ws)
    ctx.c_vil = C.collection("Village"); base.collection.children.link(ctx.c_vil)
    ctx.vil = S2.build_village(ctx.c_vil)
    ctx.c_dep = C.collection("Depot"); base.collection.children.link(ctx.c_dep)
    ctx.dep = S2.build_depot(ctx.c_dep)
    import dressing
    dressing.village(ctx.vil, ctx.c_vil, S2.VILLAGE)
    dressing.scrapyard(ctx.scrap, ctx.c_scrap)
    dressing.workshop(ctx.ws, ctx.c_ws, S2.WORKSHOP)
    dressing.depot(ctx.dep, ctx.c_dep, S2.DEPOT, S2.HALL)
    ctx.c_props = C.collection("Props"); base.collection.children.link(ctx.c_props)
    C.set_coll(ctx.c_props)
    ctx.truck = P.reclamation_truck("truck", (0, 0, -300), 0, ctx.c_props)
    print("sets", round(time.time() - t0, 1))
    import importlib
    F = 1
    ctx.bounds = {}
    for i in range(1, 7):
        if not os.path.exists(os.path.join(HERE, "seq", f"seq{i}.py")):
            break
        mod = importlib.import_module(f"seq{i}")
        n_ev = len(A.EVENTS)
        F_end = mod.build(ctx, F)
        for ev in A.EVENTS[n_ev:]:
            ev["seq"] = i
        ctx.bounds[i] = (F, F_end)
        print(f"trim seq{i}", trim_overrun(F_end))
        print(f"seq{i}", F, F_end, round(time.time() - t0, 1), flush=True)
        F = F_end + 1
    total_end = F - 1
    def lap(what):
        print(f"pass {what}", round(time.time() - t0, 1), flush=True)
    import relief
    if not quick:  # the look-only passes: skipped for a quick stills check
        relief.apply(ctx)
    lap("relief")
    if not quick:
        dressing.animate(ctx)
    lap("dressing")
    if not quick:
        handheld_pass(ctx)
    lap("handheld")
    import life
    if not quick:
        life.apply(ctx, total_end)
    lap("life")
    # no instant starts or stops: accelerate and brake over a few frames (inside shots, on the ground)
    nsm = ntu = 0
    for i, sq in sorted(ctx.seq.items()):
        scn = sq["scene"]
        cuts = sorted(m.frame for m in scn.timeline_markers)
        for actor in ctx.actors:
            if actor.rig.name in scn.objects:
                nsm += len(A.smooth_starts(actor.rig, sq["f0"], sq["f1"], cuts, fps=scn.render.fps))
                ntu += len(A.smooth_starts(actor.rig, sq["f0"], sq["f1"], cuts, fps=scn.render.fps,
                                           jump=math.radians(150), path="rotation_euler", idxs=(2,), per=1.5))
    print("smoothed starts/stops", nsm, "turns", ntu)
    lap("smooth")
    import carry
    for actor, c0, c1, *opt in ctx.carry_ranges:  # after every sequence: nothing later re-keys the arms
        carry.apply(ctx, actor, ctx.funke, c0, c1, run=bool(opt and opt[0]))
    lap("carry")
    if not quick:
        clear_foreground(ctx)  # last, on the final layout: earlier passes still move things
    lap("foreground")
    check_glides()
    lap("glides")
    import cloth
    if not quick:
        bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)  # the cloth cache lives next to the saved file
        cloth.apply(ctx, total_end)
    print("life pass", round(time.time() - t0, 1))
    # FILM scene with sequencer
    film = bpy.data.scenes.new("FILM")
    film.frame_start = 1
    film.frame_end = total_end
    S.setup_render(film, preview=not final)
    film.use_nodes = False
    se = film.sequence_editor_create()
    for i in sorted(ctx.seq):
        s = ctx.seq[i]
        st = se.sequences.new_scene(f"S{i}", s["scene"], channel=1, frame_start=s["f0"])
        st.frame_final_start = s["f0"]
        st.frame_final_end = s["f1"] + 1
    # events for the sound pipeline - and the soundtrack made from them right away, so the strip below has
    # this build's length (made afterwards, the strip kept the previous length and cut the sound short)
    import subprocess
    if not quick:
        with open(os.path.join(HERE, "sound", "events.json"), "w") as fh:
            json.dump({"fps": C.FPS, "end": total_end, "bounds": ctx.bounds, "events": A.EVENTS}, fh, indent=0)
        r = subprocess.run(["python3", os.path.join(HERE, "sound", "make_sound.py")], cwd=HERE)
        if r.returncode:
            print("WARNING: make_sound.py failed - run it by hand and rebuild for a matching soundtrack strip")
    snd = os.path.join(HERE, "sound", "soundtrack.wav")
    if not os.path.exists(snd):
        snd = os.path.join(HERE, "sound", "soundtrack.ogg")
    if os.path.exists(snd):
        se.sequences.new_sound("soundtrack", snd, channel=2, frame_start=1)
    film.render.image_settings.file_format = "FFMPEG"
    film.render.ffmpeg.format = "MPEG4"
    film.render.ffmpeg.codec = "H264"
    film.render.ffmpeg.audio_codec = "AAC"
    film.render.filepath = "//render/ausschuss_"
    for i in sorted(ctx.seq):
        sc = ctx.seq[i]["scene"]
        sc.render.filepath = f"//render/S{i}/f_"
    if bpy.context.window:
        bpy.context.window.scene = film
    # remove build scene (constraints/inverses are baked into data)
    bpy.data.scenes.remove(base)
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    print("saved", out, "frames", total_end, round(time.time() - t0, 1))
    # the coat caches: bind the details and bake in a fresh session on the saved file (baked in here
    # they did not end up on disk)
    if quick:
        return
    subprocess.run([bpy.app.binary_path, "-b", out, "--python", os.path.join(HERE, "tools", "bake_cloth.py")],
                   check=True)
    print("cloth baked to disk", round(time.time() - t0, 1))


if __name__ == "__main__":
    main()
