import json
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import roborock_discovery as rd

FAN_MAPPING = {101: "quiet", 102: "balanced", 103: "turbo", 104: "max"}
DUID = "1aB2cD3eF4"


class StateTest(unittest.TestCase):
    def test_payload(self):
        self.assertEqual(rd.vacuum_state(8, 87, "turbo", 0),
                         {"state": "docked", "battery_level": 87, "fan_speed": "turbo", "error_code": 0})

    def test_missing_error_code_is_zero(self):
        self.assertEqual(rd.vacuum_state(8, 87, None, None)["error_code"], 0)

    def test_state_mapping(self):
        expected = {
            5: "cleaning", 7: "cleaning", 11: "cleaning", 16: "cleaning", 17: "cleaning", 18: "cleaning",
            29: "cleaning", 6: "returning", 15: "returning", 26: "returning",
            8: "docked", 22: "docked", 23: "docked", 25: "docked", 100: "docked",
            10: "paused", 9: "error", 12: "error", 1: "idle", 3: "idle", 999: "idle", None: "idle",
        }
        for code, state in expected.items():
            self.assertEqual(rd.vacuum_state(code, 50, None, 0)["state"], state, code)


class UniqueIdTest(unittest.TestCase):
    def test_sanitised_and_lowercased(self):
        self.assertEqual(rd.unique_id(DUID), "roborock_1ab2cd3ef4")
        self.assertEqual(rd.unique_id("a-b.c/d"), "roborock_a_b_c_d")


class VacuumDiscoveryTest(unittest.TestCase):
    def test_config(self):
        topic, payload = rd.vacuum_discovery("rq", "homeassistant", DUID, "Qrevo", "roborock.vacuum.a114", "02.33",
                                             ["quiet", "turbo"])
        self.assertEqual(topic, "homeassistant/vacuum/roborock_1ab2cd3ef4/roborock_1ab2cd3ef4/config")
        self.assertEqual(payload, {
            "name": None,
            "unique_id": "roborock_1ab2cd3ef4",
            "object_id": "roborock_1ab2cd3ef4",
            "device": {"identifiers": ["roborock_1ab2cd3ef4"], "name": "Qrevo", "manufacturer": "Roborock",
                       "model": "roborock.vacuum.a114", "sw_version": "02.33"},
            "state_topic": "rq/ha/state",
            "command_topic": "rq/ha/command",
            "set_fan_speed_topic": "rq/ha/fan_speed/set",
            "fan_speed_list": ["quiet", "turbo"],
            "supported_features": ["start", "pause", "stop", "return_home", "locate", "fan_speed", "battery", "status"],
            "availability_topic": "rq/alive",
            "payload_available": "1",
            "payload_not_available": "0",
        })
        json.dumps(payload)

    def test_optional_device_fields(self):
        _, payload = rd.vacuum_discovery("rq", "homeassistant", DUID, "Qrevo", None, None, [])
        self.assertEqual(payload["device"], {"identifiers": ["roborock_1ab2cd3ef4"], "name": "Qrevo",
                                             "manufacturer": "Roborock"})


class ButtonDiscoveryTest(unittest.TestCase):
    def test_config(self):
        topic, payload = rd.button_discovery("rq", "homeassistant", DUID, "Qrevo", "m", "1", 16, "Kitchen")
        uid = "roborock_1ab2cd3ef4_room_16"
        self.assertEqual(topic, f"homeassistant/button/{uid}/{uid}/config")
        self.assertEqual(payload, {
            "name": "Clean Kitchen",
            "unique_id": uid,
            "object_id": uid,
            "device": {"identifiers": ["roborock_1ab2cd3ef4"], "name": "Qrevo", "manufacturer": "Roborock",
                       "model": "m", "sw_version": "1"},
            "command_topic": "rq/ha/room/16/press",
            "payload_press": "PRESS",
            "availability_topic": "rq/alive",
            "payload_available": "1",
            "payload_not_available": "0",
        })


class ImageDiscoveryTest(unittest.TestCase):
    def test_config(self):
        topic, payload = rd.image_discovery("rq", "homeassistant", DUID, "Qrevo", "m", "1")
        uid = "roborock_1ab2cd3ef4_map"
        self.assertEqual(topic, f"homeassistant/image/{uid}/{uid}/config")
        self.assertEqual(payload, {
            "name": "Map",
            "unique_id": uid,
            "object_id": uid,
            "device": {"identifiers": ["roborock_1ab2cd3ef4"], "name": "Qrevo", "manufacturer": "Roborock",
                       "model": "m", "sw_version": "1"},
            "image_topic": "rq/ha/map",
            "content_type": "image/png",
            "availability_topic": "rq/alive",
            "payload_available": "1",
            "payload_not_available": "0",
        })


