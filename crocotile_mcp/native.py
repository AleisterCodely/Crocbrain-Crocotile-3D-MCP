"""The editable subset of Crocotile's JSON format. Preserve unfamiliar fields on edit."""

import base64
import uuid
from io import BytesIO

import numpy as np
from PIL import Image

from .workspace import MAX_BYTES, Problem, decode, digest, encode, require

LIMIT = 12000
PIXELS = 8_388_608
PREFIX = "data:image/png;base64,"
FACES = [[0, 2, 1], [0, 3, 2]]
ROOT = 4


def uid():
    return str(uuid.uuid4()).upper()


def vector(v, keys="xyz"):
    return {k: float(x) for k, x in zip(keys, v, strict=True)}


def components(value, keys="xyz"):
    return {k: value[k] for k in keys}


def static_tile(t):
    """Project only the geometry fields into a standalone prefab or query."""
    value = dict(
        position=components(t["position"]),
        vertices=[components(v) for v in t["vertices"]],
        faces=t["faces"],
        uvs=[[components(v, "xy") for v in row] for row in t["uvs"]],
    )
    if "colors" in t:
        value["colors"] = [components(c, "rgb") for c in t["colors"]]
    return value


def xyz(v, prefix=""):
    return np.array([float(v[prefix + c]) for c in "xyz"])


def vertices(tile):
    return np.array([xyz(v) for v in tile["vertices"]]) + xyz(tile["position"])


def normal(points, face=(0, 2, 1)):
    a, b, c = points[list(face)]
    n = np.cross(b - a, c - a)
    return n / max(np.linalg.norm(n), 1e-12)


def quat(radians):
    x, y, z = np.array(radians) / 2
    a, b, c = np.cos([x, y, z])
    u, v, w = np.sin([x, y, z])
    return np.array(
        [u * b * c + a * v * w, a * v * c - u * b * w, a * b * w + u * v * c, a * b * c - u * v * w]
    )


def rotation(radians):
    x, y, z, w = quat(radians)
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def png(image):
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def unpack(data):
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as im:
            require(
                max(im.size) <= 4096 and im.width * im.height <= PIXELS and not im.is_animated,
                "Use a static PNG up to 4096 per side and 8 megapixels",
            )
            pixels = im.convert("RGBA")
            # A new atlas or exported GLB should carry pixels only, never the
            # source file's color-profile payload or ancillary text.
            pixels.info.clear()
            return pixels
    except Problem:
        raise
    except Exception:
        raise Problem("Could not decode static PNG") from None


def one(records, field, value):
    found = [x for x in records if x.get(field) == value]
    require(len(found) == 1, f"Expected one matching {field}, found {len(found)}")
    return found[0]


def object_prefabs(doc):
    return [p for p in doc.get("prefabs", []) if p.get("type") == "object"]


def instances(doc):
    for p in object_prefabs(doc):
        for i in p["instances"]:
            yield p, i


def panel_entries(records, depth=0):
    """Modern saves also describe the Scene panel as a tree of named entries."""
    require(depth <= 48, "Scene panel nesting too deep")
    for item in records:
        if item.get("type") == "instance":
            yield records, item
        if isinstance(item.get("content"), list):
            yield from panel_entries(item["content"], depth + 1)


def groups(doc):
    for index, m in enumerate(doc["model"]):
        yield index, m["object"]
    for p in object_prefabs(doc):
        yield None, p["object"]


def check_counts(doc):
    models = doc["model"]
    require(isinstance(models, list) and 1 <= len(models) <= 32, "Expected 1 to 32 tilesets")
    # Editor saves mix prefab definitions with a separate tree of instance names.
    records = doc.get("prefabs", [])
    require(
        isinstance(records, list)
        and len(records) <= 512 + 2048
        and sum(p.get("type") != "instance" for p in records) <= 512,
        "Too many prefabs",
    )
    require(sum(len(tiles) for _, tiles in groups(doc)) <= LIMIT, "Too many authored tiles")
    require(sum(len(p["instances"]) for p in object_prefabs(doc)) <= 2048, "Too many instances")
    expanded = sum(len(m["object"]) for m in models) + sum(
        len(p["object"]) * len(p["instances"]) for p in object_prefabs(doc)
    )
    require(expanded <= 50000, "Too many placed tiles")
    return expanded


