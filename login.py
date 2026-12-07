"""
One-time Roborock account login by e-mail code.

Usage: python login.py you@example.com
Saves $DATA_DIR/user_data.json (default /data), readable by its owner only. No password is stored.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from roborock.web_api import RoborockApiClient

USER_DATA_FILE = "user_data.json"


async def login(email: str, data_dir: Path) -> Path:
    client = RoborockApiClient(username=email)
    await client.request_code()
    code = input("A code was sent to your e-mail. Enter it: ").strip()
    user_data = await client.code_login(code)
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / USER_DATA_FILE
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(user_data.as_dict(), f)
    os.chmod(path, 0o600)
    return path


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python login.py you@example.com")
    path = asyncio.run(login(sys.argv[1], Path(os.getenv("DATA_DIR", "/data"))))
    print(f"Login successful, saved {path}")


if __name__ == "__main__":
    main()
