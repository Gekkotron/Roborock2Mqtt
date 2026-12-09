# RoborockMqtt

Bridge between `python-miio` and an MQTT broker. Exposes a Roborock (or other miio-compatible) vacuum on MQTT topics so it can be controlled from Home Assistant, Node-RED, scripts, etc.

## How to get your vacuum token

A miio token (32 hex chars) is required. Extract it from the Mi Home Android backup or via your preferred method.

## Configuration

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `VACUUM_IP` | yes | — | IP of the vacuum |
| `VACUUM_TOKEN` | yes | — | Miio token of the vacuum (32 hex chars) |
| `BROKER_IP` | yes | — | MQTT broker host |
| `BROKER_PORT` | no | `1883` | MQTT broker port |
| `BROKER_USERNAME` | no | — | MQTT username |
| `BROKER_PASSWORD` | no | — | MQTT password |
| `TOPIC_PREFIX` | no | `roborock` | Base topic |
| `MIIO_DEVICE` | no | `roborockvacuum` | miiocli device subcommand (e.g. `dreamevacuum`, `viomivacuum`, `g1vacuum`) |
| `STATUS_INTERVAL` | no | `600` | Status publish interval (s) |
| `CONSUMABLE_INTERVAL` | no | `86400` | Consumable status interval (s) |
| `ALIVE_INTERVAL` | no | `240` | Alive heartbeat interval (s) |
| `HA_DISCOVERY_ENABLED` | no | `false` | Publish Home Assistant MQTT discovery for the vacuum (`true` to enable) |
| `HA_DISCOVERY_PREFIX` | no | `homeassistant` | Discovery prefix |
| `HA_STATUS_INTERVAL` | no | `30` | HA state refresh interval (s) |
| `LOG_LEVEL` | no | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

## Run with Docker (recommended)

```bash
docker compose up -d --build
docker compose logs -f
```

The container uses `network_mode: host` because miio device discovery needs LAN access.

To update, run `./update.sh`. It pulls the latest code (`git pull --ff-only`), rebuilds the image and restarts the S5 bridge. When `.env.qrevo` exists, it restarts the Qrevo bridge too (it turns the `qrevo` profile on for that run). Then it prints each container's status and last log lines. `./update.sh --no-pull` rebuilds from the code already checked out.

geekom-updater finds `update.sh` on its own: register this folder as a project on its admin page.