def numeric(v, low=-100000, high=100000):
    return type(v) in (float, int) and low <= v <= high


def check_vector(v, keys, low=-100000, high=100000):
    require(
        isinstance(v, dict) and all(numeric(v.get(k), low, high) for k in keys),
        "Invalid numeric components in project",
    )


def check_animation(doc):
    cycles = doc.get("uvAnimation", {}).get("action", [])
    require(len(cycles) <= 1024 and len(doc.get("acts", [])) <= 512, "Too many animations")
    for cycle in cycles:
        require(
            isinstance(cycle["uuid"], str)
            and len(cycle["uuid"]) <= 128
            and type(cycle["tileset"]) is int
            and 0 <= cycle["tileset"] < len(doc["model"]),
            "Invalid UV animation reference",
        )
        require(1 <= len(cycle["frame"]) <= 512, "Invalid UV animation length")
        for frame in cycle["frame"]:
            require(
                numeric(frame["duration"], 0, 3600)
                and frame["duration"] > 0
                and len(frame["uv"]) == 4,
                "Invalid UV frame",
            )
            for pt in frame["uv"]:
                check_vector(pt, "xy", -10000, 10000)
    for act in doc.get("acts", []):
        require(len(act["segments"]) <= 2048, "Too many Theatre segments")
        require(numeric(act["duration"], 0), "Invalid act duration")
        for seg in act["segments"]:
            if seg.get("type") == "3d":
                require(
                    numeric(seg["start"])
                    and numeric(seg["duration"], 0)
                    and numeric(seg.get("timescale", 1)),
                    "Invalid segment timing",
                )
    for _, actor in instances(doc):
        actions = actor.get("animation", {}).get("actions", [])
        require(len(actions) <= 512, "Too many actor actions")
        for action in actions:
            require(len(action["properties"]) <= 64, "Too many action properties")
            for prop in action["properties"]:
                if prop["type"] not in ("position", "rotation", "scale"):
                    continue
                require(len(prop["tracks"]) <= 3, "Expected XYZ animation tracks")
                for track in prop["tracks"]:
                    require(track["component"] in ("x", "y", "z"), "Invalid animation component")
                    for key in track["keys"]:
                        require(
                            numeric(key["value"]) and numeric(key["time"], 0),
                            "Invalid animation key",
                        )


def validate(doc):
    check_counts(doc)
    for index, (_, item) in enumerate(panel_entries(doc.get("prefabs", []))):
        require(index < 2048, "Too many Scene panel entries")
        require(isinstance(item["name"], str) and len(item["name"]) <= 256, "Invalid panel name")
    for key in ("tilesizeX", "tilesizeY"):
        require(
            type(doc["config"][key]) is int and 0 < doc["config"][key] <= 4096, "Invalid tile size"
        )
    unit = doc["config"].get("baseUnit", 16)
    require(type(unit) in (int, float) and 0 < unit <= 10000, "Invalid base unit")
    for p in object_prefabs(doc):
        require(isinstance(p["name"], str) and len(p["name"]) <= 256, "Invalid prefab name")
    check_animation(doc)
    for idx, tiles in groups(doc):
        for t in tiles:
            tex = idx if idx is not None else t["texture"]
            require(type(tex) is int and 0 <= tex < len(doc["model"]), "Bad texture index")
            require(len(encode(t)) <= 16384, "Excessive per-tile metadata")
            count = len(t["vertices"])
            require(
                count in (3, 4) and 1 <= len(t["faces"]) == len(t["uvs"]) <= 2,
                "Expected triangles or quads",
            )
            check_vector(t["position"], "xyz")
            for v in t["vertices"]:
                check_vector(v, "xyz")
            require(np.abs(vertices(t)).max() <= 100000, "Vertex outside supported range")
            for face, uv in zip(t["faces"], t["uvs"]):
                require(
                    len(face) == len(uv) == 3
                    and all(type(i) is int and 0 <= i < count for i in face),
                    "Invalid triangle",
                )
                for pt in uv:
                    check_vector(pt, "xy", -10000, 10000)
            if "colors" in t:
                require(len(t["colors"]) == count, "Invalid colors")
                for color in t["colors"]:
                    check_vector(color, "rgb", 0, 100)
    parents = {}
    for _, i in instances(doc):
        require(
            isinstance(i.get("name", ""), str) and len(i.get("name", "")) <= 256,
            "Invalid actor name",
        )
        for field in ("rotation", "scale"):
            if field in i:
                prefix = "_" if "_x" in i[field] else ""
                check_vector(i[field], [prefix + k for k in "xyz"])
        if "id" in i:
            require(
                type(i["id"]) is int
                and 0 <= i["id"] <= 10_000_000
                and i["id"] != ROOT
                and i["id"] not in parents,
                "Duplicate or reserved instance ID",
            )
            require(type(i.get("parentID", ROOT)) is int, "Invalid parent ID")
            parents[i["id"]] = i.get("parentID", ROOT)
        check_vector(i["position"], "xyz")
    for node in parents:
        for _ in range(33):
            if node not in parents:
                break
            node = parents[node]
        else:
            raise Problem("Cycle or hierarchy deeper than 32")
    data = encode(doc)
    require(len(data) <= MAX_BYTES, "Project exceeds 16 MiB")
    require(sum(data.count(c) for c in (b"[", b"{", b",")) <= 1_500_000, "Project too complex")


