"""Builds the Watcher ("???") for Static Hollow: model, rig, animations, .blend and .glb.

    pip install bpy pillow numpy
    python build_watcher.py                 # the-watcher.blend + the-watcher.glb
    python build_watcher.py --renders       # and the preview pictures

Proportions are measured off assets/img/title/watcher.png, where 8 image pixels = 1 Minecraft pixel.
Everything below is in Minecraft pixels (16 = 1 block = 1 metre), feet at z = 0, facing -Y.
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
TITLE = os.path.join(HERE, "..", "..", "..", "assets", "img", "title")
RENDERS = os.path.join(HERE, "renders")
PX = 1 / 16
FPS = 24
EYE = (1.0, 0.888, 0.791)  # 255, 242, 230 in linear light


# ---------------------------------------------------------------- materials

def skin_image():
    """128x128 near-black pixel texture: ink running down it, and a little static."""
    rng = np.random.default_rng(3190)
    n = 128
    v = 8 + rng.normal(0, 3.0, (n, n))
    for x in range(n):                                  # ink runs, straight down
        if rng.random() < .35:
            top, length = rng.integers(0, n), rng.integers(10, 60)
            rows = (top - np.arange(length)) % n
            v[rows, x] += np.linspace(9, 0, length)
    v[rng.random((n, n)) < .012] += 20                  # static
    v = np.clip(v, 2, 40) / 255
    px = np.ones((n, n, 4), np.float32)
    px[..., 0], px[..., 1], px[..., 2] = v * .92, v * .88, v * 1.12
    img = bpy.data.images.new("watcher_skin", n, n, alpha=False)
    img.pixels.foreach_set(px.ravel())
    img.update()
    img.pack()
    return img


def make_materials():
    body = bpy.data.materials.new("Watcher_Skin")
    nt = body.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image, tex.interpolation = skin_image(), "Closest"
    tex.location = (-320, 200)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = .58
    bsdf.inputs["Specular IOR Level"].default_value = .22

    eyes = bpy.data.materials.new("Watcher_Eyes")
    bsdf = eyes.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*EYE, 1)
    bsdf.inputs["Emission Color"].default_value = (*EYE, 1)
    bsdf.inputs["Emission Strength"].default_value = 6
    return body, eyes


# ---------------------------------------------------------------- mesh

class Builder:
    """Collects bevelled boxes, each one glued to a single bone."""

    def __init__(self):
        self.v, self.f, self.uv, self.groups = [], [], [], {}
        self.count = 0

    def box(self, bone, lo, hi, bevel=.14, taper=1.0):
        """Box from lo to hi. taper < 1 narrows the bottom end (finger tips)."""
        lo, hi = Vector(lo), Vector(hi)
        c, h = (lo + hi) / 2, (hi - lo) / 2
        b = min(bevel, *(x * .6 for x in h))
        base, idx = len(self.v), {}
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    for ax in range(3):                 # one vertex per face meeting at the corner
                        s = (sx, sy, sz)
                        p = [s[i] * (h[i] if i == ax else h[i] - b) for i in range(3)]
                        if sz < 0:
                            p[0] *= taper
                            p[1] *= taper
                        idx[(s, ax)] = len(self.v)
                        self.v.append(tuple(c[i] + p[i] for i in range(3)))
        S = (-1, 1)
        faces = []
        for ax in range(3):
            a, d = [i for i in range(3) if i != ax]
            for s in S:                                 # six big faces
                ring = []
                for sa, sd in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    k = [0, 0, 0]
                    k[ax], k[a], k[d] = s, sa, sd
                    ring.append(idx[(tuple(k), ax)])
                faces.append(ring)
            for sa in S:                                # twelve edge strips, running along ax
                for sd in S:
                    k0, k1 = [0, 0, 0], [0, 0, 0]
                    k0[ax], k1[ax] = -1, 1
                    k0[a] = k1[a] = sa
                    k0[d] = k1[d] = sd
                    k0, k1 = tuple(k0), tuple(k1)
                    faces.append([idx[(k0, a)], idx[(k0, d)], idx[(k1, d)], idx[(k1, a)]])
        for sx in S:
            for sy in S:
                for sz in S:
                    faces.append([idx[((sx, sy, sz), i)] for i in range(3)])
        off = ((self.count * 37) % 128, (self.count * 53) % 128)
        for ring in faces:
            p = [Vector(self.v[i]) for i in ring]
            n = (p[1] - p[0]).cross(p[2] - p[0])
            if n.dot(sum(p, Vector()) / len(p) - c) < 0:
                ring.reverse()
                p.reverse()
                n = -n
            ax = max(range(3), key=lambda i: abs(n[i]))
            u, w = {0: (1, 2), 1: (0, 2), 2: (0, 1)}[ax]
            self.f.append(ring)
            self.uv.extend(((q[u] * 2 + off[0]) / 128, (q[w] * 2 + off[1]) / 128) for q in p)
        self.groups.setdefault(bone, []).extend(range(base, len(self.v)))
        self.count += 1

    def object(self, name, mat, coll):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(x * PX for x in v) for v in self.v], [], self.f)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(self.uv, np.float32).ravel())
        me.materials.append(mat)
        me.validate()
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        for bone, ids in self.groups.items():
            ob.vertex_groups.new(name=bone).add(ids, 1, "REPLACE")
        return ob


# name, distance outward from the inside of the hand's centre line, height of the tip. The two middle fingers hang lower, as on the title screen.
KNUCKLE = 6.4
FINGERS = [("index", 0.93, 3.0), ("middle", 0.31, 2.0), ("ring", -0.31, 2.1), ("little", -0.93, 3.2)]


def build_mesh(body_mat, eye_mat, coll):
    b = Builder()
    b.box("head", (-2.95, -3, 40), (2.95, 3, 48.1), .18)
    b.box("head", (-1.95, -2, 47.6), (1.95, 2, 49), .14)       # the step on top of its head
    b.box("neck", (-1, -1, 34.8), (1, 1, 40.6), .12)
    b.box("chest", (-3, -1.6, 26.6), (3, 1.6, 35.5), .18)
    b.box("spine", (-2.44, -1.2, 20.8), (2.44, 1.2, 27.4), .14)
    b.box("hips", (-2.98, -1.45, 18.4), (2.98, 1.45, 21.6), .16)
    for side, s in (("L", 1), ("R", -1)):
        def box(bone, x0, x1, y0, y1, z0, z1, *a):
            b.box(f"{bone}.{side}", (min(s * x0, s * x1), y0, z0), (max(s * x0, s * x1), y1, z1), *a)
        # each joint overlaps by half a limb so a bent elbow or knee stays a clean corner
        box("upper_arm", 2.96, 4.96, -1, 1, 22, 35.45)
        box("forearm", 3, 4.92, -.96, .96, 9.6, 24)
        box("hand", 2.76, 5.2, -.62, .62, KNUCKLE, 10.1, .12)
        for name, dx, tip in FINGERS:
            x, mid = 3.98 - dx, KNUCKLE - (KNUCKLE - tip) * .48  # index finger is nearest the body
            box(f"{name}_1", x - .29, x + .29, -.31, .31, mid - .2, KNUCKLE + .3, .06)
            box(f"{name}_2", x - .27, x + .27, -.28, .28, tip, mid + .2, .06, .7)
        box("thumb_1", 2.9, 3.46, .5, 1.12, 5.7, 8.7, .06)
        box("thumb_2", 2.92, 3.44, .54, 1.08, 4.3, 6.0, .06, .7)
        box("thigh", .56, 2.56, -1, 1, 8.5, 19)
        box("shin", .6, 2.52, -.96, .96, .76, 10.5)   # stops above the sole: it swings round the ankle
        box("foot", .53, 2.6, -2.1, 1.05, 0, 1.15, .12)
    body = b.object("Watcher_Body", body_mat, coll)

    e = Builder()
    for side, s in (("L", 1), ("R", -1)):
        e.box(f"eye.{side}", (s * 2.33 - .27, -3.09, 44.18), (s * 2.33 + .27, -2.8, 45.28), .05)
    eyes = e.object("Watcher_Eyes", eye_mat, coll)
    return body, eyes


# ---------------------------------------------------------------- rig

def build_rig(coll):
    arm = bpy.data.armatures.new("Watcher_Rig")
    ob = bpy.data.objects.new("Watcher_Rig", arm)
    coll.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(name, head, tail, parent=None, deform=True):
        eb = arm.edit_bones.new(name)
        eb.head, eb.tail = Vector(head) * PX, Vector(tail) * PX
        eb.use_deform = deform
        if parent:
            eb.parent = arm.edit_bones[parent]

    bone("root", (0, 0, 0), (0, 5, 0), deform=False)
    bone("hips", (0, 0, 18.5), (0, 0, 21.5), "root")
    bone("spine", (0, 0, 21.5), (0, 0, 27), "hips")
    bone("chest", (0, 0, 27), (0, 0, 35.5), "spine")
    bone("neck", (0, 0, 35.5), (0, 0, 40.3), "chest")
    bone("head", (0, 0, 40.3), (0, 0, 48), "neck")
    for side, s in (("L", 1), ("R", -1)):
        n = lambda x: f"{x}.{side}"
        bone(n("eye"), (s * 2.33, -3, 44.73), (s * 2.33, -3, 45.73), "head")
        bone(n("upper_arm"), (s * 3.96, 0, 34.45), (s * 3.96, 0, 23), "chest")
        bone(n("forearm"), (s * 3.96, 0, 23), (s * 3.96, 0, 10), n("upper_arm"))
        bone(n("hand"), (s * 3.96, 0, 10), (s * 3.96, 0, KNUCKLE), n("forearm"))
        for name, dx, tip in FINGERS:
            x, mid = s * (3.98 - dx), KNUCKLE - (KNUCKLE - tip) * .48
            bone(n(f"{name}_1"), (x, 0, KNUCKLE), (x, 0, mid), n("hand"))
            bone(n(f"{name}_2"), (x, 0, mid), (x, 0, tip), n(f"{name}_1"))
        bone(n("thumb_1"), (s * 3.18, .8, 8.4), (s * 3.18, .8, 5.85), n("hand"))
        bone(n("thumb_2"), (s * 3.18, .8, 5.85), (s * 3.18, .8, 4.3), n("thumb_1"))
        bone(n("thigh"), (s * 1.56, 0, 18.5), (s * 1.56, 0, 9.5), "hips")
        bone(n("shin"), (s * 1.56, 0, 9.5), (s * 1.56, 0, 1), n("thigh"))
        bone(n("foot"), (s * 1.56, 0, 1), (s * 1.56, -2, 1), n("shin"))
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.display_type = "STICK"
    ob.show_in_front = True
    return ob


# ---------------------------------------------------------------- animation

X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def R(*turns):
    """Turns about the character's own axes, applied in order: R((X, 30), (Z, -10))."""
    q = Quaternion()
    for axis, deg in turns:
        q = Quaternion(axis, math.radians(deg)) @ q
    return q


