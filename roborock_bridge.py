"""
Roborock-app backend: bridges a V1 vacuum to MQTT with python-roborock (cloud, Roborock account).

asyncio runtime. paho runs its own thread; incoming messages are handed to the event loop.
Decision logic lives in roborock_discovery; this module is the glue.
"""
import asyncio
import json
import logging
import os
import signal
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv
from roborock.data import UserData
from roborock.data.v1.v1_clean_modes import CleaningMode, get_cleaning_mode_parameters
from roborock.devices.device_manager import UserParams, create_device_manager

import roborock_discovery as rd
import safe_cache

log = logging.getLogger("roborock-mqtt")

USER_DATA_FILE = "user_data.json"
CACHE_FILE = "cache"
CONNECT_TIMEOUT = 120


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


class Bridge:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.prefix = os.getenv("TOPIC_PREFIX", "roborock").rstrip("/")
        self.discovery_prefix = os.getenv("HA_DISCOVERY_PREFIX", "homeassistant").rstrip("/")
        self.status_interval = int(os.getenv("HA_STATUS_INTERVAL", "30"))
        self.map_interval = int(os.getenv("MAP_INTERVAL", "300"))
        self.map_interval_active = int(os.getenv("MAP_INTERVAL_ACTIVE", "15"))
        self.client: mqtt.Client | None = None
        self.props = None
        self.ha_state: str | None = None
        self.last_map: bytes | None = None
        self.queue: asyncio.Queue = asyncio.Queue()
        self.tasks: set[asyncio.Task] = set()

    def topic(self, suffix: str) -> str:
        return f"{self.prefix}/{suffix}"

    # MQTT (paho thread -> event loop)

    def on_connect(self, client, userdata, flags, reason_code, properties=None):
        log.info("Connected to MQTT broker (code=%s)", reason_code)
        client.subscribe([(self.topic(t), 0) for t in ("ha/command", "ha/fan_speed/set", "ha/room/+/press")])
        # Retained so it replaces a retained LWT "0" left by an earlier crash
        client.publish(self.topic("alive"), "1", retain=True)

    def on_disconnect(self, client, userdata, *args):
        log.warning("Disconnected from MQTT broker")

    def on_message(self, client, userdata, msg):
        payload = msg.payload.decode("utf-8", errors="replace")
        log.debug("MQTT %s: %s", msg.topic, payload)
        self.loop.call_soon_threadsafe(self.queue.put_nowait, (msg.topic, payload))

    def connect_mqtt(self) -> None:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, "RoborockApp")
        username = os.getenv("BROKER_USERNAME")
        if username:
            client.username_pw_set(username, os.getenv("BROKER_PASSWORD"))
        client.on_connect = self.on_connect
        client.on_disconnect = self.on_disconnect
        client.on_message = self.on_message
        client.will_set(self.topic("alive"), payload="0", retain=True)
        broker_ip, broker_port = _required("BROKER_IP"), int(os.getenv("BROKER_PORT", "1883"))
        log.info("Connecting to MQTT %s:%s", broker_ip, broker_port)
        client.connect(broker_ip, broker_port, 60)
        client.loop_start()
        self.client = client

    # Discovery

    def publish_discovery(self, device, rooms) -> None:
        args = (self.prefix, self.discovery_prefix, device.duid, device.name,
                device.product.model, device.device_info.fv)
        configs = [
            rd.vacuum_discovery(*args, list(self.props.status.fan_speed_mapping.values())),
            rd.image_discovery(*args),
            *(rd.button_discovery(*args, room.segment_id, room.name) for room in rooms),
        ]
        for config_topic, payload in configs:
            self.client.publish(config_topic, json.dumps(payload), qos=1, retain=True)
        log.info("HA discovery published: vacuum, map and %d room buttons", len(rooms))

    # Polls (a failing poll logs and retries at the next tick)

    async def refresh_state(self) -> None:
        try:
            status = self.props.status
            await status.refresh()
            state = rd.vacuum_state(
                int(status.state) if status.state is not None else None,
                status.battery,
                status.fan_speed_name,
                int(status.error_code) if status.error_code is not None else 0,
            )
            self.ha_state = state["state"]
            self.client.publish(self.topic("ha/state"), json.dumps(state), qos=1, retain=True)
        except Exception as err:
            log.warning("Status poll failed: %s", err)

    async def refresh_map(self) -> None:
        try:
            await self.props.map_content.refresh()
            image = self.props.map_content.image_content
            if image and image != self.last_map:
                self.client.publish(self.topic("ha/map"), image, qos=1, retain=True)
                self.last_map = image
        except Exception as err:
            log.warning("Map poll failed: %s", err)

    async def status_loop(self) -> None:
        while True:
            await self.refresh_state()
            await asyncio.sleep(self.status_interval)

    async def map_loop(self) -> None:
        while True:
            await self.refresh_map()
            await asyncio.sleep(rd.map_interval(self.ha_state, self.map_interval, self.map_interval_active))

    # Commands

    async def refresh_after_command(self) -> None:
        await self.refresh_state()
        await asyncio.sleep(5)
        await self.refresh_state()

    async def handle(self, topic: str, payload: str) -> None:
        kind = rd.route(topic, self.prefix)
        if kind == "ha_command":
            command = rd.command_for(payload)
            if command is None:
                log.warning("Ignoring unknown HA vacuum command: %r", payload)
                return
            await self.props.command.send(command)
        elif kind == "ha_fan_speed":
            code = rd.fan_speed_code(payload, self.props.status.fan_speed_mapping)
            if code is None:
                log.warning("Ignoring unknown fan speed: %r", payload)
                return
            await self.props.command.send("set_custom_mode", [code])
        elif isinstance(kind, tuple):
            await self.clean_room(kind[1])
        else:
            return
        self.spawn(self.refresh_after_command())

    async def clean_room(self, segment: int) -> None:
        """ clean one room as "vacuum, then mop" when the robot can, else in its current mode """
        try:
            await self.set_vac_then_mop(segment)
        except Exception as err:
            log.warning("Could not set vacuum-then-mop for room %s, cleaning in the current mode: %s", segment, err)
        await self.props.rooms.clean_segments([segment])

    async def set_vac_then_mop(self, segment: int) -> None:
        """ the room's override vacuums fully before mopping; it applies in the global custom mode """
        trait = self.props.customize_clean_mode
        features = self.props.device_features
        if not rd.vac_then_mop_supported(trait is not None, features.is_clean_then_mop_mode_supported):
            log.info("This robot has no per-room vacuum-then-mop, cleaning room %s in the current mode", segment)
            return
        await trait.refresh()
        defaults = get_cleaning_mode_parameters(CleaningMode.VAC_AND_MOP, features)[0]
        settings = rd.vac_then_mop_settings(trait.by_segment.get(segment), defaults)
        await trait.set_segment_clean_mode(segment, **settings)
        await self.props.command.send("set_clean_motor_mode",
                                      rd.custom_mode_params(features.is_clean_route_setting_supported))

    async def command_loop(self) -> None:
        while True:
            topic, payload = await self.queue.get()
            try:
                await self.handle(topic, payload)
            except Exception as err:
                log.warning("Command on %s failed: %s", topic, err)

    def spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


