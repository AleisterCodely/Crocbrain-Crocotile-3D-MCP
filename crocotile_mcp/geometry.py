"""Tile construction, procedural layouts, and selection-based editing."""

from copy import deepcopy
from typing import Annotated, Literal

import numpy as np
from PIL import ImageColor
from pydantic import Field

from .catalog import operation
from .native import FACES, LIMIT, normal, one, rotation, vector, vertices, xyz
from .types import Brush, Cell, Color, Coord, Index, Label, Rect, Selection, Side, Vec
from .workspace import require

# Outward normal, local right, local up
AXES = {
    "front": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    "back": ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
    "left": ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    "right": ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
    "top": ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
    "bottom": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
}
CORNERS = [(-1, -1), (-1, 1), (1, 1), (1, -1)]


def tint(color):
    return vector(np.array(ImageColor.getrgb(color)[:3]) / 255, "rgb")


def coat(s, tile, brush):
    uv = s.uv(brush.atlas, brush.cell, brush.rect)
    if brush.flip_x:
        uv = uv[::-1]
    if brush.flip_y:
        uv = [uv[i] for i in (1, 0, 3, 2)]
    uv = uv[brush.turns :] + uv[: brush.turns]
    tile.pop("uvAnimation", None)
    if brush.animation:
        require(
            not (brush.turns or brush.flip_x or brush.flip_y or brush.rect),
            "Use an unrotated cell for animated tiles",
        )
        action = one(s.doc["uvAnimation"]["action"], "name", brush.animation)
        require(action["tileset"] == brush.atlas, "Animation atlas mismatch")
        uv = action["frame"][0]["uv"]
        tile["uvAnimation"] = dict(action=action["uuid"], angle=0, flipped=False, mirrored=False)
    tile["uvs"] = [[uv[i] for i in face] for face in tile["faces"]]
    tile["colors"] = [tint(brush.tint) for _ in tile["vertices"]]


def add(s, pts, brush, prefab):
    s.spend(2)
    pts = np.asarray(pts, dtype=float)
    pos = pts.mean(axis=0)
    tile = dict(position=vector(pos), vertices=[vector(v - pos) for v in pts], faces=FACES)
    coat(s, tile, brush)
    if prefab:
        obj = s.prefab(prefab)
        require(not obj.get("locked"), "Prefab locked")
        tile["texture"] = brush.atlas
        target = obj["object"]
    else:
        target = s.doc["model"][brush.atlas]["object"]
    require(len(target) < LIMIT, "Tile budget exhausted")
    target.append(tile)
    return tile


@operation
def quad(
    s,
    points: Annotated[list[Vec], Field(min_length=4, max_length=4)],
    brush: Brush = Brush(),
    prefab: Label | None = None,
    colors: Annotated[list[Color], Field(min_length=4, max_length=4)] | None = None,
    uv_pixels: Annotated[list[Cell], Field(min_length=4, max_length=4)] | None = None,
):
    """Place a free quad. Order bottom left, top left, top right, bottom right as viewed from outside."""
    tile = add(s, points, brush, prefab)
    if colors:
        tile["colors"] = list(map(tint, colors))
    if uv_pixels is not None:
        require(not brush.animation, "Specify custom UVs or a cycle")
        im = s.image(brush.atlas)
        require(all(x <= im.width and y <= im.height for x, y in uv_pixels), "UV outside atlas")
        uv = [dict(x=x / im.width, y=1 - y / im.height) for x, y in uv_pixels]
        tile["uvs"] = [[uv[i] for i in face] for face in tile["faces"]]
    return dict(tiles=1)


def panel(s, center, size, side, brush, prefab, counts=(1, 1)):
    n, u, v = np.array(AXES[side])
    a, b = counts
    midpoint = np.array(center) + n * size / 2
    dx = u * size / a
    dy = v * size / b
    for i in range(a):
        for j in range(b):
            origin = midpoint + dx * (i - (a - 1) / 2) + dy * (j - (b - 1) / 2)
            add(s, [origin + dx * x / 2 + dy * y / 2 for x, y in CORNERS], brush, prefab)
    return a * b