class Animator:
    def __init__(self, rig):
        self.rig = rig
        self.actions = {}
        rig.animation_data_create()

    def clip(self, name, length, keys):
        """keys: {frame: {bone: Quaternion | ("move", vec) | ("size", vec)}}. Unlisted bones hold rest."""
        rig = self.rig
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        rig.animation_data.action = act
        tracks = {}
        for frame, pose in keys.items():
            for bone, val in pose.items():
                tracks.setdefault(bone, {})[frame] = val
        for pb in rig.pose.bones:                           # every clip owns every bone
            pb.rotation_mode = "QUATERNION"
            pb.matrix_basis.identity()                      # start from rest, not the last clip
            t = tracks.get(pb.name, {})
            rest = pb.bone.matrix_local.to_3x3()
            rots = {f: v for f, v in t.items() if isinstance(v, Quaternion)} or {1: Quaternion()}
            prev = None
            for f in sorted(rots):
                q = (rest.inverted() @ rots[f].to_matrix() @ rest).to_quaternion()
                if prev and prev.dot(q) < 0:
                    q.negate()
                prev = q
                pb.rotation_quaternion = q
                pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
            kinds = {v[0] for v in t.values() if isinstance(v, tuple)}
            if pb.name == "hips" and "move" not in kinds:
                pb.keyframe_insert("location", frame=1, group=pb.name)
            if pb.name.startswith("eye") and "size" not in kinds:
                pb.keyframe_insert("scale", frame=1, group=pb.name)
            for f, v in t.items():
                if isinstance(v, tuple) and v[0] == "move":
                    pb.location = rest.inverted() @ (Vector(v[1]) * PX)
                    pb.keyframe_insert("location", frame=f, group=pb.name)
                if isinstance(v, tuple) and v[0] == "size":
                    pb.scale = v[1]
                    pb.keyframe_insert("scale", frame=f, group=pb.name)
        act.use_frame_range = True
        act.frame_start, act.frame_end = 1, length
        self.actions[name] = act
        return act


