"""Hedda carrying Funke - a layered system instead of one stiff pose.

Reference (researched): something precious is pressed high and tight against the chest, held mostly from the
front, hands offset (one higher, one lower), elbows tucked; a living load clings. Without arm swing the upper
body twists MORE while running and the load swings with it; the load lags the body, sinks after each foot
strike and springs back, slowly slides down and is hiked up with a quick hitch now and then. What reads as
fake: an upper body frozen like a block, a load glued to the body, symmetric arms.

Layers (applied after all sequences, per carry range):
1. CLUTCH - an asymmetric base hold (solved by IK in her chest space): her left hand high on his front, her
   right hand lower on his belly, elbows in; Funke sits high on her chest, slightly tilted, his claws
   gripping her coat.
2. torso - while running: a little hunch over him and stronger shoulder twist (the arms no longer swing).
3. spring - Funke's position relative to her chest is a damped spring driven by the real acceleration of
   the carry point (computed from her animated motion): he lags, sinks after each step and settles.
4. regrip - running, he slowly slides down; every 1.5-2.5 s she hikes him up (dip, pop, overshoot, settle).
5. hands - IK on both forearms with targets that ride along with his spring motion, so her hands stay on him
   and her elbows flex as he sinks.
6. Funke's own secondary motion - legs dangle and swing behind the bounce, head and antenna bob with a delay,
   running he looks back at the pursuer now and then (he is a robot: his head turns right round).
"""
import math
import random
import bpy
from mathutils import Vector, Matrix, Euler, Quaternion

import anim as A

# 1. base hold, solved by IK (her chest space: x = her left, y = up the spine, z = forward); the actor mirrors
# Y/Z of the _R bones
CLUTCH = {"upper_arm_L": (63, -7, 2), "forearm_L": (23, 48, -11), "hand_L": (28, 2, -40),
          "upper_arm_R": (44, 0, 2), "forearm_R": (21, -11, -16), "hand_R": (6, 5, -36)}
# (contacts placed on the surface of his round body - wrists ~4 cm off it, fingers along it - and solved
# with his body and head as obstacles, so neither forearm passes through him)
BODY_AT = Vector((0.02, -0.10, 0.33))   # Funke's body centre in her chest space: high, pressed to her chest
BODY_H = 0.3214                         # his body centre above his origin (feet)
ROT = (-90.0, 0.0, 6.0)                 # upright, facing forward, tilted a little (asymmetry)
ROBOT_LIMBS = {"leg_L": (30, 0, 8), "leg_R": (22, 0, 4), "foot_L": (-20, 0, 0), "foot_R": (-25, 0, 0),
               "arm_L": (-55, 0, -35), "arm_R": (-50, 0, -30), "fore_L": (45, 0, 0), "fore_R": (40, 0, 0)}


def rot_matrix():
    return Euler([math.radians(a) for a in ROT], "XYZ").to_matrix().to_4x4()


def origin_at():
    """Funke's origin (feet) in her chest space."""
    return BODY_AT - rot_matrix().to_3x3() @ Vector((0, 0, BODY_H))


def place(actor, robot, f):
    """Key Funke at frame f in the base hold; attach him to her chest at f afterwards."""
    cm = A.world_matrix_at(actor.rig, f, "chest")
    loc, rot, _ = (cm @ Matrix.Translation(origin_at()) @ rot_matrix()).decompose()
    ob = robot.rig
    ob.location = loc
    ob.rotation_euler = rot.to_euler("XYZ", ob.rotation_euler)
    ob.keyframe_insert("location", frame=f)
    ob.keyframe_insert("rotation_euler", frame=f)


def _chest_mats(actor, f0, f1):
    sc = bpy.context.scene
    out = {}
    for f in range(f0 - 2, f1 + 3):
        sc.frame_set(f)
        out[f] = (actor.rig.matrix_world @ actor.rig.pose.bones["chest"].matrix).copy()
    return out


