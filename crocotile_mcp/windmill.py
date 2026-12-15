"""An original, replayable scene built solely from the public batch vocabulary."""

from math import cos, radians, sin


def example():
    ops = []

    def add(command, **kw):
        ops.append(dict(op=command, **kw))

    def cell(i):
        return [i % 8, i // 8]

    def brush(i):
        return dict(cell=cell(i))

    def rect(x, y, u, v, color):
        return dict(points=[[x, y], [u, v]], color=color)

    def texture(i, base, *strokes):
        add("paint", cell=cell(i), fill=base, strokes=list(strokes))

    def box(center, size, i, **kw):
        add("box", center=center, size=size, brush=brush(i), **kw)

    def shell(x, y, z, profile, bands, segments=12, **kw):
        add(
            "lathe",
            center=[x, y, z],
            profile=profile,
            bands=list(map(brush, bands)),
            segments=segments,
            **kw,
        )

    texture(
        0,
        "#83bf56",
        rect(0, 1, 15, 2, "#98ce56"),
        rect(3, 7, 6, 7, "#b0db64"),
        rect(10, 12, 13, 13, "#63a94c"),
        rect(4, 11, 4, 12, "#cee36d"),
        rect(8, 3, 9, 4, "#73b34c"),
    )
    texture(
        1,
        "#765167",
        rect(0, 0, 15, 4, "#966263"),
        rect(0, 0, 15, 1, "#b18269"),
        rect(2, 7, 3, 13, "#5d405b"),
        rect(9, 5, 12, 9, "#895c68"),
        rect(6, 13, 12, 15, "#503b5c"),
    )
    texture(
        2,
        "#fbdaa1",
        rect(0, 0, 15, 1, "#ffefbf"),
        rect(0, 6, 4, 7, "#edb886"),
        rect(7, 12, 12, 13, "#efc28e"),
        rect(14, 2, 15, 4, "#ffe8af"),
    )
    texture(3, "#5d3340", rect(0, 1, 15, 2, "#884742"), rect(0, 12, 15, 13, "#472c3a"))
    texture(
        4,
        "#cd453a",
        rect(0, 0, 15, 4, "#f57740"),
        rect(0, 14, 15, 15, "#8b333e"),
        rect(0, 5, 1, 13, "#aa3540"),
        rect(9, 7, 10, 11, "#f05b39"),
    )
    texture(
        5,
        "#ffedbd",
        rect(0, 0, 1, 15, "#d89c61"),
        rect(0, 0, 15, 1, "#e7b377"),
        rect(14, 0, 15, 15, "#fff9d9"),
        rect(0, 14, 15, 15, "#f8c880"),
    )
    texture(
        6,
        "#d78b4e",
        rect(0, 0, 15, 2, "#ffbc67"),
        rect(5, 8, 13, 9, "#b26544"),
        rect(0, 14, 15, 15, "#934c36"),
    )
    texture(
        7,
        "#17495c",
        rect(2, 2, 13, 13, "#34a9aa"),
        rect(3, 3, 6, 7, "#99eece"),
        rect(7, 0, 8, 15, "#533043"),
        rect(0, 7, 15, 8, "#533043"),
    )
    for j in range(4):
        texture(
            8 + j,
            "#24afb9",
            rect(0, 0, 15, 1, "#42ccd0"),
            rect(j * 3, 5, j * 3 + 4, 5, "#b6fff1"),
            rect(11 - j * 2, 11, 15 - j * 2, 12, "#5fdfd7"),
            rect(0, 15, 15, 15, "#228eaa"),
        )
    texture(12, "#1b7160", rect(0, 0, 15, 3, "#23865b"), rect(9, 7, 11, 13, "#166156"))
    texture(13, "#329959", rect(0, 0, 15, 4, "#56b655"), rect(3, 7, 5, 13, "#248456"))
    texture(14, "#ffd150")
    texture(15, "#2d3546")
    add("uv_cycle", name="Ripple", frames=[dict(cell=cell(8 + j), duration=0.25) for j in range(4)])
    add(
        "terrain",
        origin=[-3.5, -1.4, -3],
        step=[1, 0.7, 1],
        top=brush(0),
        wall=brush(1),
        heights=[
            [0, 2, 2, 2, 2, 2, 0],
            [2, 2, 2, 2, 2, 2, 2],
            [2, 2, 2, 2, 2, 2, 2],
            [2, 2, 2, 2, 2, 2, 2],
            [2, 2, 0, 0, 0, 2, 2],
            [0, 2, 0, 0, 0, 2, 0],
        ],
    )
    water = dict(cell=cell(8), animation="Ripple")
    add("plane", center=[0, -0.14, 2], width=3, height=2, rows=2, columns=3, brush=water)
    add("plane", center=[0, -0.77, 3], width=3, height=1.26, side="front", columns=3, brush=water)
    # Mill body, eaves, terracotta courses and brass finial.
    x, z = -0.62, -0.62
    shell(
        x,
        0,
        z,
        [
            [1.23, 0],
            [1.23, 0.27],
            [1.13, 0.28],
            [1.02, 1.45],
            [1.08, 1.46],
            [1.08, 1.58],
            [1, 1.59],
            [0.87, 3.12],
            [1.21, 3.13],
            [1.21, 3.32],
            [0.87, 3.66],
            [0.53, 4.0],
            [0.18, 4.34],
            [0.03, 4.48],
        ],
        [3, 6, 2, 3, 3, 3, 2, 3, 3, 4, 4, 4, 14],
    )
    box([x, 4.52, z], [0.14, 0.23, 0.14], 14)
    for angle in (0, 60, 120, 180, 240, 300):
        a = radians(angle)
        r = 1.09
        box(
            [x + r * sin(a), 0.87, z + r * cos(a)],
            [0.52, 0.65, 0.14],
            3,
            rotation_deg=[0, angle, 0],
        )
        box(
            [x + (r + 0.08) * sin(a), 0.87, z + (r + 0.08) * cos(a)],
            [0.4, 0.52, 0.1],
            7,
            rotation_deg=[0, angle, 0],
        )
    box([x, 0.6, 0.55], [0.73, 1.2, 0.19], 3)
    box([x, 0.54, 0.67], [0.55, 1.08, 0.08], 6, divisions=[3, 1, 1])
    box([x + 0.17, 0.54, 0.74], [0.08, 0.08, 0.08], 14)
    box([x, 0.07, 0.86], [0.85, 0.14, 0.37], 6)
    box([x, 2.67, 0.57], [0.33, 0.33, 0.87], 3)
    # All four sails share one mesh and inherit one spinning pivot.
    add("prefab", name="Hub")
    box([0, 0, 0], [0.45, 0.45, 0.38], 3, prefab="Hub")
    box([0, 0, 0.22], [0.25, 0.25, 0.12], 14, prefab="Hub")
    add(
        "place",
        prefab="Hub",
        name="Rotor",
        pose=dict(position=[x, 2.67, 1.05], rotation=[0, 0, 32]),
    )
    add("prefab", name="Sail")
    box([0, 1.13, 0], [0.105, 2.26, 0.13], 3, prefab="Sail")
    box([0.295, 1.47, -0.01], [0.48, 1.48, 0.06], 5, prefab="Sail", divisions=[1, 4, 1])
    box([0.30, 2.1, 0.035], [0.47, 0.15, 0.045], 4, prefab="Sail")
    box([0.55, 1.47, 0], [0.065, 1.52, 0.08], 6, prefab="Sail")
    add("place", prefab="Sail", name="Arm", parent="Rotor", count=4, turn=[0, 0, 90])
    add(
        "keyframes",
        actor="Rotor",
        action="Wind",
        channel="rotation",
        keys=[dict(time=k, value=[0, 0, 32 - 90 * k]) for k in range(5)],
    )
    add("theatre", name="Breeze", duration=4, segments=[dict(actor="Rotor", action="Wind")])
    add("prefab", name="Fir")
    box([0, 0.46, 0], [0.23, 0.92, 0.23], 3, prefab="Fir")
    for k in range(3):
        shell(
            0,
            k * 0.49,
            0,
            [[0.04, 0.50], [0.71 - k * 0.1, 0.52], [0.02, 1.56]],
            [12, 12 if k == 0 else 13],
            segments=7,
            prefab="Fir",
        )
    for j, (a, b, r) in enumerate(
        [
            (2.05, -1.64, 1.2),
            (2.75, -0.6, 0.71),
            (-2.55, -1.25, 0.92),
            (-2.8, 0.36, 0.6),
            (1.1, -2.5, 0.74),
        ]
    ):
        add("place", prefab="Fir", name=f"Pine-{j}", pose=dict(position=[a, 0, b], scale=[r, r, r]))
    # Planked footbridge with low rails, flower clusters on both banks.
    box([0, 0.1, 1.97], [3.33, 0.14, 0.85], 6, divisions=[11, 1, 1])
    for a in (-1.54, 1.54):
        for b in (1.57, 2.37):
            box([a, 0.35, b], [0.14, 0.7, 0.14], 3)
            box([a, 0.72, b], [0.18, 0.08, 0.18], 14)
    for b in (1.57, 2.37):
        box([0, 0.56, b], [3.12, 0.09, 0.09], 3)
    for a, b in [(2.1, 1), (2.65, 0.55), (-2, 1.35), (-1.92, 2.43), (1.37, 0.35)]:
        for j in range(3):
            y = 0.16 + 0.06 * j
            box([a + j * 0.15, y / 2, b + (j % 2) * 0.23], [0.045, y, 0.045], 12)
            box([a + j * 0.15, y, b + (j % 2) * 0.23], [0.15, 0.13, 0.15], 14 if j % 2 else 4)
    add("camera", target=[0, 1.5, 0], distance=11, yaw=29, pitch=21)
    return dict(tile_size=16, columns=8, rows=2, ops=ops)
