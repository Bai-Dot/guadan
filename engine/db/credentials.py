"""Local credentials store (gitignored). Do not commit passwords."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from runtime_paths import data_dir

CRED_PATH = data_dir() / "credentials.json"

DEFAULTS: dict[str, dict[str, str]] = {
    "itembay": {"username": "", "password": ""},
    "itemmania": {"username": "", "password": ""},
}


def load_credentials() -> dict[str, dict[str, str]]:
    CRED_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not CRED_PATH.exists():
        CRED_PATH.write_text(
            json.dumps(DEFAULTS, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {k: dict(v) for k, v in DEFAULTS.items()}
    try:
        data = json.loads(CRED_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {k: dict(v) for k, v in DEFAULTS.items()}
    out = {k: dict(v) for k, v in DEFAULTS.items()}
    for platform, cred in (data or {}).items():
        if isinstance(cred, dict):
            out[platform] = {
                "username": str(cred.get("username") or ""),
                "password": str(cred.get("password") or ""),
            }
    return out


def get_cred(platform: str) -> dict[str, str]:
    return load_credentials().get(platform, {"username": "", "password": ""})


def save_credentials(data: dict[str, Any]) -> dict[str, dict[str, str]]:
    current = load_credentials()
    for platform, cred in data.items():
        if isinstance(cred, dict):
            current[platform] = {
                "username": str(cred.get("username") or current.get(platform, {}).get("username", "")),
                "password": str(cred.get("password") or current.get(platform, {}).get("password", "")),
            }
    CRED_PATH.parent.mkdir(parents=True, exist_ok=True)
    CRED_PATH.write_text(
        json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return current
