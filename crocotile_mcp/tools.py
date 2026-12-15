"""The same operations back the public protocol, CLI, and tests."""

from collections import Counter
from importlib.resources import files
from typing import Annotated, Literal

import numpy as np
from PIL import Image, ImageDraw
from pydantic import Field

from . import glb
from . import paint as paint_ops
from .catalog import OPS, batch, tool
from .geometry import normal, select
from .motion import Actor, Timeline, pack_prefab
from .native import (
    Scene,
    components,
    groups,
    instances,
    new_scene,
    object_prefabs,
    png,
    static_tile,
    vertices,
)
from .render import gif, render, sheet
from .types import Color, Coord, Index, Label, OpList, Selection, Time
from .windmill import example
from .workspace import digest, encode, require

Size = Annotated[int, Field(ge=64, le=1024)]
Count = Annotated[int, Field(ge=1, le=100)]
TileSize = Annotated[int, Field(ge=1, le=256)]
Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


def guide():
    return files("crocotile_mcp").joinpath("guide.md").read_text("utf-8")


@tool
def workspace_list(w):
    """List supported filenames and sizes in the local studio. No recursion. Call before choosing new output names."""
    return dict(read_only=w.read_only, remaining_write_bytes=w.remaining, files=w.files())


@tool
def operation_help(w, op: str | None = None):
    """List batch operations. Supply op to see its exact JSON argument schema. Prepend an op field to each argument object."""
    if op is None:
        return dict(
            operations={name: f.__doc__ for name, (f, _) in OPS.items()},
            example=[
                {"op": "box", "center": [0, 0.5, 0], "size": [1, 1, 1], "brush": {"cell": [0, 0]}}
            ],
        )
    require(op in OPS, "Unknown operation. Call without op for names.")
    fn, schema = OPS[op]
    return dict(op=op, description=fn.__doc__, arguments=schema.model_json_schema())


@tool
def studio_guide(w):
    """Read the agent workflow, coordinate conventions and safety notes even on clients without MCP resources."""
    return dict(guide=guide())


def finish(s, ops, output, dry_run):
    s.workspace.check_output(output, ".crocotile")
    results = batch(s, ops)
    response = dict(summary=s.summary(), operations=results, dry_run=dry_run)
    data = encode(s.doc)
    require(len(encode(response)) <= 255 * 1024, "Operation receipt too large. Split the batch.")
    if dry_run:
        s.workspace.check_output(output, ".crocotile", len(data))
        response["estimated_bytes"] = len(data)
    else:
        response.update(s.workspace.publish(output, data, ".crocotile"))
    return response


@tool
def scene_create(
    w,
    output: str,
    ops: OpList = [],
    tile_size: TileSize = 16,
    base_unit: TileSize = 16,
    columns: TileSize = 8,
    rows: TileSize = 8,
    fill: Color = "#ffffff",
    texture: str | None = None,
    background: Color = "#24334a",
    dry_run: bool = False,
):
    """Build a new native .crocotile with atlas 0, optionally from a workspace PNG. Use operation_help for ops. Dry run writes nothing."""
    s = Scene(w, new_scene(tile_size, base_unit, background))
    paint_ops.atlas(s, "Main", columns, rows, fill, texture)
    return finish(s, ops, output, dry_run)


@tool
def scene_example(w, output: str, dry_run: bool = False):
    """Build the original Windmill Isle example with painted tiles, prefabs, a UV cycle and an animated Theatre act."""
    return scene_create(w, output, **example(), dry_run=dry_run)


@tool
def scene_edit(
    w, source: str, output: str, ops: OpList, expected_sha256: Hash, dry_run: bool = False
):
    """Apply ordered ops to a checked revision, saving one new .crocotile. Source stays intact. Get expected_sha256 from scene_inspect."""
    s = Scene.open(w, source, expected_sha256)
    return finish(s, ops, output, dry_run)


@tool
def scene_inspect(w, source: str, offset: Index = 0, limit: Count = 50):
    """Inspect an embedded-PNG .crocotile. Returns SHA-256, atlas dimensions, prefabs, instance IDs, names and parent links."""
    s = Scene.open(w, source)
    objects = [
        dict(
            name=p["name"][:128],
            tiles=len(p["object"]),
            instances=len(p["instances"]),
            locked=p.get("locked", False),
        )
        for p in object_prefabs(s.doc)
    ]
    actors = [
        dict(
            name=i.get("name", "")[:128],
            prefab=p["name"][:128],
            id=i.get("id"),
            parent=i.get("parentID"),
            position=components(i["position"]),
            visible=s.visible(p, i),
        )
        for p, i in instances(s.doc)
    ]
    return dict(
        sha256=s.revision,
        **s.summary(),
        prefabs=objects[offset : offset + limit],
        actors=actors[offset : offset + limit],
        other_prefabs=sorted(
            {str(p.get("type"))[:40] for p in s.doc.get("prefabs", []) if p.get("type") != "object"}
        ),
    )