def blink(keys, *frames):
    """Eyes shut to a line for a couple of frames. The eye bones point up, so Y is their height."""
    shut, wide = ("size", (1, .06, 1)), ("size", (1, 1, 1))
    for f in frames:
        for df, v in ((-2, wide), (0, shut), (1, shut), (4, wide)):
            keys.setdefault(f + df, {}).update({"eye.L": v, "eye.R": v})


def hang(sway=0.0):
    """Arms hanging, fingers a little curled: the pose it has when it only stares."""
    p = {}
    for side, s in (("L", 1), ("R", -1)):
        p[f"upper_arm.{side}"] = R((Y, s * -1.5), (X, sway))
        p[f"forearm.{side}"] = R((X, -5 - sway))
        for i, (n, _, _) in enumerate(FINGERS):
            p[f"{n}_1.{side}"] = R((X, 5 + 2 * i + sway))
            p[f"{n}_2.{side}"] = R((X, 9 + 2 * i))
        p[f"thumb_1.{side}"] = R((X, 6))
    return p


def fingers(side, first, second, only=None):
    return {f"{n}_{j}.{side}": R((X, a))
            for n, _, _ in FINGERS if only is None or n in only for j, a in ((1, first), (2, second))}


def crouch_pose(deg):
    """Knees bent by deg each side of the joint, hips dropped so the feet stay on the ground."""
    a = math.radians(deg)
    drop = 9 * (1 - math.cos(a)) + 8.5 * (1 - math.cos(a))
    slide = 9 * math.sin(a) - 8.5 * math.sin(a)
    p = {"hips": ("move", (0, slide, -drop))}
    for side in "LR":
        p[f"thigh.{side}"] = R((X, -deg))
        p[f"shin.{side}"] = R((X, 2 * deg))
        p[f"foot.{side}"] = R((X, -deg))
    return p


