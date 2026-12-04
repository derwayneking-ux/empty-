"""Run the core: python -m atlas_core [--port 8765]"""

import argparse

import uvicorn

from .api import create_app


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    # Bind to loopback only: this service can act on the computer.
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
