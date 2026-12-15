# Crocbrain

**An agent-agnostic MCP server for Crocotile 3D.** Give your agent a brief and a triangle budget. It can paint a pixel atlas, build a scene, preview the motion and export an animated GLB. You get an editable Crocotile project to keep working on.

| [Windmill Isle](examples/Windmill-Isle.crocotile) | [Moonrise](examples/Moonrise.crocotile) | [Hearthlight](examples/Hearthlight.crocotile) |
| :---: | :---: | :---: |
| <img src="examples/Breeze.gif" width="256" alt="Canvas sails turning above a wooded island with rippling water"> | <img src="examples/Moonrise.gif" width="256" alt="A teal and gold music box opening to reveal a crescent moon"> | <img src="examples/Hearthlight.gif" width="256" alt="An orbit around a Christmas tree, toy train and gifts beside a glowing fireplace"> |
| 1,055 tiles · 4 seconds | 64 tiles · 2 seconds | 21,965 tiles · 16 seconds |

**15 MCP tools · 21 editing operations · local stdio · Python 3.11+** · [Release notes](CHANGELOG.md)

## Try the scenes

Download the repository and open a project from [examples](examples/) in Crocotile 3D. Save your current work first. Choose **Edit → Window → Animation → Theatre**, select the act and press **Play**. You can explore all three without an AI account.

- **Windmill Isle** · Play **Breeze** to see four sails turn around one hub as the water ripples independently. The [island recipe](crocotile_mcp/windmill.py) uses the same operations available to your agent.
- **Moonrise** · Play **Moonrise** to lift the lid of a 64-tile music box. Inspect the hinge to see how a single pivot moves the entire lid.
- **Hearthlight** · Play **Christmas Eve** to turn the star above the tree. The fire uses an animated texture. A separate renderer added the camera orbit, snowfall and lighting in the GIF.

To remix a scene, copy its `.crocotile` file into your agent’s workspace. Ask it to repaint the sails, hide a new treasure inside the music box or leave a present under the tree. Give the revision a fresh filename.

## Run locally

Use Python 3.11 or newer and a dedicated local directory on a filesystem with hard links. No Crocotile installation, graphics card, account or API key is needed to run the server. Run from this checkout.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
New-Item -ItemType Directory -Force studio
.\.venv\Scripts\crocbrain.exe --workspace studio --print-config json
```

**macOS and Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
mkdir -p studio
.venv/bin/crocbrain --workspace studio --print-config json
```

Merge the printed server entry into your client's configuration and reload its MCP connection. Choose the format matching your host. Printing a snippet changes no settings. Add `--read-only` when generating it for a review-only agent. Reinstall after changing the source, or use an editable installation for development.

