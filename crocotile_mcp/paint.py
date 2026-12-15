"""Bounded, integer pixel brushes and embedded atlases."""

from typing import Annotated, Literal

from PIL import Image, ImageColor, ImageDraw
from pydantic import Field

from .catalog import operation
from .native import uid, unpack
from .types import Cell, Color, Frame, Index, Inputs, Label, Rect
from .workspace import require


@operation
def atlas(
    s,
    name: Label,
    columns: Annotated[int, Field(ge=1, le=256)] = 8,
    rows: Annotated[int, Field(ge=1, le=256)] = 8,
    fill: Color = "#00000000",
    source: str | None = None,
    double_sided: bool = True,
):
    """Append a blank atlas measured in cells or embed a workspace PNG at its original size."""
    cfg = s.doc["config"]
    width, height = columns * cfg["tilesizeX"], rows * cfg["tilesizeY"]
    if source:
        im = unpack(s.workspace.read(source, ".png"))
    else:
        require(max(width, height) <= 4096 and width * height <= 8388608, "Atlas too large")
        im = Image.new("RGBA", (width, height), fill)
    return dict(atlas=s.add_image(im, name, double_sided), size=list(im.size))


class Stroke(Inputs):
    shape: Literal["box", "outline", "line", "ellipse", "pixel", "polygon"] = "box"
    color: Color
    points: Annotated[list[Cell], Field(min_length=1, max_length=32)]
    width: Annotated[int, Field(ge=1, le=16)] = 1


@operation
def paint(
    s,
    cell: Cell = [0, 0],
    atlas: Index = 0,
    rect: Rect | None = None,
    fill: Color | None = None,
    strokes: Annotated[list[Stroke], Field(max_length=128)] = [],
    pixels: Annotated[list[str], Field(max_length=256)] = [],
    palette: dict[str, Color] = {},
    copy_cell: Cell | None = None,
):
    """Paint one cell or pixel rect. Optional copy then fill, pixel rows (. skips), then inclusive local strokes."""
    im = s.image(atlas)
    x, y, w, h = s.rect(atlas, cell, rect)
    require(w * h <= 262144, "Paint at most 512x512 pixels at once")
    s.spend(1 + w * h * (1 + len(strokes)) // 256)
    if copy_cell is not None:
        u, v, c, d = s.rect(atlas, copy_cell)
        require((c, d) == (w, h), "Copy target must be cell-sized")
        tile = im.crop((u, v, u + w, v + h))
    else:
        tile = im.crop((x, y, x + w, y + h))
    if fill is not None:
        tile.paste(fill, (0, 0, w, h))
    colors = {k: ImageColor.getcolor(c, "RGBA") for k, c in palette.items()}
    require(len(pixels) <= h and all(len(line) <= w for line in pixels), "Pixel rows outside cell")
    for j, line in enumerate(pixels):
        for i, k in enumerate(line):
            if k != ".":
                require(k in colors, "Pixel missing from palette")
                tile.putpixel((i, j), colors[k])
    draw = ImageDraw.Draw(tile)
    for t in strokes:
        pts = list(map(tuple, t.points))
        require(all(i < w and j < h for i, j in pts), "Stroke outside cell")
        if t.shape == "pixel":
            draw.point(pts, t.color)
        elif t.shape in ("polygon", "line"):
            require(len(pts) >= (3 if t.shape == "polygon" else 2), "Too few stroke points")
            if t.shape == "polygon":
                draw.polygon(pts, t.color)
            else:
                draw.line(pts, t.color, width=t.width)
        else:
            require(
                len(pts) == 2 and all(a <= b for a, b in zip(*pts)),
                "Supply top left and bottom right",
            )
            if t.shape == "outline":
                draw.rectangle(pts, outline=t.color, width=t.width)
            elif t.shape == "ellipse":
                draw.ellipse(pts, t.color)
            else:
                draw.rectangle(pts, t.color)
    im.paste(tile, (x, y))
    s.doc["model"][atlas]["imgFile"] = dict(name="", path="")
    s.dirty.add(atlas)
    return dict(atlas=atlas, rect=[x, y, w, h])


@operation
def uv_cycle(
    s,
    name: Label,
    frames: Annotated[list[Frame], Field(min_length=2, max_length=256)],
    atlas: Index = 0,
):
    """Define an animated tile sequence in seconds. Bind its name via brush.animation."""
    actions = s.doc.setdefault("uvAnimation", {}).setdefault("action", [])
    require(not any(a["name"] == name for a in actions), "UV action name taken")
    actions.append(
        dict(
            name=name,
            uuid=uid(),
            tileset=atlas,
            frame=[dict(uv=s.uv(atlas, f.cell), duration=f.duration) for f in frames],
        )
    )
    return dict(name=name, seconds=sum(f.duration for f in frames))


@operation
def replace_atlas(s, source: str, atlas: Index = 0):
    """Reskin all uses of an atlas with an equal-size workspace PNG. Clears the old external image path."""
    old = s.image(atlas)
    s.spend(1 + old.width * old.height // 256)
    im = unpack(s.workspace.read(source, ".png"))
    require(old.size == im.size, "Use the same dimensions to preserve UVs")
    s.images[atlas] = im
    s.dirty.add(atlas)
    s.doc["model"][atlas]["imgFile"] = dict(name="", path="")
    return dict(atlas=atlas, size=list(im.size))
