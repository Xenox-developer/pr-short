# Direct a code change

Give an original character a goal, an obstacle and a surprising reaction. Let the change drive the cause and effect. For duplicate prevention a clerk might catch the first parcel after a double click, then reach for a second parcel that never arrives. Choose a fresh setting and character for each review. End by connecting the visual payoff to the actual change.

## Record narration first

Write the object itself in `narration.json`. The examples below show only fragments of a story.

```json
{
  "language": "en",
  "lines": [
    {"text": "One order. Two parcels.", "pause": 0.4},
    {"text": "Somebody loved that button.", "pause": 0.8}
  ],
  "tail": 1.2
}
```

`pause` gives silence in seconds before the line. An absolute `at` also works. Lines cannot overlap. `tail` leaves time for a final reaction. Prefer one short sentence per cue, usually up to 45–55 characters. Default captions follow the spoken line. Use `caption` for exact spelling and `y` from 0.11 to 0.90 to move the caption center vertically from the top. Keep sight lines clear.

Write `text` as the narrator should pronounce it. For Kokoro try `P R` in speech and `PR` on screen. For Russian Silero, an optional plus precedes the stressed vowel, for example `{"text":"Два комм+ита.","caption":"Два коммита."}`.

## Time the action

Read measured `duration` and `cues[i].start/end` in `timing.json`. Write `direction.json` with all shots. Use absolute seconds for shot starts and action beats. Start at zero, put each beat inside its shot and finish with the narration timeline.

```json
{
  "shots": [
    {"at": 0, "beat": 1.3, "purpose": "Reveal the duplicate", "camera": "Dolly past the belt", "action": "Second parcel bumps the first", "focus": ["parcel"]},
    {"at": 2.4, "beat": 3.2, "purpose": "Reaction", "camera": "Close up", "action": "The clerk slowly blinks", "focus": ["clerk"]}
  ],
  "sounds": [[1.3, "pop", 220, 0.23, 0.14, -0.1]]
}
```

Assign unique strings to `userData.actorId`, `propId` or `partId` on visible Three.js groups or meshes. The `focus` array names those visible at the beat. A mask checks projected area. If hiding a prop deliberately, focus on what remains visible. Review translucent objects and labels visually.

For a review, put `"file": "src/cart.py"` on at least one shot, replacing the example with an exact path from the change. Optional `"symbol": "place_order"` must occur literally in that file's patch. The renderer displays this evidence until the next such shot. Keep the top 14% free. Show the actual behavior change on a specific input, then the test or boundary to check. Never invent locations, test results or authors.

The original score follows the duration and last beat. In `sounds` place cues at actual contacts, e.g. `[[1.3,"paper"],[2.4,"click"],[3.1,"projector"]]`. Also available are `impact`, `jump`, `chime`, `applause`, `bell`, `pluck`, `pop`, `motor`, `swish` and `pad`. An empty list adds light accents at action beats when enabled. Leave room for silence before a joke.

Use `[seconds, type, hertz, duration, volume, pan]` for fine control. Volume is 0–1, usually 0.025–0.16. Pan is −1 to 1, default 0. Music and effects follow independent switches. The mixer lowers the background during speech.

## Build a real WebGL scene

`scene.mjs` must export `function createScene(THREE, renderer, timing)`. Create geometry, materials, lights and camera once. Return a synchronous `function render(seconds)` that sets absolute poses and calls `renderer.render(scene, camera)` on the provided canvas. The renderer handles 9∶16 at 30 fps. Use procedural CanvasTexture for gradients, textures and signs.

- Use the supplied Three.js r187 in isolated Chromium. No imports, network, external assets, timers, dynamic code execution, DOM interface or canvas resizing. Sparse preview frames may arrive out of sequence. Compute every pose from time and seed randomness.
- Compose foreground, middle distance and background with clear silhouettes, texture, rim light, soft shadows and readable eyes. Keep the lower quarter free for captions. Use bevels or a modified segmented BoxGeometry for rounded edges.
- Articulate joints, gaze, blink, weight shifts and delayed follow-through. Show anticipation, contact, resistance and inertia. Prevent foot sliding and props passing through hands. Preserve ownership, orientation and support across edits.
- Give each shot one readable action. Move the camera to reveal a detail or follow a reaction. Ease movements and align hard cuts with shot starts. Avoid arbitrary spinning. Check the first, action and final frames of every shot plus adjacent frames around fast motion.
- Shorten lines or move the beats if the voice outlasts the scene. Allow viewers to see the cause before the reaction. Check that the voice stays intelligible over the mix.