def animate(rig):
    an = Animator(rig)

    # Stare: a 5 second loop. It hardly moves; the head tips, and it blinks.
    a = {**hang(0), "head": R((X, 4)), "neck": R((X, 2)), "chest": R((X, 1))}
    b = {**hang(1.5), "head": R((X, 5), (Y, 9)), "neck": R((X, 3), (Y, 3)), "chest": R((X, 2.2))}
    k = {1: a, 50: b, 84: b, 121: a}
    blink(k, 32, 98)
    an.clip("Stare", 121, k)

    # Wave: the right arm comes up beside the head and the hand rocks.
    rest = a                                                # every clip starts and ends as Stare starts
    up = {"upper_arm.R": R((Y, 68), (Z, -8)), "forearm.R": R((Z, 90), (Y, 104), (Z, -4)), "hand.R": R((Z, 90)), "head": R((X, 3), (Y, -8)),
          **fingers("R", 2, 4), "chest": R((Y, -2))}
    out, back = dict(up), dict(up)
    out["forearm.R"], out["hand.R"] = R((Z, 90), (Y, 86), (Z, -4)), R((Z, 90), (X, 14))
    back["forearm.R"], back["hand.R"] = R((Z, 90), (Y, 116), (Z, -4)), R((Z, 90), (X, -14))
    k = {1: {**rest, "hand.R": R()}, 22: {**rest, **up}}
    for i, f in enumerate((31, 41, 51, 61, 71)):
        k[f] = {**rest, **(out if i % 2 == 0 else back)}
    k[96] = k[1]
    blink(k, 14)
    an.clip("Wave", 96, k)

    # Point: straight at you, one finger out, and it holds.
    aim = {"upper_arm.R": R((X, -84), (Z, 12)), "forearm.R": R((X, -5)), "hand.R": R((X, -2)),
           **fingers("R", 86, 92, ("middle", "ring", "little")), **fingers("R", 0, 0, ("index",)),
           "thumb_1.R": R((X, 14), (Y, -24)), "chest": R((Z, 7)), "head": R((X, 6), (Z, -5)), "neck": R((Z, -2))}
    wind = {"upper_arm.R": R((X, 8)), "forearm.R": R((X, -34)), "chest": R((Z, -3)), "head": R((X, 4))}
    start = {**rest, "hand.R": R()}
    k = {1: start, 10: {**start, **wind}, 24: {**rest, **aim}, 78: {**rest, **aim}, 100: start}
    blink(k, 46)
    an.clip("Point", 100, k)

    # Crouch: folds down to your height, tips its head, gets back up.
    low = {**hang(0), **crouch_pose(64), "spine": R((X, 14)), "chest": R((X, 12)), "neck": R((X, -8)),
           "head": R((X, -14))}
    for side, s in (("L", 1), ("R", -1)):
        low[f"upper_arm.{side}"] = R((Y, s * -9), (X, -52))
        low[f"forearm.{side}"] = R((X, -38))
    tip = {**low, "head": R((X, -14), (Y, 20))}
    stand = {**rest, **crouch_pose(0), "spine": R()}
    k = {1: stand, 34: low, 52: tip, 88: tip, 122: stand}
    # knees and hips on every other frame on the way down and up, so the feet don't slide
    for t0, t1, up_ in ((1, 34, False), (88, 122, True)):
        for f in range(t0, t1 + 1, 2):
            u = (f - t0) / (t1 - t0)
            u = u * u * (3 - 2 * u)
            k.setdefault(f, {}).update(crouch_pose(64 * (1 - u if up_ else u)))
    k[34].update(crouch_pose(64))
    k[122].update(crouch_pose(0))
    blink(k, 66)
    an.clip("Crouch", 122, k)
    return an.actions


