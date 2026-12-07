# Roborock-app backend (python-roborock)

Goal: bring a vacuum paired in the **Roborock app** (the Qrevo 2 Pro) to MQTT with its rooms and its
map, as Home Assistant discovery that Nidoo already reads. python-miio cannot reach these robots;
python-roborock (the library behind Home Assistant's Roborock integration) can, with a Roborock
account.

The existing miio bridge (the S5, paired in Mi Home) is unchanged. Its map (Xiaomi cloud) is a
later, separate piece.

## Shape

- One container per robot. `BACKEND=miio` (default, today's `main.py`) or `BACKEND=roborock`.
  `bridge.py` is the entry point and picks one; `python main.py` keeps working for miio.
- Pinned `python-roborock==7.40.0` (needs Python 3.11+, the image is 3.12). It pulls
  `vacuum-map-parser-roborock`, which renders the map to PNG.
- Only V1-protocol vacuums (`device.v1_properties` set). Anything else exits with a clear error.

## Login (once)

`python login.py you@example.com` asks Roborock for an e-mail code, prompts for it, and saves the
account's `UserData` as JSON in `$DATA_DIR/user_data.json` (mode 600). With Docker:

```bash
docker compose run --rm roborock-qrevo python login.py you@example.com
```

The bridge never stores a password. `DATA_DIR` (default `/data`, a volume) also holds
python-roborock's `FileCache` (`$DATA_DIR/cache`), so restarts do not hit the cloud for the home
data and the device's local key.

## Environment (`BACKEND=roborock`)

| Variable | Default | |
| --- | --- | --- |
| `ROBOROCK_EMAIL` | required | the account used at login |
| `ROBOROCK_DEVICE` | the only vacuum | device name (as in the app) or DUID, when the account has several |
| `DATA_DIR` | `/data` | `user_data.json` and the cache |
| `BROKER_*`, `TOPIC_PREFIX`, `HA_DISCOVERY_PREFIX`, `LOG_LEVEL` | as today | discovery is always on for this backend |
| `HA_STATUS_INTERVAL` | `30` | status poll (s) |
| `MAP_INTERVAL` | `300` | map poll while idle (s) |
| `MAP_INTERVAL_ACTIVE` | `15` | map poll while cleaning or returning (s) |

## MQTT

Device id `roborock_<duid>` (sanitised like `_unique_id`), device name = the robot's name in the
app, model = product model, sw_version = firmware.

| Discovery | Topics |
| --- | --- |
| `vacuum` `roborock_<duid>`, state schema, same features as the S5 config | state `<p>/ha/state` (retained JSON `state`, `battery_level`, `fan_speed`, `error_code`), command `<p>/ha/command`, fan speed `<p>/ha/fan_speed/set`, `fan_speed_list` from `status.fan_speed_options` names |
| `button` `roborock_<duid>_room_<segment>` per room, name `Clean <room name>` | command `<p>/ha/room/<segment>/press`, `payload_press` `PRESS` |
| `image` `roborock_<duid>_map`, name `Map`, `content_type: image/png` | `<p>/ha/map`, retained PNG bytes, published only when the bytes change |

Availability: `<p>/alive`, `1`/`0`, retained, LWT `0` (as today). Discovery configs are retained.

State mapping: reuse the miio table (`ha_discovery._STATES`), extended for newer codes:
22, 23, 25 → docked; 26 → returning; 7, 29 → cleaning; 100 → docked; 9, 12 → error; unknown → idle.

Commands: `start` → `app_start`, `pause` → `app_pause`, `stop` → `app_stop`, `return_to_base` →
`app_charge`, `locate` → `find_me` (through `v1_properties.command.send`). A fan speed name →
`set_custom_mode [code]` from `status.fan_speed_mapping`. A room press →
`rooms.clean_segments([segment])`. After any command: refresh the state now and 5 s later.

## Modules

- `roborock_discovery.py`: pure, unit tested: state mapping, discovery configs (vacuum, buttons,
  image), command mapping, topic routing (`ha/room/<n>/press` → `("room", n)`), map interval choice.
- `roborock_bridge.py`: asyncio. Loads `user_data.json`, `create_device_manager` with the
  `FileCache`, picks the device, publishes discovery, then loops: status every
  `HA_STATUS_INTERVAL`, map at the interval the state calls for. paho runs its own thread
  (`loop_start`); messages are handed to asyncio with `call_soon_threadsafe`. A failing poll logs
  and retries at the next tick, and never kills the loop.
- `login.py`: the one-time code login.
- `bridge.py`: `BACKEND` dispatch.

## Not now

- Stale room buttons after a room is deleted in the app are not removed automatically.
- The S5 map (Xiaomi cloud).
