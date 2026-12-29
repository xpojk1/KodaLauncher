"""Persistencia local de preferencias de KodaLauncher (data/launcher_config.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from app.core.profile_manager import get_app_data_dir


DEFAULT_CONFIG: Dict[str, Any] = {
    "profile_source": "minecraft",  # "koda" | "minecraft"
    "last_mc_profile_id": "",
    "last_version": "26.4",
    "username": "KodaPlayer",
    "max_memory_mb": 4096,
    "resolution": "1280x720",
    "use_profile_dir": True,
    "show_snapshots": False,
    "show_old_versions": False,
    "profile_versions": {},
}


class LauncherSettings:
    def __init__(self, config_path: Optional[Path | str] = None) -> None:
        self.path = Path(config_path) if config_path else (get_app_data_dir() / "data" / "launcher_config.json")
        self.data: Dict[str, Any] = dict(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            self.data = dict(DEFAULT_CONFIG)
            self.data["profile_versions"] = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = dict(DEFAULT_CONFIG)
            self.data["profile_versions"] = {}
            return
        merged = dict(DEFAULT_CONFIG)
        if isinstance(raw, dict):
            merged.update(raw)
        if not isinstance(merged.get("profile_versions"), dict):
            merged["profile_versions"] = {}
        self.data = merged

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        tmp.replace(self.path)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any, *, auto_save: bool = True) -> None:
        self.data[key] = value
        if auto_save:
            self.save()

    def get_version_for_profile(self, profile_id: Optional[str]) -> str:
        if profile_id:
            pv = self.data.get("profile_versions", {})
            if isinstance(pv, dict) and pv.get(profile_id):
                return str(pv[profile_id])
        return str(self.data.get("last_version") or "26.4")

    def set_version_for_profile(self, profile_id: Optional[str], version_id: str) -> None:
        self.data["last_version"] = version_id
        if profile_id:
            pv = self.data.setdefault("profile_versions", {})
            if isinstance(pv, dict):
                pv[profile_id] = version_id
        self.save()
