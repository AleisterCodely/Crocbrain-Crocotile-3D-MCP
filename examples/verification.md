# Crocbrain release checks

## Gallery

| Project | Theatre act | What to check |
| --- | --- | --- |
| [Windmill Isle](Windmill-Isle.crocotile) | Breeze · 4 s | The sails share a hub and the water has its own UV cycle. |
| [Moonrise](Moonrise.crocotile) | Moonrise · 2 s | The lid starts closed, lifts halfway by 0.5 s and returns to rest at 2 s. |
| [Hearthlight](Hearthlight.crocotile) | Christmas Eve · 16 s | The star turns 90° every four seconds and the fireplace uses the eight-frame Crackle cycle. |

For Hearthlight, use the saved interior camera in Crocotile. The MCP preview frames the whole cabin from outside. To sample the star with `animation_inspect`, use actor `Wish` and act `Christmas Eve`. The project contains 43,930 placed triangles, above the default 20,000-triangle advisory budget. The gallery GIF uses a separate renderer for the orbit, lights and snow.

## Observed on Windows, 2026-12-15

In a fresh Crocotile 3D Steam session, the included Windmill Isle project loaded with 659 loose tiles and 396 placed instance tiles. The Scene panel showed Hub, Sail and Fir. The Breeze act moved the sails in Theatre. A separate Save As copy opened in the MCP with 1,055 placed tiles, ten instances, one UV action and one act. After removing and replacing a fir and reparenting a sail, Crocotile reloaded the edited copy with the revised order and matching totals.

The editor renumbered IDs, wrote the Scene panel hierarchy separately and switched `showSkybox` on when saving. Reinspect each editor save before editing it. Check the skybox setting if the background changes. The original examples were kept separate from the editor-saved test files.

## Editor compatibility

1. Use scene_example with a fresh filename. Use scene_check and confirm 2,110 placed triangles, ten instances, one UV action and one act.
2. Save existing editor work first. In a disposable Crocotile session, load the example and check the painted island and four sails. Look for Hub, Sail and Fir in the Scene panel. Each Arm should be parented to Rotor.
3. Play Breeze through its four-second loop and check the rotating sails and water. Save to a fresh file in the same asset directory. Inspect that file with scene_inspect and animation_inspect. Object IDs may change. Compare geometry, hierarchy, pivots and action playback.
4. Export Fir with asset_export using kind prefab. In a separate scratch scene, use Import Model with the .c3dp and place it once. Check the tileset, origin and silhouette.
5. Export GLB with act Breeze. In your target engine check texture filtering, hierarchy and animation at half a second. UV animation stays in the native scene. For a rendered loop, compare the PNG sheet with the MCP previews.

## Existing scenes

Use read-only copies of trusted projects. For example, the bundled swamp.crocotile uses a legacy scene structure, waterfall.crocotile includes objects, UV actions and Theatre, and viewcube.c3dp stores its geometry in the model tileset lists. Keep the originals outside the agent workspace. Check each import against the editor version you intend to support. Do not redistribute bundled assets.
