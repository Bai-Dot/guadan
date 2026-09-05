"""Local credentials store (gitignored). Do not commit passwords."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from runtime_paths import data_dir, engine_root

DEFAULTS: dict[str, dict[str, str]] = {
    "itembay": {"username": "", "password": ""},
    "itemmania": {"username": "", "password": ""},
}


def cred_path() -> Path:
    return data_dir() / "credentials.json"


def _has_any_username(data: dict[str, Any]) -> bool:
    for platform in DEFAULTS:
        cred = data.get(platform)
        if isinstance(cred, dict) and str(cred.get("username") or "").strip():
            return True
    return False


def _credential_sources() -> list[Path]:
    sources: list[Path] = []
    portable = (os.environ.get("PORTABLE_EXECUTABLE_DIR") or "").strip()
    if portable:
        sources.append(Path(portable) / "credentials.json")
    install = (os.environ.get("GUADAN_INSTALL_DIR") or "").strip()
    if install:
        sources.append(Path(install) / "credentials.json")
    root = engine_root()
    sources.append(root / "credentials.json")
    sources.append(root / "data" / "credentials.json")
    # Dev tree: engine/data/credentials.json
    if not getattr(sys, "frozen", False):
        dev = Path(__file__).resolve().parents[1] / "data" / "credentials.json"
        sources.append(dev)
    seen: set[Path] = set()
    out: list[Path] = []
    for p in sources:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp in seen:
            continue
        seen.add(rp)
        out.append(p)
    return out


def _migrate_credentials_if_needed(target: Path) -> None:
    """Copy credentials from install dir / engine dir when AppData file is missing or empty."""
    if target.exists():
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            if _has_any_username(data or {}):
                return
        except Exception:
            pass
    for src in _credential_sources():
        if not src.is_file():
            continue
        try:
            if src.resolve() == target.resolve():
                continue
            data = json.loads(src.read_text(encoding="utf-8"))
            if not _has_any_username(data or {}):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            return
        except Exception:
            continue


def load_credentials() -> dict[str, dict[str, str]]:
    path = cred_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _migrate_credentials_if_needed(path)
    if not path.exists():
        path.write_text(
            json.dumps(DEFAULTS, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {k: dict(v) for k, v in DEFAULTS.items()}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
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
                "username": str(
                    cred.get("username")
                    or current.get(platform, {}).get("username", "")
                ),
                "password": str(
                    cred.get("password")
                    or current.get(platform, {}).get("password", "")
                ),
            }
    path = cred_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return current


# Back-compat for imports
CRED_PATH = cred_path()
