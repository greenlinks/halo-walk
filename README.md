# Halo Walk

First-person playtesting addon for Blender with Halo-style movement.

Walk around your scene using the same feel as Halo: CE, 2, 3, Reach, 4, or Infinite. Useful for checking level scale, jump heights, and geometry in real time.

## Install

1. Download `halo_walk.py`
2. In Blender: **Edit → Preferences → Add-ons → Install...**
3. Select the file and enable **Halo Walk**

Works with Blender 4.2+

## How to use

1. Open the **N** panel in the 3D Viewport
2. Go to the **Halo** tab
3. Click **Start Halo Walk**

### Controls

| Key | Action |
|-----|--------|
| WASD | Move |
| Mouse | Look |
| Space | Jump |
| C / Ctrl | Crouch |
| Shift | Sprint (Reach / 4 / Infinite) |
| 1–6 | Switch game preset |
| T | Respawn |
| R | Toggle recording |
| Esc / Right-click | Exit |

When you exit with recording on, a camera is created with the path you walked.

## Settings

- **Game** — CE / Halo 2 / 3 / Reach / 4 / Infinite
- **Scene Scale** — metres, world units, or Halo editing kit scale
- **Spawn** — under the viewport camera or at the 3D cursor
- Speed / Jump / Gravity multipliers
- FOV and mouse sensitivity

The panel also shows live numbers for run speed, jump height, crouch jump, and air time.

## Notes

- Collision uses a capsule controller against visible meshes
- Optional safety floor at Z = 0
- Recording bakes a camera with location + rotation keyframes

Made for quick playtesting of Halo-style maps and geometry in Blender.