| Format | Configuration |
| --- | --- |
| `json` | [Local MCP hosts](https://modelcontextprotocol.io/docs/develop/connect-local-servers) that accept an `mcpServers` map |
| `toml` | [Codex](https://developers.openai.com/codex/mcp/) under `[mcp_servers.crocotile]` |
| `vscode` | [VS Code](https://code.visualstudio.com/docs/agent-customization/mcp-servers) in the `servers` map of mcp.json |

Both `crocbrain` and `crocotile-mcp` launch the same server. Existing client configurations still work. Other hosts can launch either command with `--workspace` and an absolute folder path. Any model provider behind a client supporting [local MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) can use the same tools. Remote-only clients need a local host that supports stdio. The server has no HTTP mode.

**Check the connection** by asking your agent to call `workspace_list`, then `operation_help`. An empty folder is fine. For a local check without an agent, run `scripts/check_install.py` with the installed virtual environment's Python and `-I`. This starts a separate MCP session, generates the island in a temporary folder and verifies an animated GLB export.

By default a server process can publish up to 256 MiB. Set `--max-write-mib 32` to lower it. Generated client settings carry that option through. The server refuses overwrites. Use a dedicated, non-shared folder and read [the security model](SECURITY.md) before connecting a client.

## Make something

Try this prompt in your client.

> Build a moonlit canal gate in 1,200 triangles. Paint 16-pixel stone, wood and water tiles. Make the gate a separate hinged object with a two-second opening action. Show me closed and half-open poses, then deliver the native project, a transparent eight-frame strip and an animated GLB. Keep every revision.

To build Windmill Isle without an agent, run these commands from the checkout. Each invocation reads one UTF-8 JSON object on stdin. Choose fresh names if you run it again.

**Windows PowerShell**

```powershell
'{"output":"isle.crocotile"}' | .\.venv\Scripts\crocbrain.exe --workspace studio --call scene_example
'{"source":"isle.crocotile","act":"Breeze","output":"isle.glb"}' | .\.venv\Scripts\crocbrain.exe --workspace studio --call asset_export
```

**macOS and Linux**

```sh
echo '{"output":"isle.crocotile"}' | .venv/bin/crocbrain --workspace studio --call scene_example
echo '{"source":"isle.crocotile","act":"Breeze","output":"isle.glb"}' | .venv/bin/crocbrain --workspace studio --call asset_export
```

The CLI emits JSON for data tools and raw PNG bytes for image tools. Use `render_export` when you want a file.

## Agent interface

Copy [skills/crocotile-3d](skills/crocotile-3d/SKILL.md) as a folder into your host’s skills directory, or call `studio_guide` inside MCP. The same workflow is available at `crocotile://studio/guide`. The `art_direct` prompt takes a brief. The `crocotile://studio/windmill` resource supplies the sample’s scene_create arguments, to which you add an output filename.

| Goal | Tools |
| --- | --- |
| Orient and discover schemas | `workspace_list`, `studio_guide`, `operation_help` |
| Author editable revisions | `scene_create`, `scene_example`, `scene_edit` |
| Inspect content and motion | `scene_inspect`, `tile_query`, `animation_inspect`, `atlas_view` |
| Review changes and budgets | `scene_preview`, `scene_diff`, `scene_check` |
| Deliver | `asset_export`, `render_export` |

Every editing operation runs inside an ordered batch. Request `operation_help` with an empty object for the catalog and with `{"op":"keyframes"}` for a detailed schema. Use `dry_run` to validate a complete batch. The [agent guide](crocotile_mcp/guide.md) includes a small working gate example.

| Operations | Use |
| --- | --- |
| atlas, paint, replace_atlas, uv_cycle | Embed PNGs, draw pixel rows or strokes, reskin, animate tiles |
| quad, plane, box, lathe, terrain, sprite_relief | Custom UVs, subdivided panels, revolved profiles, culled heightfields, sprite silhouettes with holes |
| edit_tiles, bake_light | Transform, clone, deform corners, reverse winding, recolor, repaint, remove or light selected geometry |
| prefab, extract_prefab, place, layout, pose, remove_instance | Import static .c3dp, convert loose tiles to pivoted objects, parent parts, stamp maps, position instances |
| keyframes, theatre, camera | Key local XYZ transforms, schedule actions, frame the editor view |

## Compatibility and limits

Crocbrain is an independent, file-based integration. It reads and writes native JSON scenes and static prefabs using the structures found in Crocotile’s bundled examples. Keep a master scene in the editor and import a generated revision with **File → Import Scene**, or use **File → Load Scene** for a standalone project after saving your work. See [Crocotile’s manual](https://crocotile3d.com/howto.html) for import options. The server cannot see an unsaved viewport, drive editor menus or replace the editor's own export pipeline.

- The native adapter targets embedded PNG tilesets and triangular or quadrilateral tiles. It preserves unfamiliar fields when editing. It does not implement every generation of the private file format. Verify a copy in your target Crocotile version before production use. No application assets ship here.
- Previews are orthographic software renders with nearest texels, a depth buffer, binary alpha and optional studio shading. They approximate local XYZ transforms and simple UV cycles. They omit editor effects, billboarding, skin deformation, UV flips on imported animations, audio, camera cuts, complex blending and custom easing. Overlapping segments use the last active value per channel.
- GLB includes embedded textures, vertex colors, shared meshes, the node hierarchy and optionally one sampled Theatre act. It freezes UV motion, skips degenerate triangles and defaults to unlit materials. Use the native editor for full-fidelity playback and export. A PNG sheet preserves rendered pixel animation. GIF uses an opaque background.
- A request fits in 1 MiB. A native file or export fits in 16 MiB. Split large sets into prefab libraries and smaller scenes. Review [SECURITY.md](SECURITY.md) before connecting an agent.

## License

The [BSD Zero Clause License (0BSD)](LICENSE) covers the original server, documentation, agent skill, example projects and artwork in this repository. You can use, modify and redistribute them, including in commercial games, without giving credit or retaining a license notice.

Crocotile 3D, third-party dependencies and assets you bring to the project retain their own terms. This project is independent of the Crocotile 3D developer.

## Development

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m build
python -I scripts/check_install.py
```

The tests include real subprocess sessions with the [official Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk), project revision and failure cases, pixel-level preview checks, prefab round trips, native animation sampling and GLB inspection. The optional symlink test needs permission to create a symlink. For an installed editor, see the [compatibility checklist](examples/verification.md).
