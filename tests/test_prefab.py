import pytest

from crocotile_mcp.server import dispatch
from crocotile_mcp.workspace import Problem, Workspace


def test_extract_and_remove(tmp_path):
    w = Workspace(tmp_path)
    source = "loose.crocotile"
    args = dict(yaw=30, pitch=19, size=96)
    operations = [
        dict(
            op="quad",
            points=[[0, 0, 0], [0, 1, 0], [1, 1, 0], [1, 0, 0]],
            uv_pixels=[[0, 16], [0, 0], [16, 0], [16, 16]],
        )
    ]
    original = dispatch(w, "scene_create", dict(output=source, ops=operations))
    pivot = dict(
        op="extract_prefab", selection={}, expected=1, name="Flag", actor="Fly", pivot=[1, 1, 0]
    )
    copy = dict(op="place", prefab="Flag", name="Second", parent="Fly")
    remove = dict(op="remove_instance", actor="Second")
    edit = dict(source=source, output="pivot.crocotile", expected_sha256=original["sha256"])
    with pytest.raises(Problem, match="Reparent"):
        dispatch(w, "scene_edit", dict(**edit, ops=[pivot, copy, dict(remove, actor="Fly")]))
    moved = dispatch(w, "scene_edit", dict(**edit, ops=[pivot, copy, remove]))
    assert moved["summary"]["instances"] == 1
    assert moved["summary"]["atlases"][0]["tiles"] == 0
    before, after = [
        dispatch(w, "scene_preview", dict(source=f, **args)) for f in (source, moved["file"])
    ]
    assert before.tobytes() == after.tobytes()