# ---------------------------------------------------------------- scene

def look_at(ob, target):
    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat("-Z", "Y").to_euler()


def add_camera(name, loc, target, coll, lens=50, ortho=None):
    cam = bpy.data.cameras.new(name)
    cam.lens = lens
    if ortho:
        cam.type, cam.ortho_scale = "ORTHO", ortho
    ob = bpy.data.objects.new(name, cam)
    ob.location = loc
    look_at(ob, target)
    coll.objects.link(ob)
    return ob


def add_area(name, loc, target, size, watts, color, coll, spread=180):
    d = bpy.data.lights.new(name, "AREA")
    d.size, d.energy, d.color, d.spread = size, watts, color, math.radians(spread)
    ob = bpy.data.objects.new(name, d)
    ob.location = loc
    look_at(ob, target)
    ob.visible_camera = False
    coll.objects.link(ob)
    return ob


def card(name, file, centre, width, height, coll, strength=1.0, alpha=1.0):
    """One of the title screen's layers as a glowing cut-out standing in the scene."""
    img = bpy.data.images.load(os.path.join(TITLE, file), check_existing=True)
    img.pack()
    me = bpy.data.meshes.new(name)
    w, h = width / 2, height / 2
    me.from_pydata([(-w, 0, -h), (w, 0, -h), (w, 0, h), (-w, 0, h)], [], [(0, 1, 2, 3)])
    me.uv_layers.new().data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nt.nodes.clear()
    t, e, tr, mix, o, m = (nt.nodes.new(x) for x in (
        "ShaderNodeTexImage", "ShaderNodeEmission", "ShaderNodeBsdfTransparent", "ShaderNodeMixShader",
        "ShaderNodeOutputMaterial", "ShaderNodeMath"))
    t.image = img
    m.operation, m.inputs[1].default_value = "MULTIPLY", alpha
    e.inputs["Strength"].default_value = strength
    nt.links.new(t.outputs["Color"], e.inputs["Color"])
    nt.links.new(t.outputs["Alpha"], m.inputs[0])
    nt.links.new(m.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(e.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], o.inputs["Surface"])
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    ob.location = centre
    ob.visible_shadow = ob.visible_diffuse = ob.visible_glossy = False
    coll.objects.link(ob)
    return ob