def _spring(chest, f0, f1, fps, run, rnd):
    """Funke's offset from the base hold (her chest space), per frame."""
    p = {f: chest[f] @ BODY_AT for f in chest}
    # step frequency ~ 4.5/s running, 2/s walking; spring at 1.5x (no resonance), damping 0.45
    w = 2 * math.pi * (1.5 * (4.5 if run else 2.0))
    zeta = 0.45
    d = Vector(); v = Vector()
    sub = 8
    out = {}
    for f in range(f0, f1 + 1):
        if (p[f + 1] - p[f]).length > 0.5 or (p[f] - p[f - 1]).length > 0.5:
            d = Vector(); v = Vector()  # a cut (she jumps to another place): start the spring afresh
            out[f] = d.copy()
            continue
        a_w = (p[f + 1] - 2 * p[f] + p[f - 1]) * fps * fps
        R = chest[f].to_3x3().normalized()
        a = R.transposed() @ a_w
        dt = 1.0 / fps / sub
        for _ in range(sub):
            acc = -w * w * d - 2 * zeta * w * v - a
            v += acc * dt
            d += v * dt
        if d.length > 0.05:
            d = d.normalized() * 0.05
        out[f] = d.copy()
    # 4. running: slow slide down along her chest, hiked up now and then
    if run:
        f = f0 + rnd.randint(30, 45)
        slide = {}
        start = f0
        while f < f1 - 10:
            for g in range(start, f):  # slides down 4 cm until the hitch
                slide[g] = -0.04 * (g - start) / max(1, f - start)
            # dip (anticipation), pop, overshoot, settle
            keys = [(f, -0.04), (f + 2, -0.05), (f + 6, 0.025), (f + 9, -0.006), (f + 14, 0.0)]
            for (fa, ya), (fb, yb) in zip(keys, keys[1:]):
                for g in range(fa, fb):
                    t = A.ease((g - fa) / (fb - fa))
                    slide[g] = ya + (yb - ya) * t
            start = f + 14
            f = start + rnd.randint(36, 60)
        for g in range(start, f1 + 1):
            slide[g] = -0.04 * (g - start) / max(1, f1 - start) * 0.5
        for g in out:
            out[g] = out[g] + Vector((0, slide.get(g, 0.0), 0))
    return out


def _ensure_ik(actor, name, bone, pole_dir):
    """IK on the forearm (chain of 2) with a target and a pole empty, both children of her chest bone."""
    rig = actor.rig
    tgt = bpy.data.objects.get(name + "_tgt")
    if tgt is None:
        coll = rig.users_collection[0]
        tgt = bpy.data.objects.new(name + "_tgt", None); coll.objects.link(tgt)
        pole = bpy.data.objects.new(name + "_pole", None); coll.objects.link(pole)
        for e in (tgt, pole):
            e.parent = rig; e.parent_type = "BONE"; e.parent_bone = "chest"
            e.empty_display_size = 0.03
        pb = rig.pose.bones[bone]
        c = pb.constraints.new("IK"); c.name = "carry_ik"
        c.target = tgt; c.pole_target = pole; c.chain_count = 2
        c.influence = 0.0
        c.keyframe_insert("influence", frame=0)
    return bpy.data.objects[name + "_tgt"], bpy.data.objects[name + "_pole"], rig.pose.bones[bone].constraints["carry_ik"]


def _bone_local(rig, p_world):
    """A world point in the chest bone's local space (where the bone-parented empties live: relative to the
    bone's tail)."""
    cm = rig.matrix_world @ rig.pose.bones["chest"].matrix
    return cm.inverted() @ p_world - Vector((0, rig.pose.bones["chest"].length, 0))


