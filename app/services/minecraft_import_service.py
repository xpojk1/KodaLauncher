"""
Lector en modo SOLO LECTURA de perfiles e instalaciones existentes en .minecraft.

- No modifica, crea ni borra nada dentro de .minecraft.
- No lee ni descifra launcher_msa_credentials*.bin.
- De launcher_accounts*.json extrae únicamente el nombre público del perfil (minecraftProfile.name)
  como referencia visual/autocompletado.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class ExternalProfile:
    raw_id: str
    name: str
    profile_type: str  # "custom" | "latest-release" | "latest-snapshot"
    version_id: str
    game_dir: Path
    uses_default_game_dir: bool
    inherits_from: Optional[str] = None
    java_dir: Optional[str] = None
    java_args: Optional[str] = None
    resolution: Optional[Tuple[int, int]] = None
    last_used: str = ""
    status: str = "unknown"  # "ready_vanilla" | "ready_modded" | "dynamic" | "missing_version" | "missing_parent"
    notes: str = ""


@dataclass
class MinecraftScanResult:
    mc_dir: Path
    exists: bool
    profiles: List[ExternalProfile] = field(default_factory=list)
    reference_usernames: List[str] = field(default_factory=list)
    installed_versions: List[str] = field(default_factory=list)
    saves_count: int = 0
    mods_count: int = 0
    source_files: List[str] = field(default_factory=list)


def find_default_minecraft_dir() -> Optional[Path]:
    """Devuelve la carpeta .minecraft estándar si existe."""
    appdata = Path(os.environ.get("APPDATA", ""))
    localappdata = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates = [
        appdata / ".minecraft",
        localappdata
        / "Packages"
        / "Microsoft.4297127D64EC6_8wekyb3d8bbwe"
        / "LocalCache"
        / "Roaming"
        / ".minecraft",
    ]
    for path in candidates:
        if path.is_dir():
            return path
    return None


def _read_json_safe(path: Path) -> Optional[dict]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return raw if isinstance(raw, dict) else None
    except (OSError, ValueError):
        return None


def _parse_resolution(raw_res: object) -> Optional[Tuple[int, int]]:
    if not isinstance(raw_res, dict):
        return None
    w = raw_res.get("width")
    h = raw_res.get("height")
    if isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0:
        return (w, h)
    return None


def _inspect_version(versions_dir: Path, version_id: str, profile_type: str) -> Tuple[str, Optional[str], str]:
    """Clasifica el estado de la versión referenciada por un perfil."""
    if profile_type in ("latest-release", "latest-snapshot") or version_id in ("latest-release", "latest-snapshot"):
        return ("dynamic", None, "Se resuelve dinámicamente contra el catálogo o la última versión instalada")

    if not version_id:
        return ("missing_version", None, "El perfil no define lastVersionId")

    vjson_path = versions_dir / version_id / f"{version_id}.json"
    if not vjson_path.is_file():
        low_vid = version_id.lower()
        mod_hints = ("fabric", "forge", "neoforge", "quilt", "optifine", "liteloader", "rift", "babric", "ornithe")
        if any(h in low_vid for h in mod_hints):
            return ("missing_version", None, f"No existe versions/{version_id}/{version_id}.json en .minecraft")
        return ("downloadable", None, f"Vanilla {version_id} (se descargar\u00e1 al jugar)")

    vdata = _read_json_safe(vjson_path)
    if vdata is None:
        return ("missing_version", None, f"No se pudo leer {vjson_path.name}")

    parent = vdata.get("inheritsFrom")
    if isinstance(parent, str) and parent.strip():
        parent_id = parent.strip()
        pjson = versions_dir / parent_id / f"{parent_id}.json"
        if pjson.is_file():
            return ("ready_modded", parent_id, f"Modloader basado en {parent_id}")
        return ("missing_parent", parent_id, f"Falta la versión base {parent_id} en .minecraft/versions/")

    vjar = versions_dir / version_id / f"{version_id}.jar"
    if vjar.is_file():
        return ("ready_vanilla", None, "Vanilla instalada en .minecraft")
    return ("ready_vanilla", None, "JSON vanilla presente (el .jar se descarga si falta)")


def scan_minecraft_dir(mc_dir: Optional[Path | str] = None) -> MinecraftScanResult:
    """Escanea .minecraft en modo solo lectura."""
    target = Path(mc_dir) if mc_dir else find_default_minecraft_dir()
    if target is None or not target.is_dir():
        fallback = Path(mc_dir) if mc_dir else (Path(os.environ.get("APPDATA", "")) / ".minecraft")
        return MinecraftScanResult(mc_dir=fallback, exists=False)

    result = MinecraftScanResult(mc_dir=target, exists=True)
    versions_dir = target / "versions"

    if versions_dir.is_dir():
        result.installed_versions = sorted(p.name for p in versions_dir.iterdir() if p.is_dir())
    if (target / "saves").is_dir():
        result.saves_count = sum(1 for p in (target / "saves").iterdir() if p.is_dir())
    if (target / "mods").is_dir():
        result.mods_count = sum(1 for p in (target / "mods").iterdir() if p.is_file() and p.suffix.lower() == ".jar")

    # 1. Nombres de perfil de Minecraft como referencia visual únicamente (sin leer credenciales .bin)
    seen_names: set[str] = set()
    for acc_file in ("launcher_accounts_microsoft_store.json", "launcher_accounts.json"):
        fp = target / acc_file
        if not fp.is_file():
            continue
        data = _read_json_safe(fp)
        if not data:
            continue
        accs = data.get("accounts")
        if not isinstance(accs, dict):
            continue
        for entry in accs.values():
            if not isinstance(entry, dict):
                continue
            prof = entry.get("minecraftProfile")
            if isinstance(prof, dict):
                name = prof.get("name")
                if isinstance(name, str) and name.strip() and name.strip() not in seen_names:
                    seen_names.add(name.strip())
                    result.reference_usernames.append(name.strip())

    # 2. Perfiles del launcher oficial (soporta formato estándar y Microsoft Store)
    seen_profile_ids: set[str] = set()
    for prof_file in ("launcher_profiles.json", "launcher_profiles_microsoft_store.json"):
        fp = target / prof_file
        if not fp.is_file():
            continue
        result.source_files.append(prof_file)
        data = _read_json_safe(fp)
        if not data:
            continue
        raw_profiles = data.get("profiles")
        if not isinstance(raw_profiles, dict):
            continue
        for raw_id, entry in raw_profiles.items():
            if not isinstance(entry, dict) or raw_id in seen_profile_ids:
                continue
            seen_profile_ids.add(raw_id)

            ptype = str(entry.get("type") or "custom").strip()
            raw_name = str(entry.get("name") or "").strip()
            if not raw_name:
                if ptype == "latest-release":
                    raw_name = "Última versión (Release)"
                elif ptype == "latest-snapshot":
                    raw_name = "Última Snapshot"
                else:
                    raw_name = raw_id

            version_id = str(entry.get("lastVersionId") or "").strip()
            raw_game_dir = entry.get("gameDir")
            if isinstance(raw_game_dir, str) and raw_game_dir.strip():
                game_dir = Path(raw_game_dir.strip())
                uses_default = game_dir.resolve() == target.resolve()
            else:
                game_dir = target
                uses_default = True

            status, parent_id, notes = _inspect_version(versions_dir, version_id, ptype)
            result.profiles.append(
                ExternalProfile(
                    raw_id=str(raw_id),
                    name=raw_name,
                    profile_type=ptype,
                    version_id=version_id,
                    game_dir=game_dir,
                    uses_default_game_dir=uses_default,
                    inherits_from=parent_id,
                    java_dir=str(entry["javaDir"]).strip() if entry.get("javaDir") else None,
                    java_args=str(entry["javaArgs"]).strip() if entry.get("javaArgs") else None,
                    resolution=_parse_resolution(entry.get("resolution")),
                    last_used=str(entry.get("lastUsed") or ""),
                    status=status,
                    notes=notes,
                )
            )

    # Orden: perfiles personalizados listos primero, luego dinámicos, luego con archivos faltantes
    priority = {
        "ready_modded": 0,
        "ready_vanilla": 1,
        "dynamic": 2,
        "downloadable": 2,
        "missing_parent": 3,
        "missing_version": 4,
    }
    result.profiles.sort(
        key=lambda p: (
            0 if p.profile_type == "custom" else 1,
            priority.get(p.status, 9),
            p.name.lower(),
        )
    )
    return result
