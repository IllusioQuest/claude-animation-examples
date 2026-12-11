"""Write a self-contained copy of a built blend for a render farm: the coat simulation baked into the file
itself (no blendcache folder), every external file packed. The original file is not touched.

    blender -b ausschuss.blend --python tools/pack_for_farm.py [-- out.blend] [--to-cycles] [--samples=64]

The farm renders the scene "FILM" (frames 1-6857, 24 fps); its sequencer strips pull in the six
sequence scenes. The soundtrack is packed into the file as a sound strip in FILM (sound/soundtrack.wav or .ogg).
"""
import os
import sys
import time
import bpy

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import cloth as CL

t0 = time.time()
src = bpy.data.filepath
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
CYCLES = "--to-cycles" in args  # (not "--cycles": the Cycles add-on parses argv and rejects it) farms that only render Cycles (lib/cycles_look.py keeps the EEVEE look)
SAMPLES = next((int(a.split("=")[1]) for a in args if a.startswith("--samples=")), 64)
files = [a for a in args if not a.startswith("--")]
out = files[0] if files else os.path.splitext(src)[0] + ("_farm_cycles.blend" if CYCLES else "_farm.blend")
out = os.path.abspath(out)
# continue as the farm file right away: freeing a disk bake below would otherwise delete the source
# file's blendcache_<name>/ folder (it now looks in blendcache_<farm name>/ instead)
bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
sc = next(s for s in bpy.data.scenes if s.name != "FILM" and "Hedda" in s.objects)
CL.bind_details(sc, bpy.data.objects["Hedda"])
total = want = 0
for o in sorted((o for o in bpy.data.objects if o.name.startswith("Hedda_skirt_cloth")), key=lambda o: o.name):
    cl = o.modifiers.get("cloth")
    if cl is None:
        continue
    pc = cl.point_cache
    with bpy.context.temp_override(scene=sc, object=o, active_object=o, point_cache=pc):
        bpy.ops.ptcache.free_bake()
    pc.use_disk_cache = False  # an in-memory cache is saved inside the .blend
    sc.frame_set(pc.frame_start)
    with bpy.context.temp_override(scene=sc, object=o, active_object=o, point_cache=pc):
        bpy.ops.ptcache.bake(bake=True)
    tok = pc.info.split()[0].replace(",", "") if pc.info else ""  # "1,057 frames ..."
    n = int(tok) if tok.isdigit() else 0
    total += n
    want += pc.frame_end - pc.frame_start + 1
    print(f"baked into file: {o.name} {pc.frame_start}-{pc.frame_end}: {pc.info}")
# the soundtrack strip: refreshed from the current sound file (the strip keeps the length it had when the
# blend was built)
film = bpy.data.scenes.get("FILM")
here = os.path.dirname(os.path.abspath(__file__))
snd = next((p_ for p_ in (os.path.join(here, "..", "sound", "soundtrack.wav"), os.path.join(here, "..", "sound", "soundtrack.ogg"))
            if os.path.exists(p_)), None)
if film and film.sequence_editor and snd:
    se = film.sequence_editor
    for st in [s_ for s_ in se.sequences_all if s_.type == "SOUND"]:
        se.sequences.remove(st)
    st = se.sequences.new_sound("soundtrack", os.path.abspath(snd), channel=2, frame_start=1)
    print("soundtrack strip", st.frame_final_start, "-", st.frame_final_end, "film ends", film.frame_end)
# final quality in every scene, whatever mode the source was built in (a plain build is preview quality:
# 25 % resolution, 1 sample). FILM writes a PNG sequence: a farm splits the range into parallel chunks,
# and a movie file per chunk would not join up; the sound is muxed afterwards (README).
import sets as S_
for s_ in bpy.data.scenes:
    S_.quality(s_, preview=False)
if CYCLES:
    import cycles_look
    cycles_look.apply(samples=SAMPLES)
if film:
    film.render.image_settings.file_format = "PNG"
    film.render.image_settings.color_mode = "RGB"
    film.render.image_settings.compression = 15
    film.render.filepath = "//render/film/f_"
    film.render.use_file_extension = True
    print("FILM", film.render.engine, film.render.resolution_x, film.render.resolution_y,
          film.render.resolution_percentage, "%", film.cycles.samples if CYCLES else film.eevee.taa_render_samples,
          "samples ->", film.render.filepath)
# every scene needs an active camera: farm preflights refuse a scene without one. FILM only plays its
# sequencer strips (with strips present Blender renders the sequencer, not the camera), so it gets a
# placeholder; the sequence scenes switch cameras with markers and get their first marker camera.
for s_ in bpy.data.scenes:
    if s_.camera is not None:
        continue
    if s_ == film:
        cd = bpy.data.cameras.new("FILM_placeholder_cam")
        co = bpy.data.objects.new("FILM_placeholder_cam", cd)
        s_.collection.objects.link(co)
        s_.camera = co
    else:
        mk = sorted((m for m in s_.timeline_markers if m.camera), key=lambda m: m.frame)
        if mk:
            s_.camera = mk[0].camera
    print("camera", s_.name, s_.camera.name if s_.camera else None)
# pack images, fonts, sounds, ...; then list anything that still points outside the file
bpy.ops.file.pack_all()
external = []
for coll in (bpy.data.images, bpy.data.fonts, bpy.data.sounds, bpy.data.movieclips, bpy.data.volumes,
             bpy.data.cache_files, bpy.data.libraries, bpy.data.texts):
    for d in coll:
        fp = getattr(d, "filepath", "")
        if fp and not getattr(d, "packed_file", None) and not getattr(d, "is_in_memory", False) \
                and fp != "<builtin>" and getattr(d, "source", "FILE") not in ("GENERATED", "VIEWER"):
            external.append((type(d).__name__, d.name, fp))
for o in bpy.data.objects:
    for m in o.modifiers:
        pc = getattr(m, "point_cache", None)
        if pc and pc.use_disk_cache:
            external.append(("PointCache", o.name, "disk cache"))
bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
print("FARM cloth frames in file", total, "of", want)
print("FARM external references left:", len(external))
for e in external:
    print("FARM EXTERNAL", *e)
print("FARM wrote", out, round(os.path.getsize(out) / 1e6, 1), "MB in", round(time.time() - t0, 1), "s")