def new_scene(tile_size, base_unit, background):
    return dict(
        config=dict(
            tilesizeX=tile_size,
            tilesizeY=tile_size,
            baseUnit=base_unit,
            showSkybox=False,
            backgroundColor=background,
            modulate2x=False,
        ),
        tilePalette=dict(set=[]),
        uvAnimation=dict(action=[]),
        model=[],
        prefabs=[],
        acts=[],
    )


class Scene:
    def __init__(self, workspace, doc, revision=None):
        self.workspace = workspace
        self.doc = doc
        self.revision = revision
        self.images = []
        self.dirty = set()
        self.work = 0
        self.next_id = 1000
        self.root_id = ROOT
        self.panel = {}
        self.duplicate_entries = set()
        if doc["model"]:
            validate(doc)
            for m in doc["model"]:
                self.load_image(m)
            ids = [int(p.get("num", 0)) for p in doc.get("prefabs", [])]
            actors = [i for _, i in instances(doc)]
            actor_ids = {i["id"] for i in actors if "id" in i}
            external = {i["parentID"] for i in actors if "parentID" in i} - actor_ids
            if len(external) == 1:
                self.root_id = next(iter(external))
            ids.extend(actor_ids | external)
            ids.extend(
                p[k]
                for p in doc.get("prefabs", [])
                for k in ("id", "targetID")
                if type(p.get(k)) is int
            )
            self.next_id = max(self.next_id, max(ids, default=0) + 1)
            for container, item in panel_entries(doc.get("prefabs", [])):
                if item["name"] in self.panel:
                    self.duplicate_entries.add(item["name"])
                self.panel[item["name"]] = (container, item)
        # Keep writing this format if a batch temporarily empties the panel.
        self.has_panel = bool(self.panel)

    def visible(self, obj, actor):
        return (
            obj.get("visible", True)
            and actor.get("visible", True)
            and (self.panel_item(actor) or {}).get("visible", True)
        )

    def panel_item(self, actor):
        name = actor.get("name")
        require(name not in self.duplicate_entries, "Ambiguous Scene panel name")
        return self.panel.get(name, (None, None))[1]

    def move_panel_item(self, actor, parent, *, new=False, remove=False):
        if not self.has_panel:
            return
        name = actor["name"]
        if new:
            require(name not in self.panel, "Instance name already in Scene panel")
            entry = dict(
                type="instance", name=name, content=[], collapsed=False, visible=True, locked=False
            )
        else:
            entry = self.panel_item(actor)
            require(entry is not None, "Missing Scene panel entry")
            container, _ = self.panel.pop(name)
            container.remove(entry)
        if remove:
            return
        if parent is None:
            dest = self.doc["prefabs"]
        else:
            target = self.panel_item(self.actor(parent))
            require(target is not None, "Cycle or missing Scene panel parent")
            require(
                all(item is not target for _, item in panel_entries(entry["content"])),
                "Cycle in Scene panel",
            )
            dest = target["content"]
        dest.append(entry)
        self.panel[name] = (dest, entry)

    @classmethod
    def open(cls, workspace, source, expected=None):
        data = workspace.read(source, ".crocotile")
        revision = digest(data)
        require(
            expected is None or expected == revision, "Revision changed. Inspect the source again."
        )
        doc = decode(data)
        require("model" in doc and doc["model"], "Expected a Crocotile 3D project")
        return cls(workspace, doc, revision)

    def allocate(self):
        require(self.next_id <= 10_000_000, "No supported instance IDs available")
        self.next_id += 1
        return self.next_id - 1

    def spend(self, units):
        self.work += units
        require(self.work <= 150000, "Batch too large. Split the operations across revisions.")

    def load_image(self, m):
        require(m["texture"].startswith(PREFIX), "Only embedded PNG tilesets are supported")
        self.register(unpack(base64.b64decode(m["texture"][len(PREFIX) :], validate=True)))

    def register(self, im):
        require(
            len(self.images) < 32
            and sum(i.width * i.height for i in self.images) + im.width * im.height <= PIXELS,
            "Combined tilesets exceed 8 megapixels or 32 atlases",
        )
        self.images.append(im)

    def add_image(self, im, name, double_sided=True):
        self.register(im)
        side = 2 if double_sided else 0
        self.doc["model"].append(
            dict(
                texture="",
                imgName=name,
                imgFile=dict(path="", name=""),
                imgWrap="edge",
                imgDoubleSided=side,
                imgTransparent=False,
                imgDecal=dict(enabled=False, offset=0),
                material=dict(
                    type="MeshBasicMaterial",
                    color=16777215,
                    side=side,
                    shadowSide=side,
                    transparent=False,
                ),
                object=[],
            )
        )
        self.dirty.add(len(self.images) - 1)
        return len(self.images) - 1

    def flush(self):
        for index in self.dirty:
            self.doc["model"][index]["texture"] = (
                PREFIX + base64.b64encode(png(self.images[index])).decode()
            )
        self.dirty.clear()
        validate(self.doc)

    def image(self, index):
        require(0 <= index < len(self.images), "Atlas index out of range")
        return self.images[index]

    def rect(self, index, cell, rect=None):
        im = self.image(index)
        cfg = self.doc["config"]
        w, h = cfg["tilesizeX"], cfg["tilesizeY"]
        x, y, w, h = rect or (cell[0] * w, cell[1] * h, w, h)
        require(w and h and x + w <= im.width and y + h <= im.height, "Rectangle outside atlas")
        return x, y, w, h

    def uv(self, index, cell, rect=None):
        x, y, w, h = self.rect(index, cell, rect)
        im = self.image(index)
        return [
            dict(x=u / im.width, y=1 - v / im.height)
            for u, v in ((x, y + h), (x, y), (x + w, y), (x + w, y + h))
        ]

    def prefab(self, name):
        return one(object_prefabs(self.doc), "name", name)

    def actor(self, ref):
        return one(
            [i for _, i in instances(self.doc)], "id" if isinstance(ref, int) else "name", ref
        )

    def summary(self):
        d = self.doc
        return dict(
            tile_size=[d["config"][k] for k in ("tilesizeX", "tilesizeY")],
            base_unit=d["config"].get("baseUnit", 16),
            atlases=[
                dict(index=i, size=list(im.size), tiles=len(d["model"][i]["object"]))
                for i, im in enumerate(self.images)
            ],
            prefab_count=len(object_prefabs(d)),
            instances=sum(1 for _ in instances(d)),
            placed_tiles=check_counts(d),
            uv_actions=len(d.get("uvAnimation", {}).get("action", [])),
            acts=[str(a.get("name"))[:64] for a in d.get("acts", [])[:64]],
        )