def build_graveyard(coll):
    """The main menu, in 3D: its own layers behind and in front of the model."""
    cam_y, eye_z, lens = -9.5, 1.74, 50
    cam = add_camera("Cam_Title", (0, cam_y, eye_z), (0, 0, eye_z), coll, lens)

    def layer(name, file, y, cx, cy, w, aspect, **kw):
        """Placed in fractions of the frame (0..1, from the top left), at depth y."""
        fw = (y - cam_y) * 36 / lens
        fh = fw * 9 / 16
        return card(name, file, ((cx - .5) * fw, y, eye_z + (.5 - cy) * fh), w * fw, w * fw / aspect, coll, **kw)

    layer("Sky_Clouds", "clouds.png", 60, .5, .25, 1.1, 4, strength=1.6)
    layer("Moon", "moon.png", 55, .60, .30, .52, 1, strength=1.0)
    layer("Cathedral", "far.png", 40, .5, .50, 1.05, 16 / 9, strength=1.25)
    layer("Fog_Far", "fog.png", 30, .5, .80, 1.1, 4.5, strength=.8, alpha=.75)
    layer("Graves", "mid.png", 14, .5, .53, 1.05, 16 / 9)
    layer("Fog_Near", "fog.png", 3, .5, .86, 1.3, 7, strength=.6, alpha=.5)
    layer("Fog_Ankles", "fog.png", -1.4, .62, .99, 1.7, 8, strength=.5, alpha=.38)
    me = bpy.data.meshes.new("Ground")
    me.from_pydata([(-9, -9, 0), (9, -9, 0), (9, 2, 0), (-9, 2, 0)], [], [(0, 1, 2, 3)])
    mat = bpy.data.materials.new("Ground")
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.0022, .0014, .002, 1)
    mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9
    mat.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0
    me.materials.append(mat)
    coll.objects.link(bpy.data.objects.new("Ground", me))
    layer("Branches", "near.png", -4, .5, .5, 1.04, 16 / 9)
    add_area("Moon_Rim_R", (3.4, 3.4, 3.6), (0, 0, 2), 1.4, 520, (1, .2, .14), coll)
    add_area("Moon_Rim_L", (-3.6, 2.6, 2.6), (0, 0, 1.7), 1.2, 420, (.62, .5, 1), coll)
    add_area("Cold_Fill", (-2.5, -6, 3.5), (0, 0, 1.8), 3, 60, (.62, .56, .9), coll)
    return cam


def build_studio(coll):
    """Plain grey backdrop, for looking at the model itself."""
    me = bpy.data.meshes.new("Backdrop")
    # floor that curves up into a wall, so there is no horizon line
    curve = [(-14, 0), (3, 0)] + [(3 + 4 * math.sin(t), 4 - 4 * math.cos(t))
                                  for t in (math.radians(a) for a in range(9, 91, 9))] + [(7, 16)]
    pts = [(x, y, z) for y, z in curve for x in (-20, 20)]
    me.from_pydata(pts, [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(curve) - 1)])
    me.shade_smooth()
    mat = bpy.data.materials.new("Backdrop")
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (.30, .27, .31, 1)
    b.inputs["Roughness"].default_value = .95
    me.materials.append(mat)
    ob = bpy.data.objects.new("Backdrop", me)
    coll.objects.link(ob)
    add_area("Key", (-4.5, -5, 6), (0, 0, 1.6), 2.5, 420, (1, .95, .9), coll)
    add_area("Side", (5, -2, 3.5), (0, 0, 1.6), 1.8, 260, (.75, .78, 1), coll)
    add_area("Back", (1.5, 5, 5), (0, 0, 1.8), 2.5, 260, (1, .55, .5), coll, 70)
    return add_camera("Cam_Studio", (0, -13, 1.9), (0, 0, 1.52), coll, 125)


def setup_scene():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    sc.cycles.transparent_max_bounces = 24
    sc.render.fps = FPS
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("Night")
    w.node_tree.nodes["Background"].inputs["Color"].default_value = (.0176, .0052, .0116, 1)  # #24101c
    sc.world = w

    # eyes bloom, as they do on the menu
    ng = bpy.data.node_groups.new("Eye_Glow", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl, gl, out = (ng.nodes.new(x) for x in ("CompositorNodeRLayers", "CompositorNodeGlare", "NodeGroupOutput"))
    gl.location, out.location = (300, 0), (600, 0)
    for key, val in (("Type", "Bloom"), ("Threshold", 1.4), ("Strength", .55), ("Size", .35)):
        gl.inputs[key].default_value = val
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs[0])
    sc.compositing_node_group = ng
    return sc