@tool
def tile_query(
    w, source: str, selection: Selection = Selection(), offset: Index = 0, limit: Count = 12
):
    """Find tiles by prefab or loose atlas, center bounds, facing, cell or indices. Returns match count, local points and UVs."""
    s = Scene.open(w, source)
    records = list(select(s, selection))
    results = []
    for _, j, t, tex in records[offset : offset + limit]:
        pts = vertices(t)
        tile = static_tile(t)
        results.append(
            dict(
                index=j,
                atlas=tex,
                points=pts.round(6).tolist(),
                normal=normal(pts, t["faces"][0]).round(6).tolist(),
                faces=t["faces"],
                uvs=tile["uvs"],
                colors=tile.get("colors"),
                animated="uvAnimation" in t,
            )
        )
    return dict(sha256=s.revision, total=len(records), tiles=results)


@tool
def animation_inspect(
    w, source: str, actor: Actor | None = None, act: Label | None = None, time: Time = 0
):
    """List UV cycles and Theatre acts. Supply an actor name or ID for actions and sampled local pose in degrees."""
    s = Scene.open(w, source)
    data = dict(
        acts=[
            dict(name=a["name"], duration=a["duration"], segments=len(a["segments"]))
            for a in s.doc.get("acts", [])[:100]
        ],
        cycles=[
            dict(name=a["name"], frames=len(a["frame"]), atlas=a["tileset"])
            for a in s.doc.get("uvAnimation", {}).get("action", [])[:100]
        ],
    )
    if actor is not None:
        i = s.actor(actor)
        pose = Timeline(s.doc, act).evaluate(i, time)
        pose["rotation"] = np.degrees(pose["rotation"])
        data.update(
            pose={k: v.tolist() for k, v in pose.items()},
            actions=[
                dict(name=a["name"], channels=[p["type"] for p in a["properties"]])
                for a in i.get("animation", {}).get("actions", [])[:100]
            ],
        )
    return data


@tool
def scene_diff(w, before: str, after: str):
    """Compare revisions, including modified authored tiles, embedded textures, actor states, and timeline changes."""
    a, b = [Scene.open(w, f).doc for f in (before, after)]

    def change(x, y):
        return dict(added=sum((y - x).values()), removed=sum((x - y).values()))

    def tile_hashes(doc):
        return Counter(
            digest(encode([context, t]))
            for context, tiles in [(j, m["object"]) for j, m in enumerate(doc["model"])]
            + [(p["name"], p["object"]) for p in object_prefabs(doc)]
            for t in tiles
        )

    return dict(
        tiles=change(tile_hashes(a), tile_hashes(b)),
        instances=change(
            *(Counter(digest(encode([p["name"], i])) for p, i in instances(d)) for d in (a, b))
        ),
        textures=change(
            *(Counter(digest(m["texture"].encode()) for m in d["model"]) for d in (a, b))
        ),
        config_changed=a.get("config") != b.get("config"),
        panel_changed=[p for p in a.get("prefabs", []) if p.get("type") != "object"]
        != [p for p in b.get("prefabs", []) if p.get("type") != "object"],
        acts_changed=a.get("acts") != b.get("acts"),
        uv_changed=a.get("uvAnimation") != b.get("uvAnimation"),
    )


