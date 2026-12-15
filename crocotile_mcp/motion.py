"""Native prefab and Theatre operations plus local-space animation sampling."""

from bisect import bisect_right
from operator import itemgetter
from typing import Annotated, Literal

import numpy as np
from pydantic import Field

from .catalog import operation
from .native import (
    Scene,
    components,
    instances,
    one,
    rotation,
    static_tile,
    uid,
    validate,
    vector,
    xyz,
)
from .types import Index, Inputs, Key, Label, Pose, Selection, Time, Vec
from .workspace import decode, require

Actor = Label | Index
Channel = Literal["position", "rotation", "scale"]


class Point(Inputs):
    name: Label
    position: Vec


@operation
def prefab(
    s,
    name: Label,
    billboard: bool = False,
    points: Annotated[list[Point], Field(max_length=64)] = [],
    source: str | None = None,
):
    """Define a reusable object at local origin with attachment points. Optionally import a static workspace .c3dp."""
    require(not any(p.get("name") == name for p in s.doc.get("prefabs", [])), "Prefab name taken")
    slots = [dict(name="Origin", pos=vector([0, 0, 0]))] + [
        dict(name=p.name, pos=vector(p.position)) for p in points
    ]
    obj = dict(
        type="object",
        name=name,
        num=str(s.allocate()),
        visible=True,
        locked=False,
        object=[],
        instances=[],
        points=slots,
        properties=dict(
            billboard=dict(enabled=billboard, y=False),
            mirror=dict(enabled=False, axis="x"),
            custom=[],
        ),
    )
    if source:
        src = decode(s.workspace.read(source, ".c3dp"))
        require(
            all("pos" in p for p in src.get("prefabs", [])),
            "Only single-object prefab files supported",
        )
        validate(src)
        require(not src.get("uvAnimation", {}).get("action"), "Import a static prefab")
        for model in src["model"]:
            s.load_image(model)
            idx = len(s.images) - 1
            for t in model["object"]:
                require("uvAnimation" not in t, "Unsupported prefab UV action")
                t["texture"] = idx
                obj["object"].append(t)
            model["object"] = []
            model["imgFile"] = dict(name="", path="")
            s.doc["model"].append(model)
        obj["points"] = src.get("prefabs") or slots
    s.doc.setdefault("prefabs", []).append(obj)
    return dict(name=name, tiles=len(obj["object"]))


def pose_fields(pose):
    require(all(pose.scale), "Scale must be nonzero")
    rot = {"_" + k: float(v) for k, v in zip("xyz", np.radians(pose.rotation))}
    return dict(
        position=vector(pose.position), scale=vector(pose.scale), rotation=dict(**rot, _order="XYZ")
    )


def editable(s, actor):
    i = s.actor(actor)
    owner = next(p for p, a in instances(s.doc) if a is i)
    require(not owner.get("locked"), "Prefab locked")
    require(not (s.panel_item(i) or {}).get("locked"), "Instance locked")
    return owner, i


def parent_id(s, parent):
    if parent is None:
        return s.root_id
    i = s.actor(parent)
    require("id" in i, "Legacy parent has no ID. Resave in Crocotile before parenting.")
    return i["id"]


def next_slot(doc, pid):
    return 1 + max(
        (a.get("childIndex", -1) for _, a in instances(doc) if a.get("parentID") == pid), default=-1
    )


def close_slot(doc, i):
    if "childIndex" not in i:
        return
    for _, sibling in instances(doc):
        if (
            sibling.get("parentID") == i.get("parentID")
            and sibling.get("childIndex", -1) > i["childIndex"]
        ):
            sibling["childIndex"] -= 1


@operation
def place(
    s,
    prefab: Label,
    name: Label,
    pose: Pose = Pose(),
    parent: Actor | None = None,
    count: Annotated[int, Field(ge=1, le=256)] = 1,
    step: Vec = [0, 0, 0],
    turn: Vec = [0, 0, 0],
):
    """Place a named instance or linear array with local step and Euler turn in degrees. First keeps name, then name-2 etc."""
    obj = s.prefab(prefab)
    require(not obj.get("locked"), "Prefab locked")
    root = parent_id(s, parent)
    names = {i.get("name") for _, i in instances(s.doc)}
    start = next_slot(s.doc, root)
    ids = []
    for j in range(count):
        label = name if j == 0 else f"{name}-{j + 1}"
        require(len(label) <= 64 and label not in names, "Instance name too long or taken")
        value = Pose(
            position=(np.array(pose.position) + np.array(step) * j).tolist(),
            rotation=(np.array(pose.rotation) + np.array(turn) * j).tolist(),
            scale=pose.scale,
        )
        actor = dict(
            name=label,
            id=s.allocate(),
            parentID=root,
            childIndex=start + j,
            collapsed=False,
            **pose_fields(value),
            properties=dict(custom=[]),
        )
        ids.append(actor["id"])
        obj["instances"].append(actor)
        s.move_panel_item(actor, parent, new=True)
    return dict(ids=ids)


