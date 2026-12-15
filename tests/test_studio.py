import json
import struct
from pathlib import Path

import pytest
from PIL import Image

from crocotile_mcp import __version__
from crocotile_mcp.native import validate
from crocotile_mcp.server import dispatch
from crocotile_mcp.tools import guide
from crocotile_mcp.workspace import Problem, Workspace


@pytest.fixture
def call(tmp_path):
    w = Workspace(tmp_path)
    return lambda tool, **kw: dispatch(w, tool, kw)


def test_guide_example(call):
    spec = json.loads(guide().split("```json")[1].split("```")[0])
    result = call("scene_create", **spec)
    assert result["summary"]["instances"] == 2
    assert call("scene_check", source=result["file"])["warnings"] == {}
    skill = Path("skills/crocotile-3d/SKILL.md").read_text(encoding="utf8")
    assert skill.endswith(guide())


def test_transaction_and_edit(call, tmp_path):
    source = "a.crocotile"
    output = "b.crocotile"
    ops = [dict(op="box", center=[0, 1, 0], size=[1, 2, 1], divisions=[1, 2, 1])]
    assert (
        call("scene_create", output=source, ops=ops, dry_run=True)["summary"]["placed_tiles"] == 10
    )
    assert not list(tmp_path.iterdir())
    call("scene_create", output=source, ops=ops)
    path = tmp_path / source
    native = json.loads(path.read_bytes())
    native["future"] = {"preserved": 42}
    path.write_text(json.dumps(native))
    before = path.read_bytes()
    sel = {"facing": "front", "low": [-1, 1, 0]}
    query = call("tile_query", source=source, selection=sel)
    assert query["total"] == 1
    assert query["tiles"][0]["normal"] == [0, 0, 1]
    op = dict(op="edit_tiles", selection=sel, mode="transform", offset=[0, 2, 0], expected=1)
    params = dict(source=source, output=output, expected_sha256=query["sha256"])
    with pytest.raises(Problem, match="Revision"):
        call("scene_edit", **dict(params, expected_sha256="0" * 64), ops=[op])
    with pytest.raises(Problem, match="Operation 1"):
        call("scene_edit", **params, ops=[op, dict(op, expected=2)])
    assert not (tmp_path / output).exists()
    call("scene_edit", **params, ops=[op])
    assert json.loads((tmp_path / output).read_bytes())["future"] == native["future"]
    assert path.read_bytes() == before
    assert call("scene_diff", before=source, after=output)["tiles"] == dict(added=1, removed=1)


def test_paint_and_uv(call, tmp_path):
    ops = [
        dict(op="paint", cell=[0, 0], fill="#ff0000"),
        dict(op="paint", cell=[1, 0], fill="#00ff00"),
        dict(
            op="uv_cycle", name="Pulse", frames=[dict(cell=[j, 0], duration=0.25) for j in (0, 1)]
        ),
        dict(
            op="plane",
            center=[0, 0, 0],
            width=1,
            height=1,
            side="front",
            brush=dict(animation="Pulse"),
        ),
    ]
    source = "pulse.crocotile"
    call("scene_create", output=source, ops=ops)
    for time, rgb in [(0, (255, 0, 0)), (0.27, (0, 255, 0)), (0.51, (255, 0, 0))]:
        img = call("scene_preview", source=source, size=64, yaw=0, pitch=0, time=time, shade=False)
        assert img.getpixel((32, 32))[:3] == rgb
    call(
        "render_export",
        source=source,
        output="strip.png",
        frames=4,
        columns=2,
        duration=0.5,
        size=64,
        background="#00000000",
    )
    with Image.open(tmp_path / "strip.png") as im:
        assert im.size == (128, 128) and im.getpixel((0, 0))[3] == 0
    call("render_export", source=source, output="pulse.gif", frames=2, duration=0.5, size=64)
    with Image.open(tmp_path / "pulse.gif") as im:
        assert im.n_frames == 2


def test_c3dp_roundtrip(call, tmp_path):
    source = "a.crocotile"
    ops = [
        dict(op="prefab", name="Base"),
        dict(op="box", prefab="Base", size=[1, 1, 1], center=[0, 0, 0]),
    ]
    call("scene_create", output=source, ops=ops)
    call("asset_export", source=source, kind="prefab", prefab="Base", output="a.c3dp")
    ops = [
        dict(op="prefab", name="Reload", source="a.c3dp"),
        dict(op="place", prefab="Reload", name="Prop"),
    ]
    result = call("scene_create", output="b.crocotile", ops=ops)
    assert result["summary"]["placed_tiles"] == 6
    assert (
        call("tile_query", source="b.crocotile", selection=dict(prefab="Reload"))["tiles"][0][
            "atlas"
        ]
        == 1
    )


