# Changelog

## 0.1.2 · 2026-12-15

- Named the project **Crocbrain**. The new `crocbrain` command runs the same server as `crocotile-mcp`. Existing package names, client settings and skill IDs still work.
- Added [Hearthlight](examples/Hearthlight.crocotile), an editable winter cabin, alongside [Windmill Isle](examples/Windmill-Isle.crocotile) and [Moonrise](examples/Moonrise.crocotile). All three have animated previews and Theatre playback instructions.
- Switched the original code, documentation, agent skill, example projects and artwork to [0BSD](LICENSE). Reuse requires no attribution or notice retention.

## 0.1.1 · 2026-12-15

### Security and reliability

- Added a per-process write budget of 256 MiB by default. Set `--max-write-mib` to change it. Dry runs now check names, existing destinations and remaining space in the budget.
- Recheck workspace identity and detect file changes during reads. Enforce read-only access through an explicit list of permitted tools.
- Tightened validation of native geometry, animation, identifiers, JSON and image data. Serialized heavy tool calls while keeping the MCP connection responsive.
- Removed unrelated project metadata from static prefab exports and ancillary data from re-encoded PNGs. Native edits still preserve unfamiliar fields. See [the security model](SECURITY.md) before sharing assets.

### Editor compatibility

- Preserve the editor’s root ID and update Scene panel entries during placement, reparenting and removal. Count panel entries separately from prefab definitions.
- Respect locked prefabs and individual panel entries during instance edits. Keep sibling indices consistent when moving actors.
- Corrected cumulative GIF timing. Added tests for both downloadable animated projects.

### Distribution

- Added Moonrise, a music box with a two-second Theatre act, alongside Windmill Isle.
- Added a clean-install check, a cross-platform GitHub Actions workflow and [editor verification notes](examples/verification.md).
- Added license files to the repository and the standalone skill.

## 0.1.0

Initial local build with 15 MCP tools, 21 editing operations, a provider-neutral agent guide, native project creation and revision, previews, static prefabs, animated GLB export and Windmill Isle.