async def run() -> None:
    load_dotenv()
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    email = _required("ROBOROCK_EMAIL")
    _required("BROKER_IP")
    data_dir = Path(os.getenv("DATA_DIR", "/data"))
    user_data_path = data_dir / USER_DATA_FILE
    if not user_data_path.is_file():
        raise SystemExit(f"{user_data_path} not found: run `python login.py {email}` first")

    os.umask(0o077)
    user_data = UserData.from_dict(json.loads(user_data_path.read_text()))
    cache = safe_cache.file_cache(data_dir / CACHE_FILE)
    manager = await create_device_manager(UserParams(username=email, user_data=user_data), cache=cache)
    try:
        try:
            device = rd.choose_device(await manager.get_devices(), os.getenv("ROBOROCK_DEVICE"))
        except ValueError as err:
            raise SystemExit(str(err))
        ready = asyncio.Event()
        device.add_ready_callback(lambda _device: ready.set())
        try:
            await asyncio.wait_for(ready.wait(), CONNECT_TIMEOUT)
        except TimeoutError:
            raise SystemExit(f"Could not reach {device.name} within {CONNECT_TIMEOUT}s")

        loop = asyncio.get_running_loop()
        bridge = Bridge(loop)
        bridge.props = device.v1_properties
        await bridge.props.rooms.refresh()
        await safe_cache.flush(cache)
        bridge.connect_mqtt()
        bridge.publish_discovery(device, bridge.props.rooms.rooms or [])

        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        loops = [asyncio.create_task(fn()) for fn in (bridge.status_loop, bridge.map_loop, bridge.command_loop)]
        await stop.wait()
        log.info("Shutting down")
        for task in loops:
            task.cancel()
        await asyncio.gather(*loops, return_exceptions=True)
        bridge.client.publish(bridge.topic("alive"), "0", retain=True).wait_for_publish(timeout=5)
        bridge.client.loop_stop()
        bridge.client.disconnect()
    finally:
        await manager.close()
        await safe_cache.flush(cache)


def main() -> None:
    asyncio.run(run())