@operation
def box(
    s,
    center: Vec,
    size: Vec,
    brush: Brush = Brush(),
    prefab: Label | None = None,
    sides: dict[Side, Brush] = {},
    omit: list[Side] = [],
    divisions: Vec = [1, 1, 1],
    rotation_deg: Vec = [0, 0, 0],
):
    """Box or tiled wall. Override side brushes, omit faces, subdivide by integer XYZ counts, rotate around center."""
    require(
        min(size) > 0 and all(int(x) == x and 1 <= x <= 128 for x in divisions),
        "Positive dimensions and divisions 1..128 required",
    )
    total = 0
    offsets = [
        (lst, len(lst))
        for lst in (
            [s.prefab(prefab)["object"]] if prefab else [m["object"] for m in s.doc["model"]]
        )
    ]
    for side, (_, u, v) in AXES.items():
        if side not in omit:
            counts = [int(np.dot(np.abs(axis), divisions)) for axis in (u, v)]
            total += panel(s, center, size, side, sides.get(side, brush), prefab, counts)
    if any(rotation_deg):
        mat = rotation(np.radians(rotation_deg))
        for lst, start in offsets:
            for t in lst[start:]:
                transform(t, mat, center, [0, 0, 0])
    return dict(tiles=total)


@operation
def plane(
    s,
    center: Vec,
    width: Coord,
    height: Coord,
    side: Side = "top",
    columns: Annotated[int, Field(ge=1, le=128)] = 1,
    rows: Annotated[int, Field(ge=1, le=128)] = 1,
    brush: Brush = Brush(),
    prefab: Label | None = None,
):
    """Oriented grid of individually editable tiles. Width and height span the full grid."""
    require(width > 0 and height > 0, "Positive plane size required")
    _, u, v = np.array(AXES[side])
    return dict(
        tiles=panel(
            s, center, np.abs(u) * width + np.abs(v) * height, side, brush, prefab, (columns, rows)
        )
    )


@operation
def lathe(
    s,
    center: Vec,
    profile: Annotated[
        list[Annotated[list[Coord], Field(min_length=2, max_length=2)]],
        Field(min_length=2, max_length=64),
    ],
    segments: Annotated[int, Field(ge=3, le=64)] = 8,
    brush: Brush = Brush(),
    bands: list[Brush] = [],
    prefab: Label | None = None,
):
    """Revolve ascending [radius,y] pairs around Y into an open tiled shell. Optional material per band."""
    require(
        all(r > 0 for r, y in profile) and all(a[1] < b[1] for a, b in zip(profile, profile[1:])),
        "Use positive radii and ascending Y",
    )
    require(not bands or len(bands) == len(profile) - 1, "Supply one brush per band")

    def point(level, i):
        r, y = profile[level]
        angle = 2 * np.pi * i / segments
        return np.array(center) + [r * np.sin(angle), y, r * np.cos(angle)]

    for j in range(len(profile) - 1):
        for i in range(segments):
            add(
                s,
                [point(j, i), point(j + 1, i), point(j + 1, i + 1), point(j, i + 1)],
                bands[j] if bands else brush,
                prefab,
            )
    return dict(tiles=(len(profile) - 1) * segments)


Height = Annotated[int, Field(ge=0, le=128)]
Row = Annotated[list[Height], Field(min_length=1, max_length=96)]


