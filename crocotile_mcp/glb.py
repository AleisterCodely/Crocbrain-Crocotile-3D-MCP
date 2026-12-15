"""Self-contained glTF 2.0 with shared meshes and baked rigid node animation."""

import math
import struct
from collections import defaultdict

import numpy as np

from . import __version__
from .motion import Timeline, rest
from .native import instances, object_prefabs, png, quat
from .render import triangles
from .workspace import encode, require


def chunk(data, tag):
    return struct.pack("<I4s", len(data), tag) + data


def export(s, act, fps, unlit):
    doc = s.doc
    binary = bytearray()
    root = dict(
        asset=dict(version="2.0", generator=f"Crocbrain {__version__}"),
        scene=0,
        scenes=[dict(nodes=[])],
        nodes=[],
        meshes=[],
        accessors=[],
        bufferViews=[],
        materials=[],
        textures=[],
        images=[],
        samplers=[],
    )
    if unlit:
        root["extensionsUsed"] = ["KHR_materials_unlit"]

    def blob(payload):
        idx = len(root["bufferViews"])
        root["bufferViews"].append(dict(buffer=0, byteOffset=len(binary), byteLength=len(payload)))
        binary.extend(payload)
        binary.extend(bytes(-len(payload) % 4))
        return idx

    def accessor(values, kind, bounds=False):
        arr = np.asarray(values, dtype="<f4")
        require(np.isfinite(arr).all(), "Nonfinite GLB values")
        acc = dict(bufferView=blob(arr.tobytes()), componentType=5126, count=len(arr), type=kind)
        if bounds:
            acc.update(
                min=arr.min(axis=0).reshape(-1).tolist(), max=arr.max(axis=0).reshape(-1).tolist()
            )
        root["accessors"].append(acc)
        return len(root["accessors"]) - 1

    for j, m in enumerate(doc["model"]):
        root["images"].append(dict(bufferView=blob(png(s.images[j])), mimeType="image/png"))
        wrap = 10497 if m.get("imgWrap") == "repeat" else 33071
        root["samplers"].append(dict(magFilter=9728, minFilter=9728, wrapS=wrap, wrapT=wrap))
        root["textures"].append(dict(source=j, sampler=j))
        mat = dict(
            name=str(m.get("imgName") or f"Atlas {j}")[:96],
            alphaMode="MASK",
            doubleSided=m.get("imgDoubleSided", 0) == 2,
            pbrMetallicRoughness=dict(
                baseColorTexture=dict(index=j), metallicFactor=0, roughnessFactor=1
            ),
        )
        if unlit:
            mat["extensions"] = {"KHR_materials_unlit": {}}
        root["materials"].append(mat)

    def mesh(name, tiles, index=None):
        grouped = defaultdict(list)
        for atlas, points, uv, colors in triangles(tiles, index):
            normal = np.cross(points[1] - points[0], points[2] - points[0])
            length = np.linalg.norm(normal)
            if length < 1e-10:
                continue
            grouped[atlas].append((points, uv, colors, np.tile(normal / length, (3, 1))))
        primitives = []
        for atlas, parts in grouped.items():
            p, uv, c, n = [np.concatenate(items) for items in zip(*parts)]
            attrs = dict(
                POSITION=accessor(p, "VEC3", True),
                NORMAL=accessor(n, "VEC3"),
                TEXCOORD_0=accessor(uv, "VEC2"),
                COLOR_0=accessor(c.clip(0, 1), "VEC3"),
            )
            primitives.append(dict(attributes=attrs, material=atlas))
        if not primitives:
            return None
        root["meshes"].append(dict(name=name, primitives=primitives))
        return len(root["meshes"]) - 1

    roots = root["scenes"][0]["nodes"]
    nodes = root["nodes"]
    for j, m in enumerate(doc["model"]):
        idx = mesh(f"Tiles {j}", m["object"], j)
        if idx is not None:
            roots.append(len(nodes))
            nodes.append(dict(name=f"Tiles {j}", mesh=idx))

    meshes = {id(p): mesh(p["name"], p["object"]) for p in object_prefabs(doc) if p["instances"]}
    ids = {}
    actors = []
    for p, i in instances(doc):
        pose = rest(i)
        node = dict(
            name=i.get("name", p["name"]),
            translation=pose["position"].tolist(),
            rotation=quat(pose["rotation"]).tolist(),
            scale=pose["scale"].tolist(),
        )
        idx = meshes[id(p)]
        if idx is not None and s.visible(p, i):
            node["mesh"] = idx
        if "id" in i:
            ids[i["id"]] = len(nodes)
        actors.append((i, len(nodes)))
        nodes.append(node)
    for i, node in actors:
        if i.get("parentID") in ids:
            nodes[ids[i["parentID"]]].setdefault("children", []).append(node)
        else:
            roots.append(node)
    require(any("mesh" in node for node in nodes), "Nothing visible to export")
    if act:
        timeline = Timeline(doc, act)
        count = math.ceil(fps * timeline.duration) + 1
        require(
            timeline.tracks and 2 <= count <= 4096 and count * len(timeline.tracks) <= 60000,
            "Need at least one rigid track, at most 4096 frames and 60000 actor samples",
        )
        times = np.linspace(0, timeline.duration, count)
        require((np.diff(times.astype("f4")) > 0).all(), "Act duration too small")
        input_id = accessor(times, "SCALAR", True)
        clip = dict(name=act, channels=[], samplers=[])
        for i, node in actors:
            if i.get("id") not in timeline.tracks:
                continue
            poses = [timeline.evaluate(i, t) for t in times]
            for key, path, typ in [
                ("position", "translation", "VEC3"),
                ("rotation", "rotation", "VEC4"),
                ("scale", "scale", "VEC3"),
            ]:
                values = [p[key] for p in poses]
                if key == "rotation":
                    values = [quat(x) for x in values]
                    for k in range(1, len(values)):
                        if np.dot(values[k - 1], values[k]) < 0:
                            values[k] *= -1
                clip["channels"].append(
                    dict(sampler=len(clip["samplers"]), target=dict(node=node, path=path))
                )
                clip["samplers"].append(
                    dict(input=input_id, output=accessor(values, typ), interpolation="LINEAR")
                )
        root["animations"] = [clip]
    root["buffers"] = [dict(byteLength=len(binary))]
    header = encode(root)
    payload = chunk(header + b" " * (-len(header) % 4), b"JSON") + chunk(binary, b"BIN\0")
    return struct.pack("<4sII", b"glTF", 2, 12 + len(payload)) + payload
