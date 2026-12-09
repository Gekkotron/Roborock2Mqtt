"""
Home Assistant MQTT discovery for the Roborock-app (python-roborock) backend.

Pure functions only (no MQTT, no network) so they can be unit tested:
- vacuum_state(): robot status values -> JSON state published on <prefix>/ha/state
- vacuum_discovery() / button_discovery() / image_discovery(): the retained discovery configs
- command_for() / fan_speed_code(): an HA command -> the Roborock command to send
- route(): an MQTT topic -> what the bridge should do with it
- map_interval(): how long to wait before the next map poll
- vac_then_mop_supported() / vac_then_mop_settings(): the "vacuum, then mop" room clean
- choose_device(): which of the account's devices this container drives
"""
import re

import ha_discovery

# HA command payload -> Roborock command name
_COMMANDS = {
    "start": "app_start",
    "pause": "app_pause",
    "stop": "app_stop",
    "return_to_base": "app_charge",
    "locate": "find_me",
}

_ACTIVE_STATES = ("cleaning", "returning")

_ROOM_PRESS = re.compile(r"ha/room/(\d+)/press")

# CleanRoutes.STANDARD: a per-room override must carry a route, firmware rejects one without it
_STANDARD_ROUTE = 300
# VacuumModes / WaterModes / CleanRoutes.CUSTOMIZED: the global custom mode
_CUSTOM_FAN, _CUSTOM_WATER, _CUSTOM_ROUTE = 106, 204, 302


def unique_id(duid):
    """ roborock_<duid>, sanitised like the miio unique id """
    return ha_discovery._unique_id({}, duid)


def vacuum_state(state_code, battery, fan_speed, error_code):
    """ the JSON state for <prefix>/ha/state; unknown state codes are idle """
    return {
        "state": ha_discovery._STATES.get(state_code, "idle"),
        "battery_level": battery,
        "fan_speed": fan_speed,
        "error_code": error_code or 0,
    }


def command_for(action):
    return _COMMANDS.get(action.strip())


def fan_speed_code(name, mapping):
    """ the code of a fan speed name in a {code: name} mapping, None when unknown """
    wanted = name.strip()
    return next((code for code, label in mapping.items() if label == wanted), None)


def map_interval(state, idle_interval, active_interval):
    """ poll the map faster while the robot is cleaning or returning """
    return active_interval if state in _ACTIVE_STATES else idle_interval


def vac_then_mop_supported(has_trait, clean_then_mop_supported):
    """ a room clean can be "vacuum, then mop" only with the per-room settings trait and the feature """
    return bool(has_trait and clean_then_mop_supported)


def custom_mode_params(route_setting_supported):
    """ set_clean_motor_mode params for the global custom mode ("Personnaliser"), where per-room settings apply

    Sent raw: python-roborock 7.40 refuses CleaningMode.CUSTOM on water-slider robots.
    """
    params = {"fan_power": _CUSTOM_FAN, "water_box_mode": _CUSTOM_WATER}
    if route_setting_supported:
        params["mop_mode"] = _CUSTOM_ROUTE
    return [params]


def vac_then_mop_settings(existing, defaults):
    """ the per-room override for a "vacuum, then mop" clean

    existing is the room's current override (or None): its suction, water and route are kept.
    defaults are the vac-and-mop mode's {fan_power, water_box_mode[, mop_mode]} codes, used for what it lacks.
    """
    def pick(field, fallback):
        value = getattr(existing, field, None)
        return value if value is not None else fallback

    return {
        "fan_power": pick("fan_power", defaults["fan_power"]),
        "water_box_mode": pick("water_box_mode", defaults["water_box_mode"]),
        "mop_mode": pick("mop_mode", defaults.get("mop_mode", _STANDARD_ROUTE)),
        "clean_then_mop": True,
    }


def _device(uid, name, model, sw_version):
    device = {"identifiers": [uid], "name": name, "manufacturer": "Roborock"}
    if model:
        device["model"] = model
    if sw_version:
        device["sw_version"] = sw_version
    return device


def _availability(prefix):
    return {
        "availability_topic": f"{prefix}/alive",
        "payload_available": "1",
        "payload_not_available": "0",
    }


def vacuum_discovery(prefix, discovery_prefix, duid, name, model, sw_version, fan_speeds):
    """ (topic, payload) announcing the vacuum with the HA state schema """
    uid = unique_id(duid)
    payload = {
        "name": None,
        "unique_id": uid,
        "object_id": uid,
        "device": _device(uid, name, model, sw_version),
        "state_topic": f"{prefix}/ha/state",
        "command_topic": f"{prefix}/ha/command",
        "set_fan_speed_topic": f"{prefix}/ha/fan_speed/set",
        "fan_speed_list": list(fan_speeds),
        "supported_features": list(ha_discovery.SUPPORTED_FEATURES),
        **_availability(prefix),
    }
    return f"{discovery_prefix}/vacuum/{uid}/{uid}/config", payload


def button_discovery(prefix, discovery_prefix, duid, name, model, sw_version, segment, room_name):
    """ (topic, payload) announcing the "Clean <room>" button of one room segment """
    device_uid = unique_id(duid)
    uid = f"{device_uid}_room_{segment}"
    payload = {
        "name": f"Clean {room_name}",
        "unique_id": uid,
        "object_id": uid,
        "device": _device(device_uid, name, model, sw_version),
        "command_topic": f"{prefix}/ha/room/{segment}/press",
        "payload_press": "PRESS",
        **_availability(prefix),
    }
    return f"{discovery_prefix}/button/{uid}/{uid}/config", payload


def image_discovery(prefix, discovery_prefix, duid, name, model, sw_version):
    """ (topic, payload) announcing the map image """
    device_uid = unique_id(duid)
    uid = f"{device_uid}_map"
    payload = {
        "name": "Map",
        "unique_id": uid,
        "object_id": uid,
        "device": _device(device_uid, name, model, sw_version),
        "image_topic": f"{prefix}/ha/map",
        "content_type": "image/png",
        **_availability(prefix),
    }
    return f"{discovery_prefix}/image/{uid}/{uid}/config", payload


def route(topic, prefix):
    """ "ha_command", "ha_fan_speed", ("room", segment) or None for anything else """
    if not topic.startswith(prefix + "/"):
        return None
    rest = topic[len(prefix) + 1:]
    if rest == "ha/command":
        return "ha_command"
    if rest == "ha/fan_speed/set":
        return "ha_fan_speed"
    match = _ROOM_PRESS.fullmatch(rest)
    return ("room", int(match.group(1))) if match else None


def choose_device(devices, wanted):
    """ the one V1 vacuum to drive: by name or DUID when wanted is set, else the only one; ValueError if unclear """
    vacuums = [d for d in devices if getattr(d, "v1_properties", None) is not None]
    if wanted:
        found = [d for d in vacuums if wanted in (d.name, d.duid)]
    else:
        found = vacuums
    if len(found) == 1:
        return found[0]
    names = ", ".join(f"{d.name} ({d.duid})" for d in vacuums) or "none"
    if not found:
        raise ValueError(f"No matching vacuum for ROBOROCK_DEVICE={wanted!r}; available: {names}")
    raise ValueError(f"Several vacuums on this account, set ROBOROCK_DEVICE; available: {names}")
