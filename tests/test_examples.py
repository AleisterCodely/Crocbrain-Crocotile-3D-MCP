"""Keep the downloadable projects, previews and skill consistent with the README."""

import json
import tomllib
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageSequence

from crocotile_mcp.server import dispatch
from crocotile_mcp.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "source, act, preview, tiles, seconds",
    [
        ("Windmill-Isle.crocotile", "Breeze", "Breeze.gif", 1055, 4),
        ("Moonrise.crocotile", "Moonrise", "Moonrise.gif", 64, 2),
        ("Hearthlight.crocotile", "Christmas Eve", "Hearthlight.gif", 21965, 16),
    ],
)
def test_shared_projects(source, act, preview, tiles, seconds):
    w = Workspace(ROOT / "examples", read_only=True)
    report = dispatch(w, "scene_check", {"source": source, "triangle_budget": 2 * tiles})
    assert report["placed_triangles"] == 2 * tiles
    assert not report["warnings"]
    assert report["placed_tiles"] == tiles
    assert report["acts"] == [act]
    doc = json.loads(w.read(source, ".crocotile"))
    assert doc["acts"][0]["duration"] == seconds
    assert all(not atlas["imgFile"]["path"] for atlas in doc["model"])

    with Image.open(w.root / preview) as gif:
        assert gif.is_animated and gif.info["loop"] == 0
        assert gif.width == gif.height
        assert sum(f.info["duration"] for f in ImageSequence.Iterator(gif)) == seconds * 1000


@pytest.mark.parametrize(
    "source, act", [("Windmill-Isle.crocotile", "Breeze"), ("Moonrise.crocotile", "Moonrise")]
)
def test_visible_motion(source, act):
    w = Workspace(ROOT / "examples", read_only=True)

    def pose(time):
        args = dict(source=source, act=act, size=160, time=time)
        return dispatch(w, "scene_preview", args).tobytes()

    # At half a second the lid is mid-lift and the rotor has turned 45 degrees.
    assert pose(0) != pose(0.5)


def test_cabin_motion():
    # The automatic preview frames the exterior. Inspect the interior animation directly.
    w = Workspace(ROOT / "examples", read_only=True)
    args = dict(source="Hearthlight.crocotile", act="Christmas Eve", actor="Wish")
    start = dispatch(w, "animation_inspect", args)
    later = dispatch(w, "animation_inspect", dict(args, time=4))
    assert later["pose"]["rotation"][1] - start["pose"]["rotation"][1] == pytest.approx(90)
    assert start["cycles"] == [dict(name="Crackle", frames=8, atlas=0)]


def test_project_and_skill_license():
    skill = ROOT / "skills/crocotile-3d"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    metadata = yaml.safe_load((skill / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1])
    assert project["license"] == metadata["license"] == "0BSD"
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert license_text.startswith("BSD Zero Clause License")
    assert "Crocotile MCP contributors" in license_text
    assert (skill / "LICENSE").read_text(encoding="utf-8") == license_text
