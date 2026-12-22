# Halo Walk

First-person playtesting addon for Blender with Halo-style movement.

Walk around your scene using the same feel as Halo: CE, 2, 3, Reach, 4, or Infinite. Useful for checking level scale, jump heights, and geometry in real time.

**Version 1.2** — controller support, fly mode, jump trails, distance readout.

## Install

1. Download `halo_walk.py`
2. In Blender: **Edit → Preferences → Add-ons → Install...**
3. Select the file and enable **Halo Walk**

Works with Blender 4.2+

## How to use

1. Open the **N** panel in the 3D Viewport
2. Go to the **Halo** tab
3. Click **Start Halo Walk**

### Keyboard / mouse

| Key | Action |
|-----|--------|
| WASD | Move |
| Mouse | Look |
| Space | Jump |
| C / Ctrl | Crouch |
| Shift | Sprint (Reach / 4 / Infinite) |
| G | Set spawn point |
| F | Toggle fly mode |
| J | Toggle jump trails |
| V | Toggle distance readout |
| 1–6 | Switch game preset |
| T | Respawn |
| R | Toggle recording |
| Esc / Right-click | Exit |

### Controller (XInput — Windows only)

| Input | Action |
|-------|--------|
| Left stick | Move |
| Right stick | Look |
| A (or LB in Bumper Jumper) | Jump |
| LB (or A in Bumper Jumper) | Toggle sprint |
| LS / B | Crouch |
| X | Set spawn |
| Y | Toggle fly |
| D-pad left / right | Change preset |
| D-pad up | Toggle recording |
| D-pad down | Toggle jump trails |
| RS click | Toggle distance readout |
| Back | Respawn |
| Start | Exit |

When you exit with recording on, a camera is created with the path you walked.

## Settings

- **Game** — CE / Halo 2 / 3 / Reach / 4 / Infinite
- **Scene Scale** — metres, world units, or Halo editing kit scale
- **Spawn** — under the viewport camera or at the 3D cursor
- Speed / Jump / Gravity multipliers
- FOV and mouse sensitivity
- **Controller** — button layout (Default / Bumper Jumper), look sensitivity, invert Y
- **Testing tools** — jump trails, distance readout, clear trails

The panel also shows live numbers for run speed, jump height, crouch jump, and air time.

## Testing tools

- **Jump trails** — draws the arc of each jump (orange lines). Keeps the last 50.
- **Distance readout** — shows horizontal distance and height difference to whatever is under the crosshair.
- **Fly mode** — free camera movement for scouting geometry without physics.
- **Set spawn** — mark your current position as the respawn point.

## Known limitations

- Collision only against visible mesh/curve/surface objects (hidden or wireframe objects are ignored)
- Controller support is XInput only (Windows)
- No vehicles, weapons, or ability systems — pure movement playtest
- Gravity and sprint values for Reach / Halo 4 / Infinite are estimates
- Very complex or high-poly scenes may build the collider slowly the first time
- No sliding, ladder climbing, or soft landing animations

## Data sources

Run speeds and acceleration come from the [TSG Forge wiki's movement table](https://wiki.thescriptersguild.com/forge/layout/level-design/metrics/movement-and-player-character-information).

Jump velocities follow [Halopedia](https://www.halopedia.org/Master_Chief_(gameplay)), which lists 2.1 world units per second for CE. The wiki table groups CE with 2 and 3 at 3.08, so Halopedia was used for CE.

## Notes

- Uses a capsule controller + BVH collision
- Optional safety floor at Z = 0
- Recording bakes a camera with location + rotation keyframes

Made for quick playtesting of Halo-style maps and geometry in Blender.

## License

MIT
