import os

import pytest

from crocotile_mcp.server import dispatch
from crocotile_mcp.workspace import MAX_BYTES, Problem, Workspace, decode


@pytest.mark.parametrize(
    "name",
    [
        "../x.png",
        "/x.png",
        r"C:\temp\x.png",
        r"..\x.png",
        "CON.png",
        "com8.png",
        "aux .png",
        "x.png:stream",
        "x..png",
        "a.png.png",
        "a.PnG",
        r"\\host\share\a.png",
        "a.png\n",
        "x.crocotile",
        "a\x00.png",
        ".hidden.png",
        "x.svg",
    ],
)
def test_reject_names(tmp_path, name):
    w = Workspace(tmp_path)
    with pytest.raises(Problem):
        w.publish(name, b"data", ".png")
    with pytest.raises(Problem):
        w.read(name, ".png")
    assert not list(tmp_path.iterdir())


def test_exclusive_publication_and_links(tmp_path):
    w = Workspace(tmp_path)
    w.publish("a.png", b"first", ".png")
    with pytest.raises(Problem):
        w.publish("a.png", b"second", ".png")
    assert w.read("a.png", ".png") == b"first"
    assert w.files() == [dict(name="a.png", bytes=5)]
    os.link(tmp_path / "a.png", tmp_path / "b.png")
    with pytest.raises(Problem):
        w.read("b.png", ".png")
    assert not w.files()


def test_no_symlinks(tmp_path):
    w = Workspace(tmp_path)
    (tmp_path / "file").write_bytes(b"x")
    try:
        (tmp_path / "alias.png").symlink_to(tmp_path / "file")
    except OSError:
        pytest.skip("Symlink creation unavailable")
    with pytest.raises(Problem):
        w.read("alias.png", ".png")
    with pytest.raises(Problem):
        w.publish("alias.png", b"y", ".png")
    assert (tmp_path / "file").read_bytes() == b"x"


@pytest.mark.parametrize(
    "payload", [b'{"x":1,"x":2}', b'{"__proto__":{}}', b'{"n":1e400}', b'{"n":NaN}', b"[]"]
)
def test_bad_json(payload):
    with pytest.raises(Problem):
        decode(payload)


def test_bad_inputs(tmp_path):
    w = Workspace(tmp_path)
    (tmp_path / "x.png").write_bytes(b"invalid")
    with pytest.raises(Problem):
        dispatch(w, "scene_create", dict(output="a.crocotile", texture="x.png"))
    with (tmp_path / "huge.crocotile").open("wb") as f:
        f.truncate(MAX_BYTES + 1)
    with pytest.raises(Problem):
        dispatch(w, "scene_inspect", dict(source="huge.crocotile"))
    with pytest.raises(Problem):
        dispatch(
            w, "scene_create", dict(output="a.crocotile", tile_size=256, rows=256, columns=256)
        )
    for ops in [
        [dict(op="unknown")],
        [dict(op="box", size=[1, 1, 1], center=[0, 0, 0], script="invalid")],
        [dict(op="plane", center=[0, 0, 0], width=True, height=5)],
        [dict(op="paint", cell=[0, 0], fill="#ffffff")] * 301,
    ]:
        with pytest.raises(Problem):
            dispatch(w, "scene_create", dict(output="a.crocotile", ops=ops))
    assert not (tmp_path / "a.crocotile").exists()


def test_cycle_rejected(tmp_path):
    w = Workspace(tmp_path)
    ops = [
        dict(op="prefab", name="Arm"),
        dict(op="place", prefab="Arm", name="A"),
        dict(op="place", prefab="Arm", name="B", parent="A"),
        dict(op="pose", actor="A", parent="B"),
    ]
    with pytest.raises(Problem, match="Cycle"):
        dispatch(w, "scene_create", dict(output="x.crocotile", ops=ops))
    assert not list(tmp_path.iterdir())