@operation
def pose(
    s,
    actor: Actor,
    position: Vec | None = None,
    rotation: Vec | None = None,
    scale: Vec | None = None,
    parent: Actor | None = None,
    detach: bool = False,
):
    """Update local rest transform. Rotation is XYZ degrees. Reparent keeps local values. Keyframes are independent."""
    _, i = editable(s, actor)
    if parent is not None or detach:
        require(not (detach and parent is not None), "Choose detach or parent")
        require("id" in i, "Legacy actor has no ID. Resave before parenting.")
        pid = parent_id(s, parent)
        if pid != i.get("parentID"):
            close_slot(s.doc, i)
            i.update(parentID=pid, childIndex=next_slot(s.doc, pid))
            s.move_panel_item(i, parent)
    for attr, value in zip(("position", "rotation", "scale"), (position, rotation, scale)):
        if value is not None:
            i[attr] = pose_fields(Pose(**{attr: value}))[attr]
    return dict(actor=actor)


@operation
def keyframes(
    s,
    actor: Actor,
    action: Label,
    channel: Channel,
    keys: Annotated[list[Key], Field(min_length=2, max_length=512)],
    replace: bool = False,
):
    """Add one local XYZ track group to a named action. Increasing seconds, absolute values, degrees for rotation."""
    require(all(a.time < b.time for a, b in zip(keys, keys[1:])), "Times must strictly increase")
    _, i = editable(s, actor)
    require("id" in i, "Legacy actor has no ID. Resave before animating.")
    anim = i.setdefault("animation", dict(uuid=uid(), actions=[]))
    if not any(a["name"] == action for a in anim["actions"]):
        anim["actions"].append(dict(type="default", name=action, uuid=uid(), properties=[]))
    act = one(anim["actions"], "name", action)
    props = act["properties"]
    if any(p["type"] == channel for p in props):
        require(replace, "Track exists. Set replace to update.")
        props.remove(one(props, "type", channel))
    tracks = []
    for j, c in enumerate("xyz"):
        tracks.append(
            dict(
                component=c,
                keys=[
                    dict(
                        time=k.time,
                        interpolation=k.ease,
                        value=float(np.radians(k.value[j]))
                        if channel == "rotation"
                        else k.value[j],
                    )
                    for k in keys
                ],
            )
        )
    props.append(dict(type=channel, expanded=False, tracks=tracks))
    anim.update(editAction=act["uuid"], editKeyType=channel)
    return dict(actor=actor, action=action, channel=channel, end=keys[-1].time)


class Segment(Inputs):
    actor: Actor
    action: Label
    start: Time = 0
    duration: Time | None = None
    loop: bool = True


@operation
def theatre(
    s,
    name: Label,
    duration: Time,
    segments: Annotated[list[Segment], Field(min_length=1, max_length=256)],
    replace: bool = False,
):
    """Sequence actor actions into a named Theatre act. Segment duration defaults to the rest of the act."""
    acts = s.doc.setdefault("acts", [])
    require(duration > 0, "Positive act duration required")
    act = dict(name=name, uuid=uid(), duration=duration, segments=[], markers=[])
    if any(a["name"] == name for a in acts):
        require(replace, "Act name taken")
        old = one(acts, "name", name)
        act["uuid"] = old["uuid"]
        acts.remove(old)
    for segment in segments:
        i = s.actor(segment.actor)
        require("id" in i, "Legacy actor has no ID. Resave before animating.")
        action = one(i.get("animation", {}).get("actions", []), "name", segment.action)
        length = duration - segment.start if segment.duration is None else segment.duration
        require(length > 0 and length + segment.start <= duration + 1e-8, "Segment outside act")
        act["segments"].append(
            dict(
                type="3d",
                uuid=uid(),
                enabled=True,
                actor=i["id"],
                action=action["uuid"],
                start=segment.start,
                duration=length,
                loop=segment.loop,
                weights=[dict(uuid=uid(), type="discrete", start=0, amount=1)],
            )
        )
    acts.append(act)
    return dict(name=name, segments=len(segments))


