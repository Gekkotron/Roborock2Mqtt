import asyncio
import os
import pickle
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from roborock.data.v1.v1_containers import NetworkInfo
from roborock.devices.cache import CacheData, DeviceCache, DeviceCacheData
from roborock.devices.traits.v1.network_info import NetworkInfoTrait
from roborock.devices.file_cache import FileCache

import safe_cache


def _closure():
    def cb():
        return 1
    return cb


class SafeDumpsTest(unittest.TestCase):
    def test_plain_data_is_pickled_whole(self):
        data = CacheData(device_info={"duid": DeviceCacheData(trait_data={"dock_type": 3})})
        self.assertEqual(pickle.loads(safe_cache.dumps(data)), data)

    def test_unpicklable_parts_are_dropped_and_the_rest_kept(self):
        # A live callback inside the cache made pickle fail and killed the bridge
        data = CacheData(
            device_info={
                "duid": DeviceCacheData(trait_data={"dock_type": 3, "live": _closure()}),
            },
            home_map_content_base64={1: "abc"},
        )
        with self.assertRaises(Exception):
            pickle.dumps(data)
        with self.assertLogs("roborock-mqtt", level="WARNING") as logs:
            restored = pickle.loads(safe_cache.dumps(data))
        self.assertEqual(restored.home_map_content_base64, {1: "abc"})
        self.assertEqual(restored.device_info["duid"].trait_data, {"dock_type": 3})
        self.assertIn("live", "\n".join(logs.output))
        # The live cache is left untouched
        self.assertIn("live", data.device_info["duid"].trait_data)

    def test_a_live_trait_is_cached_as_its_plain_data(self):
        # The library stores the NetworkInfoTrait itself (network_info = self); its connection
        # attributes kept the whole cache from saving, live on the Qrevo
        trait = NetworkInfoTrait("duid", DeviceCache("duid", safe_cache.file_cache(Path("/tmp/x"))))
        trait.ip, trait.mac = "192.168.1.42", "aa:bb"
        trait._rpc_channel = _closure()
        data = CacheData(device_info={"duid": DeviceCacheData(network_info=trait)})
        restored = pickle.loads(safe_cache.dumps(data)).device_info["duid"].network_info
        self.assertIs(type(restored), NetworkInfo)
        self.assertEqual((restored.ip, restored.mac), ("192.168.1.42", "aa:bb"))
        self.assertIsInstance(data.device_info["duid"].network_info, NetworkInfoTrait, "live cache untouched")

    def test_file_cache_flushes_and_reloads(self):
        data = CacheData(device_info={"duid": DeviceCacheData(trait_data={"live": _closure()})})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache"

            async def roundtrip():
                cache = safe_cache.file_cache(path)
                await cache.set(data)
                await safe_cache.flush(cache)
                return await safe_cache.file_cache(path).get()

            with self.assertLogs("roborock-mqtt", level="WARNING"):
                restored = asyncio.run(roundtrip())
        self.assertEqual(restored.device_info["duid"].trait_data, {})

    def test_a_bad_cache_file_starts_fresh(self):
        # A crash mid-save left an empty file, and the next start died on EOFError
        for content in (b"", b"not a pickle", pickle.dumps({"not": "cache data"})):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "cache"
                path.write_bytes(content)
                with self.assertLogs("roborock-mqtt", level="WARNING"):
                    loaded = asyncio.run(safe_cache.file_cache(path).get())
                self.assertEqual(loaded, CacheData(), content)

    def test_a_good_cache_file_loads(self):
        data = CacheData(home_map_content_base64={1: "abc"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache"
            path.write_bytes(pickle.dumps(data))
            self.assertEqual(asyncio.run(safe_cache.file_cache(path).get()), data)

    def test_flush_never_raises(self):
        class Broken(FileCache):
            async def flush(self):
                raise OSError("disk full")

        with self.assertLogs("roborock-mqtt", level="WARNING"):
            asyncio.run(safe_cache.flush(Broken(Path("/nonexistent/cache"))))


if __name__ == "__main__":
    unittest.main()