@operation
def terrain(
    s,
    heights: Annotated[list[Row], Field(min_length=1, max_length=96)],
    top: Brush,
    wall: Brush,
    origin: Vec = [0, 0, 0],
    step: Vec = [1, 1, 1],
    prefab: Label | None = None,
    levels: dict[str, Brush] = {},
):
    """Heightfield from back to front (+Z). Origin is lower corner. Zero is empty. Cull hidden sides, tile exposed steps."""
    require(
        min(step) > 0 and len(set(map(len, heights))) == 1,
        "Rectangular heights and positive step required",
    )
    total = 0
    for z, row in enumerate(heights):
        for x, h in enumerate(row):
            if not h:
                continue
            pos = np.array(origin) + (np.array([x, h - 1, z]) + 0.5) * step
            total += panel(s, pos, step, "top", levels.get(str(h), top), prefab)
            for side in ["front", "back", "left", "right"]:
                dx, _, dz = AXES[side][0]
                other = (
                    heights[z + dz][x + dx]
                    if 0 <= z + dz < len(heights) and 0 <= x + dx < len(row)
                    else 0
                )
                for y in range(other, h):
                    total += panel(s, pos - [0, (h - 1 - y) * step[1], 0], step, side, wall, prefab)
    return dict(tiles=total)


def select(s, selection):
    sel = selection
    if sel.atlas is not None:
        s.image(sel.atlas)
    lists = (
        [(None, s.prefab(sel.prefab)["object"])]
        if sel.prefab
        else [
            (i, m["object"])
            for i, m in enumerate(s.doc["model"])
            if sel.atlas is None or sel.atlas == i
        ]
    )
    require(not sel.indices or len(lists) == 1, "Specify a single atlas or prefab with indices")
    indices = set(sel.indices or [])
    for index, lst in lists:
        s.spend(len(lst))
        for j, t in enumerate(lst):
            tex = index if index is not None else t["texture"]
            if (indices and j not in indices) or (sel.atlas is not None and sel.atlas != tex):
                continue
            pts = vertices(t)
            center = pts.mean(axis=0)
            if sel.low and np.any(center < sel.low) or sel.high and np.any(center > sel.high):
                continue
            if sel.facing and np.dot(normal(pts, t["faces"][0]), AXES[sel.facing][0]) < 0.999:
                continue
            if sel.cell:
                x, y, w, h = s.rect(tex, sel.cell)
                im = s.image(tex)
                uv = [pt for tri in t["uvs"] for pt in tri]
                u = np.mean([p["x"] for p in uv]) * im.width
                v = (1 - np.mean([p["y"] for p in uv])) * im.height
                if not (x <= u < x + w and y <= v < y + h):
                    continue
            yield lst, j, t, tex


def transform(t, mat, pivot, offset):
    pts = (vertices(t) - pivot) @ mat.T + pivot + offset
    center = pts.mean(axis=0)
    t.update(position=vector(center), vertices=[vector(p - center) for p in pts])


def reverse(t):
    for key in ("faces", "uvs", "uvs2"):
        if key in t:
            t[key] = [tri[::-1] for tri in t[key]]


@operation
def edit_tiles(
    s,
    selection: Selection,
    mode: Literal["transform", "clone", "delete", "repaint", "reverse", "tint", "deform"],
    expected: Index,
    offset: Vec = [0, 0, 0],
    rotation_deg: Vec = [0, 0, 0],
    scale: Vec = [1, 1, 1],
    pivot: Vec = [0, 0, 0],
    brush: Brush | None = None,
    color: Color | None = None,
    corners: Annotated[list[Index], Field(max_length=4)] = [],
):
    """Edit exactly expected matches. Empty selection targets loose tiles. Deform moves selected corner indices. Repaint stays on atlas."""
    if selection.prefab:
        require(not s.prefab(selection.prefab).get("locked"), "Prefab locked")
    matched = list(select(s, selection))
    require(
        len(matched) == expected > 0,
        f"Matched {len(matched)} tiles. Check tile_query and expected.",
    )
    mat = rotation(np.radians(rotation_deg)) @ np.diag(scale)
    for lst, j, t, tex in reversed(matched):
        if mode == "delete":
            lst.pop(j)
        elif mode == "repaint":
            require(brush and brush.atlas == tex, "Supply a brush on the same atlas")
            coat(s, t, brush)
        elif mode == "tint":
            require(color, "Supply color")
            t["colors"] = [tint(color) for _ in t["vertices"]]
        elif mode == "reverse":
            reverse(t)
        elif mode == "deform":
            require(corners and max(corners) < len(t["vertices"]), "Specify valid corner indices")
            for i in set(corners):
                t["vertices"][i] = vector(xyz(t["vertices"][i]) + offset)
        else:
            require(all(scale), "Zero scale")
            if mode == "clone":
                t = deepcopy(t)
                lst.append(t)
            transform(t, mat, pivot, offset)
            if np.prod(scale) < 0:
                reverse(t)
    return dict(affected=expected)


