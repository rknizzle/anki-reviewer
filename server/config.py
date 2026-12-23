"""The server's settings, in server_config.json."""

import json
import os
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlsplit

CONFIG_NAME = "server_config.json"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class AnkiWebSettings:
    credentials_path: Path  # the user's own file, with "username" and "password". Only ever read
    login_path: Path  # where the server keeps the login key
    endpoint: str = ""  # another sync server, for tests. Empty means the real AnkiWeb


@dataclass(frozen=True)
class Config:
    access_key: str
    collection_dir: Path
    cache_dir: Path
    port: int = 3345
    decks: List[str] = field(default_factory=list)  # empty means all
    ankiweb: Optional[AnkiWebSettings] = None  # None means don't sync


def load_config(base_dir: Path) -> Config:
    """Reads the settings. The first time, or if the key is empty, makes a random key, saves it and prints it."""
    path = base_dir / CONFIG_NAME
    settings = {"access_key": "", "port": 3345, "collection_dir": "db", "decks": [], "ankiweb": False}
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise ConfigError(f"{path} isn't valid JSON: {error}") from error
        if not isinstance(saved, dict):
            raise ConfigError(f"{path} must hold a JSON object")
        settings.update(saved)

    key, port, collection_dir, decks = (settings[k] for k in ("access_key", "port", "collection_dir", "decks"))
    if not isinstance(key, str):
        raise ConfigError(f"access_key in {path} must be text")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ConfigError(f"port in {path} must be a number from 1 to 65535")
    if not isinstance(collection_dir, str) or not collection_dir:
        raise ConfigError(f"collection_dir in {path} must be a folder")
    if not isinstance(decks, list) or not all(isinstance(name, str) for name in decks):
        raise ConfigError(f"decks in {path} must be a list of deck names")
    ankiweb, endpoint = settings["ankiweb"], settings.get("ankiweb_endpoint", "")
    if type(ankiweb) is not bool:
        raise ConfigError(f"ankiweb in {path} must be true or false")
    if not _is_endpoint(endpoint):
        raise ConfigError(f"ankiweb_endpoint in {path} must be an http or https address, or left out")

    if not key.strip():
        key = settings["access_key"] = secrets.token_urlsafe(24)
        save_private(path, settings)
        print(f"Made a new access key, saved in {path}. The device needs it in its config.txt:\n\n    {key}\n", flush=True)

    return Config(
        access_key=key.strip(),
        port=port,
        collection_dir=base_dir / collection_dir,
        cache_dir=base_dir / "bundle_cache",
        decks=decks,
        ankiweb=AnkiWebSettings(
            credentials_path=base_dir / "anki_credentials.json",
            login_path=base_dir / "ankiweb_login.json",
            endpoint=endpoint and endpoint.rstrip("/") + "/",
        )
        if ankiweb
        else None,
    )


def _is_endpoint(value: object) -> bool:
    if value == "":
        return True
    try:
        parts = urlsplit(value) if isinstance(value, str) else None
    except ValueError:
        return False
    return bool(parts and parts.scheme in ("http", "https") and parts.hostname)


def save_private(path: Path, settings: dict) -> None:
    """Saves settings as JSON in a file that only the user can read."""
    # mkstemp makes a file only the user can read, and os.replace keeps that.
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(settings, file, indent=2, ensure_ascii=False)
            file.write("\n")
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