def test_example_animation_and_glb(call, tmp_path):
    source = "example.crocotile"
    result = call("scene_example", output=source)
    assert result["summary"]["instances"] == 10
    report = call("scene_check", source=source)
    assert not report["warnings"]
    info = call("animation_inspect", source=source, actor="Rotor", act="Breeze", time=0.5)
    assert info["pose"]["rotation"][2] == pytest.approx(-13)
    call("asset_export", source=source, output="demo.glb", act="Breeze")
    glb = (tmp_path / "demo.glb").read_bytes()
    magic, version, size, json_size, tag = struct.unpack_from("<4sIII4s", glb)
    assert (magic, version, size, tag) == (b"glTF", 2, len(glb), b"JSON")
    data = json.loads(glb[20 : 20 + json_size])
    assert data["asset"]["generator"] == f"Crocbrain {__version__}"
    assert len(data["meshes"]) == 4
    assert len(data["nodes"]) == 11
    assert len(data["animations"][0]["channels"]) == 3
    rotor = next(n for n in data["nodes"] if n["name"] == "Rotor")
    assert len(rotor["children"]) == 4
    assert len({data["nodes"][i]["mesh"] for i in rotor["children"]}) == 1
    assert data["buffers"][0]["byteLength"] == len(glb) - 28 - json_size
    assert all(v["byteOffset"] % 4 == 0 for v in data["bufferViews"])


def test_heightfield_culling_and_corner_edit(call):
    ops = [
        dict(op="terrain", heights=[[1, 1]], top={}, wall={}),
        dict(
            op="edit_tiles",
            selection=dict(facing="top"),
            expected=2,
            mode="deform",
            corners=[0],
            offset=[0, 1, 0],
        ),
    ]
    result = call("scene_create", output="hill.crocotile", ops=ops)
    assert result["summary"]["placed_tiles"] == 8
    assert call("tile_query", source=result["file"], selection={"facing": "top"})["total"] == 0


def test_native_legacy():
    # A scene predating explicit material settings, instance IDs and vertex colors.
    doc = {
        "config": {"tilesizeX": 16, "tilesizeY": 16},
        "model": [{"object": []}],
        "prefabs": [
            {
                "type": "object",
                "name": "cube",
                "num": "7",
                "instances": [
                    {"position": {"x": 1, "y": 2, "z": 3}, "rotation": {"_x": 0, "_y": 0, "_z": 0}}
                ],
                "object": [],
            }
        ],
    }
    validate(doc)


def test_relief_map_camera_and_lighting(call, tmp_path):
    ops = [
        dict(op="paint", fill="#00000000", pixels=["aaa", "a.a", "aaa"], palette={"a": "#f05535"}),
        dict(op="prefab", name="Ring"),
        dict(op="sprite_relief", prefab="Ring", center=[0, 0, 0], depth=0.2, rect=[0, 0, 3, 3]),
        dict(op="bake_light", selection={"prefab": "Ring"}, direction=[0, 1, 1]),
        dict(op="layout", prefix="Gate", rows=["a.", "aa"], legend={"a": "Ring"}),
        dict(op="camera", target=[0, 1, 0], yaw=0, pitch=0, distance=8),
    ]
    result = call("scene_create", output="map.crocotile", ops=ops)
    assert result["operations"][2] == dict(op="sprite_relief", tiles=24, solid_pixels=8)
    assert result["summary"]["placed_tiles"] == 72
    assert result["operations"][-1]["position"] == [0, 1, 8]
    source = result["file"]
    assert len(call("scene_inspect", source=source)["actors"]) == 3
    assert call("scene_preview", source=source, yaw=0, pitch=0, size=80).getcolors()
    Image.new("RGBA", (128, 128), "blue").save(tmp_path / "new.png")
    call(
        "scene_edit",
        source=source,
        output="blue.crocotile",
        expected_sha256=result["sha256"],
        ops=[dict(op="replace_atlas", source="new.png")],
    )
    assert call("atlas_view", source="blue.crocotile").getpixel((0, 0)) == (0, 0, 255, 255)


def test_reverse_changes_selection(call):
    result = call(
        "scene_create",
        output="face.crocotile",
        ops=[
            dict(op="plane", width=1, height=1, center=[0, 0, 0]),
            dict(op="edit_tiles", selection={"facing": "top"}, mode="reverse", expected=1),
        ],
    )
    assert call("tile_query", source=result["file"], selection=dict(facing="bottom"))["total"] == 1