# ---------------------------------------------------------------- pictures

def set_action(rig, act, frame):
    rig.animation_data.action = act
    if act.slots:
        rig.animation_data.action_slot = act.slots[0]
    bpy.context.scene.frame_set(frame)


def shoot(sc, cam, w, h, path, samples=96, transparent=False):
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.cycles.samples = samples
    sc.render.film_transparent = transparent
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


def sheet(name, parts):
    """Puts finished pictures side by side in one file and drops the singles."""
    from PIL import Image
    files = [os.path.join(RENDERS, p + ".png") for p in parts]
    ims = [Image.open(f).convert("RGB") for f in files]
    out = Image.new("RGB", (sum(i.width for i in ims), ims[0].height))
    x = 0
    for i in ims:
        out.paste(i, (x, 0))
        x += i.width
    out.save(os.path.join(RENDERS, name + ".png"))
    for f in files:
        os.remove(f)


def show(coll, on):
    coll.hide_render = coll.hide_viewport = not on


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backups
    sc = setup_scene()
    colls = {}
    for n in ("The Watcher", "Graveyard", "Studio"):
        colls[n] = bpy.data.collections.new(n)
        sc.collection.children.link(colls[n])
    body, eyes = build_mesh(*make_materials(), colls["The Watcher"])
    rig = build_rig(colls["The Watcher"])
    for ob in (body, eyes):
        ob.parent = rig
        ob.modifiers.new("Rig", "ARMATURE").object = rig
    acts = animate(rig)
    title_cam = build_graveyard(colls["Graveyard"])
    studio_cam = build_studio(colls["Studio"])
    show(colls["Studio"], False)
    set_action(rig, acts["Stare"], 1)
    sc.camera = title_cam
    sc.frame_start, sc.frame_end = 1, 121
    sc.render.resolution_x, sc.render.resolution_y = 1920, 1080

    bpy.ops.object.select_all(action="DESELECT")
    for ob in (rig, body, eyes):
        ob.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.gltf(
        filepath=os.path.join(HERE, "the-watcher.glb"), export_format="GLB", use_selection=True,
        export_animation_mode="ACTIONS", export_force_sampling=True, export_yup=True)
    set_action(rig, acts["Stare"], 1)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "the-watcher.blend"), compress=True)

    if "--renders" in sys.argv:
        os.makedirs(RENDERS, exist_ok=True)
        only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
        q = 20 if "--draft" in sys.argv else 48
        k = .5 if "--draft" in sys.argv else 1
        want = lambda n: only is None or n in only
        out = lambda n: os.path.join(RENDERS, n + ".png")
        if want("title"):
            set_action(rig, acts["Stare"], 60)
            rig.rotation_euler.z = math.radians(-13)
            shoot(sc, title_cam, int(1920 * k), int(1080 * k), out("title"), q)
            rig.rotation_euler.z = 0
        show(colls["Graveyard"], False)
        show(colls["Studio"], True)
        if want("turnaround"):
            set_action(rig, acts["Stare"], 1)
            for n, deg in (("front", 0), ("three-quarter", 35), ("side", 90), ("back", 180)):
                rig.rotation_euler.z = math.radians(deg)
                shoot(sc, studio_cam, int(700 * k), int(1300 * k), out("view-" + n), q)
            rig.rotation_euler.z = 0
            sheet("turnaround", ["view-front", "view-three-quarter", "view-side", "view-back"])
        if want("poses"):
            for n, f in (("Wave", 31), ("Point", 60), ("Crouch", 70)):
                rig.rotation_euler.z = math.radians(28 if n != "Wave" else 12)
                set_action(rig, acts[n], f)
                shoot(sc, studio_cam, int(1300 * k), int(1300 * k), out("pose-" + n.lower()), q)
            rig.rotation_euler.z = 0
            sheet("poses", ["pose-wave", "pose-point", "pose-crouch"])
        if want("face"):
            set_action(rig, acts["Stare"], 60)
            cam = add_camera("Cam_Face", (-1.5, -3.6, 2.9), (0, 0, 2.66), colls["Studio"], 85)
            shoot(sc, cam, int(1200 * k), int(1200 * k), out("face"), q)


if __name__ == "__main__":
    main()