@tool
def scene_check(w, source: str, triangle_budget: Index = 20000):
    """Check authored geometry, missing UV actions, linked media indicators and estimated placed triangle budget."""
    s = Scene.open(w, source)
    d = s.doc
    warnings = Counter()
    uv_ids = {a["uuid"] for a in d.get("uvAnimation", {}).get("action", [])}
    for index, tiles in groups(d):
        seen = set()
        for t in tiles:
            pts = vertices(t)
            key = tuple(sorted(map(tuple, pts.round(5))))
            if key in seen:
                warnings["coincident_tiles_in_group"] += 1
            seen.add(key)
            for face in t["faces"]:
                a, b, c = pts[face]
                if np.linalg.norm(np.cross(b - a, c - a)) < 1e-8:
                    warnings["degenerate_triangles"] += 1
            if any(
                float(p[k]) < -1e-5 or float(p[k]) > 1.00001
                for tri in t["uvs"]
                for p in tri
                for k in "xy"
            ):
                warnings["uv_outside_unit_square"] += 1
            if "uvAnimation" in t and t["uvAnimation"]["action"] not in uv_ids:
                warnings["missing_uv_action"] += 1
    for m in d["model"]:
        if m.get("imgFile", {}).get("path"):
            warnings["linked_texture_paths"] += 1
    for p in object_prefabs(d):
        if not p["instances"]:
            warnings["unplaced_prefabs"] += 1
    count = sum(len(t["faces"]) for m in d["model"] for t in m["object"]) + sum(
        len(t["faces"]) * len(p["instances"]) for p in object_prefabs(d) for t in p["object"]
    )
    if count > triangle_budget:
        warnings["over_budget_by"] = count - triangle_budget
    return dict(sha256=s.revision, placed_triangles=count, warnings=dict(warnings), **s.summary())


@tool
def atlas_view(w, source: str, atlas: Index = 0, grid: bool = False):
    """Return the embedded tileset as an MCP PNG image, optionally with cell boundaries. Downscales large images."""
    s = Scene.open(w, source)
    im = s.image(atlas).copy()
    if grid:
        cfg = s.doc["config"]
        draw = ImageDraw.Draw(im)
        for x in range(0, im.width, cfg["tilesizeX"]):
            draw.line((x, 0, x, im.height), "#fe277e")
        for y in range(0, im.height, cfg["tilesizeY"]):
            draw.line((0, y, im.width, y), "#fe277e")
    im.thumbnail((768, 768), Image.Resampling.NEAREST)
    return im


@tool
def scene_preview(
    w,
    source: str,
    yaw: Coord = 35,
    pitch: Coord = 24,
    size: Size = 512,
    act: Label | None = None,
    time: Time = 0,
    background: Color = "#24334a",
    shade: bool = True,
):
    """Return a textured orthographic PNG image. Yaw 0 looks from +Z. Supply a Theatre act and time in seconds for motion."""
    return render(Scene.open(w, source), size, yaw, pitch, background, shade, act, time)[0]


@tool
def render_export(
    w,
    source: str,
    output: str,
    frames: Annotated[int, Field(ge=1, le=64)] = 1,
    columns: Annotated[int, Field(ge=1, le=16)] = 4,
    size: Size = 256,
    act: Label | None = None,
    duration: Time = 1,
    spin: bool = False,
    yaw: Coord = 35,
    pitch: Coord = 24,
    background: Color = "#24334a",
    shade: bool = True,
):
    """Save a single PNG, PNG sprite sheet or opaque GIF. Loop excludes final duplicate frame. Use #00000000 for transparent PNG."""
    require(duration > 0, "Use a positive duration")
    is_gif = output.endswith(".gif")
    w.check_output(output, ".gif" if is_gif else ".png")
    require(
        not is_gif
        or (len(background) == 7 and frames >= 2 and 0.02 <= duration / frames and duration <= 655),
        "GIF needs opaque RGB, at least 2 frames, at least 0.02 seconds per frame and at most 655 seconds total",
    )
    images = render(
        Scene.open(w, source), size, yaw, pitch, background, shade, act, 0, frames, duration, spin
    )
    data = gif(images, duration) if is_gif else png(sheet(images, min(columns, frames)))
    return w.publish(output, data, ".gif" if is_gif else ".png")


@tool
def asset_export(
    w,
    source: str,
    output: str,
    kind: Literal["glb", "prefab", "atlas"] = "glb",
    prefab: Label | None = None,
    atlas: Index = 0,
    act: Label | None = None,
    fps: Annotated[int, Field(ge=1, le=60)] = 24,
    unlit: bool = True,
):
    """Export embedded .glb with optional baked rigid act, static .c3dp by prefab name, or original atlas .png. GLB freezes UV animation."""
    w.check_output(output, {"glb": ".glb", "prefab": ".c3dp", "atlas": ".png"}[kind])
    s = Scene.open(w, source)
    if kind == "atlas":
        return w.publish(output, png(s.image(atlas)), ".png")
    if kind == "prefab":
        require(prefab, "Choose a prefab")
        return w.publish(output, encode(pack_prefab(s, prefab)), ".c3dp")
    return dict(
        **w.publish(output, glb.export(s, act, fps, unlit), ".glb"),
        animation=act,
        limitations="Rigid TRS only. No UV playback, skins, effects, camera tracks or billboarding.",
    )