@operation
def sprite_relief(
    s,
    center: Vec,
    depth: Coord,
    cell: Cell = [0, 0],
    atlas: Index = 0,
    rect: Rect | None = None,
    pixel_size: Coord | None = None,
    threshold: Annotated[int, Field(ge=1, le=255)] = 128,
    prefab: Label | None = None,
):
    """Extrude a painted sprite along Z. Scanline quads follow the alpha silhouette with exposed edge walls and cutouts."""
    x, y, w, h = s.rect(atlas, cell, rect)
    require(w * h <= 4096 and depth > 0, "Use positive depth and at most 4096 source pixels")
    pitch = 1 / s.doc["config"].get("baseUnit", 16) if pixel_size is None else pixel_size
    require(pitch > 0, "Use positive world units per pixel")
    opaque = np.asarray(s.image(atlas))[y : y + h, x : x + w, 3] >= threshold
    require(opaque.any(), "No pixels at or above the alpha threshold")
    total = 0
    for row in range(h):
        for col in np.flatnonzero(opaque[row]).tolist():
            pos = np.array(center) + [(col + 0.5 - w / 2) * pitch, (h / 2 - row - 0.5) * pitch, 0]
            if col == 0 or not opaque[row, col - 1]:
                end = col + 1
                while end < w and opaque[row, end]:
                    end += 1
                length = end - col
                mid = pos + [pitch * (length - 1) / 2, 0, 0]
                for side in ("front", "back"):
                    brush = Brush(
                        atlas=atlas, rect=[x + col, y + row, length, 1], flip_x=side == "back"
                    )
                    total += panel(s, mid, [length * pitch, pitch, depth], side, brush, prefab)
            for side, dx, dy in (
                ("left", -1, 0),
                ("right", 1, 0),
                ("top", 0, -1),
                ("bottom", 0, 1),
            ):
                if not (0 <= col + dx < w and 0 <= row + dy < h and opaque[row + dy, col + dx]):
                    brush = Brush(atlas=atlas, rect=[x + col, y + row, 1, 1])
                    total += panel(s, pos, [pitch, pitch, depth], side, brush, prefab)
    return dict(tiles=total, solid_pixels=int(opaque.sum()))


@operation
def bake_light(
    s,
    selection: Selection,
    direction: Vec,
    ambient: Color = "#706890",
    sun: Color = "#fff6cb",
    strength: Annotated[float, Field(ge=0, le=2)] = 0.6,
):
    """Bake flat local directional light into vertex RGB using outward normals. Multiplies existing color. No shadows."""
    light = np.array(direction)
    require(np.linalg.norm(light) > 0, "Supply direction toward light")
    light /= np.linalg.norm(light)
    if selection.prefab:
        require(not s.prefab(selection.prefab).get("locked"), "Prefab locked")
    count = 0
    for _, _, t, _ in select(s, selection):
        facing = max(0, float(normal(vertices(t), t["faces"][0]) @ light))
        rgb = np.array(ImageColor.getrgb(ambient)[:3]) + facing * strength * np.array(
            ImageColor.getrgb(sun)[:3]
        )
        colors = t.get("colors", [tint("#ffffff") for _ in t["vertices"]])
        t["colors"] = [
            vector(np.clip(np.array([c[k] for k in "rgb"]) * rgb / 255, 0, 1), "rgb")
            for c in colors
        ]
        count += 1
    require(count, "No matches")
    return dict(affected=count)
