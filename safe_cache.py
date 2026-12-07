"""
python-roborock's FileCache, made safe to save.

The library keeps some live objects (callbacks holding a connection) in its cache data, which plain
pickle cannot save. dumps() pickles what it can and drops the rest with a warning; loads() reads a
bad file (empty after a crash mid-save, corrupt, or not cache data) as no cache; flush() never
raises. The cache only speeds up the next start, so losing it is never fatal.
"""
import copy
import dataclasses
import logging
import pickle
from pathlib import Path

from roborock.devices.cache import CacheData
from roborock.devices.file_cache import FileCache

log = logging.getLogger("roborock-mqtt")


def _picklable(value) -> bool:
    try:
        pickle.dumps(value)
    except Exception:
        return False
    return True


def _prune(value, path: str):
    """ a copy of value without the parts pickle cannot save, walking into dicts and dataclasses """
    if _picklable(value):
        return value
    if isinstance(value, dict):
        kept = {}
        for key, item in value.items():
            pruned = _prune(item, f"{path}.{key}")
            if pruned is not _DROP:
                kept[key] = pruned
        return kept
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        kept = copy.copy(value)
        for field in dataclasses.fields(value):
            pruned = _prune(getattr(value, field.name), f"{path}.{field.name}")
            setattr(kept, field.name, None if pruned is _DROP else pruned)
        return kept
    log.warning("Not caching %s: it cannot be saved", path)
    return _DROP


_DROP = object()


def dumps(data) -> bytes:
    try:
        return pickle.dumps(data)
    except Exception:
        pruned = _prune(data, "cache")
        return pickle.dumps(None if pruned is _DROP else pruned)


def loads(data: bytes):
    """ the saved cache, or None (start fresh) when the file cannot be read back """
    try:
        value = pickle.loads(data)
    except Exception as err:
        log.warning("Ignoring the saved cache, it cannot be read: %r", err)
        return None
    if not isinstance(value, CacheData):
        log.warning("Ignoring the saved cache, it holds %s", type(value).__name__)
        return None
    return value


def file_cache(path: Path) -> FileCache:
    return FileCache(path, serialize_fn=dumps, deserialize_fn=loads)


async def flush(cache: FileCache) -> None:
    try:
        await cache.flush()
    except Exception as err:
        log.warning("Could not save the cache: %s", err)
