"""Small orthographic CPU rasterizer with a depth buffer, vertex colors and nearest texels."""

import math
from io import BytesIO

import numpy as np
from PIL import Image, ImageColor

from .motion import Timeline, matrices
from .native import check_counts, instances, vertices
from .workspace import require


def animated_uv(actions, t, time):
    info = t.get("uvAnimation")
    if not info or info.get("action") not in actions:
        return t["uvs"]
    frames, end = actions[info["action"]]
    current = time % end
    for frame in frames:
        current -= frame["duration"]
        if current < 0:
            break
    uv = frame["uv"]
    return [[uv[j] for j in face] for face in t["faces"]]


def triangles(tiles, index=None, actions=None, time=0):
    for t in tiles:
        tex = index if index is not None else t["texture"]
        pts = vertices(t)
        colors = np.ones_like(pts)
        if "colors" in t:
            colors = np.array([[c[k] for k in "rgb"] for c in t["colors"]], dtype=float)
        uvs = t["uvs"] if not actions else animated_uv(actions, t, time)
        for face, uv in zip(t["faces"], uvs):
            yield tex, pts[face], np.array([[v["x"], 1 - v["y"]] for v in uv]), colors[face]


def world(s, timeline, time):
    mat = matrices(s.doc, timeline, time)
    actions = {}
    for a in s.doc.get("uvAnimation", {}).get("action", []):
        end = sum(f["duration"] for f in a["frame"])
        if end > 0:
            require(len(a["frame"]) <= 512, "Too many UV frames")
            actions[a["uuid"]] = (a["frame"], end)
    for idx, m in enumerate(s.doc["model"]):
        yield from triangles(m["object"], idx, actions, time)
    for p, i in instances(s.doc):
        if s.visible(p, i):
            transform = mat(i)
            for tex, pts, uvs, colors in triangles(p["object"], None, actions, time):
                yield tex, pts @ transform[:3, :3].T + transform[:3, 3], uvs, colors


def view(yaw, pitch):
    a, b = np.radians([yaw, pitch])
    right = np.array([np.cos(a), 0, -np.sin(a)])
    front = np.array([np.sin(a) * np.cos(b), np.sin(b), np.cos(a) * np.cos(b)])
    return np.array([right, np.cross(right, front), front])


def raster(data, textures, wrap, sides, size, background, center, scale, shade, budget):
    image = np.full((size, size, 4), ImageColor.getcolor(background, "RGBA"), dtype=np.uint8)
    depth = np.full((size, size), -np.inf)
    for tex, pts, uv, colors in data:
        pts = (pts - center) * scale + size / 2
        lo = np.maximum(0, np.floor(pts[:, :2].min(axis=0)).astype(int))
        hi = np.minimum(size, np.ceil(pts[:, :2].max(axis=0)).astype(int))
        if np.any(hi <= lo):
            continue
        a, b, c = pts
        ab, ac = b - a, c - a
        n = np.cross(ab, ac)
        det = n[2]
        if abs(det) < 1e-9 or (det > 0 and sides[tex] == 0) or (det < 0 and sides[tex] == 1):
            continue
        x0, y0 = lo
        x1, y1 = hi
        budget[0] -= (x1 - x0) * (y1 - y0)
        require(budget[0] >= 0, "Excessive overdraw. Reduce resolution or frames.")
        # Compute barycentric coordinates in pixel centers.
        y, x = np.ogrid[y0:y1, x0:x1]
        x = x + 0.5 - a[0]
        y = y + 0.5 - a[1]
        u = (x * ac[1] - y * ac[0]) / det
        v = (y * ab[0] - x * ab[1]) / det
        z = a[2] + u * ab[2] + v * ac[2]
        yy, xx = np.nonzero(
            (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1.0000001) & (z > depth[y0:y1, x0:x1])
        )
        if not len(yy):
            continue
        weights = np.column_stack((1 - u[yy, xx] - v[yy, xx], u[yy, xx], v[yy, xx]))
        texture = textures[tex]
        h, w = texture.shape[:2]
        ij = np.floor((weights @ uv) * [w, h]).astype(int)
        if wrap[tex]:
            ij %= [w, h]
        else:
            np.clip(ij, 0, [w - 1, h - 1], out=ij)
        pixels = texture[ij[:, 1], ij[:, 0]]
        mask = pixels[:, 3] >= 128
        intensity = 1
        if shade:
            unit = n / np.linalg.norm(n)
            if det > 0:
                unit = -unit
            intensity = 0.68 + 0.36 * max(0, np.dot(unit, [0.42, 0.77, -0.48]))
        pixels[:, :3] = np.clip(pixels[:, :3] * (weights @ colors) * intensity, 0, 255)
        y, x = yy[mask] + y0, xx[mask] + x0
        depth[y, x] = z[yy[mask], xx[mask]]
        image[y, x] = pixels[mask]
    return Image.fromarray(image)


def render(s, size, yaw, pitch, background, shade, act, time, frames=1, duration=0, spin=False):
    require(
        check_counts(s.doc) * frames <= 45000 and frames * size**2 <= 10000000,
        "Preview budget exceeded. Reduce frames, size or placed tiles.",
    )
    timeline = Timeline(s.doc, act)
    duration = duration or timeline.duration or 1
    textures = [np.asarray(im) for im in s.images]
    wrap = [m.get("imgWrap") == "repeat" for m in s.doc["model"]]
    sides = [m.get("imgDoubleSided", 0) for m in s.doc["model"]]
    views = []
    for k in range(frames):
        camera = view(yaw + (360 * k / frames if spin else 0), pitch)
        data = [
            (idx, pts @ camera.T, uv, c)
            for idx, pts, uv, c in world(s, timeline, time + duration * k / frames)
        ]
        require(data, "No visible tiles. Place a prefab instance or add loose tiles.")
        views.append(data)
    bounds = np.concatenate([pts[:, :2] for data in views for _, pts, _, _ in data])
    lower, upper = bounds.min(axis=0), bounds.max(axis=0)
    center = np.append((lower + upper) / 2, 0)
    scale = size * 0.9 / max(1e-6, max(upper - lower))
    budget = [60000000]
    return [
        raster(data, textures, wrap, sides, size, background, center, scale, shade, budget)
        for data in views
    ]


def sheet(images, columns):
    w, h = images[0].size
    result = Image.new("RGBA", (columns * w, math.ceil(len(images) / columns) * h))
    for i, im in enumerate(images):
        result.paste(im, (w * (i % columns), h * (i // columns)))
    return result


def gif(images, duration):
    buf = BytesIO()
    frames = [im.convert("RGB") for im in images]
    # Round cumulative time to GIF centiseconds to avoid drift.
    ticks = [round(i * duration * 100 / len(images)) for i in range(len(images) + 1)]
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        loop=0,
        duration=[10 * (end - start) for start, end in zip(ticks, ticks[1:])],
    )
    return buf.getvalue()