def sample(keys, t):
    if t <= keys[0]["time"]:
        return keys[0]["value"]
    index = bisect_right(keys, t, key=itemgetter("time"))
    if index == len(keys):
        return keys[-1]["value"]
    left, right = keys[index - 1], keys[index]
    a = (t - left["time"]) / (right["time"] - left["time"])
    if left.get("interpolation") == "discrete":
        a = 0
    elif left.get("interpolation") == "easeInOutCubic":
        a = 4 * a**3 if a < 0.5 else 1 - 4 * (1 - a) ** 3
    return (1 - a) * left["value"] + a * right["value"]


def rest(i):
    rot = i.get("rotation", {})
    return dict(
        position=xyz(i["position"]),
        rotation=xyz(rot, "_" if "_x" in rot else ""),
        scale=xyz(i["scale"]) if "scale" in i else np.ones(3),
    )


class Timeline:
    def __init__(self, doc, name):
        self.tracks = {}
        self.duration = 0
        if name is None:
            return
        act = one(doc.get("acts", []), "name", name)
        self.duration = float(act["duration"])
        actors = {i["id"]: i for _, i in instances(doc) if "id" in i}
        budget = 0
        for seg in act["segments"]:
            aid = seg["actor"]
            if seg.get("type") != "3d" or not seg.get("enabled", True) or aid not in actors:
                continue
            actions = actors[aid].get("animation", {}).get("actions", [])
            action = one(actions, "uuid", seg["action"])
            tracks = []
            end = 0
            for prop in action["properties"]:
                if prop["type"] not in ("position", "rotation", "scale"):
                    continue
                for track in prop["tracks"]:
                    if not track["keys"]:
                        continue
                    budget += len(track["keys"])
                    require(budget <= 32000, "Act too complex to sample")
                    keys = sorted(track["keys"], key=lambda k: k["time"])
                    end = max(end, keys[-1]["time"])
                    tracks.append((prop["type"], "xyz".index(track["component"]), keys))
            if tracks:
                self.tracks.setdefault(aid, []).append((seg, end, tracks))

    def evaluate(self, i, time):
        pose = rest(i)
        for seg, end, tracks in self.tracks.get(i.get("id"), []):
            t = time - seg["start"]
            if not 0 <= t <= seg["duration"]:
                continue
            t *= seg.get("timescale", 1)
            if seg["loop"] and end and t >= end:
                t %= end
            for prop, index, keys in tracks:
                pose[prop][index] = sample(keys, t)
        return pose


def matrices(doc, timeline, time):
    actors = {i["id"]: i for _, i in instances(doc) if "id" in i}
    cache = {}

    def matrix(i):
        if id(i) not in cache:
            pose = timeline.evaluate(i, time)
            m = np.eye(4)
            m[:3, :3] = rotation(pose["rotation"]) @ np.diag(pose["scale"])
            m[:3, 3] = pose["position"]
            if i.get("parentID") in actors:
                m = matrix(actors[i["parentID"]]) @ m
            require(np.max(np.abs(m)) < 1e8, "Transform outside preview range")
            cache[id(i)] = m
        return cache[id(i)]

    return matrix


@operation
def layout(
    s,
    rows: Annotated[list[str], Field(min_length=1, max_length=64)],
    legend: dict[str, Label],
    prefix: Label,
    origin: Vec = [0, 0, 0],
    step: Vec = [1, 0, 1],
    parent: Actor | None = None,
    yaw: dict[str, float] = {},
):
    """Stamp a prefab map from single characters. Dot and space skip. Rows advance +Z, columns +X. Step Y raises each row."""
    require(
        0 < len(rows[0]) <= 64 and all(len(row) == len(rows[0]) for row in rows),
        "Use rectangular rows up to 64 columns",
    )
    count = 0
    for z, row in enumerate(rows):
        for x, char in enumerate(row):
            if char in ". ":
                continue
            require(char in legend, "Map symbol missing from legend")
            count += 1
            require(count <= 512, "Limit each layout to 512 placements")
            pos = (np.array(origin) + np.array(step) * [x, z, z]).tolist()
            local = Pose(position=pos, rotation=[0, yaw.get(char, 0), 0])
            place(s, legend[char], f"{prefix}-{x}-{z}", local, parent)
    return dict(placed=count)


