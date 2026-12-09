import asyncio
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import roborock_bridge


def _features(clean_then_mop=True, water_slide=True):
    return SimpleNamespace(
        is_support_water_mode=True,
        is_pure_clean_mop_supported=True,
        is_customized_clean_supported=True,
        is_smart_clean_mode_set_supported=False,
        is_water_slide_mode_supported=water_slide,
        is_mop_shake_module_supported=False,
        is_custom_water_box_distance_supported=False,
        is_mop_shake_water_max_supported=False,
        is_clean_route_setting_supported=True,
        is_clean_then_mop_mode_supported=clean_then_mop,
    )


class FakeCustomizeCleanMode:
    def __init__(self, calls, overrides):
        self.calls = calls
        self.by_segment = overrides

    async def refresh(self):
        self.calls.append(("refresh",))

    async def set_segment_clean_mode(self, segment, **settings):
        self.calls.append(("set_segment_clean_mode", segment, settings))


class FakeCommand:
    def __init__(self, calls):
        self.calls = calls

    async def send(self, command, params=None):
        self.calls.append((command, params))


class FakeRooms:
    def __init__(self, calls):
        self.calls = calls

    async def clean_segments(self, segments):
        self.calls.append(("clean_segments", segments))


def _bridge(features, overrides=None, with_trait=True):
    calls = []
    bridge = roborock_bridge.Bridge(asyncio.new_event_loop())
    bridge.loop.close()
    bridge.props = SimpleNamespace(
        device_features=features,
        customize_clean_mode=FakeCustomizeCleanMode(calls, overrides or {}) if with_trait else None,
        command=FakeCommand(calls),
        rooms=FakeRooms(calls),
    )
    return bridge, calls


class CleanRoomTest(unittest.IsolatedAsyncioTestCase):
    async def test_room_press_vacuums_then_mops(self):
        bridge, calls = _bridge(_features())
        await bridge.clean_room(16)
        self.assertEqual(calls, [
            ("refresh",),
            ("set_segment_clean_mode", 16,
             {"fan_power": 102, "water_box_mode": 235, "mop_mode": 300, "clean_then_mop": True}),
            ("set_clean_motor_mode", [{"fan_power": 106, "water_box_mode": 204, "mop_mode": 302}]),
            ("clean_segments", [16]),
        ])

    async def test_robot_without_the_water_slider_gets_its_own_defaults(self):
        bridge, calls = _bridge(_features(water_slide=False))
        await bridge.clean_room(16)
        self.assertEqual(calls[1][2]["water_box_mode"], 202)

    async def test_room_keeps_its_own_override(self):
        override = SimpleNamespace(fan_power=104, water_box_mode=240, mop_mode=301)
        bridge, calls = _bridge(_features(), {16: override})
        await bridge.clean_room(16)
        self.assertEqual(calls[1], ("set_segment_clean_mode", 16,
                                    {"fan_power": 104, "water_box_mode": 240, "mop_mode": 301,
                                     "clean_then_mop": True}))

    async def test_unsupported_robot_cleans_in_its_current_mode(self):
        for bridge, calls in (_bridge(_features(clean_then_mop=False)),
                              _bridge(_features(), with_trait=False)):
            await bridge.clean_room(16)
            self.assertEqual(calls, [("clean_segments", [16])])

    async def test_a_failed_mode_change_still_cleans(self):
        bridge, calls = _bridge(_features())

        async def boom(segment, **settings):
            raise RuntimeError("rejected")

        bridge.props.customize_clean_mode.set_segment_clean_mode = boom
        with self.assertLogs("roborock-mqtt", "WARNING"):
            await bridge.clean_room(16)
        self.assertEqual(calls[-1], ("clean_segments", [16]))


if __name__ == "__main__":
    unittest.main()
