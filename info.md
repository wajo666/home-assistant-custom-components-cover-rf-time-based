# Cover Time Based (script/entity)

A cover whose **position is calculated from travel time**, for covers without position feedback: RF motors behind an RF bridge, relay/switch driven motors, or an existing cover entity that can only open/close.

## Highlights

- **Script, wrapper and hybrid modes**: scripts for open/close/stop, or wrap an existing cover and add positions and tilt
- **UI configuration** with one-click YAML → UI migration (entity IDs are kept)
- **Tilt**: continuous or **discrete** (fixed slat positions), `tilt_only_when_closed`, `block_tilt_if_open`
- **Wrapper mode** follows the wrapped cover (wall switch, its own app) and sends intermediate positions to it directly when it supports positions
- **Stop always works**, even when Home Assistant thinks the cover is idle
- **Command delay** for slow RF/motor reaction (start and stop)
- Positions and tilt survive restarts; availability template; services `set_known_position`, `set_known_action`, `send_command`

Requires Home Assistant 2024.11+. [Documentation](https://github.com/wajo666/home-assistant-custom-components-cover-rf-time-based)

## Authors & contributors

@davidramosweb, @nagyrobi, @Alfiegerner, @regevbr, @wajo666

[Support forum](https://community.home-assistant.io/t/custom-component-cover-time-based/187654/3)
