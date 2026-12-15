"""Compatibility and privacy tests derived from the native editor round trip."""

import json
from io import BytesIO

import pytest
from PIL import Image, ImageCms

from crocotile_mcp.render import gif
from crocotile_mcp.server import dispatch
from crocotile_mcp.workspace import Problem, Workspace, digest, encode


@pytest.fixture
def studio(tmp_path):
    return Workspace(tmp_path)


def setup_scene(studio):
    dispatch(
        studio,
        "scene_create",
        dict(
            output="original.crocotile",
            ops=[
                dict(op="prefab", name="Part"),
                dict(op="box", prefab="Part", size=[1, 2, 3], center=[0, 0, 0]),
                dict(op="place", prefab="Part", name="A", count=3, step=[2, 0, 0]),
            ],
        ),
    )
    return json.loads(studio.read("original.crocotile", ".crocotile"))


def edit(studio, doc, ops):
    data = encode(doc)
    (studio.root / "saved.crocotile").write_bytes(data)
    dispatch(
        studio,
        "scene_edit",
        dict(
            source="saved.crocotile",
            expected_sha256=digest(data),
            output="edited.crocotile",
            ops=ops,
        ),
    )
    return json.loads(studio.read("edited.crocotile", ".crocotile"))


def test_replace_last_panel_instance(studio):
    doc = setup_scene(studio)
    doc["prefabs"][0]["instances"] = doc["prefabs"][0]["instances"][:1]
    doc["prefabs"].append(dict(type="instance", name="A", content=[]))
    edited = edit(
        studio,
        doc,
        [
            dict(op="remove_instance", actor="A"),
            dict(op="place", prefab="Part", name="New"),
        ],
    )
    part, entry = edited["prefabs"]
    assert entry["name"] == part["instances"][0]["name"] == "New"


def test_editor_panel_has_separate_limit(studio):
    doc = setup_scene(studio)
    doc["prefabs"].extend(
        dict(type="instance", name=i["name"], content=[]) for i in doc["prefabs"][0]["instances"]
    )
    edited = edit(
        studio,
        doc,
        [dict(op="place", prefab="Part", name=name, count=256) for name in ("B", "C")],
    )
    assert len(edited["prefabs"][0]["instances"]) == len(edited["prefabs"]) - 1 == 515
    edited["prefabs"][1]["content"] = [
        dict(type="instance", name=f"Extra-{n}", content=[]) for n in range(1534)
    ]
    (studio.root / "excess.crocotile").write_bytes(encode(edited))
    with pytest.raises(Problem, match="Too many Scene panel entries"):
        dispatch(studio, "scene_check", dict(source="excess.crocotile"))


def test_editor_resave_and_reparent(studio):
    doc = setup_scene(studio)
    for i in doc["prefabs"][0]["instances"]:
        i["parentID"] = 6
        doc["prefabs"].append(dict(type="instance", name=i["name"], content=[], custom=43))
    edited = edit(
        studio,
        doc,
        [
            dict(op="pose", actor="A-2", parent="A"),
            dict(op="pose", actor="A-2", parent="A"),
            dict(op="place", prefab="Part", name="New"),
            dict(op="remove_instance", actor="A-3"),
        ],
    )
    part, root, new = edited["prefabs"]
    assert [root["name"], new["name"]] == ["A", "New"]
    assert root["content"] == [dict(type="instance", name="A-2", content=[], custom=43)]
    assert [(i["parentID"], i["childIndex"]) for i in part["instances"]] == [
        (6, 0),
        (part["instances"][0]["id"], 0),
        (6, 1),
    ]
    diff = dispatch(studio, "scene_diff", dict(before="saved.crocotile", after="edited.crocotile"))
    assert diff["panel_changed"] and not diff["config_changed"]


