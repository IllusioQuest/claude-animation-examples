# Working notes for this repository

## AUSSCHUSS (ausschuss/) – how to work
- Talk to the user in German; everything inside the film is English.
- Render only extremely low-res previews; the user renders the final quality (farm file: `tools/pack_for_farm.py`).
- Keep working without asking for permission or decisions; commit and push after every step.
- **Check with many single test stills first, render clips/previews only once the stills are right.** Rendering
  takes very long: a handful of stills from several angles (plus measurements) answers most questions about
  poses, contacts and gaps. Motion clips only for questions that need motion, and only after the stills pass.
- For quick checks use `blender -b -P build.py -- --quick` (writes `ausschuss_quick.blend`, ~2-4 min: no coat
  simulation, no sound, no look-only passes). The full build (~25 min) only for previews and the farm file.
- Check physical plausibility with measurements, not only by eye: penetration (convex-hull overlap), real
  contact distances on the meshes, and the reduced physics test of the carry (see `lib/carry.py` header).
  A nearest-surface distance of 0 does not mean "touching" - it can mean "inside".
- Look at problems from several angles (front, side, 3/4, back) before calling them solved.
- Stills of a scene camera: `blender -b file -S <scene> -o path -F PNG -f a,b,c` (markers bind the cameras;
  `bpy.ops.render.render` after `frame_set` ignores them). For own test cameras bind them with timeline markers.
- Headless evaluation: `sc.frame_set(f); vl = sc.view_layers[0]; vl.update(); ob.evaluated_get(vl.depsgraph)`.
