"""Shared pieces for Static Hollow's Blender models: boxes, animation clips, lights, cameras, pictures.

Everything is measured in Minecraft pixels (16 = 1 block = 1 metre), feet at z = 0, facing -Y.
"""
import math
import os

import bpy
import numpy as np
from mathutils import Quaternion, Vector

PX = 1 / 16
FPS = 24
TITLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "img", "title")


# ---------------------------------------------------------------- mesh

class Builder:
    """Collects bevelled boxes, each one glued to a single bone."""

    def __init__(self, paint=None):
        """paint: {material name: (texels per pixel, image size)} for textures painted in place, where
        the front of the model is the first quarter of the image, then its left, back and right."""
        self.v, self.f, self.uv, self.groups = [], [], [], {}
        self.mats, self.face_mat, self.paint = [], [], paint or {}
        self.count = 0

    def box(self, bone, lo, hi, bevel=.14, taper=1.0, mat=None, end=(2, -1)):
        """Box from lo to hi. taper scales one end: the bottom, or end=(axis, sign)."""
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
                        if s[end[0]] == end[1]:
                            p = [q if i == end[0] else q * taper for i, q in enumerate(p)]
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
        if mat not in self.mats:
            self.mats.append(mat)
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
            self.face_mat.append(self.mats.index(mat))
            if mat in self.paint:
                dens, size = self.paint[mat]
                quarter = {0: 1 if n[0] > 0 else 3, 1: 0 if n[1] < 0 else 2, 2: 0}[ax]
                self.uv.extend((((q[u] * dens) / size + .125 + .25 * quarter), q[2] * dens / size) for q in p)
            else:
                self.uv.extend(((q[u] * 2 + off[0]) / 128, (q[w] * 2 + off[1]) / 128) for q in p)
        self.groups.setdefault(bone, []).extend(range(base, len(self.v)))
        self.count += 1

    def object(self, name, mat, coll):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(x * PX for x in v) for v in self.v], [], self.f)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(self.uv, np.float32).ravel())
        for m in self.mats:                             # one material, or a dict of them by name
            me.materials.append(mat[m] if isinstance(mat, dict) else mat)
        me.polygons.foreach_set("material_index", self.face_mat)
        me.validate()
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        for bone, ids in self.groups.items():
            ob.vertex_groups.new(name=bone).add(ids, 1, "REPLACE")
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
    def __init__(self, rig, moves=("hips",), sizes=()):
        """moves, sizes: bones whose place or size some clip changes. Every clip keys them."""
        self.rig, self.moves, self.sizes = rig, moves, sizes
        self.actions = {}
        rig.animation_data_create()

    def clip(self, name, length, keys):
        """keys: {frame: {bone: Quaternion | ("move", vec) | ("size", vec), or a list of those}}.
        Unlisted bones hold rest."""
        rig = self.rig
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        rig.animation_data.action = act
        tracks = {}
        for frame, pose in keys.items():
            for bone, val in pose.items():
                for v in val if isinstance(val, list) else [val]:
                    kind = "turn" if isinstance(v, Quaternion) else v[0]
                    tracks.setdefault(bone, {}).setdefault(kind, {})[frame] = v
        for pb in rig.pose.bones:                           # every clip owns every bone
            pb.rotation_mode = "QUATERNION"
            pb.matrix_basis.identity()                      # start from rest, not the last clip
            t = tracks.get(pb.name, {})
            rest = pb.bone.matrix_local.to_3x3()
            rots = t.get("turn") or {1: Quaternion()}
            prev = None
            for f in sorted(rots):
                q = (rest.inverted() @ rots[f].to_matrix() @ rest).to_quaternion()
                if prev and prev.dot(q) < 0:
                    q.negate()
                prev = q
                pb.rotation_quaternion = q
                pb.keyframe_insert("rotation_quaternion", frame=f, group=pb.name)
            for f, v in (t.get("move") or ({1: (0, (0, 0, 0))} if pb.name in self.moves else {})).items():
                pb.location = rest.inverted() @ (Vector(v[1]) * PX)
                pb.keyframe_insert("location", frame=f, group=pb.name)
            for f, v in (t.get("size") or ({1: (0, (1, 1, 1))} if pb.name in self.sizes else {})).items():
                pb.scale = v[1]
                pb.keyframe_insert("scale", frame=f, group=pb.name)
        act.use_frame_range = True
        act.frame_start, act.frame_end = 1, length
        self.actions[name] = act
        return act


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


def sheet(folder, name, parts):
    """Puts finished pictures side by side in one file and drops the singles."""
    from PIL import Image
    files = [os.path.join(folder, p + ".png") for p in parts]
    ims = [Image.open(f).convert("RGB") for f in files]
    out = Image.new("RGB", (sum(i.width for i in ims), ims[0].height))
    x = 0
    for i in ims:
        out.paste(i, (x, 0))
        x += i.width
    out.save(os.path.join(folder, name + ".png"))
    for f in files:
        os.remove(f)


def show(coll, on):
    coll.hide_render = coll.hide_viewport = not on