def apply(ctx, actor, robot, f0, f1, run=False):
    rnd = random.Random(f0)
    fps = bpy.context.scene.render.fps
    # 1. base hold keys (replacing walk/run swing and gestures in the range)
    A._replace_keys(actor, CLUTCH, f0, f1, 6)
    A._replace_keys(robot, ROBOT_LIMBS, f0, f1, 6)
    # 2. torso while running: a little hunch over him, stronger shoulder twist
    if run:
        A.add_rot_delta(actor, "chest", (6, 0, 0), f0, f1)
        A.add_rot_delta(actor, "spine", (3, 0, 0), f0, f1)
        act = actor.rig.animation_data.action
        fc = act.fcurves.find('pose.bones["chest"].rotation_euler', index=1)
        if fc:
            for kp in fc.keyframe_points:
                if f0 <= kp.co.x <= f1:
                    kp.co.y *= 1.7; kp.handle_left.y *= 1.7; kp.handle_right.y *= 1.7
            fc.update()
    # 3./4. spring + regrip: Funke's offset from the base hold
    chest = _chest_mats(actor, f0, f1)
    offs = _spring(chest, f0, f1, fps, run, rnd)
    R0 = rot_matrix()
    ob = robot.rig
    # through the Child Of that holds him (its inverse was set when he was picked up; the torso layer has
    # changed her chest since, so the chest at f0 is no longer the one the inverse was made from)
    con_c = None
    for c in ob.constraints:
        if c.type == "CHILD_OF" and c.target == actor.rig and c.subtarget == "chest":
            fcv = ob.animation_data.action.fcurves.find(f'constraints["{c.name}"].influence')
            if fcv and fcv.evaluate(f0 + 1) > 0.5:
                con_c = c
    pre = con_c.inverse_matrix.inverted() if con_c else chest[f0]

    def key_funke(press):
        for f in range(f0, f1 + 1):
            d = offs[f]
            tilt = Euler((d.z * 4.0, 0.0, -d.x * 3.0), "XYZ").to_matrix().to_4x4()  # he rocks a little with it
            basis = pre @ Matrix.Translation(origin_at() + d + press) @ R0 @ tilt
            loc, rot, _ = basis.decompose()
            ob.location = loc
            ob.rotation_euler = rot.to_euler("XYZ", ob.rotation_euler)
            ob.keyframe_insert("location", frame=f)
            ob.keyframe_insert("rotation_euler", frame=f)

    # pressed against her: move him back (towards her, along -z of her chest) until his back lies on her coat,
    # measured on the real meshes over the range (her coat and posture differ between scenes)
    from mathutils.bvhtree import BVHTree
    coat = ["Hedda_torso", "Hedda_lapel1", "Hedda_lapel-1", "Hedda_belt", "Hedda_scarfknot", "Hedda_collar",
            "Hedda_skirt", "Hedda_pouch"]
    sc_ = bpy.context.scene
    press = Vector()
    for it in range(3):
        key_funke(press)
        gaps = []
        for f in range(f0 + 2, f1 - 2, max(6, (f1 - f0) // 10)):
            sc_.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            verts, tris = [], []
            for nm in coat:
                o_ = bpy.data.objects.get(nm)
                if o_ is None or o_.hide_render:
                    continue
                e = o_.evaluated_get(dg); me = e.to_mesh(); base = len(verts)
                verts += [e.matrix_world @ v.co for v in me.vertices]
                tris += [[base + i for i in p_.vertices] for p_ in me.polygons]
                e.to_mesh_clear()
            tree = BVHTree.FromPolygons(verts, tris)
            e = bpy.data.objects["Funke_body"].evaluated_get(dg); me = e.to_mesh()
            gaps.append(min(tree.find_nearest(e.matrix_world @ v.co)[3] for v in list(me.vertices)[::2]))
            e.to_mesh_clear()
        g = sorted(gaps)[len(gaps) // 2]  # median over the range: lies on her most of the time
        print("carry press", f0, it, round(g, 3), [round(x, 3) for x in gaps])
        if g < 0.006:
            break
        press = press + Vector((0, 0, -(g - 0.003)))
    key_funke(press)
    # 5. hands: IK targets at the base-hold wrists, riding along with his offset; poles out and back
    sc = bpy.context.scene
    sc.frame_set(f0)
    rig = actor.rig
    for side, s in (("L", 1), ("R", -1)):
        tgt, pole, con = _ensure_ik(actor, f"Hedda_carry_{side}", f"forearm_{side}", s)
        wrist = rig.matrix_world @ rig.pose.bones[f"forearm_{side}"].tail
        elbow = rig.matrix_world @ rig.pose.bones[f"forearm_{side}"].head
        cm = rig.matrix_world @ rig.pose.bones["chest"].matrix
        out_ = cm.to_3x3() @ Vector((s * 0.25, -0.05, -0.15))
        base_t = _bone_local(rig, wrist); base_p = _bone_local(rig, elbow + out_)
        for f in range(f0, f1 + 1, 2):
            tgt.location = base_t + offs[f]
            tgt.keyframe_insert("location", frame=f)
        pole.location = base_p
        pole.keyframe_insert("location", frame=f0)
        con.influence = 0.0; con.keyframe_insert("influence", frame=f0 - 1)
        con.influence = 1.0; con.keyframe_insert("influence", frame=f0)
        con.influence = 1.0; con.keyframe_insert("influence", frame=f1)
        con.influence = 0.0; con.keyframe_insert("influence", frame=f1 + 1)
        for fcv in rig.animation_data.action.fcurves:
            if "carry_ik" in fcv.data_path:
                for kp in fcv.keyframe_points:
                    kp.interpolation = "CONSTANT"
    # pole angle: pick the one that puts the elbow where the base hold has it
    for side in ("L", "R"):
        pb = rig.pose.bones[f"forearm_{side}"]; con = pb.constraints["carry_ik"]
        con.mute = True  # the base hold's own elbow at f0 (FK)
        sc.frame_set(f0)
        want = (rig.matrix_world @ rig.pose.bones[f"upper_arm_{side}"].tail).copy()
        con.mute = False
        best = None
        def trial(ang):
            con.pole_angle = math.radians(ang)
            sc.frame_set(f0)
            return ((rig.matrix_world @ rig.pose.bones[f"upper_arm_{side}"].tail) - want).length
        for ang in (-180, -135, -90, -45, 0, 45, 90, 135):
            e_ = trial(ang)
            if best is None or e_ < best[0]:
                best = (e_, ang)
        for ang in [best[1] + d_ for d_ in range(-20, 21, 4)]:
            e_ = trial(ang)
            if e_ < best[0]:
                best = (e_, ang)
        con.pole_angle = math.radians(best[1])
        print(f"carry ik {side} pole angle {best[1]} elbow error {best[0]:.3f}")
    # 5b. contact: move each hand's IK target until the palm lies on his real surface (measured on his meshes)
    from mathutils.bvhtree import BVHTree
    for it in range(3):
        sc.frame_set(f0)
        dg = bpy.context.evaluated_depsgraph_get()
        tris = []
        verts = []
        for nm in ("Funke_body", "Funke_can", "Funke_neck"):
            o_ = bpy.data.objects.get(nm)
            if o_ is None:
                continue
            e = o_.evaluated_get(dg); me = e.to_mesh(); base = len(verts)
            verts += [e.matrix_world @ v.co for v in me.vertices]
            tris += [[base + i for i in p_.vertices] for p_ in me.polygons]
            e.to_mesh_clear()
        tree = BVHTree.FromPolygons(verts, tris)
        cm = rig.matrix_world @ rig.pose.bones["chest"].matrix
        moved = []
        for side in ("L", "R"):
            hb = rig.pose.bones[f"hand_{side}"]
            palm = rig.matrix_world @ (hb.head.lerp(hb.tail, 0.55))
            q, nrm, _, dist = tree.find_nearest(palm)
            if q is None:
                continue
            want_gap = 0.03  # about half the mitten's thickness (it presses in a little, no more)
            delta_w = (q - palm) * ((dist - want_gap) / max(dist, 1e-6))
            delta_l = cm.to_3x3().inverted() @ delta_w
            tgt = bpy.data.objects[f"Hedda_carry_{side}_tgt"]
            fcs = [tgt.animation_data.action.fcurves.find("location", index=i) for i in range(3)]
            for i, fcv in enumerate(fcs):
                for kp in fcv.keyframe_points:
                    if f0 <= kp.co.x <= f1:
                        kp.co.y += delta_l[i]; kp.handle_left.y += delta_l[i]; kp.handle_right.y += delta_l[i]
                fcv.update()
            moved.append(f"{side} {dist:.3f}")
        print("carry contact", f0, it, moved)
    # 6. Funke's own secondary motion: legs dangle behind the bounce, head and antenna bob, glances back
    glance = {}
    if run:
        f = f0 + rnd.randint(40, 60)
        while f < f1 - 30:
            yaw = rnd.choice((150.0, -150.0))
            for g in range(f, f + 26):
                t = (g - f)
                k = A.ease(t / 6) if t < 6 else (1.0 if t < 18 else 1 - A.ease((t - 18) / 7))
                glance[g] = yaw * k
            f += rnd.randint(70, 100)
    ys = {f: offs[f].y for f in offs}
    for f in range(f0, f1 + 1, 2):
        lag = ys.get(f - 3, 0.0)
        swing = max(-25.0, min(25.0, -lag * 700.0))
        hb = max(-12.0, min(12.0, -ys.get(f - 2, 0.0) * 300.0))
        robot.pose(f, {"leg_L": (30 + swing, 0, 8), "leg_R": (22 + swing * 0.8, 0, 4),
                       "head": (-6 + hb, glance.get(f, 0.0), 0), "antenna": (15 + hb * 2.0, 0, 20)})
