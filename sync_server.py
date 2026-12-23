"""Starts the server: python sync_server.py"""

import logging
import sys
from pathlib import Path

import waitress

from server.app import create_app
from server.config import ConfigError, load_config

BASE_DIR = Path(__file__).resolve().parent


def __getattr__(name: str):
    # `sync_server:app` for other WSGI servers. Made when it's first asked for, because loading the settings can
    # create an access key, and importing this file shouldn't.
    if name == "app":
        globals()["app"] = app = create_app(load_config(BASE_DIR))
        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        config = load_config(BASE_DIR)
    except ConfigError as error:
        sys.exit(str(error))
    app = create_app(config)
    # The device is on the Wi-Fi, so this listens on the whole network. Every request needs the access key.
    waitress.serve(app, host="0.0.0.0", port=config.port, threads=8)


if __name__ == "__main__":
    main()
