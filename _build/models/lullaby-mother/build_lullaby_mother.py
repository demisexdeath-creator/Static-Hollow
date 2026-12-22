"""Builds the Lullaby Mother for Static Hollow: model, rig, animations, .blend and .glb.

    pip install bpy pillow numpy
    python build_lullaby_mother.py                 # lullaby-mother.blend + lullaby-mother.glb
    python build_lullaby_mother.py --renders       # and the preview pictures

Her face, hair, pleated headcloth and colours follow the mod's head texture and spawn egg
(assets/img/az/lullaby_mother_*.png). The site has no picture of the rest of her: the gown, the
empty swaddling and the key on its cord are built from what the site says about her.
Minecraft pixels throughout (16 = 1 block = 1 metre), feet at z = 0, facing -Y.
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
RENDERS = os.path.join(HERE, "renders")
ITEMS = os.path.join(HERE, "..", "..", "..", "assets", "img", "az")
sys.path.insert(0, os.path.dirname(HERE))
from modelkit import (PX, Animator, Builder, R, X, Y, Z, add_area, add_camera, build_studio,  # noqa: E402
                      look_at, set_action, setup_scene, sheet, shoot, show)

DENS, SIZE = 4, 256                 # texels per pixel, and the size of the textures painted in place


# ---------------------------------------------------------------- textures

def to_image(name, rgb):
    """rgb: rows from the bottom up, 0..255."""
    h, w, _ = rgb.shape
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.clip(rgb, 0, 255) / 255
    img = bpy.data.images.new(name, w, h, alpha=False)
    img.pixels.foreach_set(px.ravel())
    img.update()
    img.pack()
    return img


def quarter(q, x0, x1, z0, z1):
    """Texture slice for part of one side: q = 0 front, 1 her left, 2 back, 3 her right."""
    c = SIZE // 8 + q * SIZE // 4
    return (slice(max(0, round(z0 * DENS)), round(z1 * DENS)),
            slice(max(q * 64, round(c + x0 * DENS)), min(q * 64 + 64, round(c + x1 * DENS))))


def drip(img, rng, q, x, z, length, colour, width=1, strength=.8):
    """A run of something down one side, thinning as it goes."""
    c = SIZE // 8 + q * SIZE // 4 + round(x * DENS)
    top = round(z * DENS)
    for i in range(int(length * DENS)):
        k = strength * (1 - .55 * i / (length * DENS)) * rng.uniform(.8, 1)
        w = width if i < length * DENS * .6 else max(1, width - 1)
        img[top - i, c:c + w] = img[top - i, c:c + w] * (1 - k) + np.array(colour) * k


def stain(img, rng, q, x, z, rx, rz, colour, strength=.85):
    c = SIZE // 8 + q * SIZE // 4 + x * DENS
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    d = np.hypot((xx - c) / (rx * DENS), (yy - z * DENS) / (rz * DENS)) + rng.normal(0, .13, (SIZE, SIZE))
    side = (xx // 64) == q
    k = (np.clip((1.1 - d) * 2.2, 0, 1) * strength * side)[..., None]
    img[:] = img * (1 - k) + np.array(colour) * k


BLOOD, OLD_BLOOD, SOIL = (112, 22, 26), (74, 30, 28), (58, 47, 42)


def gown_image(rng):
    """Cold blue-grey and pleated, soil up from the hem, an old stain where she holds the bundle."""
    n = SIZE
    img = np.empty((n, n, 3))
    img[:] = (158, 163, 178)
    fold = np.repeat(rng.choice([-22, -10, 0, 8, 14], n // 4), 4)
    img += fold[None, :, None] + rng.normal(0, 3.2, (n, n, 1))
    img[:, ::4] -= 7
    z = np.arange(n)[:, None, None] / DENS
    grime = np.clip((15 - z) / 15, 0, 1) ** 1.35
    grime = np.clip(grime + rng.normal(0, .06, (n, n, 1)) * (z < 17), 0, .92)
    img[:] = img * (1 - grime) + np.array(SOIL) * grime
    stain(img, rng, 0, .4, 19.6, 3.0, 2.5, OLD_BLOOD, .8)
    stain(img, rng, 0, -.6, 19.8, 1.6, 1.4, BLOOD, .7)
    for x, ln in ((-2.6, 5), (-1.7, 8), (-.9, 6), (.1, 10), (1.2, 7), (2.0, 4), (2.7, 6)):
        drip(img, rng, 0, x, 19.2, ln, OLD_BLOOD, 2)
    stain(img, rng, 3, .3, 14, 1.3, 2.5, OLD_BLOOD, .6)     # her right cuff, the knife hand
    stain(img, rng, 0, -4.2, 13.4, 1.2, 1.7, OLD_BLOOD, .75)
    return img


def skin_image(rng, dirt=10.2, fade=5):
    """Pale and cold, a few veins; black with soil below dirt (her hands, or her feet)."""
    n = SIZE
    img = np.empty((n, n, 3))
    img[:] = (172, 170, 180)
    blotch = np.kron(rng.normal(0, 5, (n // 4, n // 4)), np.ones((4, 4)))
    img += blotch[..., None] + rng.normal(0, 2.5, (n, n, 1))
    for _ in range(46):                                     # veins
        x, y = rng.integers(0, n), rng.integers(0, n)
        for _ in range(rng.integers(8, 26)):
            img[y % n, x % n] = img[y % n, x % n] * .55 + np.array((104, 88, 124)) * .45
            y += 1
            x += rng.choice([-1, 0, 0, 0, 1])
    z = np.arange(n)[:, None] / DENS
    soil = np.clip((dirt - z) / fade, 0, .9) + rng.normal(0, .05, (n, n)) * (z < dirt + .8)
    soil = np.clip(soil, 0, .92)[..., None]
    img[:] = img * (1 - soil) + np.array((44, 36, 34)) * soil
    return img


def face_image(rng):
    """Same skin, with her face on the front quarter."""
    img = skin_image(np.random.default_rng(12))
    dark, tear = (30, 24, 30), (40, 34, 44)
    for s in (-1, 1):                                       # bruised round the eyes
        stain(img, rng, 0, s * 1.3, 36.3, 1.15, 1.35, (96, 84, 108), .62)
    stain(img, rng, 0, 0, 33.0, 2.6, .7, (138, 128, 140), .5)
    drip(img, rng, 0, 1.0, 35.6, 3.2, tear, 2, .9)          # what runs out of her left eye
    drip(img, rng, 0, 1.7, 35.6, 1.4, tear, 1, .75)
    drip(img, rng, 0, -1.35, 35.6, 1.1, tear, 1, .75)
    c = SIZE // 8
    base = round(33.6 * DENS)
    crack = (0, 0, 0, 0, 0, -1, -1, -1, -2, -2, -3, -4, -5)     # sags towards her left, and runs on down
    for i, dz in enumerate(crack):
        img[base + dz, c - 6 + i] = dark
        if 1 < i < 9:
            img[base + dz - 1, c - 6 + i] = (58, 36, 44)
    for i in (2, 5, 8):                                     # sewn once, badly
        img[base + crack[i] - 2:base + crack[i] + 2, c - 6 + i] = (64, 52, 62)
    return img


def cloth_image(rng):
    """The gown's cloth, clean enough to tile."""
    n = 128
    img = np.empty((n, n, 3))
    img[:] = (166, 170, 186)
    img += np.repeat(rng.choice([-20, -8, 0, 10], n // 2), 2)[None, :, None] + rng.normal(0, 3.5, (n, n, 1))
    return img


def hair_image(rng):
    n = 128
    img = np.empty((n, n, 3))
    img[:] = (21, 18, 22)
    img += np.repeat(rng.normal(0, 5.5, (1, n, 1)), n, 0) + rng.normal(0, 1.3, (n, n, 1))
    return img


def wrap_image(rng):
    """Cream swaddling, bloodstained."""
    n = 128
    img = np.empty((n, n, 3))
    img[:] = (186, 177, 163)
    img += np.repeat(rng.choice([-14, -5, 0, 7], n // 2), 2)[:, None, None] + rng.normal(0, 4, (n, n, 1))
    yy, xx = np.mgrid[0:n, 0:n]
    for _ in range(15):
        x, y, r = rng.integers(0, n), rng.integers(0, n), rng.uniform(3, 9)
        dx, dy = np.minimum(abs(xx - x), n - abs(xx - x)), np.minimum(abs(yy - y), n - abs(yy - y))
        k = (np.clip(1.15 - np.hypot(dx, dy) / r + rng.normal(0, .16, (n, n)), 0, 1) * .9)[..., None]
        img[:] = img * (1 - k) + np.array(BLOOD if rng.random() < .55 else OLD_BLOOD) * k
    return img


def steel_image(rng):
    n = 64
    img = np.empty((n, n, 3))
    img[:] = (150, 154, 162)
    img += np.repeat(rng.normal(0, 7, (n, 1, 1)), n, 1)
    for _ in range(9):
        x, y = rng.integers(0, n), rng.integers(0, n)
        img[max(0, y - 2):y + 3, max(0, x - 3):x + 4] = np.array(BLOOD) * rng.uniform(.7, 1)
    return img


def make_materials():
    rng = np.random.default_rng(31)

    def mat(name, image, rough, spec=.3, metal=0.0, sheen=0.0):
        m = bpy.data.materials.new("Mother_" + name)
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        b.inputs["Roughness"].default_value = rough
        b.inputs["Specular IOR Level"].default_value = spec
        b.inputs["Metallic"].default_value = metal
        if isinstance(image, tuple):
            b.inputs["Base Color"].default_value = image
        else:
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image, t.interpolation, t.location = image, "Closest", (-320, 200)
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        return m

    rust = bpy.data.images.load(os.path.join(ITEMS, "rusted_lullaby_key.png"))
    rust.pack()
    return {
        "skin": mat("Skin", to_image("mother_skin", skin_image(rng)), .7),
        "legs": mat("Legs", to_image("mother_legs", skin_image(rng, 4.6, 4.4)), .7),
        "face": mat("Face", to_image("mother_face", face_image(rng)), .65),
        "gown": mat("Gown", to_image("mother_gown", gown_image(rng)), .95, .1),
        "cloth": mat("Headcloth", to_image("mother_headcloth", cloth_image(rng)), .95, .1),
        "hair": mat("Hair", to_image("mother_hair", hair_image(rng)), .5, .3),
        "wrap": mat("Swaddling", to_image("mother_swaddling", wrap_image(rng)), .95, .1),
        "steel": mat("Steel", to_image("mother_steel", steel_image(rng)), .3, .5, .85),
        "rust": mat("Key", rust, .85, .2, .3),
        "pit": mat("Pit", (.0008, .0004, .0008, 1), 1, 0),
        "wood": mat("Wood", (.028, .013, .008, 1), .7),
    }


# ---------------------------------------------------------------- mesh

SHOULDER, ELBOW, WRIST, KNUCKLE = 28.0, 18.6, 9.4, 7.5
ARM = 4.15                                                  # how far out her arms hang
# name, distance back from the front of the hand, height of the tip. Her palms face in.
FINGERS = [("index", -.72, 3.9), ("middle", -.24, 3.5), ("ring", .24, 3.7), ("little", .72, 4.5)]


def build_mesh(mats, coll):
    rng = np.random.default_rng(9)
    b = Builder({"skin": (DENS, SIZE), "legs": (DENS, SIZE), "face": (DENS, SIZE), "gown": (DENS, SIZE)})

    def box(bone, lo, hi, mat, bevel=.08, taper=1.0, end=(2, -1)):
        lo, hi = [min(p) for p in zip(lo, hi)], [max(p) for p in zip(lo, hi)]
        b.box(bone, lo, hi, bevel, taper, mat, end)

    # head: a core with plates over it, so her eyes are holes and not paint
    box("head", (-2.6, -2.45, 35.4), (2.6, 2.6, 40.6), "face")
    box("head", (-2.5, -2.4, 32.2), (2.5, 2.3, 35.7), "face", .08, .8)
    box("head", (-2.62, -3.0, 37.05), (2.62, -2.3, 40.6), "face", .03)
    box("head", (-.72, -3.05, 35.55), (.72, -2.3, 37.1), "face", .03)
    box("head", (-2.6, -2.98, 32.2), (2.6, -2.2, 35.6), "face", .03, .8)
    for s in (-1, 1):
        box("head", (s * 1.92, -3.0, 35.55), (s * 2.62, -2.3, 37.1), "face", .03)
        box("head", (s * .6, -2.6, 35.5), (s * 2.0, -2.42, 37.15), "pit", .01)
    box("head", (-.36, -3.3, 34.7), (.36, -2.9, 36.5), "face", .05)                 # nose

    # hair: cap, ragged fringe, a curtain down her back and two in front
    box("head", (-3.0, -2.5, 38.6), (3.0, 3.1, 41.3), "hair", .2)
    box("head", (-3.02, .2, 33.5), (3.02, 3.12, 39), "hair", .1)
    for i, x in enumerate(np.linspace(-2.55, 2.55, 7)):
        z = (36.9, 37.7, 38.1, 38.3, 37.9, 37.5, 36.6)[i]
        box("head", (x - .47, -3.4 - .06 * (i % 2), z), (x + .47, -2.2, 41.12 + .08 * (i % 2)), "hair", .06, .75)
    for i, x in enumerate(np.linspace(-2.75, 2.75, 7)):                              # back
        y, low = 2.75 + .25 * (i % 2), 18.2 + rng.uniform(0, 3.4)
        box("hair_back_1", (x - .5, y, 29.4), (x + .5, y + .75, 38), "hair", .08)
        box("hair_back_2", (x - .48, y + .03, low), (x + .48, y + .7, 29.8), "hair", .08, .45)
    for s in (-1, 1):
        for y, low in ((1.15, 21.5), (2.05, 19.6)):
            box("hair_back_1", (s * 2.65, y - .5, 29.4), (s * 3.5, y + .5, 39.4), "hair", .08)
            box("hair_back_2", (s * 2.68, y - .47, low), (s * 3.45, y + .47, 29.8), "hair", .08, .45)
    for side, s in (("L", 1), ("R", -1)):
        for i, (x, y, low) in enumerate(((2.72, -2.75, 23.2), (3.1, -1.85, 21.4), (3.2, -.85, 24.0), (3.2, .15, 25.5))):
            box(f"hair_front_1.{side}", (s * (x - .4), y - .5, 31.2), (s * (x + .4), y + .5, 40.4), "hair", .08)
            box(f"hair_front_2.{side}", (s * (x - .38), y - .47, low), (s * (x + .38), y + .47, 31.6), "hair", .08, .4)
        # the headcloth: a strip hanging each side in pleats, joined over the top by a band
        for i, y in enumerate((-1.75, -1.0, -.25)):
            out = 3.95 + .16 * (i % 2)
            box(f"headcloth.{side}", (s * 3.5, y - .4, 32.4 + .35 * i), (s * out, y + .4, 39.2), "cloth", .05)
        box("head", (s * 2.9, -1.95, 38.9), (s * 3.75, .05, 41.45), "cloth", .1)
    box("head", (-3.6, -1.95, 41.2), (3.6, .05, 41.62), "cloth", .08)
    box("head", (-.62, -1.6, 41.5), (.62, -.3, 42.35), "cloth", .12)           # the knot
    for s in (-1, 1):
        box("head", (s * .45, -1.4, 41.55), (s * 1.75, -.5, 42.1), "cloth", .08, .6, (0, s))

    box("neck", (-1.05, -.95, 28.4), (1.05, .95, 32.7), "skin")
    # gown
    box("chest", (-1.75, -1.6, 28.7), (1.75, 1.6, 29.9), "gown", .1)
    box("chest", (-3.2, -1.75, 24.2), (3.2, 1.75, 29.1), "gown", .16)
    box("spine", (-2.75, -1.6, 20.4), (2.75, 1.6, 24.7), "gown", .1)
    box("hips", (-3.05, -1.85, 14.2), (3.05, 1.85, 21.2), "gown", .12, 1.18)
    # below the hips the skirt is torn strips, hung in six pieces that the legs push about
    for side, s in (("L", 1), ("R", -1)):
        for face, y in (("front", -1), ("back", 1)):
            for i in range(3):
                x, low = .62 + 1.2 * i, rng.uniform(1.6, 5.6)
                yy = y * (1.98 + .16 * (i % 2))
                box(f"skirt_{face}.{side}", (s * (x - .62), yy - .24, low), (s * (x + .62), yy + .24, 15.2),
                    "gown", .05, .72)
        for i, y in enumerate((-1.25, 0, 1.25)):
            low, xx = rng.uniform(1.8, 5.4), 3.42 + .14 * (i % 2)
            box(f"skirt_side.{side}", (s * (xx - .24), y - .64, low), (s * (xx + .24), y + .64, 15.2), "gown", .05, .72)

        # legs
        box(f"thigh.{side}", (s * .5, -.8, 9.4), (s * 2.1, .8, 18.4), "legs", .1)
        box(f"shin.{side}", (s * .62, -.68, .62), (s * 1.98, .68, 10.8), "legs", .1)
        box(f"foot.{side}", (s * .55, -2.3, 0), (s * 2.05, .85, .95), "legs", .1, .8, (1, -1))

        # arms: wide sleeves torn off below the elbow
        a = s * ARM
        box(f"upper_arm.{side}", (a - .95, -.95, ELBOW - .95), (a + .95, .95, 28.95), "gown", .12)
        box(f"forearm.{side}", (a - .9, -.9, 14.6), (a + .9, .9, ELBOW + .9), "gown", .1)
        for i in range(4):                                                            # cuff
            for dx, dy in (((i - 1.5) * .46, -.86), ((i - 1.5) * .46, .86), (-.86, (i - 1.5) * .46), (.86, (i - 1.5) * .46)):
                h = (.24, .08) if abs(dy) == .86 else (.08, .24)
                box(f"forearm.{side}", (a + dx - h[0], dy - h[1], 14.7 - rng.uniform(.4, 2.4)),
                    (a + dx + h[0], dy + h[1], 15.4), "gown", .02, .7)
        box(f"forearm.{side}", (a - .62, -.62, WRIST - .5), (a + .62, .62, 16), "skin", .1)
        box(f"hand.{side}", (a - .38, -1.0, KNUCKLE - .1), (a + .38, 1.0, WRIST + .45), "skin", .08)
        for name, dy, tip in FINGERS:
            mid = KNUCKLE - (KNUCKLE - tip) * .5
            box(f"{name}_1.{side}", (a - .23, dy - .22, mid - .15), (a + .23, dy + .22, KNUCKLE + .2), "skin", .05)
            box(f"{name}_2.{side}", (a - .21, dy - .2, tip), (a + .21, dy + .2, mid + .15), "skin", .05, .5)
        inn = a - s * .5                                                              # thumb
        box(f"thumb_1.{side}", (inn - .24, -1.35, 6.7), (inn + .24, -.87, 9.1), "skin", .05)
        box(f"thumb_2.{side}", (inn - .22, -1.33, 5.3), (inn + .22, -.89, 6.9), "skin", .05, .55)

    # the swaddling, along the front of her left forearm. There's nothing in it.
    # It stops short of the elbow (z 17.6), where her upper arm comes up past it.
    x = ARM - .55
    box("bundle", (x - 1.7, -4.2, 8.5), (x + 1.7, -.85, 12.4), "wrap", .4, .74)
    box("bundle", (x - 2.0, -1.8, 11.4), (x + 2.0, -.7, 16.9), "wrap", .3)          # back of the hood
    for s in (-1, 1):
        box("bundle", (x + s * 1.35, -4.2, 12.0), (x + s * 2.15, -1.1, 16.3), "wrap", .22)
        box("bundle", (x + s * .75, -4.0, 15.6), (x + s * 1.8, -1.1, 17.2), "wrap", .22)
    box("bundle", (x - 1.2, -4.1, 16.4), (x + 1.2, -1.0, 17.55), "wrap", .22)
    box("bundle", (x - 2.05, -4.55, 10.7), (x + 2.05, -1.0, 12.6), "wrap", .3)      # folded under the chin
    box("bundle", (x - 1.5, -2.5, 12.4), (x + 1.5, -1.7, 16.6), "pit", .02)
    box("bundle", (x - 1.62, -4.32, 9.2), (x + 1.62, -.65, 9.95), "wrap", .1)       # band
    box("bundle_tail", (x - 1.1, -1.2, 10.9), (x - .1, 5.2, 11.35), "wrap", .05, .55, (1, 1))
    box("bundle_tail", (x + .15, -1.2, 10.2), (x + 1.0, 3.4, 10.65), "wrap", .05, .5, (1, 1))

    # kitchen knife. The handle fills the space between her palm, fingers and thumb in fist().
    x, z = -ARM + .85, KNUCKLE + .54
    box("knife", (x - .45, -1.8, z - .55), (x + .45, 1.45, z + .55), "wood", .14)
    box("knife", (x - .4, 1.35, z - .62), (x + .4, 1.75, z + .62), "steel", .05)
    box("knife", (x - .1, 1.7, z - .72), (x + .1, 6.2, z + .6), "steel", .02)
    box("knife", (x - .1, 6.15, z - .72), (x + .1, 8.3, z + .6), "steel", .02, .12, (1, 1))

    # the Rusted Lullaby Key, on a cord
    for s in (-1, 1):
        for x, z0, z1 in ((1.42, 28.9, 29.95), (1.08, 28.2, 29.1), (.72, 27.6, 28.4), (.36, 27.1, 27.8)):
            box("chest", (s * (x - .42), -1.98, z0), (s * x, -1.72, z1), "wood", .02)
    for lo, hi in (((-.7, 26.95), (.7, 27.35)), ((-.7, 25.75), (.7, 26.15)), ((-.7, 25.75), (-.32, 27.35)),
                   ((.32, 25.75), (.7, 27.35)), ((-.2, 22.6), (.2, 25.9)), ((.1, 22.7), (.95, 23.1)), ((.1, 23.5), (.75, 23.9))):
        box("key", (lo[0], -2.25, lo[1]), (hi[0], -1.85, hi[1]), "rust", .05)

    body = b.object("Lullaby_Mother", mats, coll)
    return body


# ---------------------------------------------------------------- rig

def build_rig(coll):
    arm = bpy.data.armatures.new("Mother_Rig")
    ob = bpy.data.objects.new("Mother_Rig", arm)
    coll.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(name, head, tail, parent=None, deform=True):
        eb = arm.edit_bones.new(name)
        eb.head, eb.tail, eb.use_deform = Vector(head) * PX, Vector(tail) * PX, deform
        if parent:
            eb.parent = arm.edit_bones[parent]

    bone("root", (0, 0, 0), (0, 5, 0), deform=False)
    bone("hips", (0, 0, 18), (0, 0, 21), "root")
    bone("spine", (0, 0, 21), (0, 0, 24.5), "hips")
    bone("chest", (0, 0, 24.5), (0, 0, 29), "spine")
    bone("neck", (0, 0, 29), (0, 0, 32.2), "chest")
    bone("head", (0, 0, 32.2), (0, 0, 40.6), "neck")
    bone("key", (0, -2.05, 27.1), (0, -2.05, 22.6), "chest")
    bone("hair_back_1", (0, 3, 37), (0, 3, 29.6), "head")
    bone("hair_back_2", (0, 3, 29.6), (0, 3, 20), "hair_back_1")
    for side, s in (("L", 1), ("R", -1)):
        n = lambda x: f"{x}.{side}"
        a = s * ARM
        bone(n("hair_front_1"), (s * 3, -1.3, 39.5), (s * 3, -1.3, 31.4), "head")
        bone(n("hair_front_2"), (s * 3, -1.3, 31.4), (s * 3, -1.3, 23.5), n("hair_front_1"))
        bone(n("headcloth"), (s * 3.7, -1, 39), (s * 3.7, -1, 33), "head")
        bone(n("upper_arm"), (a, 0, SHOULDER), (a, 0, ELBOW), "chest")
        bone(n("forearm"), (a, 0, ELBOW), (a, 0, WRIST), n("upper_arm"))
        bone(n("hand"), (a, 0, WRIST), (a, 0, KNUCKLE), n("forearm"))
        for name, dy, tip in FINGERS:
            mid = KNUCKLE - (KNUCKLE - tip) * .5
            bone(n(f"{name}_1"), (a, dy, KNUCKLE), (a, dy, mid), n("hand"))
            bone(n(f"{name}_2"), (a, dy, mid), (a, dy, tip), n(f"{name}_1"))
        inn = a - s * .5
        bone(n("thumb_1"), (inn, -1.1, 8.9), (inn, -1.1, 6.8), n("hand"))
        bone(n("thumb_2"), (inn, -1.1, 6.8), (inn, -1.1, 5.3), n("thumb_1"))
        bone(n("thigh"), (s * 1.3, 0, 18), (s * 1.3, 0, 10.1), "hips")
        bone(n("shin"), (s * 1.3, 0, 10.1), (s * 1.3, 0, .95), n("thigh"))
        bone(n("foot"), (s * 1.3, 0, .95), (s * 1.3, -2.2, .95), n("shin"))
        bone(n("skirt_front"), (s * 1.8, -2, 15), (s * 1.8, -2, 4), "hips")
        bone(n("skirt_back"), (s * 1.8, 2, 15), (s * 1.8, 2, 4), "hips")
        bone(n("skirt_side"), (s * 3.45, 0, 15), (s * 3.45, 0, 4), "hips")
    bone("bundle", (ARM - .55, -1, 8.5), (ARM - .55, -1, 17), "forearm.L")
    bone("bundle_tail", (ARM - .55, -1, 11), (ARM - .55, 4, 11), "bundle")
    x, z = -ARM + .85, KNUCKLE + .54
    bone("knife", (x, 0, z), (x, 6, z), "hand.R")
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.display_type = "STICK"
    ob.show_in_front = True
    return ob


# ---------------------------------------------------------------- posing

def turn_of(m):
    return m.to_quaternion()


def aim(direction, front):
    """The turn that points a hanging limb along direction, with its front facing (about) front."""
    z = -Vector(direction).normalized()
    y = -Vector(front)
    y = (y - z * y.dot(z)).normalized()
    x = y.cross(z)
    return turn_of(Matrix((x, y, z)).transposed())


BODY = ("hips", "spine", "chest", "neck", "head")


def turn_only(v):
    return next((q for q in (v if isinstance(v, list) else [v]) if isinstance(q, Quaternion)), Quaternion())


def body_turn(pose, upto):
    """How far a body bone has turned altogether, counting everything it hangs from."""
    q = Quaternion()
    for b in BODY[:BODY.index(upto) + 1]:
        q = q @ turn_only(pose.get(b, Quaternion()))
    return q


def arm(pose, side, upper, forearm, hand=None):
    """Sets an arm from directions in the world: each is (where it points, where its front faces)."""
    chest = body_turn(pose, "chest")
    u, f = aim(*upper), aim(*forearm)
    h = aim(*hand) if hand else f
    pose[f"upper_arm.{side}"] = chest.inverted() @ u
    pose[f"forearm.{side}"] = u.inverted() @ f
    pose[f"hand.{side}"] = f.inverted() @ h


def hang(pose, *names, by=1.0):
    """Hair, headcloth and key hang straight down whatever her head and chest do."""
    for n in names:
        q = body_turn(pose, "chest" if n == "key" else "head").inverted()
        pose[n] = Quaternion().slerp(q, by)


def grip(side, a, b, only=None, thumb=(0, 0)):
    s = -1 if side == "R" else 1
    p = {}
    for n, _, _ in FINGERS:
        if only is None or n in only:
            p[f"{n}_1.{side}"], p[f"{n}_2.{side}"] = R((Y, s * a)), R((Y, s * b))
    if only is None:
        p[f"thumb_1.{side}"], p[f"thumb_2.{side}"] = R((Y, s * thumb[0]), (X, 14)), R((Y, s * thumb[1]))
    return p


def fist(side, only=None):
    """Closed round the knife handle: fingertips back against it, thumb over the top and down across them."""
    s = -1 if side == "R" else 1
    p = {}
    for n, second in (("index", 132), ("middle", 133), ("ring", 131), ("little", 110)):
        if only is None or n in only:
            p[f"{n}_1.{side}"], p[f"{n}_2.{side}"] = R((Y, s * 72)), R((Y, s * second))
    over, down = R((Y, s * 89), (Z, -s * 38)), R((Y, s * -20))
    p[f"thumb_1.{side}"], p[f"thumb_2.{side}"] = over, over.inverted() @ down
    return p


FRONT, UP = Vector((0, -1, 0)), Vector((0, 0, 1))


def stand(lean=0.0, sway=0.0, nod=0.0, tilt=0.0, rock=0.0, knife=None):
    """How she stands: bent over the bundle in her left arm, the knife hanging in her right hand."""
    p = {"hips": R((Y, sway * .5)), "spine": R((X, 7 + lean), (Y, sway)), "chest": R((X, 9 + lean), (Y, sway), (Z, 4)),
         "neck": R((X, 6)), "head": R((X, -6 + nod), (Y, 9 + tilt), (Z, 8))}
    for side in "LR":                                       # legs stay put while the hips sway
        p[f"thigh.{side}"] = R((Y, -sway * .5))
        for f in ("front", "back", "side"):
            p[f"skirt_{f}.{side}"] = R((Y, -sway * .5))
    arm(p, "L", ((.22, -.12 - rock * .004, -1), FRONT), ((-.93, -.62, .12 + rock * .012), UP),
        ((-.42, -.2, .9), FRONT))
    p.update(grip("L", 38, 46, thumb=(22, 16)))
    p["bundle"] = R((Z, 52))
    p["bundle_tail"] = R((Z, -38))
    if knife:
        arm(p, "R", *knife)
    else:
        arm(p, "R", ((-.16, .1, -1), FRONT), ((-.1, -.16, -1), FRONT), ((-.05, -.55, -1), FRONT))
    p.update(fist("R"))
    p["foot.L"], p["foot.R"] = R((Y, 0)), R((Y, 0))
    hang(p, "hair_front_1.L", "hair_front_1.R", by=.55)
    hang(p, "headcloth.L", "headcloth.R", by=.5)
    hang(p, "hair_back_1", by=.25)
    hang(p, "key", by=.8)
    return p


def bone_point(rig, pose, bone, point):
    """Where a point on a bone ends up in a pose. point is in the rest pose; both in pixels."""
    rig.animation_data.action = None                        # or the last clip poses her instead
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.matrix_basis.identity()
        if pb.name in pose:
            rest = pb.bone.matrix_local.to_3x3()
            pb.rotation_quaternion = (rest.inverted() @ turn_only(pose[pb.name]).to_matrix() @ rest).to_quaternion()
    bpy.context.view_layer.update()
    pb = rig.pose.bones[bone]
    return (pb.matrix @ pb.bone.matrix_local.inverted() @ (Vector(point) * PX)) / PX


def reach(shoulder, wrist, bend):
    """Two bones from shoulder to wrist: which way each points, with the elbow pushed towards bend."""
    a, b = SHOULDER - ELBOW, ELBOW - WRIST
    v = wrist - shoulder
    d = min(v.length, a + b - .05)
    v.normalize()
    side = (Vector(bend) - v * v.dot(Vector(bend))).normalized()
    along = (a * a - b * b + d * d) / (2 * d)
    elbow = shoulder + v * along + side * math.sqrt(max(0, a * a - along * along))
    return elbow - shoulder, (shoulder + v * d) - elbow


# ---------------------------------------------------------------- clips

def lullaby(an):
    """Rocks the empty swaddling, swaying foot to foot, her head coming down over it. Loops."""
    keys = {}
    for i in range(9):
        t = 2 * math.pi * i / 8
        s, c = math.sin(t), math.cos(t)
        p = stand(lean=.6 * (1 - c), sway=2.6 * s, nod=1.6 * (1 - c), tilt=2.5 * s, rock=10 * s)
        for side in "LR":
            p[f"hair_front_2.{side}"] = R((Y, -3.2 * math.sin(t - .8)))
        p["hair_back_2"], p["key"] = R((Y, -2.6 * math.sin(t - .9))), p["key"] @ R((Y, -4 * math.sin(t - .5)))
        p["bundle_tail"] = R((Z, -38 + 7 * math.sin(t - .7)))
        keys[1 + 12 * i] = p
    an.clip("Lullaby", 97, keys)


def start_pose():
    """Frame one of Lullaby: where every other standing clip starts and ends."""
    p = stand()
    for side in "LR":
        p[f"hair_front_2.{side}"] = R((Y, -3.2 * math.sin(-.8)))
    p["hair_back_2"], p["key"] = R((Y, -2.6 * math.sin(-.9))), p["key"] @ R((Y, -4 * math.sin(-.5)))
    p["bundle_tail"] = R((Z, -38 + 7 * math.sin(-.7)))
    return p


def hush(an):
    """Looks up at you and lays a finger on her lips, the knife still in the same hand."""
    a = start_pose()
    up = stand(lean=-1, nod=2, tilt=6)
    up["head"] = R((X, -13), (Y, 13))
    hang(up, "hair_front_1.L", "hair_front_1.R", by=.55)
    hang(up, "headcloth.L", "headcloth.R", by=.5)
    mouth = bone_point(an.rig, up, "head", (0, -3.0, 33.5))
    shoulder = bone_point(an.rig, up, "chest", (-ARM, 0, SHOULDER))
    point, facing = Vector((.2, .16, 1)).normalized(), Vector((.35, 1, -.1))        # index beside her chin
    turn = aim(point, facing)
    tip = turn @ (Vector((0, FINGERS[0][1], FINGERS[0][2] + .5)) - Vector((0, 0, WRIST)))
    wrist = mouth + Vector((0, -.3, 0)) - tip
    u, f = reach(shoulder, wrist, (-1, -.25, -.8))
    arm(up, "R", (u, FRONT), (f, facing), (point, facing))
    up.update(grip("R", 0, 0, only=("index",)))
    mid = {**up, "head": R((X, -8), (Y, 10), (Z, 4))}
    arm(mid, "R", ((-.5, -.45, -.9), FRONT), ((.2, -.85, .35), UP), ((.2, -.6, .6), UP))
    deep = {**up, "head": R((X, -13), (Y, 17))}
    k = {1: a, 16: mid, 28: up, 72: deep, 88: mid, 108: a}
    an.clip("Hush", 108, k)


def knife(an):
    """Five stabs, fast."""
    a = start_pose()
    raised = stand(lean=-7, tilt=-6, nod=4, knife=(((-.55, -.35, .8), (0, 1, .5)), ((.12, .3, 1), (0, 1, -.2)),
                                                    ((.05, .1, 1), (0, 1, -.1))))
    struck = stand(lean=9, tilt=2, nod=-8, knife=(((-.1, -1, -.35), (0, -.3, 1)), ((.32, -1, -.42), (0, -.4, 1)),
                                                   ((.25, -1, -.75), (0, -.6, 1))))
    for p, lag in ((raised, 14), (struck, -12)):
        for n in ("hair_front_2.L", "hair_front_2.R", "hair_back_2"):
            p[n] = R((X, lag))
        p["bundle_tail"] = R((Z, -38 - lag))
    k = {1: a, 12: raised}
    f = 12
    for i in range(5):
        k[f + 3] = struck
        f += 8
        k[f] = raised
    k[f + 16] = a
    an.clip("Knife", f + 16, k)


def walk(an):
    """A slow barefoot walk on the spot, bundle held close. Loops."""
    n = 40
    keys = {}
    for f in range(1, n + 2):
        t = 2 * math.pi * (f - 1) / n
        p = stand(lean=1.5, sway=1.6 * math.sin(t), tilt=-1.6 * math.sin(t), nod=1.2 * math.cos(2 * t), rock=3 * math.sin(2 * t))
        p["hips"] = R((Z, 5 * math.cos(t)))
        p["chest"] = p["chest"] @ R((Z, -6 * math.cos(t)))
        for side, ph in (("L", t), ("R", t + math.pi)):
            swing = max(0.0, math.sin(ph - math.pi)) if math.sin(ph) < 0 else 0.0
            th = -17 * math.cos(ph) - 13 * swing
            sh = 7 + 36 * swing
            p[f"thigh.{side}"], p[f"shin.{side}"] = R((X, th)), R((X, sh))
            p[f"foot.{side}"] = R((X, -(th + sh) + 16 * swing))
            p[f"skirt_front.{side}"] = R((X, min(2, th * 1.04 - 1)))
            p[f"skirt_back.{side}"] = R((X, max(-2, th * .9 + sh * .42)))
            p[f"skirt_side.{side}"] = R((X, th * .45))
        arm(p, "R", ((-.3, .1 + .16 * math.cos(t), -1), FRONT), ((-.2, -.18 + .2 * math.cos(t), -1), FRONT),
            ((-.15, -.55 + .1 * math.cos(t), -1), FRONT))
        for side in "LR":
            p[f"hair_front_2.{side}"] = R((X, 3 * math.sin(2 * t - .8)), (Y, -2 * math.sin(t - .6)))
        p["hair_back_2"] = R((X, 5 + 3 * math.sin(2 * t - 1)))
        p["bundle_tail"] = R((Z, -38 + 5 * math.sin(2 * t - .7)))
        keys[f] = p
    # drop or lift the hips so whichever foot is lowest is on the floor
    for p in keys.values():
        low = min((bone_point(an.rig, p, f"foot.{s}", (x, y, 0)).z
                   for s, sx in (("L", 1), ("R", -1)) for x in (sx * .6, sx * 2) for y in (-2.25, .8)))
        p["hips"] = [p["hips"], ("move", (0, 0, -low))]
    an.clip("Walk", n + 1, keys)


def animate(rig):
    an = Animator(rig)
    lullaby(an)
    hush(an)
    knife(an)
    walk(an)
    return an.actions


# ---------------------------------------------------------------- the nursery

def build_nursery(coll):
    """A sealed black room, one cold window and an empty crib."""
    rng = np.random.default_rng(5)

    def boards(name, base, spread, n=128, plank=16):
        img = np.empty((n, n, 3))
        img[:] = base
        img += np.repeat(rng.normal(0, spread, n // plank), plank)[:, None, None]
        img += np.repeat(rng.normal(0, spread * .5, (n, 1, 1)), n, 1) + rng.normal(0, 1.5, (n, n, 1))
        img[::plank] *= .35
        return to_image(name, img)

    def material(name, image, rough, scale, spec=.3):
        m = bpy.data.materials.new(name)
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        t, mp, co = (nt.nodes.new(x) for x in ("ShaderNodeTexImage", "ShaderNodeMapping", "ShaderNodeTexCoord"))
        t.image, t.interpolation, t.projection = image, "Closest", "BOX"
        mp.inputs["Scale"].default_value = (scale,) * 3
        nt.links.new(co.outputs["Object"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], t.inputs["Vector"])
        nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        b.inputs["Roughness"].default_value = rough
        b.inputs["Specular IOR Level"].default_value = spec
        return m

    def cuboid(name, lo, hi, mat):
        lo, hi = Vector(lo), Vector(hi)
        me = bpy.data.meshes.new(name)
        v = [(x, y, z) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
        me.from_pydata(v, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        return ob

    floor = material("Floorboards", boards("floorboards", (54, 42, 38), 8), .55, .5)
    wall = material("Wallpaper", boards("wallpaper", (62, 66, 76), 5, plank=32), .95, .5, .1)
    crib_img = bpy.data.images.load(os.path.join(ITEMS, "crib.png"))
    crib_img.pack()
    paint = material("Crib_Paint", crib_img, .6, 1)
    cloth = material("Crib_Sheet", boards("crib_sheet", (96, 86, 80), 6), .95, .7, .1)

    cuboid("Floor", (-4, -7, -.2), (4.2, 2.6, 0), floor)
    cuboid("Wall_Back", (-4, 2.6, 0), (4.2, 2.8, 5), wall)
    cuboid("Wall_Right", (4.2, -7, 0), (4.4, 2.8, 5), wall)
    cuboid("Skirting", (-4, 2.54, 0), (4.2, 2.6, .22), paint)
    # left wall, with a tall window in it
    y0, y1, z0, z1 = -1.5, .7, 1.1, 3.9
    for lo, hi in (((-4.2, -7, 0), (-4, y0, 5)), ((-4.2, y1, 0), (-4, 2.8, 5)), ((-4.2, y0, 0), (-4, y1, z0)), ((-4.2, y0, z1), (-4, y1, 5))):
        cuboid("Wall_Left", lo, hi, wall)
    ym = (y0 + y1) / 2
    cuboid("Window_Bar", (-4.14, ym - .07, z0), (-4.04, ym + .07, z1), paint)
    for z in (2.0, 2.95):
        cuboid("Window_Bar", (-4.14, y0, z - .07), (-4.04, y1, z + .07), paint)

    # the crib
    cx0, cx1, cy0, cy1 = 1.35, 3.15, .75, 1.85
    for x in (cx0, cx1):
        for y in (cy0, cy1):
            cuboid("Crib_Post", (x - .06, y - .06, 0), (x + .06, y + .06, 1.42), paint)
    for y in (cy0, cy1):
        for z in (.42, 1.22):
            cuboid("Crib_Rail", (cx0, y - .04, z), (cx1, y + .04, z + .09), paint)
        for i, x in enumerate(np.linspace(cx0 + .18, cx1 - .18, 9)):
            if not (y == cy0 and i == 2):                   # one bar's gone
                cuboid("Crib_Bar", (x - .025, y - .025, .45), (x + .025, y + .025, 1.25), paint)
    for x in (cx0, cx1):
        cuboid("Crib_End", (x - .03, cy0, .42), (x + .03, cy1, 1.32), paint)
    cuboid("Crib_Mattress", (cx0 + .05, cy0 + .05, .42), (cx1 - .05, cy1 - .05, .6), cloth)

    moon = bpy.data.lights.new("Moon", "SPOT")
    moon.energy, moon.color, moon.spot_size, moon.shadow_soft_size = 14000, (.62, .74, 1), math.radians(40), .05
    ob = bpy.data.objects.new("Moon", moon)
    ob.location = (-9.5, -3.4, 4.1)
    look_at(ob, (-.6, .5, 1.75))
    coll.objects.link(ob)
    add_area("Hall_Glow", (3.6, -2.5, 1.2), (.2, 0, 1.5), 1.2, 9, (1, .3, .2), coll, 120)
    add_area("Room_Fill", (-1, -5.5, 3.4), (0, 0, 1.6), 3, 44, (.55, .62, .85), coll)
    add_area("Hair_Rim", (1.3, 2.2, 3.6), (0, 0, 2.1), .8, 150, (.6, .72, 1), coll, 110)
    return add_camera("Cam_Nursery", (.75, -5.6, 1.15), (.42, 0, 1.42), coll, 38)


# ---------------------------------------------------------------- build

def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 backups
    sc = setup_scene()
    colls = {}
    for n in ("Lullaby Mother", "Nursery", "Studio"):
        colls[n] = bpy.data.collections.new(n)
        sc.collection.children.link(colls[n])
    mats = make_materials()
    body = build_mesh(mats, colls["Lullaby Mother"])
    rig = build_rig(colls["Lullaby Mother"])
    body.parent = rig
    body.modifiers.new("Rig", "ARMATURE").object = rig
    acts = animate(rig)
    room_cam = build_nursery(colls["Nursery"])
    studio_cam = build_studio(colls["Studio"])
    show(colls["Studio"], False)
    set_action(rig, acts["Lullaby"], 1)
    sc.camera = room_cam
    sc.frame_start, sc.frame_end = 1, 97
    sc.render.resolution_x, sc.render.resolution_y = 1920, 1080

    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = rig
    if "--no-save" not in sys.argv:
        bpy.ops.export_scene.gltf(
            filepath=os.path.join(HERE, "lullaby-mother.glb"), export_format="GLB", use_selection=True,
            export_animation_mode="ACTIONS", export_force_sampling=True, export_yup=True)
        set_action(rig, acts["Lullaby"], 1)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "lullaby-mother.blend"), compress=True)

    if "--renders" in sys.argv:
        os.makedirs(RENDERS, exist_ok=True)
        only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
        draft = "--draft" in sys.argv
        q, k = (16, .5) if draft else (32, 1)
        want = lambda n: only is None or n in only
        out = lambda n: os.path.join(RENDERS, n + ".png")
        if want("nursery"):
            set_action(rig, acts["Lullaby"], 31)
            shoot(sc, room_cam, int(1920 * k), int(1080 * k), out("nursery"), q * 2)
        show(colls["Nursery"], False)
        show(colls["Studio"], True)
        studio_cam.data.lens = 145
        look_at(studio_cam, (0, 0, 1.33))
        if want("turnaround"):
            set_action(rig, acts["Lullaby"], 1)
            views = (("front", 0), ("three-quarter", 38), ("side", 90), ("back", 180))
            for n, deg in views:
                rig.rotation_euler.z = math.radians(deg)
                shoot(sc, studio_cam, int(700 * k), int(1200 * k), out("view-" + n), q)
            sheet(RENDERS, "turnaround", ["view-" + n for n, _ in views])
        if want("poses"):
            poses = (("Hush", 50, 14), ("Knife", 20, 38), ("Knife", 23, 38), ("Walk", 4, 52))
            studio_cam.data.lens = 122
            look_at(studio_cam, (0, 0, 1.56))
            for i, (n, f, deg) in enumerate(poses):
                rig.rotation_euler.z = math.radians(deg)
                set_action(rig, acts[n], f)
                shoot(sc, studio_cam, int(900 * k), int(1200 * k), out(f"pose-{i}"), q)
            sheet(RENDERS, "poses", [f"pose-{i}" for i in range(len(poses))])
        rig.rotation_euler.z = 0
        if want("face"):
            set_action(rig, acts["Hush"], 1)
            cam = add_camera("Cam_Face", (-.9, -3.6, 2.1), (.02, -.35, 2.2), colls["Studio"], 85)
            shoot(sc, cam, int(1200 * k), int(1200 * k), out("face"), q)
        if want("grip"):
            set_action(rig, acts["Knife"], 12)
            at = rig.pose.bones["knife"].head.copy()
            cam = add_camera("Cam_Grip", at + Vector((1.25, -1.0, .2)), at + Vector((.02, -.12, -.03)), colls["Studio"], 62)
            shoot(sc, cam, int(1200 * k), int(1200 * k), out("grip"), q)


if __name__ == "__main__":
    main()