@operation
def camera(
    s,
    target: Vec,
    distance: Annotated[float, Field(gt=0, le=10000)],
    yaw: float = 35,
    pitch: Annotated[float, Field(ge=-89.9, le=89.9)] = 24,
    orthographic: bool = False,
    fov: Annotated[float, Field(ge=10, le=120)] = 50,
):
    """Set the saved editor view around a target in world units. Yaw and elevation in degrees. Preview uses its own framing."""
    a, b = np.radians([yaw, pitch])
    pos = np.array(target) + distance * np.array(
        [np.sin(a) * np.cos(b), np.sin(b), np.cos(a) * np.cos(b)]
    )
    c, d = np.cos([a / 2, b / 2])
    u, v = np.sin([a / 2, b / 2])
    q = [float(n) for n in (-c * v, u * d, u * v, c * d)]
    common = dict(
        position=pos.tolist(), quaternion=q, near=0.01, far=max(100, 4 * distance), zoom=1
    )
    half = float(distance * np.tan(np.radians(fov / 2)))
    s.doc["config"]["camera"] = dict(
        perspective=dict(**common, aspect=1, fov=fov),
        orthographic=dict(**common, left=-half, right=half, top=half, bottom=-half),
        cameraType="OrthographicCamera" if orthographic else "PerspectiveCamera",
        target=target,
        cameraZoom=1,
        zoom=1,
    )
    return dict(position=pos.tolist())


@operation
def extract_prefab(s, selection: Selection, expected: Index, name: Label, actor: Label, pivot: Vec):
    """Move loose tiles into a named prefab with a world-space pivot. Place its first instance without moving the geometry."""
    from .geometry import select

    require(selection.prefab is None, "Select loose tiles only")
    matched = list(select(s, selection))
    require(len(matched) == expected > 0, f"Matched {len(matched)} tiles. Check expected.")
    prefab(s, name)
    target = s.prefab(name)["object"]
    for lst, j, t, tex in reversed(matched):
        lst.pop(j)
        t.update(texture=tex, position=vector(xyz(t["position"]) - pivot))
        target.append(t)
    target.reverse()
    placement = place(s, name, actor, Pose(position=pivot))
    return dict(tiles=expected, id=placement["ids"][0])


@operation
def remove_instance(s, actor: Actor):
    """Remove one unanimated leaf instance from the new revision. Retains its source prefab."""
    owner, i = editable(s, actor)
    require(
        "id" in i and not i.get("animation", {}).get("actions"),
        "Only identified unanimated instances",
    )
    require(
        not any(child.get("parentID") == i["id"] for _, child in instances(s.doc)),
        "Reparent children first",
    )
    require(
        not any(
            seg.get("actor") == i["id"] for act in s.doc.get("acts", []) for seg in act["segments"]
        ),
        "Referenced by Theatre",
    )
    s.move_panel_item(i, None, remove=True)
    owner["instances"].remove(i)
    close_slot(s.doc, i)
    return dict(id=i["id"])


def pack_prefab(s, name):
    obj = s.prefab(name)
    require(obj["object"], "Empty prefab")
    cfg = s.doc["config"]
    # Never package the rest of the scene (skyboxes, camera, links or custom metadata).
    out = Scene(
        s.workspace,
        dict(
            config=dict(
                tilesizeX=cfg["tilesizeX"],
                tilesizeY=cfg["tilesizeY"],
                baseUnit=cfg.get("baseUnit", 16),
            ),
            model=[],
            prefabs=[dict(name=p["name"], pos=components(p["pos"])) for p in obj["points"]],
        ),
    )
    for idx, m in enumerate(s.doc["model"]):
        tiles = []
        for t in obj["object"]:
            if t["texture"] == idx:
                require("uvAnimation" not in t, "Export animated objects as a scene")
                tiles.append(static_tile(t))
        if tiles:
            index = out.add_image(s.image(idx), f"Atlas {idx}", m.get("imgDoubleSided", 0) == 2)
            target = out.doc["model"][index]
            target["object"] = tiles
            if m.get("imgWrap") == "repeat":
                target["imgWrap"] = "repeat"
    out.flush()
    return out.doc