class CommandTest(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(rd.command_for("start"), "app_start")
        self.assertEqual(rd.command_for("pause"), "app_pause")
        self.assertEqual(rd.command_for("stop"), "app_stop")
        self.assertEqual(rd.command_for("return_to_base"), "app_charge")
        self.assertEqual(rd.command_for(" locate "), "find_me")

    def test_unknown_command(self):
        self.assertIsNone(rd.command_for("dance"))

    def test_fan_speed_code(self):
        self.assertEqual(rd.fan_speed_code("turbo", FAN_MAPPING), 103)
        self.assertEqual(rd.fan_speed_code(" quiet ", FAN_MAPPING), 101)

    def test_unknown_fan_speed(self):
        self.assertIsNone(rd.fan_speed_code("warp", FAN_MAPPING))
        self.assertIsNone(rd.fan_speed_code("turbo", {}))


class MapIntervalTest(unittest.TestCase):
    def test_active_while_cleaning_or_returning(self):
        self.assertEqual(rd.map_interval("cleaning", 300, 15), 15)
        self.assertEqual(rd.map_interval("returning", 300, 15), 15)

    def test_idle_otherwise(self):
        for state in ("docked", "paused", "idle", "error", None):
            self.assertEqual(rd.map_interval(state, 300, 15), 300, state)


class RouteTest(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(rd.route("rq/ha/command", "rq"), "ha_command")
        self.assertEqual(rd.route("rq/ha/fan_speed/set", "rq"), "ha_fan_speed")
        self.assertEqual(rd.route("rq/ha/room/16/press", "rq"), ("room", 16))
        self.assertEqual(rd.route("rq/ha/room/0/press", "rq"), ("room", 0))

    def test_ignored(self):
        for topic in ("rq/ha/state", "rq/ha/map", "rq/alive", "rq/command", "other/ha/command",
                      "rq/ha/room/abc/press", "rq/ha/room//press", "rq/ha/room/16", "rq/ha/room/16/press/x",
                      "rq/ha/room/-1/press", "rqx/ha/command", ""):
            self.assertIsNone(rd.route(topic, "rq"), topic)


def _device(name, duid, v1=True):
    return SimpleNamespace(name=name, duid=duid, v1_properties=object() if v1 else None)


class ChooseDeviceTest(unittest.TestCase):
    def test_only_vacuum(self):
        qrevo = _device("Qrevo", "d1")
        self.assertIs(rd.choose_device([qrevo, _device("Other", "d2", v1=False)], None), qrevo)

    def test_by_name_or_duid(self):
        qrevo, s7 = _device("Qrevo", "d1"), _device("S7", "d2")
        self.assertIs(rd.choose_device([qrevo, s7], "S7"), s7)
        self.assertIs(rd.choose_device([qrevo, s7], "d1"), qrevo)

    def test_several_without_choice(self):
        with self.assertRaises(ValueError) as ctx:
            rd.choose_device([_device("Qrevo", "d1"), _device("S7", "d2")], None)
        self.assertIn("Qrevo (d1)", str(ctx.exception))

    def test_no_match(self):
        with self.assertRaises(ValueError):
            rd.choose_device([_device("Qrevo", "d1")], "nope")
        with self.assertRaises(ValueError):
            rd.choose_device([_device("Other", "d2", v1=False)], None)


VAC_AND_MOP = {"fan_power": 102, "water_box_mode": 235, "mop_mode": 300}


class VacThenMopTest(unittest.TestCase):
    def test_new_room_gets_the_vac_and_mop_defaults(self):
        self.assertEqual(rd.vac_then_mop_settings(None, VAC_AND_MOP),
                         {"fan_power": 102, "water_box_mode": 235, "mop_mode": 300, "clean_then_mop": True})

    def test_room_keeps_its_own_settings(self):
        existing = SimpleNamespace(fan_power=104, water_box_mode=203, mop_mode=301)
        self.assertEqual(rd.vac_then_mop_settings(existing, VAC_AND_MOP),
                         {"fan_power": 104, "water_box_mode": 203, "mop_mode": 301, "clean_then_mop": True})

    def test_missing_room_settings_fall_back_to_the_defaults(self):
        existing = SimpleNamespace(fan_power=104, water_box_mode=None, mop_mode=None)
        self.assertEqual(rd.vac_then_mop_settings(existing, VAC_AND_MOP),
                         {"fan_power": 104, "water_box_mode": 235, "mop_mode": 300, "clean_then_mop": True})

    def test_route_defaults_to_standard_without_a_route_setting(self):
        settings = rd.vac_then_mop_settings(None, {"fan_power": 102, "water_box_mode": 202})
        self.assertEqual(settings["mop_mode"], 300)

    def test_supported_only_with_the_trait_and_the_feature(self):
        self.assertTrue(rd.vac_then_mop_supported(True, True))
        for flags in ((False, True), (True, False), (True, None)):
            self.assertFalse(rd.vac_then_mop_supported(*flags), flags)

    def test_custom_mode_params(self):
        self.assertEqual(rd.custom_mode_params(True), [{"fan_power": 106, "water_box_mode": 204, "mop_mode": 302}])
        self.assertEqual(rd.custom_mode_params(False), [{"fan_power": 106, "water_box_mode": 204}])


if __name__ == "__main__":
    unittest.main()