@pytest.mark.parametrize(
    "op",
    [
        dict(op="pose", actor="A", position=[1, 1, 1]),
        dict(op="place", prefab="Part", name="Extra"),
        dict(op="remove_instance", actor="A"),
        dict(
            op="keyframes",
            actor="A",
            action="Walk",
            channel="position",
            keys=[dict(time=0, value=[0, 0, 0]), dict(time=1, value=[1, 0, 0])],
        ),
    ],
)
def test_locked_prefabs(studio, op):
    doc = setup_scene(studio)
    doc["prefabs"][0]["locked"] = True
    with pytest.raises(Problem, match="locked"):
        edit(studio, doc, [op])
    assert not (studio.root / "edited.crocotile").exists()


@pytest.mark.parametrize("name", ["original.crocotile", "bad.name.crocotile", "wrong.png"])
def test_dry_run_checks_destination(studio, name):
    setup_scene(studio)
    before = studio.files()
    with pytest.raises(Problem):
        dispatch(studio, "scene_create", dict(output=name, dry_run=True))
    assert studio.files() == before


def test_dry_run_budget(studio):
    before = studio.remaining
    result = dispatch(studio, "scene_create", dict(output="a.crocotile", dry_run=True))
    assert studio.remaining == before and not studio.files()
    studio.remaining = result["estimated_bytes"] - 1
    for dry_run in (True, False):
        with pytest.raises(Problem, match="budget"):
            dispatch(studio, "scene_create", dict(output="a.crocotile", dry_run=dry_run))
    assert not studio.files()


def test_stable_workspace(tmp_path):
    folder = tmp_path / "art"
    folder.mkdir()
    w = Workspace(folder)
    folder.rename(tmp_path / "original")
    folder.mkdir()
    with pytest.raises(Problem, match="changed"):
        w.files()
    with pytest.raises(Problem, match="changed"):
        w.publish("x.png", b"hello", ".png")
    assert not list(folder.iterdir())


def test_image_exports_strip_profile(studio):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new("RGB", (16, 16), "#67338d").save(studio.root / "profile.png", icc_profile=profile)
    dispatch(studio, "scene_create", dict(output="p.crocotile", texture="profile.png"))
    dispatch(studio, "asset_export", dict(source="p.crocotile", kind="atlas", output="out.png"))
    with Image.open(studio.root / "out.png") as im:
        assert "icc_profile" not in im.info
        assert im.getpixel((1, 1)) == (103, 51, 141, 255)


def test_prefab_and_queries_do_not_copy_project_metadata(studio):
    doc = setup_scene(studio)
    marker = "not-for-export"
    doc["config"]["skybox"] = marker
    doc["model"][0]["imgFile"]["path"] = marker
    part = doc["prefabs"][0]
    part["instances"][0]["position"]["other"] = marker
    part["object"][0]["uvs"][0][0]["other"] = marker
    part["object"][0]["annotation"] = marker
    edit(studio, doc, [])
    assert marker.encode() in studio.read("edited.crocotile", ".crocotile")
    source = "edited.crocotile"
    dispatch(
        studio, "asset_export", dict(source=source, output="out.c3dp", kind="prefab", prefab="Part")
    )
    assert marker.encode() not in studio.read("out.c3dp", ".c3dp")
    for name, args in [("scene_inspect", {}), ("tile_query", dict(selection={"prefab": "Part"}))]:
        assert marker.encode() not in encode(dispatch(studio, name, dict(source=source, **args)))


def test_gif_timing():
    frames = [Image.new("RGB", (12, 12), (10 * i, 60, 40)) for i in range(24)]
    with Image.open(BytesIO(gif(frames, 1))) as im:
        duration = 0
        for i in range(im.n_frames):
            im.seek(i)
            duration += im.info["duration"]
    assert duration == 1000


@pytest.mark.parametrize("value", ["1", True, None, 1e25])
def test_malformed_component(studio, value):
    doc = setup_scene(studio)
    doc["prefabs"][0]["object"][0]["vertices"][0]["y"] = value
    with pytest.raises(Problem):
        edit(studio, doc, [])
    assert not (studio.root / "edited.crocotile").exists()
