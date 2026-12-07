"""
Entry point: BACKEND=miio (default) runs main.py, BACKEND=roborock runs the Roborock-app bridge.

Each backend is imported only when selected: main.py reads its required env vars at import time.
"""
import os

from dotenv import load_dotenv


def main() -> None:
    # BACKEND may come from .env when run outside Docker
    load_dotenv()
    backend = os.getenv("BACKEND", "miio").strip().lower()
    if backend == "miio":
        import main as miio_main
        miio_main.main()
    elif backend == "roborock":
        import roborock_bridge
        roborock_bridge.main()
    else:
        raise SystemExit(f"Unknown BACKEND {backend!r}: use miio or roborock")


if __name__ == "__main__":
    main()