## Run locally

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python main.py
```

## MQTT topics

All topics are prefixed by `TOPIC_PREFIX` (default `roborock`).

| Topic | Direction | Payload |
| --- | --- | --- |
| `roborock/command` | in | Any miiocli subcommand: `start`, `stop`, `home`, `pause`, `find`, `fan_speed`, `set_fan_speed 60`, `consumable_status`, ... |
| `roborock/status` | out | Vacuum status JSON, every `STATUS_INTERVAL` seconds |
| `roborock/consumable_status` | out | Consumable status JSON, every `CONSUMABLE_INTERVAL` seconds |
| `roborock/alive` | out | `1` every `ALIVE_INTERVAL` seconds, retained `0` on disconnect (LWT) |
| `roborock/result` | out | Result of any ad-hoc command sent on `roborock/command` |
| `roborock/error` | out | Error output from miiocli, prefixed by the originating topic |

### Examples

```bash
mosquitto_pub -t roborock/command -m "start"
mosquitto_pub -t roborock/command -m "stop"
mosquitto_pub -t roborock/command -m "home"
mosquitto_pub -t roborock/command -m "set_fan_speed 60"
```

Subscribe to everything:

```bash
mosquitto_sub -t 'roborock/#' -v
```

## Home Assistant discovery

With `HA_DISCOVERY_ENABLED=true` the bridge announces one `vacuum` entity (HA state schema) on
`homeassistant/vacuum/roborock_<mac>/roborock_<mac>/config`, built from the unit's `info` and `fan_speed_presets`.

| Topic | Direction | Payload |
| --- | --- | --- |
| `roborock/ha/state` | out, retained | `{"state": "docked", "battery_level": 100, "fan_speed": "Turbo", "error_code": 0}` every `HA_STATUS_INTERVAL` s and right after each command |
| `roborock/ha/command` | in | `start`, `pause`, `stop`, `return_to_base`, `locate` |
| `roborock/ha/fan_speed/set` | in | a preset name from `fan_speed_list`, e.g. `Turbo` |

Availability is `roborock/alive` (`1` / `0`, retained). The `info` result on `roborock/result` no longer contains the miio token.

## Troubleshooting

- **`No such command 'roborockvacuum'`** — your vacuum is a different vendor. Set `MIIO_DEVICE` in `.env` to one of: `dreamevacuum`, `viomivacuum`, `g1vacuum`, ...
- **`TypeError: argument of type 'bool' is not iterable`** — `click` 8.2+ is incompatible with `python-miio` 0.5.12. `requirements.txt` already pins `click<8.2`; rebuild with `docker compose build --no-cache`.
- **Cannot reach the vacuum** — make sure the container can reach `VACUUM_IP`. The compose file uses `network_mode: host` for that reason.

## Roborock app vacuums (Qrevo...)

Robots paired in the Roborock app (not Mi Home) cannot be reached with `python-miio`. With `BACKEND=roborock` the bridge talks to the Roborock cloud through `python-roborock` and publishes Home Assistant MQTT discovery for the vacuum, one "Clean <room>" button per room, and the map as an image. Only V1-protocol vacuums are supported. The default `BACKEND=miio` is unchanged.

### Log in (once)

The bridge never stores your password. Log in with an e-mail code; the account data is saved in `$DATA_DIR/user_data.json` (mode 600):

```bash
docker compose run --rm roborock-qrevo python login.py you@example.com
```

Roborock e-mails you a code and the command asks for it. Locally: `DATA_DIR=./data-qrevo python login.py you@example.com`. With Docker, `DATA_DIR` is the `qrevo-data` volume. `DATA_DIR` also holds a cache of the home data and the device key, so restarts do not hit the cloud.

### Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `BACKEND` | yes | `miio` | Set to `roborock` |
| `ROBOROCK_EMAIL` | yes | — | The account used at login |
| `ROBOROCK_DEVICE` | no | the only vacuum | Robot name (as in the app) or DUID, when the account has several |
| `DATA_DIR` | no | `/data` | `user_data.json` and the cache (a volume) |
| `BROKER_*`, `TOPIC_PREFIX`, `HA_DISCOVERY_PREFIX`, `LOG_LEVEL` | no | as above | Discovery is always on with this backend |
| `HA_STATUS_INTERVAL` | no | `30` | Status poll (s) |
| `MAP_INTERVAL` | no | `300` | Map poll while idle (s) |
| `MAP_INTERVAL_ACTIVE` | no | `15` | Map poll while cleaning or returning (s) |

`VACUUM_IP` and `VACUUM_TOKEN` are not needed.

### MQTT topics

Prefixed by `TOPIC_PREFIX`. The device id is `roborock_<duid>`.

| Topic | Direction | Payload |
| --- | --- | --- |
| `<p>/ha/state` | out, retained | JSON `state`, `battery_level`, `fan_speed`, `error_code` |
| `<p>/ha/command` | in | `start`, `pause`, `stop`, `return_to_base`, `locate` |
| `<p>/ha/fan_speed/set` | in | A fan speed name from the vacuum's `fan_speed_list` |
| `<p>/ha/room/<n>/press` | in | `PRESS`: clean room (segment) `<n>` |
| `<p>/ha/map` | out, retained | PNG bytes, published only when the map changes |
| `<p>/alive` | out, retained | `1` when running, `0` on disconnect (LWT) |

After a command the state is refreshed immediately and again 5 s later. A room deleted in the app keeps its button until you remove the retained discovery topic.

A room button cleans that room as "vacuum, then mop" ("Aspirer puis laver"): the room is vacuumed fully before it is mopped. Before starting, the bridge saves that room's setting on the robot. It keeps the room's own suction, water and route, or uses the vacuum-and-mop defaults if the room has none. Then it switches the robot to the custom mode, because per-room settings only apply there. So after a room button press, the Roborock app shows "Personnaliser" (custom), and every room you cleaned from a button keeps "vacuum, then mop". A robot without that feature, or one that refuses the change, cleans the room in its current mode (the log says which).

### Two robots: S5 (miio) and Qrevo (app)

Run one container per robot, each with its own env file and prefix:

1. `.env` stays as it is for the S5 (`BACKEND` unset, `TOPIC_PREFIX=roborock`).
2. `cp .env.qrevo.example .env.qrevo`, then set `ROBOROCK_EMAIL` and the `BROKER_*` values (the same as in `.env`). Keep a `TOPIC_PREFIX` different from the S5's (the example uses `roborock_qrevo`). Don't nest it under the S5's prefix (`roborock/qrevo`): the S5 bridge subscribes to `roborock/#` and would take the Qrevo's commands.
3. If your broker has an ACL, give the new prefix its own entry (see [Broker ACL](#broker-acl) below).
4. Build and log in once: `docker compose build`, then `docker compose run --rm roborock-qrevo python login.py you@example.com`. The login is kept in the `qrevo-data` volume.
5. Start it. The `roborock-qrevo` service sits behind the `qrevo` profile, so a plain `docker compose up` still starts only the S5:
   - `docker compose --profile qrevo up -d --build` starts both, or
   - add `COMPOSE_PROFILES=qrevo` to `.env` so that `docker compose up -d --build` always starts both.

The env file syntax with `required: false` needs Docker Compose 2.24 or later.

#### Broker ACL

A broker with an ACL (Mosquitto's `acl_file`) only lets each login use the topics it lists. A new `TOPIC_PREFIX` is not covered by the S5's entry, and Mosquitto drops a denied message without telling the client. The bridge then logs that it is connected and has published discovery, but nothing else gets through. The robot appears in Home Assistant or Nidoo (discovery goes under `homeassistant/`), its state stays unknown, its commands time out and its map stays empty.

Worked example: the S5 uses `roborock` and the Qrevo `roborock_qrevo`. Find every line that grants `roborock/#`, for the bridge's login and for the login of whatever reads the robot (Home Assistant, Nidoo), and add the same line for the new prefix:

```
user roborock
topic readwrite homeassistant/#
topic readwrite roborock/#
topic readwrite roborock_qrevo/#

user nidoo
topic readwrite roborock/#
topic readwrite roborock_qrevo/#
```

The user names are examples: keep yours. A line before any `user` line applies to clients that connect without a login. A `pattern readwrite #` line already covers every prefix, so nothing needs adding then. Then reload the broker without restarting it:

```bash
docker compose kill -s HUP mosquitto
```

No bridge restart is needed: within `HA_STATUS_INTERVAL` the bridge publishes its state again, and its retained `alive` is sent on its next reconnect (`docker compose restart roborock-qrevo` sends it right away). Check with `mosquitto_sub -h <broker> -u <login> -P <password> -t 'roborock_qrevo/#' -v`: the state should arrive within 30 s.

