"""Puente JS <-> Python para la interfaz pywebview de KodaLauncher.

Nota: todos los atributos internos usan prefijo '_' para evitar que pywebview
intente serializar objetos no compatibles (Popen, Path, servicios, etc.).
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import threading
import time
import base64
import urllib.request
from app.services.fabric_service import fetch_fabric_game_versions, fetch_fabric_loaders, prepare_fabric_command
from app.services.modrinth_service import (
    ModrinthError,
    fetch_modpack_filters,
    get_project_detail,
    scan_instance_content_summary,
    search_modpacks,
)
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.services.auth_service import AuthError
from app.services.external_launch_service import prepare_external_command
from app.services.java_service import discover_javas
from app.services.launch_service import LaunchError, prepare_and_build_command
from app.services.minecraft_import_service import ExternalProfile, scan_minecraft_dir


APP_VERSION = "0.1.0"
MOJANG_MANIFEST_URL = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"
MAX_LOG_LINES = 2000
SKIN_CACHE_TTL_SEC = 21600
DEFAULT_ACCOUNT_COLORS = [
    "#7c5cff",
    "#06b6d4",
    "#22c55e",
    "#f59e0b",
    "#ec4899",
    "#3b82f6",
    "#ef4444",
    "#14b8a6",
]


def _detect_system_ram_gb() -> int:
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                total_gb = int(stat.ullTotalPhys // (1024 ** 3))
                if total_gb >= 8:
                    return max(4, min(total_gb - 2, 24))
                return max(2, total_gb - 1)
    except Exception:
        pass
    return 16


def _parse_resolution(label: str) -> Optional[Tuple[int, int]]:
    if not label or "x" not in label.lower():
        return None
    parts = label.lower().split("x", 1)
    if parts[0].strip().isdigit() and parts[1].strip().isdigit():
        return int(parts[0].strip()), int(parts[1].strip())
    return None


def _serialize_mc_profile(p: ExternalProfile) -> Dict[str, Any]:
    return {
        "raw_id": p.raw_id,
        "name": p.name,
        "profile_type": p.profile_type,
        "version_id": p.version_id,
        "inherits_from": p.inherits_from,
        "status": p.status,
        "notes": p.notes,
        "game_dir": str(p.game_dir),
    }


def _open_path_in_os(path: Path) -> bool:
    try:
        target = path.resolve()
        if not target.exists():
            return False
        if os.name == "nt":
            os.startfile(str(target))
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True
    except Exception:
        return False



# === Helpers de Mundos, Datapacks, Shaders y Resource Packs ===

def _fmt_bytes(num: int) -> str:
    val = float(max(0, int(num)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{int(val)} B" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} TB"


def _fmt_ts_local(ts: Optional[float]) -> str:
    if not ts or ts <= 0:
        return "\u2014"
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%d/%m/%Y %H:%M")
    except (OSError, OverflowError, ValueError):
        return "\u2014"


def _fmt_play_time(ticks: int) -> str:
    if ticks <= 0:
        return "\u2014"
    total_sec = int(ticks // 20)
    if total_sec < 60:
        return f"{total_sec}s"
    hours, rem = divmod(total_sec, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {mins}m"
    return f"{mins}m {secs}s"


def _read_level_dat_info(level_dat: Path) -> Dict[str, Any]:
    """Lector NBT minimo en Python puro para Data.LevelName, LastPlayed, GameType y Version.Name."""
    import gzip
    import struct

    out: Dict[str, Any] = {}
    if not level_dat.is_file():
        return out
    try:
        try:
            with gzip.open(level_dat, "rb") as gz:
                buf = gz.read()
        except OSError:
            buf = level_dat.read_bytes()
    except OSError:
        return out

    n = len(buf)
    pos = 0

    def need(k: int) -> None:
        if pos + k > n:
            raise ValueError("EOF NBT")

    def read_u16() -> int:
        nonlocal pos
        need(2)
        v = struct.unpack_from(">H", buf, pos)[0]
        pos += 2
        return v

    def read_i32() -> int:
        nonlocal pos
        need(4)
        v = struct.unpack_from(">i", buf, pos)[0]
        pos += 4
        return v

    def read_i64() -> int:
        nonlocal pos
        need(8)
        v = struct.unpack_from(">q", buf, pos)[0]
        pos += 8
        return v

    def read_str() -> str:
        nonlocal pos
        ln = read_u16()
        need(ln)
        s = buf[pos : pos + ln].decode("utf-8", errors="replace")
        pos += ln
        return s

    def skip_payload(tag_type: int, depth: int = 0) -> None:
        nonlocal pos
        if depth > 32:
            raise ValueError("Profundidad NBT excesiva")
        if tag_type == 1:
            need(1)
            pos += 1
        elif tag_type == 2:
            need(2)
            pos += 2
        elif tag_type in (3, 5):
            need(4)
            pos += 4
        elif tag_type in (4, 6):
            need(8)
            pos += 8
        elif tag_type == 7:
            ln = max(0, read_i32())
            need(ln)
            pos += ln
        elif tag_type == 8:
            ln = read_u16()
            need(ln)
            pos += ln
        elif tag_type == 9:
            need(1)
            elem = buf[pos]
            pos += 1
            cnt = max(0, read_i32())
            for _ in range(cnt):
                skip_payload(elem, depth + 1)
        elif tag_type == 10:
            while True:
                need(1)
                t = buf[pos]
                pos += 1
                if t == 0:
                    break
                ln = read_u16()
                need(ln)
                pos += ln
                skip_payload(t, depth + 1)
        elif tag_type == 11:
            cnt = max(0, read_i32())
            need(4 * cnt)
            pos += 4 * cnt
        elif tag_type == 12:
            cnt = max(0, read_i32())
            need(8 * cnt)
            pos += 8 * cnt
        elif tag_type == 0:
            return
        else:
            raise ValueError(f"Tag NBT desconocido: {tag_type}")

    def read_version_compound() -> Optional[str]:
        nonlocal pos
        ver_name = None
        while True:
            need(1)
            t = buf[pos]
            pos += 1
            if t == 0:
                break
            k = read_str()
            if t == 8 and k == "Name":
                ver_name = read_str()
            else:
                skip_payload(t, 3)
        return ver_name

    def read_data_compound() -> None:
        nonlocal pos
        while True:
            need(1)
            t = buf[pos]
            pos += 1
            if t == 0:
                break
            k = read_str()
            if t == 8 and k == "LevelName":
                out["level_name"] = read_str()
            elif t == 4 and k == "LastPlayed":
                out["last_played_ms"] = read_i64()
            elif t == 3 and k == "GameType":
                out["game_type"] = read_i32()
            elif t == 10 and k == "Version":
                vn = read_version_compound()
                if vn:
                    out["version_name"] = vn
            else:
                skip_payload(t, 2)

    try:
        need(1)
        root_type = buf[pos]
        pos += 1
        if root_type != 10:
            return out
        _ = read_str()
        while True:
            need(1)
            t = buf[pos]
            pos += 1
            if t == 0:
                break
            k = read_str()
            if t == 10 and k == "Data":
                read_data_compound()
                break
            else:
                skip_payload(t, 1)
    except Exception:
        pass
    return out


def _game_mode_label(gt: Any) -> str:
    return {
        0: "Supervivencia",
        1: "Creativo",
        2: "Aventura",
        3: "Espectador",
    }.get(gt, "")


def _read_world_icon_b64(world_dir: Path) -> Optional[str]:
    icon_path = world_dir / "icon.png"
    if not icon_path.is_file():
        return None
    try:
        if icon_path.stat().st_size > 512 * 1024:
            return None
        raw = icon_path.read_bytes()
        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    except OSError:
        return None


def _read_world_play_ticks(world_dir: Path) -> int:
    # Minecraft 26.1+ movio stats/ -> players/stats/
    candidates = [world_dir / "stats", world_dir / "players" / "stats"]
    by_player: Dict[str, int] = {}
    for stats_dir in candidates:
        if not stats_dir.is_dir():
            continue
        try:
            for fp in stats_dir.glob("*.json"):
                try:
                    data = json.loads(fp.read_text(encoding="utf-8", errors="replace"))
                except (OSError, ValueError):
                    continue
                if not isinstance(data, dict):
                    continue
                val = 0
                stats = data.get("stats")
                if isinstance(stats, dict):
                    custom = stats.get("minecraft:custom")
                    if isinstance(custom, dict):
                        raw = custom.get("minecraft:play_time")
                        if raw is None:
                            raw = custom.get("minecraft:play_one_minute")
                        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
                            val = int(raw)
                if val == 0:
                    raw_old = data.get("stat.playOneMinute")
                    if isinstance(raw_old, (int, float)) and not isinstance(raw_old, bool) and raw_old > 0:
                        val = int(raw_old)
                if val > 0:
                    key = fp.stem.lower()
                    if val > by_player.get(key, 0):
                        by_player[key] = val
        except OSError:
            continue
    return sum(by_player.values())

def _dir_size_bytes(path: Path) -> int:
    total = 0
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                        elif entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _estimate_world_created_ts(world_dir: Path, st_dir=None) -> float:
    """Estima la fecha de creacion real tomando el minimo valido entre metadatos y carpetas clave."""
    candidates: List[float] = []
    if st_dir is not None:
        t_dir = float(getattr(st_dir, "st_birthtime", st_dir.st_ctime))
        if t_dir > 0:
            candidates.append(t_dir)
    for fname in ("level.dat", "level.dat_old"):
        p = world_dir / fname
        if p.is_file():
            try:
                st = p.stat()
                for t in (float(getattr(st, "st_birthtime", st.st_ctime)), float(st.st_mtime)):
                    if t > 0:
                        candidates.append(t)
            except OSError:
                pass
    for sub in ("region", "stats", "advancements", "players/stats", "players/advancements"):
        p = world_dir / sub
        if not p.is_dir():
            continue
        try:
            with os.scandir(p) as it:
                for entry in it:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    try:
                        st_e = entry.stat(follow_symlinks=False)
                        for t in (float(getattr(st_e, "st_birthtime", st_e.st_ctime)), float(st_e.st_mtime)):
                            if t > 0:
                                candidates.append(t)
                    except OSError:
                        pass
        except OSError:
            pass
    return min(candidates) if candidates else 0.0


def _is_minecraft_world_dir(world_dir: Path) -> bool:
    """True solo si la carpeta corresponde a un mundo real de Minecraft Java."""
    if not world_dir.is_dir() or world_dir.name.startswith("."):
        return False
    return (world_dir / "level.dat").is_file() or (world_dir / "level.dat_old").is_file()


def _list_datapacks_detailed(world_dir: Path) -> List[Dict[str, Any]]:
    dp_dir = world_dir / "datapacks"
    if not dp_dir.is_dir():
        return []
    items: List[Dict[str, Any]] = []
    try:
        entries = sorted(dp_dir.iterdir(), key=lambda x: x.name.lower())
        for p in entries:
            if p.name.startswith("."):
                continue
            low = p.name.lower()
            is_disabled = low.endswith(".disabled")
            is_dir = p.is_dir()
            if not is_dir:
                is_zip_like = low.endswith(".zip") or low.endswith(".zip.disabled")
                if not is_zip_like:
                    continue
            display = p.name[:-9] if is_disabled else p.name
            try:
                sz = _dir_size_bytes(p) if is_dir else p.stat().st_size
            except OSError:
                sz = 0
            items.append({
                "filename": p.name,
                "display_name": display,
                "enabled": not is_disabled,
                "is_dir": is_dir,
                "size_bytes": sz,
                "size_str": _fmt_bytes(sz),
            })
    except OSError:
        return []
    items.sort(key=lambda x: (not x["enabled"], x["display_name"].lower()))
    return items


def _list_datapacks(world_dir: Path) -> List[str]:
    return [d["filename"] for d in _list_datapacks_detailed(world_dir)]


def _sanitize_backup_prefix(folder_name: str) -> str:
    import re as _re
    cleaned = _re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(folder_name or "")).strip(" .")
    return cleaned or "world"


def _list_world_backups(game_dir: Path, world_folder: str, limit: int = 5) -> Dict[str, Any]:
    backups_dir = game_dir / "backups"
    if not backups_dir.is_dir():
        return {"count": 0, "items": []}
    prefix = _sanitize_backup_prefix(world_folder) + "_"
    found: List[tuple[float, Dict[str, Any]]] = []
    try:
        for p in backups_dir.iterdir():
            if not p.is_file() or p.suffix.lower() != ".zip":
                continue
            if not p.name.startswith(prefix):
                continue
            try:
                st = p.stat()
                found.append((st.st_mtime, {
                    "name": p.name,
                    "size_bytes": st.st_size,
                    "size_str": _fmt_bytes(st.st_size),
                    "created_str": _fmt_ts_local(st.st_mtime),
                }))
            except OSError:
                continue
    except OSError:
        return {"count": 0, "items": []}
    found.sort(key=lambda x: x[0], reverse=True)
    return {"count": len(found), "items": [x[1] for x in found[:limit]]}

def _scan_pack_folder(folder: Path) -> List[Dict[str, Any]]:
    if not folder.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    try:
        for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
            if p.name.startswith("."):
                continue
            if not (p.is_dir() or p.suffix.lower() == ".zip"):
                continue
            try:
                st = p.stat()
                sz = _dir_size_bytes(p) if p.is_dir() else st.st_size
                mtime = st.st_mtime
            except OSError:
                sz = 0
                mtime = 0.0
            out.append({
                "name": p.name,
                "is_dir": p.is_dir(),
                "size_bytes": sz,
                "size_str": _fmt_bytes(sz),
                "modified_str": _fmt_ts_local(mtime),
            })
    except OSError:
        return []
    return out


def _sanitize_world_folder_name(name: str) -> str:
    import re as _re

    s = _re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(name or "")).strip(" .")
    if not s:
        s = "Mundo restaurado"
    if len(s) > 80:
        s = s[:80].strip(" .") or "Mundo restaurado"
    reserved = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
    if s.upper().split(".", 1)[0] in reserved:
        s = "_" + s
    return s


def _derive_folder_from_zip_name(zip_name: str) -> str:
    import re as _re

    stem = zip_name[:-4] if zip_name.lower().endswith(".zip") else zip_name
    stem = _re.sub(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_+", "", stem)
    stem = _re.sub(r"_+\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$", "", stem)
    return _sanitize_world_folder_name(stem)


def _unique_restored_folder(saves_dir: Path, base_name: str) -> str:
    clean = _sanitize_world_folder_name(base_name)
    cand = f"{clean} (restaurado)"
    if not (saves_dir / cand).exists():
        return cand
    n = 2
    while True:
        cand = f"{clean} (restaurado {n})"
        if not (saves_dir / cand).exists():
            return cand
        n += 1


def _safe_backup_zip_path(game_dir: Path, zip_name: str) -> Optional[Path]:
    clean = str(zip_name or "").strip()
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        return None
    if not clean.lower().endswith(".zip"):
        return None
    backups_dir = game_dir / "backups"
    raw = backups_dir / clean
    try:
        if raw.is_symlink():
            return None
        b_res = backups_dir.resolve()
        cand = raw.resolve()
        cand.relative_to(b_res)
        return cand
    except (OSError, ValueError):
        return None


def _inspect_backup_zip_file(zip_path: Path) -> Dict[str, Any]:
    import re as _re
    import zipfile as _zipfile

    try:
        with _zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            level_candidates: List[tuple[int, List[str]]] = []
            for leaf in ("level.dat", "level.dat_old"):
                for info in infos:
                    if info.is_dir():
                        continue
                    norm = info.filename.replace("\\", "/")
                    if norm.startswith("/") or _re.match(r"^[A-Za-z]:", norm):
                        continue
                    raw_parts = norm.split("/")
                    if ".." in raw_parts:
                        continue
                    parts = [p for p in raw_parts if p and p != "."]
                    if not parts or "__MACOSX" in parts:
                        continue
                    if parts[-1] == leaf:
                        level_candidates.append((len(parts), parts[:-1]))
                if level_candidates:
                    break

            if not level_candidates:
                return {
                    "ok": False,
                    "error": "El archivo .zip no parece ser un mundo de Minecraft (no contiene level.dat).",
                }

            level_candidates.sort(key=lambda x: (x[0], "/".join(x[1])))
            root_parts = level_candidates[0][1]
            suggested = (
                _sanitize_world_folder_name(root_parts[-1])
                if root_parts
                else _derive_folder_from_zip_name(zip_path.name)
            )

            total_files = 0
            total_bytes = 0
            for info in infos:
                if info.is_dir():
                    continue
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    continue
                norm = info.filename.replace("\\", "/")
                if norm.startswith("/") or _re.match(r"^[A-Za-z]:", norm):
                    continue
                raw_parts = norm.split("/")
                if ".." in raw_parts:
                    continue
                parts = [p for p in raw_parts if p and p != "."]
                if not parts or parts[: len(root_parts)] != root_parts:
                    continue
                rel_parts = parts[len(root_parts) :]
                if not rel_parts or rel_parts[-1].lower() == "session.lock":
                    continue
                total_files += 1
                total_bytes += max(0, int(info.file_size))

            if total_files == 0:
                return {"ok": False, "error": "El respaldo .zip est\u00e1 vac\u00edo o no contiene archivos v\u00e1lidos."}

            return {
                "ok": True,
                "root_parts": root_parts,
                "suggested_folder": suggested,
                "total_files": total_files,
                "total_bytes": total_bytes,
                "total_str": _fmt_bytes(total_bytes),
            }
    except _zipfile.BadZipFile:
        return {"ok": False, "error": "El archivo .zip est\u00e1 da\u00f1ado o incompleto."}
    except OSError as exc:
        return {"ok": False, "error": f"No se pudo leer el respaldo: {exc}"}


def _safe_child_dir(parent: Path, name: str) -> Optional[Path]:
    clean = str(name or "").strip()
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        return None
    try:
        parent_res = parent.resolve()
        cand = (parent / clean).resolve()
        cand.relative_to(parent_res)
        return cand
    except (OSError, ValueError):
        return None


class WebBridge:
    def __init__(
        self,
        *,
        auth_service: Any,
        profile_manager: Any,
        launcher_settings: Any,
        runtime_root: Path,
    ) -> None:
        self._auth = auth_service
        self._pm = profile_manager
        self._settings = launcher_settings
        self._runtime_root = Path(runtime_root)
        self._mc_scan = scan_minecraft_dir()
        self._manifest_versions: List[Dict[str, str]] = []
        self._max_ram_gb = _detect_system_ram_gb()

        self._lock = threading.Lock()
        self._backup_lock = threading.Lock()
        self._backup_cancel = False
        self._backup_state: Dict[str, Any] = {
            "status": "idle",
            "op": "backup",
            "source": "",
            "profile_id": "",
            "world_folder": "",
            "world_name": "",
            "zip_name": "",
            "zip_size_str": "",
            "done_files": 0,
            "total_files": 0,
            "done_bytes": 0,
            "total_bytes": 0,
            "done_str": "0 B",
            "total_str": "0 B",
            "percent": 0,
            "error": "",
            "seq": 0,
        }
        self._proc: Optional[subprocess.Popen] = None
        self._log_lines: List[str] = []
        self._launch: Dict[str, Any] = {
            "busy": False,
            "running": False,
            "pid": None,
            "status": "Listo.",
            "status_error": False,
            "java_info": "",
            "active_version": "",
        }
        self._active_game_dir: Optional[Path] = None

        self._login_cancel = False
        self._login_state: Dict[str, Any] = {
            "status": "idle",
            "uri": "",
            "code": "",
            "error": "",
        }

    def _append_log(self, line: str) -> None:
        with self._lock:
            self._log_lines.append(line)
            if len(self._log_lines) > MAX_LOG_LINES:
                self._log_lines = self._log_lines[-MAX_LOG_LINES:]

    def _set_status(self, text: str, *, error: bool = False, java_info: Optional[str] = None) -> None:
        with self._lock:
            self._launch["status"] = text
            self._launch["status_error"] = error
            if java_info is not None:
                self._launch["java_info"] = java_info

    def _installed_koda_versions(self) -> List[str]:
        vdir = self._runtime_root / "versions"
        if not vdir.is_dir():
            return []
        found = [
            p.name
            for p in vdir.iterdir()
            if p.is_dir() and (p / f"{p.name}.jar").is_file() and (p / f"{p.name}.json").is_file()
        ]
        found.sort(reverse=True)
        return found

    def _find_mc_profile(self, raw_id: Optional[str]) -> Optional[ExternalProfile]:
        profs = self._mc_scan.profiles if self._mc_scan else []
        if not profs:
            return None
        if raw_id:
            for p in profs:
                if p.raw_id == raw_id:
                    return p
        return profs[0]

    def _build_state_dict(self) -> Dict[str, Any]:
        accs = self._auth.list_accounts()
        active = self._auth.get_active_account()
        colors_map = self._resolve_account_colors(accs)
        koda_profiles = []
        sel_koda = None
        if not self._pm.load_error:
            sel_koda = self._pm.get_selected_profile()
            for p in self._pm.get_profiles():
                p_copy = dict(p)
                p_copy["version"] = self._settings.get_version_for_profile(p.get("id"))
                koda_profiles.append(p_copy)

        sel_id = sel_koda.get("id") if sel_koda else None
        active_koda_ver = self._settings.get_version_for_profile(sel_id)

        settings_out = {
            "profile_source": str(self._settings.get("profile_source") or "minecraft"),
            "last_mc_profile_id": str(self._settings.get("last_mc_profile_id") or ""),
            "max_memory_mb": int(self._settings.get("max_memory_mb") or 4096),
            "language": str(self._settings.get("language") or "auto"),
            "resolution": str(self._settings.get("resolution") or "1280x720"),
            "show_snapshots": bool(self._settings.get("show_snapshots", False)),
            "use_profile_dir": bool(self._settings.get("use_profile_dir", True)),
            "theme_mode": str(self._settings.get("theme_mode") or "acrylic"),
            "accent_color": str(self._settings.get("accent_color") or "#7c5cff"),
            "show_skin_head": bool(self._settings.get("show_skin_head", True)),
            "skin_head_size": max(50, min(110, int(self._settings.get("skin_head_size") or 74))),
            "allow_modrinth_appdata": bool(self._settings.get("allow_modrinth_appdata", False)),
            "show_old_versions": bool(self._settings.get("show_old_versions", False)),
            "profile_ram_overrides": self._get_ram_overrides(),
            "profile_loaders": self._get_profile_loaders(),
            "favorite_profiles": self._get_favorite_profiles(),
            "recent_profiles": self._get_recent_profiles(),
        }

        with self._lock:
            launch_copy = dict(self._launch)

        return {
            "version": APP_VERSION,
            "max_ram_gb": self._max_ram_gb,
            "settings": settings_out,
            "accounts": [
                {"username": a.username, "uuid": a.uuid, "color": colors_map.get(a.uuid, DEFAULT_ACCOUNT_COLORS[0])}
                for a in accs
            ],
            "active_account": (
                {
                    "username": active.username,
                    "uuid": active.uuid,
                    "color": colors_map.get(active.uuid, DEFAULT_ACCOUNT_COLORS[0]),
                }
                if active
                else None
            ),
            "mc": {
                "exists": bool(self._mc_scan and self._mc_scan.exists),
                "profiles": [_serialize_mc_profile(p) for p in (self._mc_scan.profiles if self._mc_scan else [])],
            },
            "koda_profiles": koda_profiles,
            "selected_koda_profile": sel_koda,
            "active_koda_version": active_koda_ver,
            "installed_koda_versions": self._installed_koda_versions(),
            "manifest_versions": self._manifest_versions,
            "launch": launch_copy,
        }

    # --- API publica para JavaScript ---

    def get_bootstrap(self) -> Dict[str, Any]:
        return self._build_state_dict()

    def poll_launch(self, log_offset: int = 0) -> Dict[str, Any]:
        with self._lock:
            total = len(self._log_lines)
            if log_offset < 0 or log_offset > total:
                new_lines = list(self._log_lines)
            else:
                new_lines = self._log_lines[log_offset:]
            out = dict(self._launch)
            out["new_lines"] = new_lines
            out["total_lines"] = total
            out["mc_scan_seq"] = getattr(self, "_mc_scan_seq", 0)
            return out

    def clear_log(self) -> Dict[str, Any]:
        with self._lock:
            self._log_lines = []
        return {"ok": True}

    def set_profile_source(self, source: str) -> Dict[str, Any]:
        if str(source or "").strip().lower() == "minecraft" and not getattr(self, "_in_mc_rescan", False):
            self._in_mc_rescan = True
            try:
                self.rescan_minecraft()
            except Exception:
                pass
            finally:
                self._in_mc_rescan = False
        norm = "minecraft" if source == "minecraft" else "koda"
        self._settings.set("profile_source", norm)
        return {"ok": True, "state": self._build_state_dict()}

    def select_mc_profile(self, raw_id: str) -> Dict[str, Any]:
        self._settings.set("last_mc_profile_id", str(raw_id))
        return {"ok": True, "state": self._build_state_dict()}

    def rescan_minecraft(self) -> Dict[str, Any]:
        self._mc_scan = scan_minecraft_dir()
        return {"ok": True, "state": self._build_state_dict()}

    def select_koda_profile(self, profile_id: str) -> Dict[str, Any]:
        ok, err = self._pm.select_profile(profile_id)
        if not ok:
            return {"ok": False, "error": err or "No se pudo seleccionar el perfil."}
        return {"ok": True, "state": self._build_state_dict()}

    def create_koda_profile(self, name: str) -> Dict[str, Any]:
        prof, err = self._pm.create_profile(str(name or ""))
        if err or prof is None:
            return {"ok": False, "error": err or "No se pudo crear el perfil."}
        self._pm.select_profile(prof["id"])
        return {"ok": True, "state": self._build_state_dict()}

    def rename_koda_profile(self, profile_id: str, new_name: str) -> Dict[str, Any]:
        ok, err = self._pm.update_profile_name(profile_id, str(new_name or ""))
        if not ok:
            return {"ok": False, "error": err or "No se pudo renombrar el perfil."}
        return {"ok": True, "state": self._build_state_dict()}

    def delete_koda_profile(self, profile_id: str) -> Dict[str, Any]:
        ok, err = self._pm.delete_profile(profile_id)
        if not ok:
            return {"ok": False, "error": err or "No se pudo eliminar el perfil."}
        return {"ok": True, "state": self._build_state_dict()}

    def set_koda_version(self, version_id: str) -> Dict[str, Any]:
        sel = None if self._pm.load_error else self._pm.get_selected_profile()
        self._settings.set_version_for_profile(sel.get("id") if sel else None, str(version_id))
        return {"ok": True, "state": self._build_state_dict()}

    def load_manifest_catalog(self) -> Dict[str, Any]:
        try:
            req = urllib.request.Request(MOJANG_MANIFEST_URL, headers={"User-Agent": f"KodaLauncher/{APP_VERSION}"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            versions = data.get("versions", [])
            self._manifest_versions = [
                {"id": str(v["id"]), "type": str(v.get("type", "release"))}
                for v in versions
                if isinstance(v, dict) and v.get("id")
            ]
            self._append_log(f"[Koda] Cat\u00e1logo Mojang cargado ({len(self._manifest_versions)} versiones).")
            return {"ok": True, "state": self._build_state_dict()}
        except Exception as exc:
            self._append_log(f"[ERROR] No se pudo cargar el cat\u00e1logo Mojang: {exc}")
            return {"ok": False, "error": str(exc)}

    def select_account(self, uuid_str: str) -> Dict[str, Any]:
        self._auth.set_active_account(uuid_str)
        return {"ok": True, "state": self._build_state_dict()}

    def remove_account(self, uuid_str: str) -> Dict[str, Any]:
        self._auth.remove_account(uuid_str)
        return {"ok": True, "state": self._build_state_dict()}

    def _is_valid_hex(self, val: Any) -> bool:
        if not isinstance(val, str) or len(val) != 7 or not val.startswith("#"):
            return False
        try:
            int(val[1:], 16)
            return True
        except ValueError:
            return False

    def _resolve_account_colors(self, accounts: List[Any]) -> Dict[str, str]:
        raw = self._settings.get("account_colors")
        saved: Dict[str, str] = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(k, str) and self._is_valid_hex(v):
                    saved[k] = v.lower()
        used = set(saved.values())
        changed = False
        for acc in accounts:
            uid = str(acc.uuid)
            if uid not in saved:
                pick = next(
                    (c for c in DEFAULT_ACCOUNT_COLORS if c.lower() not in used),
                    DEFAULT_ACCOUNT_COLORS[len(saved) % len(DEFAULT_ACCOUNT_COLORS)],
                )
                saved[uid] = pick.lower()
                used.add(pick.lower())
                changed = True
        if changed:
            self._settings.set("account_colors", saved)
        return saved

    def set_account_color(self, uuid_str: str, color_hex: str) -> Dict[str, Any]:
        val = str(color_hex or "").strip().lower()
        if not self._is_valid_hex(val):
            return {"ok": False, "error": "Color inv\u00e1lido."}
        raw = self._settings.get("account_colors")
        cmap: Dict[str, str] = dict(raw) if isinstance(raw, dict) else {}
        cmap[str(uuid_str)] = val
        self._settings.set("account_colors", cmap)
        return {"ok": True, "state": self._build_state_dict()}

    def get_skin_data(self, uuid_str: str, force_refresh: bool = False) -> Dict[str, Any]:
        clean = "".join(ch for ch in str(uuid_str or "").lower() if ch in "0123456789abcdef")
        if len(clean) != 32:
            return {"ok": False, "data_url": None, "source": "invalid_uuid"}

        cache_dir = self._runtime_root / "cache" / "skins"
        cache_dir.mkdir(parents=True, exist_ok=True)
        png_path = cache_dir / f"{clean}.png"
        meta_path = cache_dir / f"{clean}.meta.json"

        now = time.time()
        if not force_refresh and png_path.is_file() and meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                fetched_at = float(meta.get("fetched_at", 0))
                if (now - fetched_at) < SKIN_CACHE_TTL_SEC:
                    raw = png_path.read_bytes()
                    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                        b64 = base64.b64encode(raw).decode("ascii")
                        return {"ok": True, "data_url": f"data:image/png;base64,{b64}", "source": "cache"}
            except Exception:
                pass

        try:
            prof_url = f"https://sessionserver.mojang.com/session/minecraft/profile/{clean}"
            req = urllib.request.Request(prof_url, headers={"User-Agent": f"KodaLauncher/{APP_VERSION}"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                if resp.status == 200:
                    prof_data = json.loads(resp.read().decode("utf-8"))
                    props = prof_data.get("properties") or []
                    tex_prop = next((p for p in props if p.get("name") == "textures" and p.get("value")), None)
                    if tex_prop:
                        tex_json = json.loads(base64.b64decode(tex_prop["value"]).decode("utf-8"))
                        skin_url = ((tex_json.get("textures") or {}).get("SKIN") or {}).get("url")
                        if isinstance(skin_url, str) and skin_url:
                            if skin_url.startswith("http://textures.minecraft.net/"):
                                skin_url = "https://" + skin_url[len("http://"):]
                            sreq = urllib.request.Request(skin_url, headers={"User-Agent": f"KodaLauncher/{APP_VERSION}"})
                            with urllib.request.urlopen(sreq, timeout=10) as sresp:
                                raw_png = sresp.read()
                            if raw_png.startswith(b"\x89PNG\r\n\x1a\n"):
                                png_path.write_bytes(raw_png)
                                meta_path.write_text(
                                    json.dumps({"fetched_at": now, "url": skin_url}),
                                    encoding="utf-8",
                                )
                                b64 = base64.b64encode(raw_png).decode("ascii")
                                return {"ok": True, "data_url": f"data:image/png;base64,{b64}", "source": "mojang"}
        except Exception:
            pass

        if png_path.is_file():
            try:
                raw = png_path.read_bytes()
                if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                    b64 = base64.b64encode(raw).decode("ascii")
                    return {"ok": True, "data_url": f"data:image/png;base64,{b64}", "source": "stale_cache"}
            except Exception:
                pass
        return {"ok": False, "data_url": None, "source": "fallback"}

    def start_ms_login(self) -> Dict[str, Any]:
        self._login_cancel = False
        self._login_state = {"status": "waiting_code", "uri": "", "code": "", "error": ""}

        def on_code(uri: str, code: str, _msg: str) -> None:
            self._login_state = {"status": "awaiting_user", "uri": uri, "code": code, "error": ""}
            try:
                webbrowser.open(uri)
            except Exception:
                pass

        def worker() -> None:
            try:
                self._auth.login_with_device_code(
                    on_code=on_code,
                    should_cancel=lambda: self._login_cancel,
                )
                self._login_state = {"status": "success", "uri": "", "code": "", "error": ""}
            except AuthError as exc:
                if self._login_cancel:
                    self._login_state = {"status": "cancelled", "uri": "", "code": "", "error": ""}
                else:
                    self._login_state = {"status": "error", "uri": "", "code": "", "error": str(exc)}
            except Exception as exc:
                self._login_state = {"status": "error", "uri": "", "code": "", "error": str(exc)}

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def get_ms_login_state(self) -> Dict[str, Any]:
        return dict(self._login_state)

    def cancel_ms_login(self) -> Dict[str, Any]:
        self._login_cancel = True
        self._login_state["status"] = "cancelled"
        return {"ok": True}

    def open_login_url(self, uri: str) -> Dict[str, Any]:
        if isinstance(uri, str) and uri.startswith("https://"):
            webbrowser.open(uri)
            return {"ok": True}
        return {"ok": False}

    def update_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(patch, dict):
            return {"ok": False, "error": "Ajustes inv\u00e1lidos."}
        if "max_memory_mb" in patch:
            mb = max(512, min(int(patch["max_memory_mb"]), self._max_ram_gb * 1024))
            self._settings.set("max_memory_mb", mb, auto_save=False)
        if "resolution" in patch:
            self._settings.set("resolution", str(patch["resolution"]), auto_save=False)
        if "show_snapshots" in patch:
            self._settings.set("show_snapshots", bool(patch["show_snapshots"]), auto_save=False)
        if "language" in patch:
            lang = str(patch["language"] or "auto").lower()
            if lang not in ("auto", "en", "es"):
                lang = "auto"
            self._settings.set("language", lang, auto_save=False)
        if "theme_mode" in patch:
            mode = "dark" if patch["theme_mode"] == "dark" else "acrylic"
            self._settings.set("theme_mode", mode, auto_save=False)
        if "accent_color" in patch:
            val = str(patch["accent_color"]).strip()
            if len(val) == 7 and val.startswith("#"):
                self._settings.set("accent_color", val, auto_save=False)
        if "show_skin_head" in patch:
            self._settings.set("show_skin_head", bool(patch["show_skin_head"]), auto_save=False)
        if "skin_head_size" in patch:
            try:
                sz = max(50, min(110, int(patch["skin_head_size"])))
                self._settings.set("skin_head_size", sz, auto_save=False)
            except (TypeError, ValueError):
                pass
        if "allow_modrinth_appdata" in patch:
            self._settings.set("allow_modrinth_appdata", bool(patch["allow_modrinth_appdata"]), auto_save=False)
        if "show_old_versions" in patch:
            self._settings.set("show_old_versions", bool(patch["show_old_versions"]), auto_save=False)
        self._settings.save()
        return {"ok": True, "state": self._build_state_dict()}

    def _get_ram_overrides(self) -> Dict[str, int]:
        raw = self._settings.get("profile_ram_overrides")
        out: Dict[str, int] = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(k, str):
                    try:
                        mb = int(v)
                        if mb >= 512:
                            out[k] = min(mb, self._max_ram_gb * 1024)
                    except (TypeError, ValueError):
                        pass
        return out

    def _get_profile_loaders(self) -> Dict[str, Dict[str, str]]:
        raw = self._settings.get("profile_loaders")
        out: Dict[str, Dict[str, str]] = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(k, str) and isinstance(v, dict):
                    ldr = str(v.get("loader") or "vanilla").lower()
                    if ldr not in ("vanilla", "fabric"):
                        ldr = "vanilla"
                    lver = str(v.get("loader_version") or "").strip()
                    out[k] = {"loader": ldr, "loader_version": lver}
        return out

    def _save_profile_loader(self, profile_id: str, loader: str, loader_version: str = "", *, auto_save: bool = True) -> None:
        ldr = "fabric" if str(loader).lower() == "fabric" else "vanilla"
        lver = str(loader_version or "").strip() if ldr == "fabric" else ""
        data = self._get_profile_loaders()
        data[str(profile_id)] = {"loader": ldr, "loader_version": lver}
        self._settings.set("profile_loaders", data, auto_save=auto_save)

    def _save_profile_ram(self, source: str, profile_id: str, ram_mb: Any, *, auto_save: bool = True) -> None:
        prefix = "mc" if str(source).lower() == "minecraft" else "koda"
        key = f"{prefix}:{profile_id}"
        data = self._get_ram_overrides()
        if ram_mb is None or ram_mb == "" or ram_mb is False:
            data.pop(key, None)
        else:
            mb = max(512, min(int(ram_mb), self._max_ram_gb * 1024))
            data[key] = mb
        self._settings.set("profile_ram_overrides", data, auto_save=auto_save)

    def _get_favorite_profiles(self) -> Dict[str, str]:
        raw = self._settings.get("favorite_profiles")
        out = {"minecraft": "", "koda": ""}
        if isinstance(raw, dict):
            for k in ("minecraft", "koda"):
                v = raw.get(k)
                if isinstance(v, str):
                    out[k] = v.strip()
        return out

    def _get_recent_profiles(self) -> Dict[str, List[str]]:
        raw = self._settings.get("recent_profiles")
        out: Dict[str, List[str]] = {"minecraft": [], "koda": []}
        if isinstance(raw, dict):
            for k in ("minecraft", "koda"):
                vals = raw.get(k)
                if isinstance(vals, list):
                    seen: List[str] = []
                    for item in vals:
                        s = str(item or "").strip()
                        if s and s not in seen:
                            seen.append(s)
                        if len(seen) >= 3:
                            break
                    out[k] = seen
        return out

    def _record_recent_profile(self, source: str, profile_id: str, *, auto_save: bool = True) -> None:
        src = "minecraft" if str(source).lower() == "minecraft" else "koda"
        pid = str(profile_id or "").strip()
        if not pid:
            return
        data = self._get_recent_profiles()
        cur = [x for x in data.get(src, []) if x != pid]
        cur.insert(0, pid)
        data[src] = cur[:3]
        self._settings.set("recent_profiles", data, auto_save=auto_save)

    def set_favorite_profile(self, source: str, profile_id: str = "") -> Dict[str, Any]:
        src = "minecraft" if str(source).lower() == "minecraft" else "koda"
        pid = str(profile_id or "").strip()
        if pid:
            if src == "minecraft":
                if self._find_mc_profile(pid) is None:
                    return {"ok": False, "error": "No se encontr\u00f3 el perfil de .minecraft."}
            else:
                profs = self._pm.get_profiles() if not self._pm.load_error else []
                if not any(str(p.get("id") or "") == pid for p in profs):
                    return {"ok": False, "error": "No se encontr\u00f3 la instancia de KodaLauncher."}
        favs = self._get_favorite_profiles()
        favs[src] = pid
        self._settings.set("favorite_profiles", favs, auto_save=True)
        return {"ok": True, "state": self._build_state_dict()}

    def record_recent_profile(self, source: str, profile_id: str) -> Dict[str, Any]:
        src = "minecraft" if str(source).lower() == "minecraft" else "koda"
        pid = str(profile_id or "").strip()
        if not pid:
            return {"ok": False, "error": "Perfil inv\u00e1lido."}
        self._record_recent_profile(src, pid, auto_save=True)
        return {"ok": True, "state": self._build_state_dict()}

    def get_fabric_game_versions(self) -> Dict[str, Any]:
        if not hasattr(self, "_fabric_games_cache"):
            self._fabric_games_cache = None
        now = time.time()
        if self._fabric_games_cache and (now - self._fabric_games_cache[0]) < 1800:
            return {"ok": True, "versions": self._fabric_games_cache[1]}
        try:
            vers = fetch_fabric_game_versions()
            self._fabric_games_cache = (now, vers)
            return {"ok": True, "versions": vers}
        except Exception as exc:
            return {"ok": False, "versions": [], "error": str(exc)}

    def _validate_fabric_game_version(self, mc_version: str) -> Optional[str]:
        res = self.get_fabric_game_versions()
        if res.get("ok") and res.get("versions"):
            if mc_version not in res["versions"]:
                return f"Fabric no est\u00e1 disponible para Minecraft {mc_version}."
        return None

    def get_fabric_loaders(self, mc_version: str) -> Dict[str, Any]:
        if not hasattr(self, "_fabric_cache"):
            self._fabric_cache = {}
        ver = str(mc_version or "").strip()
        if not ver:
            return {"ok": True, "mc_version": ver, "loaders": []}
        now = time.time()
        cached = self._fabric_cache.get(ver)
        if cached and (now - cached[0]) < 1800:
            return {"ok": True, "mc_version": ver, "loaders": cached[1]}
        try:
            loaders = fetch_fabric_loaders(ver)
            self._fabric_cache[ver] = (now, loaders)
            return {"ok": True, "mc_version": ver, "loaders": loaders}
        except Exception as exc:
            return {"ok": False, "mc_version": ver, "loaders": [], "error": str(exc)}

    def set_profile_ram(self, source: str, profile_id: str, ram_mb: Any = None) -> Dict[str, Any]:
        try:
            self._save_profile_ram(source, str(profile_id), ram_mb, auto_save=True)
            return {"ok": True, "state": self._build_state_dict()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def create_koda_instance(
        self,
        name: str,
        version_id: str,
        loader: str = "vanilla",
        loader_version: str = "",
        ram_mb: Any = None,
    ) -> Dict[str, Any]:
        vid = str(version_id or "").strip()
        if not vid:
            return {"ok": False, "error": "Selecciona una versi\u00f3n de Minecraft."}
        ldr = "fabric" if str(loader).lower() == "fabric" else "vanilla"
        lver = str(loader_version or "").strip()
        if ldr == "fabric" and not lver:
            return {"ok": False, "error": "Selecciona una versi\u00f3n de Fabric Loader."}
        if ldr == "fabric":
            f_err = self._validate_fabric_game_version(vid)
            if f_err:
                return {"ok": False, "error": f_err}
        prof, err = self._pm.create_profile(str(name or ""))
        if err or not prof:
            return {"ok": False, "error": err or "No se pudo crear la instancia."}
        pid = str(prof["id"])
        self._pm.select_profile(pid)
        self._settings.set_version_for_profile(pid, vid)
        self._save_profile_loader(pid, ldr, lver, auto_save=False)
        if ram_mb is not None and ram_mb != "":
            self._save_profile_ram("koda", pid, ram_mb, auto_save=False)
        self._settings.save()
        if prof.get("instance_dir"):
            (Path(prof["instance_dir"]) / "mods").mkdir(parents=True, exist_ok=True)
        return {"ok": True, "state": self._build_state_dict()}

    def update_koda_instance(
        self,
        profile_id: str,
        name: str,
        version_id: str,
        loader: str = "vanilla",
        loader_version: str = "",
        ram_mb: Any = None,
    ) -> Dict[str, Any]:
        pid = str(profile_id or "").strip()
        cur = self._pm.get_profile(pid)
        if not cur:
            return {"ok": False, "error": "No se encontr\u00f3 el perfil."}
        new_name = str(name or "").strip()
        if not new_name:
            return {"ok": False, "error": "El nombre no puede estar vac\u00edo."}
        if new_name != cur.get("name"):
            ok, err = self._pm.update_profile_name(pid, new_name)
            if not ok:
                return {"ok": False, "error": err or "No se pudo renombrar el perfil."}
        vid = str(version_id or "").strip()
        if not vid:
            return {"ok": False, "error": "Selecciona una versi\u00f3n de Minecraft."}
        ldr = "fabric" if str(loader).lower() == "fabric" else "vanilla"
        lver = str(loader_version or "").strip()
        if ldr == "fabric" and not lver:
            return {"ok": False, "error": "Selecciona una versi\u00f3n de Fabric Loader."}
        if ldr == "fabric":
            f_err = self._validate_fabric_game_version(vid)
            if f_err:
                return {"ok": False, "error": f_err}
        self._settings.set_version_for_profile(pid, vid)
        self._save_profile_loader(pid, ldr, lver, auto_save=False)
        self._save_profile_ram("koda", pid, ram_mb, auto_save=False)
        self._settings.save()
        return {"ok": True, "state": self._build_state_dict()}

    def open_active_mods_folder(self) -> Dict[str, Any]:
        has_mc = bool(self._mc_scan and self._mc_scan.exists and self._mc_scan.profiles)
        src = str(self._settings.get("profile_source") or "minecraft")
        if src == "minecraft" and not has_mc:
            src = "koda"
        if src == "minecraft":
            if not bool(self._settings.get("allow_modrinth_appdata", False)):
                return {"ok": False, "error": "Modrinth est\u00e1 bloqueado para .minecraft en Configuraci\u00f3n."}
            prof = self._find_mc_profile(str(self._settings.get("last_mc_profile_id") or ""))
            if prof is None:
                return {"ok": False, "error": "No hay perfil seleccionado."}
            target = Path(prof.game_dir) / "mods"
        else:
            sel = None if self._pm.load_error else self._pm.get_selected_profile()
            if sel and sel.get("instance_dir"):
                target = Path(sel["instance_dir"]) / "mods"
            else:
                vid = self._settings.get_version_for_profile(sel.get("id") if sel else None)
                target = self._runtime_root / "instances" / vid / "mods"
        target.mkdir(parents=True, exist_ok=True)
        return {"ok": _open_path_in_os(target)}

    def _resolve_profile_game_dir(self, source: str, profile_id: str) -> tuple[Optional[Path], Optional[str]]:
        src = str(source or "koda").lower()
        pid = str(profile_id or "").strip()
        if src == "minecraft":
            prof = self._find_mc_profile(pid)
            if prof is None:
                return None, "No se encontr\u00f3 el perfil en .minecraft."
            return Path(prof.game_dir), None
        sel = self._pm.get_profile(pid) if (pid and not self._pm.load_error) else None
        if not sel:
            return None, "No se encontr\u00f3 la instancia en KodaLauncher."
        if sel.get("instance_dir"):
            return Path(sel["instance_dir"]), None
        vid = self._settings.get_version_for_profile(sel.get("id"))
        return self._runtime_root / "instances" / vid, None

    def inspect_instance_content(self, source: str, profile_id: str) -> Dict[str, Any]:
        src = str(source or "koda").lower()
        if src == "minecraft" and not bool(self._settings.get("allow_modrinth_appdata", False)):
            return {"ok": True, "locked": True, "summary": None}
        g_dir, err = self._resolve_profile_game_dir(src, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "No se pudo resolver la carpeta."}
        return {"ok": True, "locked": False, "summary": scan_instance_content_summary(g_dir)}

    def open_instance_subfolder(self, source: str, profile_id: str, subfolder: str = "") -> Dict[str, Any]:
        sub = str(subfolder or "").strip().lower()
        if sub not in ("", "mods", "resourcepacks", "shaderpacks", "saves"):
            return {"ok": False, "error": "Subcarpeta no permitida."}
        src = str(source or "koda").lower()
        if src == "minecraft" and sub != "" and not bool(self._settings.get("allow_modrinth_appdata", False)):
            return {"ok": False, "error": "Modrinth est\u00e1 bloqueado para .minecraft en Configuraci\u00f3n."}
        g_dir, err = self._resolve_profile_game_dir(src, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "No se pudo resolver la carpeta."}
        target = (g_dir / sub) if sub else g_dir
        target.mkdir(parents=True, exist_ok=True)
        return {"ok": _open_path_in_os(target)}

    def get_modpack_filters(self) -> Dict[str, Any]:
        if not hasattr(self, "_mp_filters_cache"):
            self._mp_filters_cache = None
        now = time.time()
        if self._mp_filters_cache and (now - self._mp_filters_cache[0]) < 1800:
            return {"ok": True, **self._mp_filters_cache[1]}
        try:
            data = fetch_modpack_filters()
            self._mp_filters_cache = (now, data)
            return {"ok": True, **data}
        except ModrinthError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"Error cargando filtros: {exc}"}

    def search_modpacks(
        self,
        query: str = "",
        version: str = "",
        loader: str = "",
        category: str = "",
        sort: str = "downloads",
        limit: int = 20,
        offset: int = 0,
    ) -> Dict[str, Any]:
        if not hasattr(self, "_mp_search_cache"):
            self._mp_search_cache = {}
        key = (
            str(query or "").strip().lower(),
            str(version or "").strip(),
            str(loader or "").strip().lower(),
            str(category or "").strip().lower(),
            str(sort or "downloads"),
            int(limit or 20),
            int(offset or 0),
        )
        now = time.time()
        cached = self._mp_search_cache.get(key)
        if cached and (now - cached[0]) < 120:
            return {"ok": True, **cached[1]}
        try:
            data = search_modpacks(
                query=query,
                version=version,
                loader=loader,
                category=category,
                sort=sort,
                limit=limit,
                offset=offset,
            )
            if len(self._mp_search_cache) > 40:
                self._mp_search_cache.clear()
            self._mp_search_cache[key] = (now, data)
            return {"ok": True, **data}
        except ModrinthError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"Error buscando modpacks: {exc}"}

    def get_modpack_detail(self, project_id: str, version: str = "", loader: str = "") -> Dict[str, Any]:
        try:
            data = get_project_detail(project_id, version=version, loader=loader)
            return {"ok": True, **data}
        except ModrinthError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            return {"ok": False, "error": f"Error cargando modpack: {exc}"}

    def open_modrinth_url(self, url: str) -> Dict[str, Any]:
        safe = str(url or "").strip()
        if not safe.startswith("https://modrinth.com/"):
            return {"ok": False, "error": "URL no permitida."}
        try:
            return {"ok": bool(webbrowser.open(safe))}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _get_mc_root_dir(self) -> Path:
        import os
        for attr in ("_mc_dir", "_mc_root", "_appdata_mc", "_minecraft_dir"):
            val = getattr(self, attr, None)
            if val:
                return Path(val)
        for obj_attr in ("_mc", "_mc_scan", "_mc_scanner"):
            obj = getattr(self, obj_attr, None)
            if obj is not None:
                for p_attr in ("minecraft_dir", "mc_dir", "root", "base_dir", "path"):
                    pv = getattr(obj, p_attr, None)
                    if pv:
                        return Path(pv)
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / ".minecraft"
        return Path.home() / "AppData" / "Roaming" / ".minecraft"

    def get_mc_folder_status(self) -> Dict[str, Any]:
        import json as _json
        mc_dir = self._get_mc_root_dir()
        exists = mc_dir.is_dir()
        has_versions = (mc_dir / "versions").is_dir() if exists else False
        lp = mc_dir / "launcher_profiles.json"
        has_lp = lp.is_file() if exists else False
        profiles_count = 0
        lp_corrupt = False
        if has_lp:
            try:
                data = _json.loads(lp.read_text(encoding="utf-8"))
                profs = data.get("profiles") if isinstance(data, dict) else None
                if isinstance(profs, dict):
                    profiles_count = len(profs)
            except Exception:
                lp_corrupt = True
        return {
            "ok": True,
            "path": str(mc_dir),
            "exists": exists,
            "has_versions": has_versions,
            "has_launcher_profiles": has_lp,
            "profiles_count": profiles_count,
            "lp_corrupt": lp_corrupt,
        }

    def open_mc_root_folder(self) -> Dict[str, Any]:
        mc_dir = self._get_mc_root_dir()
        target = mc_dir if mc_dir.is_dir() else mc_dir.parent
        target.mkdir(parents=True, exist_ok=True)
        return {"ok": _open_path_in_os(target)}

    def init_minecraft_dir(self) -> Dict[str, Any]:
        import json as _json
        from datetime import datetime, timezone

        mc_dir = self._get_mc_root_dir()
        created_folder = not mc_dir.is_dir()
        created_profiles = False
        try:
            mc_dir.mkdir(parents=True, exist_ok=True)
            for sub in ("versions", "saves", "resourcepacks"):
                (mc_dir / sub).mkdir(parents=True, exist_ok=True)

            lp = mc_dir / "launcher_profiles.json"
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            default_profile = {
                "created": now_iso,
                "icon": "Grass",
                "lastUsed": now_iso,
                "lastVersionId": "latest-release",
                "name": "\u00daltima versi\u00f3n",
                "type": "latest-release",
            }
            if not lp.exists():
                payload = {
                    "profiles": {"latest-release": default_profile},
                    "settings": {
                        "crashAssistance": False,
                        "enableAdvanced": False,
                        "enableAnalytics": False,
                        "enableHistorical": False,
                        "enableReleases": True,
                        "enableSnapshots": False,
                        "keepLauncherOpen": False,
                        "profileSorting": "ByLastPlayed",
                        "showGameLog": False,
                        "showMenu": False,
                        "soundOn": False,
                    },
                    "version": 3,
                }
                lp.write_text(_json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
                created_profiles = True
            else:
                try:
                    data = _json.loads(lp.read_text(encoding="utf-8"))
                except Exception:
                    return {
                        "ok": False,
                        "error": "launcher_profiles.json existe pero est\u00e1 da\u00f1ado. Ren\u00f3mbralo o haz copia antes de inicializar.",
                    }
                if not isinstance(data, dict):
                    return {
                        "ok": False,
                        "error": "launcher_profiles.json tiene un formato inesperado.",
                    }
                profs = data.get("profiles")
                if not isinstance(profs, dict) or len(profs) == 0:
                    bak = mc_dir / "launcher_profiles.json.bak"
                    if not bak.exists():
                        bak.write_bytes(lp.read_bytes())
                    data["profiles"] = {"latest-release": default_profile}
                    data.setdefault("settings", {})
                    data.setdefault("version", 3)
                    lp.write_text(_json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
                    created_profiles = True
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo crear .minecraft: {exc}"}

        scan_res = self.rescan_minecraft()
        status = self.get_mc_folder_status()
        if isinstance(scan_res, dict):
            return {
                **scan_res,
                "created_folder": created_folder,
                "created_profiles": created_profiles,
                "path": str(mc_dir),
                "mc_status": status,
            }
        return {
            "ok": True,
            "created_folder": created_folder,
            "created_profiles": created_profiles,
            "path": str(mc_dir),
            "mc_status": status,
        }

    def scan_javas(self) -> Dict[str, Any]:
        rts = discover_javas()
        return {
            "ok": True,
            "javas": [
                {
                    "major": r.major,
                    "version_str": r.version_str,
                    "is_64bit": bool(r.is_64bit),
                    "component": r.component or "",
                    "source": r.source or "",
                    "path": str(r.path),
                }
                for r in rts
            ],
        }

    def open_folder(self, kind: str, profile_id: Optional[str] = None) -> Dict[str, Any]:
        target: Optional[Path] = None
        if kind == "mc":
            target = self._mc_scan.mc_dir if self._mc_scan else None
        elif kind == "mc_profile":
            p = self._find_mc_profile(profile_id)
            target = p.game_dir if p else None
        elif kind == "koda_profile" and profile_id and not self._pm.load_error:
            p = self._pm.get_profile(profile_id)
            if p and p.get("instance_dir"):
                target = Path(p["instance_dir"])
                target.mkdir(parents=True, exist_ok=True)
        elif kind == "active":
            src = str(self._settings.get("profile_source") or "minecraft")
            if src == "minecraft" and self._mc_scan and self._mc_scan.exists and self._mc_scan.profiles:
                p = self._find_mc_profile(str(self._settings.get("last_mc_profile_id") or ""))
                target = p.game_dir if p else self._mc_scan.mc_dir
            else:
                sel = None if self._pm.load_error else self._pm.get_selected_profile()
                if sel and sel.get("instance_dir"):
                    target = Path(sel["instance_dir"])
                else:
                    vid = self._settings.get_version_for_profile(None)
                    target = self._runtime_root / "instances" / vid
                target.mkdir(parents=True, exist_ok=True)
        if target is None:
            return {"ok": False}
        return {"ok": _open_path_in_os(target)}

    def stop_game(self) -> Dict[str, Any]:
        with self._lock:
            proc = self._proc
        if proc is None or proc.poll() is not None:
            return {"ok": True}

        def stopper() -> None:
            self._append_log("[Koda] Deteniendo proceso del juego...")
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            except Exception:
                pass

        threading.Thread(target=stopper, daemon=True).start()
        return {"ok": True}

    def launch_active(self) -> Dict[str, Any]:
        with self._lock:
            if self._launch["busy"] or self._launch["running"]:
                return {"ok": False, "error": "Ya hay un lanzamiento en curso."}

        active_acc = self._auth.get_active_account()
        if active_acc is None:
            msg = "Inicia sesi\u00f3n con tu cuenta Microsoft en Configuraci\u00f3n antes de jugar."
            self._set_status(msg, error=True)
            return {"ok": False, "error": msg}

        has_mc = bool(self._mc_scan and self._mc_scan.exists and self._mc_scan.profiles)
        src = str(self._settings.get("profile_source") or "minecraft")
        if src == "minecraft" and not has_mc:
            src = "koda"

        global_ram_mb = max(512, int(self._settings.get("max_memory_mb") or 4096))
        ram_overrides = self._get_ram_overrides()
        ram_is_custom = False
        ram_mb = global_ram_mb
        koda_loader = "vanilla"
        koda_loader_ver = ""
        res_tuple = _parse_resolution(str(self._settings.get("resolution") or "1280x720"))

        if src == "minecraft":
            prof = self._find_mc_profile(str(self._settings.get("last_mc_profile_id") or ""))
            if prof is None:
                return {"ok": False, "error": "No hay perfil seleccionado en .minecraft."}
            if prof.status in ("missing_version", "missing_parent"):
                self._set_status(prof.notes, error=True)
                return {"ok": False, "error": prof.notes}
            display_name = prof.name
            rkey = f"mc:{prof.raw_id}"
            if rkey in ram_overrides:
                ram_mb = ram_overrides[rkey]
                ram_is_custom = True
        else:
            sel = None if self._pm.load_error else self._pm.get_selected_profile()
            sel_id = sel.get("id") if sel else None
            vid = self._settings.get_version_for_profile(sel_id)
            prof = None
            display_name = sel.get("name") if sel else vid
            if sel_id:
                rkey = f"koda:{sel_id}"
                if rkey in ram_overrides:
                    ram_mb = ram_overrides[rkey]
                    ram_is_custom = True
                lcfg = self._get_profile_loaders().get(str(sel_id))
                if lcfg:
                    koda_loader = lcfg.get("loader", "vanilla")
                    koda_loader_ver = lcfg.get("loader_version", "")

        with self._lock:
            self._log_lines = []
            self._launch["busy"] = True
            self._launch["running"] = False
            self._launch["pid"] = None
            self._launch["status_error"] = False
            self._launch["status"] = f"Preparando {display_name}..."
            self._launch["active_version"] = prof.version_id if prof else vid

        def worker() -> None:
            t0 = time.time()
            try:
                valid_acc = self._auth.ensure_valid_session(active_acc.uuid)
                auth_kwargs = self._auth.to_launch_kwargs(valid_acc)
                self._append_log(f"[Koda] Sesi\u00f3n Microsoft verificada: {valid_acc.username}")
                ram_tag = "RAM perfil" if ram_is_custom else "RAM global"
                self._append_log(f"[Koda] Perfil: {display_name} | {ram_tag}: {ram_mb} MB")

                if prof is not None and prof.status not in ("dynamic", "downloadable"):
                    plan = prepare_external_command(
                        prof,
                        self._mc_scan.mc_dir,
                        runtime_root=self._runtime_root,
                        max_memory_mb=ram_mb,
                        resolution=res_tuple,
                        **auth_kwargs,
                    )
                    safe_ver = prof.version_id.replace("/", "_")
                else:
                    if prof is not None and prof.status == "downloadable":
                        target_vid = prof.version_id
                        target_dir = prof.game_dir
                        self._append_log(f"[Koda] Descargando/verificando Vanilla {target_vid} para .minecraft...")
                    elif prof is not None and prof.status == "dynamic":
                        req = urllib.request.Request(MOJANG_MANIFEST_URL, headers={"User-Agent": f"KodaLauncher/{APP_VERSION}"})
                        with urllib.request.urlopen(req, timeout=15) as resp:
                            mdata = json.loads(resp.read().decode("utf-8"))
                        key = "snapshot" if prof.profile_type == "latest-snapshot" or prof.version_id == "latest-snapshot" else "release"
                        target_vid = mdata.get("latest", {}).get(key)
                        if not target_vid:
                            raise LaunchError(f"No se encontr\u00f3 latest.{key} en Mojang.")
                        target_dir = prof.game_dir
                    else:
                        sel_inner = None if self._pm.load_error else self._pm.get_selected_profile()
                        target_vid = self._settings.get_version_for_profile(sel_inner.get("id") if sel_inner else None)
                        target_dir = Path(sel_inner["instance_dir"]) if (sel_inner and sel_inner.get("instance_dir")) else None

                    if prof is None and koda_loader == "fabric" and koda_loader_ver:
                        self._append_log(f"[Koda] Preparando Fabric {koda_loader_ver} sobre {target_vid}...")
                        plan = prepare_fabric_command(
                            target_vid,
                            koda_loader_ver,
                            runtime_root=self._runtime_root,
                            game_dir=target_dir,
                            max_memory_mb=ram_mb,
                            resolution=res_tuple,
                            **auth_kwargs,
                        )
                        safe_ver = plan.version_id.replace("/", "_")
                    else:
                        target_rt_root = (
                            self._mc_scan.mc_dir
                            if (prof is not None and self._mc_scan and self._mc_scan.mc_dir)
                            else self._runtime_root
                        )
                        plan = prepare_and_build_command(
                            target_vid,
                            runtime_root=target_rt_root,
                            game_dir=target_dir,
                            max_memory_mb=ram_mb,
                            resolution=res_tuple,
                            **auth_kwargs,
                        )
                        safe_ver = target_vid.replace("/", "_")
                        if prof is not None and prof.status == "downloadable":
                            try:
                                _mc_root = self._mc_scan.mc_dir if (self._mc_scan and self._mc_scan.mc_dir) else None
                                self._mc_scan = scan_minecraft_dir(_mc_root) if _mc_root else scan_minecraft_dir()
                                with self._lock:
                                    self._mc_scan_seq = getattr(self, "_mc_scan_seq", 0) + 1
                                self._append_log("[Koda] Perfil .minecraft actualizado en disco.")
                            except Exception as _re_exc:
                                self._append_log(f"[Koda] Aviso re-escaneo: {_re_exc}")


                dt = time.time() - t0
                bits = "64-bit" if plan.java_runtime.is_64bit else "32-bit"
                jinfo = f"Java {plan.java_runtime.major} ({plan.java_runtime.version_str}) [{bits}]"
                self._append_log(f"[Koda] Listo en {dt:.1f}s | {jinfo} | CP={plan.classpath_count}")

                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                log_path = self._runtime_root / "logs" / f"web_{safe_ver}_{stamp}.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)

                with open(log_path, "w", encoding="utf-8", errors="replace") as lf:
                    proc = subprocess.Popen(
                        plan.command,
                        cwd=str(plan.game_dir),
                        env=plan.env,
                        stdin=subprocess.DEVNULL,
                        stdout=lf,
                        stderr=subprocess.STDOUT,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    with self._lock:
                        self._proc = proc
                        self._active_game_dir = plan.game_dir
                        self._launch["busy"] = False
                        self._launch["running"] = True
                        self._launch["pid"] = proc.pid
                        self._launch["java_info"] = jinfo
                        self._launch["status"] = f"En ejecuci\u00f3n (PID {proc.pid})"
                        self._launch["status_error"] = False

                    with open(log_path, "r", encoding="utf-8", errors="replace") as rf:
                        while proc.poll() is None:
                            chunk = rf.read()
                            if chunk:
                                for line in chunk.splitlines():
                                    self._append_log(line)
                            time.sleep(0.25)
                        tail = rf.read()
                        if tail:
                            for line in tail.splitlines():
                                self._append_log(line)

                    rc = proc.returncode
                    with self._lock:
                        self._proc = None
                        self._launch["running"] = False
                        self._launch["busy"] = False
                        self._launch["pid"] = None
                        if rc == 0:
                            self._launch["status"] = "Juego cerrado."
                            self._launch["status_error"] = False
                        else:
                            self._launch["status"] = f"Juego cerr\u00f3 con c\u00f3digo {rc}."
                            self._launch["status_error"] = True
                    self._append_log(f"[Koda] Proceso finalizado (c\u00f3digo {rc}).")

            except (AuthError, LaunchError, Exception) as exc:
                msg = str(exc)
                self._append_log(f"[ERROR] {msg}")
                with self._lock:
                    self._proc = None
                    self._launch["busy"] = False
                    self._launch["running"] = False
                    self._launch["pid"] = None
                    self._launch["status"] = msg
                    self._launch["status_error"] = True

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def _load_mc_launcher_profiles(self) -> tuple[Optional[Path], Optional[Dict[str, Any]], Optional[str]]:
        import json as _json
        mc_dir = self._get_mc_root_dir()
        lp = mc_dir / "launcher_profiles.json"
        if not lp.is_file():
            return None, None, "No existe launcher_profiles.json en .minecraft."
        try:
            data = _json.loads(lp.read_text(encoding="utf-8"))
        except Exception as exc:
            return None, None, f"No se pudo leer launcher_profiles.json: {exc}"
        if not isinstance(data, dict):
            return None, None, "Formato inv\u00e1lido en launcher_profiles.json."
        if not isinstance(data.get("profiles"), dict):
            data["profiles"] = {}
        return lp, data, None

    def _save_mc_launcher_profiles(self, lp: Path, data: Dict[str, Any]) -> None:
        import json as _json
        bak = lp.with_suffix(".json.bak")
        if lp.is_file() and not bak.exists():
            bak.write_bytes(lp.read_bytes())
        lp.write_text(_json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def create_mc_profile(self, name: str, version_id: str, ram_mb: Optional[int] = None) -> Dict[str, Any]:
        import uuid as _uuid
        from datetime import datetime, timezone

        clean_name = str(name or "").strip()
        clean_ver = str(version_id or "").strip() or "latest-release"
        if not clean_name:
            return {"ok": False, "error": "Escribe un nombre para el perfil."}

        lp, data, err = self._load_mc_launcher_profiles()
        if err or lp is None or data is None:
            return {"ok": False, "error": err or "No se pudo abrir launcher_profiles.json."}

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        pid = _uuid.uuid4().hex
        entry: Dict[str, Any] = {
            "created": now_iso,
            "icon": "Grass",
            "lastUsed": now_iso,
            "lastVersionId": clean_ver,
            "name": clean_name,
            "type": "latest-release" if clean_ver == "latest-release" else ("latest-snapshot" if clean_ver == "latest-snapshot" else "custom"),
        }
        data["profiles"][pid] = entry
        try:
            self._save_mc_launcher_profiles(lp, data)
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo guardar el perfil: {exc}"}

        if ram_mb is not None:
            try:
                mb_int = int(ram_mb)
                if mb_int >= 512:
                    self._settings.set_profile_ram("minecraft", pid, mb_int)
            except Exception:
                pass

        return self.rescan_minecraft()

    def update_mc_profile(self, raw_id: str, name: str, version_id: str, ram_mb: Optional[int] = None) -> Dict[str, Any]:
        pid = str(raw_id or "").strip()
        clean_name = str(name or "").strip()
        clean_ver = str(version_id or "").strip()
        if not pid:
            return {"ok": False, "error": "Perfil inv\u00e1lido."}
        if not clean_name:
            return {"ok": False, "error": "Escribe un nombre para el perfil."}

        lp, data, err = self._load_mc_launcher_profiles()
        if err or lp is None or data is None:
            return {"ok": False, "error": err or "No se pudo abrir launcher_profiles.json."}

        if pid not in data["profiles"]:
            return {"ok": False, "error": "No se encontr\u00f3 el perfil en launcher_profiles.json."}

        entry = data["profiles"][pid]
        if not isinstance(entry, dict):
            entry = {}
            data["profiles"][pid] = entry
        entry["name"] = clean_name
        if clean_ver:
            entry["lastVersionId"] = clean_ver
            if clean_ver in ("latest-release", "latest-snapshot"):
                entry["type"] = clean_ver
            elif entry.get("type") in ("latest-release", "latest-snapshot"):
                entry["type"] = "custom"

        try:
            self._save_mc_launcher_profiles(lp, data)
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo actualizar el perfil: {exc}"}

        if ram_mb is not None:
            try:
                mb_int = int(ram_mb)
                if mb_int >= 512:
                    self._settings.set_profile_ram("minecraft", pid, mb_int)
            except Exception:
                pass

        return self.rescan_minecraft()

    def delete_mc_profile(self, raw_id: str) -> Dict[str, Any]:
        pid = str(raw_id or "").strip()
        if not pid:
            return {"ok": False, "error": "Perfil inv\u00e1lido."}

        lp, data, err = self._load_mc_launcher_profiles()
        if err or lp is None or data is None:
            return {"ok": False, "error": err or "No se pudo abrir launcher_profiles.json."}

        if pid not in data["profiles"]:
            return {"ok": False, "error": "No se encontr\u00f3 el perfil en launcher_profiles.json."}

        del data["profiles"][pid]
        try:
            self._save_mc_launcher_profiles(lp, data)
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo eliminar el perfil: {exc}"}

        return self.rescan_minecraft()

    def _collect_content_sources(self) -> Dict[str, List[Dict[str, str]]]:
        mc_list: List[Dict[str, str]] = []
        seen_mc_dirs: set[str] = set()
        if self._mc_scan and self._mc_scan.mc_dir:
            root_str = str(self._mc_scan.mc_dir.resolve())
            seen_mc_dirs.add(os.path.normcase(root_str))
            mc_list.append({"id": "__mc_root__", "label": ".minecraft (principal)", "game_dir": root_str})
            for p in (self._mc_scan.profiles or []):
                try:
                    gd = str(p.game_dir.resolve())
                except OSError:
                    gd = str(p.game_dir)
                norm = os.path.normcase(gd)
                if norm not in seen_mc_dirs:
                    seen_mc_dirs.add(norm)
                    mc_list.append({"id": p.raw_id, "label": p.name, "game_dir": gd})

        koda_list: List[Dict[str, str]] = []
        if not self._pm.load_error:
            raw_profs = []
            if hasattr(self._pm, "list_profiles"):
                try:
                    raw_profs = self._pm.list_profiles() or []
                except Exception:
                    raw_profs = []
            elif hasattr(self._pm, "profiles") and isinstance(self._pm.profiles, list):
                raw_profs = self._pm.profiles
            for p in raw_profs:
                if not isinstance(p, dict):
                    continue
                pid = str(p.get("id") or "")
                pname = str(p.get("name") or pid or "Instancia")
                pdir = str(p.get("instance_dir") or "")
                if pid:
                    koda_list.append({"id": pid, "label": pname, "game_dir": pdir})
        if not koda_list:
            vid = self._settings.get_version_for_profile(None)
            koda_list.append({
                "id": "__koda_default__",
                "label": f"Instancia {vid}",
                "game_dir": str((self._runtime_root / "instances" / vid).resolve()),
            })
        return {"minecraft": mc_list, "koda": koda_list}

    def _resolve_content_game_dir(self, source: str, profile_id: str = "") -> tuple[Optional[Path], Optional[str]]:
        src = str(source or self._settings.get("profile_source") or "minecraft").lower()
        pid = str(profile_id or "").strip()
        if src == "minecraft":
            if pid and pid != "__mc_root__":
                p = self._find_mc_profile(pid)
                if p and p.game_dir:
                    return Path(p.game_dir), None
            if self._mc_scan and self._mc_scan.mc_dir:
                return Path(self._mc_scan.mc_dir), None
            mc_dir = self._get_mc_root_dir()
            return mc_dir, None
        else:
            if not self._pm.load_error:
                prof = self._pm.get_profile(pid) if (pid and pid != "__koda_default__") else self._pm.get_selected_profile()
                if prof and prof.get("instance_dir"):
                    return Path(prof["instance_dir"]), None
            vid = self._settings.get_version_for_profile(None)
            return self._runtime_root / "instances" / vid, None

    def list_content_overview(self, source: str = "", profile_id: str = "") -> Dict[str, Any]:
        src = str(source or self._settings.get("profile_source") or "minecraft").lower()
        if src not in ("minecraft", "koda"):
            src = "minecraft"
        sources = self._collect_content_sources()
        g_dir, err = self._resolve_content_game_dir(src, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "No se pudo resolver la carpeta.", "sources": sources}

        worlds: List[Dict[str, Any]] = []
        saves_dir = g_dir / "saves"
        if saves_dir.is_dir():
            try:
                for entry in saves_dir.iterdir():
                    if not entry.is_dir() or entry.name.startswith("."):
                        continue
                    level_dat = entry / "level.dat"
                    nbt = _read_level_dat_info(level_dat) if level_dat.is_file() else {}
                    try:
                        st_dir = entry.stat()
                        created_ts = _estimate_world_created_ts(entry, st_dir)
                        dir_mtime = float(st_dir.st_mtime)
                    except OSError:
                        created_ts = 0.0
                        dir_mtime = 0.0
                    last_ms = nbt.get("last_played_ms")
                    if isinstance(last_ms, int) and last_ms > 0:
                        last_ts = last_ms / 1000.0
                    elif level_dat.is_file():
                        try:
                            last_ts = float(level_dat.stat().st_mtime)
                        except OSError:
                            last_ts = dir_mtime
                    else:
                        last_ts = dir_mtime
                    if not _is_minecraft_world_dir(entry):
                        continue
                    dp_items = _list_datapacks_detailed(entry)
                    dp_enabled = sum(1 for d in dp_items if d["enabled"])
                    worlds.append({
                        "folder": entry.name,
                        "name": str(nbt.get("level_name") or entry.name),
                        "icon_data_url": _read_world_icon_b64(entry),
                        "datapacks_count": len(dp_items),
                        "datapacks_enabled_count": dp_enabled,
                        "created_str": _fmt_ts_local(created_ts),
                        "last_played_ts": last_ts,
                        "last_played_str": _fmt_ts_local(last_ts),
                        "version_name": str(nbt.get("version_name") or ""),
                        "game_mode": _game_mode_label(nbt.get("game_type")),
                    })
            except OSError:
                pass
        worlds.sort(key=lambda w: w.get("last_played_ts", 0.0), reverse=True)

        shaders = _scan_pack_folder(g_dir / "shaderpacks")
        resourcepacks = _scan_pack_folder(g_dir / "resourcepacks")
        return {
            "ok": True,
            "source": src,
            "profile_id": profile_id,
            "game_dir": str(g_dir),
            "exists": g_dir.is_dir(),
            "sources": sources,
            "worlds": worlds,
            "shaders": shaders,
            "resourcepacks": resourcepacks,
        }

    def get_world_detail(self, source: str, profile_id: str, world_folder: str) -> Dict[str, Any]:
        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        saves_dir = g_dir / "saves"
        world_dir = _safe_child_dir(saves_dir, world_folder)
        if world_dir is None or not world_dir.is_dir():
            return {"ok": False, "not_found": True, "error": "No se encontr\u00f3 la carpeta del mundo."}

        level_dat = world_dir / "level.dat"
        nbt = _read_level_dat_info(level_dat) if level_dat.is_file() else {}
        try:
            st_dir = world_dir.stat()
            created_ts = _estimate_world_created_ts(world_dir, st_dir)
            dir_mtime = float(st_dir.st_mtime)
        except OSError:
            created_ts = 0.0
            dir_mtime = 0.0
        last_ms = nbt.get("last_played_ms")
        if isinstance(last_ms, int) and last_ms > 0:
            last_ts = last_ms / 1000.0
        elif level_dat.is_file():
            try:
                last_ts = float(level_dat.stat().st_mtime)
            except OSError:
                last_ts = dir_mtime
        else:
            last_ts = dir_mtime

        ticks = _read_world_play_ticks(world_dir)
        size_b = _dir_size_bytes(world_dir)
        dp_items = _list_datapacks_detailed(world_dir)
        dp_enabled = sum(1 for d in dp_items if d["enabled"])
        bkp_info = _list_world_backups(g_dir, world_dir.name)

        return {
            "ok": True,
            "folder": world_dir.name,
            "name": str(nbt.get("level_name") or world_dir.name),
            "icon_data_url": _read_world_icon_b64(world_dir),
            "created_str": _fmt_ts_local(created_ts),
            "last_played_str": _fmt_ts_local(last_ts),
            "play_time_ticks": ticks,
            "play_time_str": _fmt_play_time(ticks),
            "size_bytes": size_b,
            "size_str": _fmt_bytes(size_b),
            "datapacks_count": len(dp_items),
            "datapacks_enabled_count": dp_enabled,
            "datapacks": [d["filename"] for d in dp_items],
            "datapacks_items": dp_items,
            "backups_count": bkp_info["count"],
            "backups": bkp_info["items"],
            "version_name": str(nbt.get("version_name") or ""),
            "game_mode": _game_mode_label(nbt.get("game_type")),
            "world_dir": str(world_dir),
        }

    def open_content_folder(self, source: str, profile_id: str, kind: str, world_folder: str = "") -> Dict[str, Any]:
        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        k = str(kind or "").lower()
        target: Optional[Path] = None
        if k == "saves":
            target = g_dir / "saves"
            target.mkdir(parents=True, exist_ok=True)
        elif k == "shaders":
            target = g_dir / "shaderpacks"
            target.mkdir(parents=True, exist_ok=True)
        elif k == "resourcepacks":
            target = g_dir / "resourcepacks"
            target.mkdir(parents=True, exist_ok=True)
        elif k == "world":
            wd = _safe_child_dir(g_dir / "saves", world_folder)
            if wd is None or not wd.is_dir():
                return {"ok": False, "error": "El mundo no existe."}
            target = wd
        elif k == "datapacks":
            wd = _safe_child_dir(g_dir / "saves", world_folder)
            if wd is None or not wd.is_dir():
                return {"ok": False, "error": "El mundo no existe."}
            target = wd / "datapacks"
            target.mkdir(parents=True, exist_ok=True)
        elif k == "backups":
            target = g_dir / "backups"
            target.mkdir(parents=True, exist_ok=True)
        elif k == "root":
            target = g_dir
            target.mkdir(parents=True, exist_ok=True)
        else:
            return {"ok": False, "error": "Tipo de carpeta desconocido."}

        return {"ok": _open_path_in_os(target), "path": str(target)}

    def _ensure_backup_attrs(self) -> None:
        if not hasattr(self, "_backup_lock"):
            self._backup_lock = threading.Lock()
            self._backup_cancel = False
            self._backup_state = {"status": "idle", "seq": 0}

    def inspect_world_backup(self, source: str, profile_id: str, zip_name: str) -> Dict[str, Any]:
        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        zip_path = _safe_backup_zip_path(g_dir, zip_name)
        if zip_path is None or not zip_path.is_file():
            return {"ok": False, "not_found": True, "error": "No se encontr\u00f3 el archivo de respaldo."}
        info = _inspect_backup_zip_file(zip_path)
        if not info.get("ok"):
            return info
        suggested = str(info["suggested_folder"])
        saves_dir = g_dir / "saves"
        exists = (saves_dir / suggested).exists()
        return {
            "ok": True,
            "zip_name": zip_path.name,
            "suggested_folder": suggested,
            "exists": exists,
            "total_files": info["total_files"],
            "total_bytes": info["total_bytes"],
            "total_str": info["total_str"],
        }

    def delete_world_backup(self, source: str, profile_id: str, zip_name: str) -> Dict[str, Any]:
        self._ensure_backup_attrs()
        clean = str(zip_name or "").strip()
        with self._backup_lock:
            if (
                self._backup_state.get("status") == "running"
                and self._backup_state.get("op") == "restore"
                and self._backup_state.get("zip_name") == clean
            ):
                return {"ok": False, "error": "No puedes eliminar un respaldo que se est\u00e1 restaurando."}
        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        zip_path = _safe_backup_zip_path(g_dir, clean)
        if zip_path is None or not zip_path.is_file():
            return {"ok": False, "not_found": True, "error": "El archivo de respaldo ya no existe."}
        try:
            zip_path.unlink()
        except PermissionError:
            return {"ok": False, "error": "El archivo est\u00e1 en uso y no se pudo eliminar."}
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo eliminar el respaldo: {exc}"}
        return {"ok": True, "deleted": zip_path.name}

    def start_world_restore(self, source: str, profile_id: str, zip_name: str, mode: str = "restore") -> Dict[str, Any]:
        import re as _re
        import shutil as _shutil
        import zipfile as _zipfile

        self._ensure_backup_attrs()
        req_mode = str(mode or "restore").strip().lower()
        if req_mode not in ("restore", "copy", "overwrite"):
            return {"ok": False, "error": "Modo de restauraci\u00f3n no v\u00e1lido."}

        with self._backup_lock:
            if self._backup_state.get("status") == "running":
                return {"ok": False, "error": "Ya hay un respaldo o restauraci\u00f3n en curso."}

        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        zip_path = _safe_backup_zip_path(g_dir, zip_name)
        if zip_path is None or not zip_path.is_file():
            return {"ok": False, "not_found": True, "error": "No se encontr\u00f3 el archivo de respaldo."}

        info = _inspect_backup_zip_file(zip_path)
        if not info.get("ok"):
            return info

        saves_dir = g_dir / "saves"
        try:
            saves_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo acceder a saves/: {exc}"}

        suggested = str(info["suggested_folder"])
        root_parts: List[str] = list(info["root_parts"])
        total_files = int(info["total_files"])
        total_bytes = int(info["total_bytes"])

        if req_mode == "overwrite":
            target_name = suggested
        else:
            target_name = _unique_restored_folder(saves_dir, suggested) if (saves_dir / suggested).exists() else suggested

        margin = 128 * 1024 * 1024
        try:
            free_b = _shutil.disk_usage(g_dir).free
            if free_b < total_bytes + margin:
                return {
                    "ok": False,
                    "error": (
                        f"Espacio insuficiente en disco: se necesitan ~{_fmt_bytes(total_bytes + margin)} "
                        f"libres y hay {_fmt_bytes(free_b)} disponibles."
                    ),
                }
        except OSError:
            pass

        stamp_ms = int(time.time() * 1000)
        stage_dir = g_dir / f".koda_restore_tmp_{stamp_ms}"
        rollback_dir = g_dir / f".koda_restore_old_{stamp_ms}"

        with self._backup_lock:
            self._backup_cancel = False
            next_seq = int(self._backup_state.get("seq") or 0) + 1
            self._backup_state = {
                "status": "running",
                "op": "restore",
                "source": str(source or "minecraft"),
                "profile_id": str(profile_id or ""),
                "world_folder": target_name,
                "world_name": target_name,
                "zip_name": zip_path.name,
                "zip_size_str": "",
                "done_files": 0,
                "total_files": total_files,
                "done_bytes": 0,
                "total_bytes": total_bytes,
                "done_str": "0 B",
                "total_str": _fmt_bytes(total_bytes),
                "percent": 0,
                "error": "",
                "seq": next_seq,
            }

        def restore_worker() -> None:
            done_bytes = 0
            done_files = 0
            last_report = 0.0
            final_name = target_name
            try:
                stage_dir.mkdir(parents=True, exist_ok=True)
                stage_res = stage_dir.resolve()
                with _zipfile.ZipFile(zip_path, "r") as zf:
                    for zinfo in zf.infolist():
                        if zinfo.is_dir():
                            continue
                        if ((zinfo.external_attr >> 16) & 0o170000) == 0o120000:
                            continue
                        norm = zinfo.filename.replace("\\", "/")
                        if norm.startswith("/") or _re.match(r"^[A-Za-z]:", norm):
                            continue
                        raw_parts = norm.split("/")
                        if ".." in raw_parts:
                            continue
                        parts = [p for p in raw_parts if p and p != "."]
                        if not parts or parts[: len(root_parts)] != root_parts:
                            continue
                        rel_parts = parts[len(root_parts) :]
                        if not rel_parts or rel_parts[-1].lower() == "session.lock":
                            continue

                        with self._backup_lock:
                            if self._backup_cancel:
                                raise InterruptedError("Restauraci\u00f3n cancelada por el usuario.")

                        dest_fp = stage_dir.joinpath(*rel_parts)
                        try:
                            dest_fp.resolve().relative_to(stage_res)
                        except (OSError, ValueError):
                            continue
                        dest_fp.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(zinfo, "r") as rf, open(dest_fp, "wb") as wf:
                            while True:
                                chunk = rf.read(2 * 1024 * 1024)
                                if not chunk:
                                    break
                                wf.write(chunk)
                                done_bytes += len(chunk)
                                now = time.monotonic()
                                if now - last_report >= 0.12:
                                    last_report = now
                                    pct = int(min(99, (done_bytes * 100 // total_bytes) if total_bytes > 0 else 99))
                                    with self._backup_lock:
                                        if self._backup_cancel:
                                            raise InterruptedError("Restauraci\u00f3n cancelada por el usuario.")
                                        self._backup_state["done_bytes"] = done_bytes
                                        self._backup_state["done_files"] = done_files
                                        self._backup_state["done_str"] = _fmt_bytes(done_bytes)
                                        self._backup_state["percent"] = pct
                        try:
                            dt_ts = datetime(*zinfo.date_time).timestamp()
                            if dt_ts > 0:
                                os.utime(dest_fp, (dt_ts, dt_ts))
                        except Exception:
                            pass
                        done_files += 1

                if not ((stage_dir / "level.dat").is_file() or (stage_dir / "level.dat_old").is_file()):
                    raise ValueError("El mundo extra\u00eddo no contiene level.dat.")

                with self._backup_lock:
                    if self._backup_cancel:
                        raise InterruptedError("Restauraci\u00f3n cancelada por el usuario.")

                target_dir = saves_dir / final_name
                if req_mode == "overwrite":
                    if target_dir.exists():
                        target_dir.rename(rollback_dir)
                        try:
                            stage_dir.rename(target_dir)
                        except Exception:
                            if rollback_dir.exists() and not target_dir.exists():
                                rollback_dir.rename(target_dir)
                            raise
                        _shutil.rmtree(rollback_dir, ignore_errors=True)
                    else:
                        stage_dir.rename(target_dir)
                else:
                    if target_dir.exists():
                        final_name = _unique_restored_folder(saves_dir, suggested)
                        target_dir = saves_dir / final_name
                    stage_dir.rename(target_dir)

                nbt = _read_level_dat_info(target_dir / "level.dat")
                disp = str(nbt.get("level_name") or final_name)
                with self._backup_lock:
                    self._backup_state["status"] = "done"
                    self._backup_state["world_folder"] = final_name
                    self._backup_state["world_name"] = disp
                    self._backup_state["done_files"] = total_files
                    self._backup_state["done_bytes"] = total_bytes
                    self._backup_state["done_str"] = _fmt_bytes(total_bytes)
                    self._backup_state["zip_size_str"] = _fmt_bytes(total_bytes)
                    self._backup_state["percent"] = 100
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1
            except InterruptedError:
                _shutil.rmtree(stage_dir, ignore_errors=True)
                with self._backup_lock:
                    self._backup_state["status"] = "cancelled"
                    self._backup_state["error"] = "Restauraci\u00f3n cancelada."
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1
            except PermissionError:
                _shutil.rmtree(stage_dir, ignore_errors=True)
                with self._backup_lock:
                    self._backup_state["status"] = "error"
                    self._backup_state["error"] = "El mundo est\u00e1 en uso. Cierra Minecraft e int\u00e9ntalo de nuevo."
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1
            except Exception as exc:
                _shutil.rmtree(stage_dir, ignore_errors=True)
                with self._backup_lock:
                    self._backup_state["status"] = "error"
                    self._backup_state["error"] = f"Error al restaurar respaldo: {exc}"
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1

        threading.Thread(target=restore_worker, daemon=True).start()
        with self._backup_lock:
            return {"ok": True, "state": dict(self._backup_state)}

    def list_all_backups(self, source: str = "", profile_id: str = "") -> Dict[str, Any]:
        src = str(source or self._settings.get("profile_source") or "minecraft").lower()
        if src not in ("minecraft", "koda"):
            src = "minecraft"
        g_dir, err = self._resolve_content_game_dir(src, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "No se pudo resolver la carpeta."}
        backups_dir = g_dir / "backups"
        items = []
        if backups_dir.is_dir():
            try:
                rows = []
                for p in backups_dir.iterdir():
                    if not p.is_file() or p.suffix.lower() != ".zip":
                        continue
                    try:
                        st = p.stat()
                        rows.append((st.st_mtime, {
                            "name": p.name,
                            "size_bytes": st.st_size,
                            "size_str": _fmt_bytes(st.st_size),
                            "created_str": _fmt_ts_local(st.st_mtime),
                        }))
                    except OSError:
                        continue
                rows.sort(key=lambda x: x[0], reverse=True)
                items = [x[1] for x in rows]
            except OSError:
                items = []
        return {
            "ok": True,
            "source": src,
            "game_dir": str(g_dir),
            "backups_dir": str(backups_dir),
            "count": len(items),
            "items": items,
        }

    def poll_world_backup(self) -> Dict[str, Any]:
        self._ensure_backup_attrs()
        with self._backup_lock:
            return dict(self._backup_state)

    def cancel_world_backup(self) -> Dict[str, Any]:
        self._ensure_backup_attrs()
        with self._backup_lock:
            if self._backup_state.get("status") == "running":
                self._backup_cancel = True
                return {"ok": True}
        return {"ok": False}

    def start_world_backup(self, source: str, profile_id: str, world_folder: str) -> Dict[str, Any]:
        import shutil as _shutil
        import zipfile as _zipfile

        self._ensure_backup_attrs()
        with self._backup_lock:
            if self._backup_state.get("status") == "running":
                return {"ok": False, "error": "Ya hay un respaldo en curso."}

        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        world_dir = _safe_child_dir(g_dir / "saves", world_folder)
        if world_dir is None or not world_dir.is_dir():
            return {"ok": False, "not_found": True, "error": "No se encontr\u00f3 la carpeta del mundo."}

        backups_dir = g_dir / "backups"
        try:
            backups_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo crear la carpeta backups/: {exc}"}

        files_to_zip: List[tuple[Path, str, int]] = []
        total_bytes = 0
        try:
            for root, _dirs, files in os.walk(world_dir, followlinks=False):
                root_p = Path(root)
                for fname in files:
                    if fname.lower() == "session.lock":
                        continue
                    fp = root_p / fname
                    try:
                        if fp.is_symlink() or not fp.is_file():
                            continue
                        sz = fp.stat().st_size
                        rel = fp.relative_to(world_dir).as_posix()
                        files_to_zip.append((fp, f"{world_dir.name}/{rel}", sz))
                        total_bytes += sz
                    except OSError:
                        continue
        except OSError as exc:
            return {"ok": False, "error": f"Error leyendo archivos del mundo: {exc}"}

        if not files_to_zip:
            return {"ok": False, "error": "La carpeta del mundo no contiene archivos para respaldar."}

        margin = 128 * 1024 * 1024
        try:
            free_b = _shutil.disk_usage(backups_dir).free
            if free_b < total_bytes + margin:
                return {
                    "ok": False,
                    "error": (
                        f"Espacio insuficiente en disco: se necesitan ~{_fmt_bytes(total_bytes + margin)} "
                        f"libres y hay {_fmt_bytes(free_b)} disponibles."
                    ),
                }
        except OSError:
            pass

        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        zip_name = f"{_sanitize_backup_prefix(world_dir.name)}_{stamp}.zip"
        dest_zip = backups_dir / zip_name
        tmp_zip = backups_dir / (zip_name + ".tmp")

        nbt = _read_level_dat_info(world_dir / "level.dat")
        display_name = str(nbt.get("level_name") or world_dir.name)
        total_files = len(files_to_zip)

        with self._backup_lock:
            self._backup_cancel = False
            next_seq = int(self._backup_state.get("seq") or 0) + 1
            self._backup_state = {
                "status": "running",
                "op": "backup",
                "source": str(source or "minecraft"),
                "profile_id": str(profile_id or ""),
                "world_folder": world_dir.name,
                "world_name": display_name,
                "zip_name": zip_name,
                "zip_size_str": "",
                "done_files": 0,
                "total_files": total_files,
                "done_bytes": 0,
                "total_bytes": total_bytes,
                "done_str": "0 B",
                "total_str": _fmt_bytes(total_bytes),
                "percent": 0,
                "error": "",
                "seq": next_seq,
            }

        def backup_worker() -> None:
            done_bytes = 0
            done_files = 0
            last_report = 0.0
            try:
                with _zipfile.ZipFile(tmp_zip, "w", compression=_zipfile.ZIP_STORED, allowZip64=True) as zf:
                    for fp, arcname, _sz in files_to_zip:
                        with self._backup_lock:
                            if self._backup_cancel:
                                raise InterruptedError("Respaldo cancelado por el usuario.")
                        zinfo = _zipfile.ZipInfo.from_file(fp, arcname=arcname)
                        zinfo.compress_type = _zipfile.ZIP_STORED
                        with open(fp, "rb") as rf, zf.open(zinfo, "w", force_zip64=True) as wf:
                            while True:
                                chunk = rf.read(2 * 1024 * 1024)
                                if not chunk:
                                    break
                                wf.write(chunk)
                                done_bytes += len(chunk)
                                now = time.monotonic()
                                if now - last_report >= 0.12:
                                    last_report = now
                                    pct = int(min(99, (done_bytes * 100 // total_bytes) if total_bytes > 0 else 99))
                                    with self._backup_lock:
                                        if self._backup_cancel:
                                            raise InterruptedError("Respaldo cancelado por el usuario.")
                                        self._backup_state["done_bytes"] = done_bytes
                                        self._backup_state["done_files"] = done_files
                                        self._backup_state["done_str"] = _fmt_bytes(done_bytes)
                                        self._backup_state["percent"] = pct
                        done_files += 1

                tmp_zip.replace(dest_zip)
                final_sz = dest_zip.stat().st_size if dest_zip.is_file() else done_bytes
                with self._backup_lock:
                    self._backup_state["status"] = "done"
                    self._backup_state["done_files"] = total_files
                    self._backup_state["done_bytes"] = total_bytes
                    self._backup_state["done_str"] = _fmt_bytes(total_bytes)
                    self._backup_state["zip_size_str"] = _fmt_bytes(final_sz)
                    self._backup_state["percent"] = 100
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1
            except InterruptedError:
                try:
                    if tmp_zip.exists():
                        tmp_zip.unlink()
                except OSError:
                    pass
                with self._backup_lock:
                    self._backup_state["status"] = "cancelled"
                    self._backup_state["error"] = "Respaldo cancelado."
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1
            except PermissionError:
                try:
                    if tmp_zip.exists():
                        tmp_zip.unlink()
                except OSError:
                    pass
                with self._backup_lock:
                    self._backup_state["status"] = "error"
                    self._backup_state["error"] = "Un archivo del mundo est\u00e1 bloqueado. Cierra el mundo en Minecraft e int\u00e9ntalo de nuevo."
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1
            except Exception as exc:
                try:
                    if tmp_zip.exists():
                        tmp_zip.unlink()
                except OSError:
                    pass
                with self._backup_lock:
                    self._backup_state["status"] = "error"
                    self._backup_state["error"] = f"Error al crear respaldo: {exc}"
                    self._backup_state["seq"] = int(self._backup_state.get("seq") or 0) + 1

        threading.Thread(target=backup_worker, daemon=True, name="koda-world-backup").start()
        return {"ok": True, "state": self.poll_world_backup()}

    def toggle_datapack(
        self,
        source: str,
        profile_id: str,
        world_folder: str,
        filename: str,
        enabled: bool,
    ) -> Dict[str, Any]:
        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        world_dir = _safe_child_dir(g_dir / "saves", world_folder)
        if world_dir is None or not world_dir.is_dir():
            return {"ok": False, "error": "No se encontr\u00f3 el mundo."}
        dp_dir = world_dir / "datapacks"
        if not dp_dir.is_dir():
            return {"ok": False, "error": "No existe la carpeta datapacks/."}
        src_item = _safe_child_dir(dp_dir, filename)
        if src_item is None or not src_item.exists():
            return {"ok": False, "error": "No se encontr\u00f3 el datapack."}

        cur_name = src_item.name
        is_disabled = cur_name.lower().endswith(".disabled")
        want_enabled = bool(enabled)
        if want_enabled and is_disabled:
            new_name = cur_name[:-9]
        elif (not want_enabled) and (not is_disabled):
            new_name = cur_name + ".disabled"
        else:
            return {"ok": True, "detail": self.get_world_detail(source, profile_id, world_folder)}

        dst_item = _safe_child_dir(dp_dir, new_name)
        if dst_item is None:
            return {"ok": False, "error": "Nombre de destino inv\u00e1lido."}
        if dst_item.exists():
            return {"ok": False, "error": f"Ya existe '{new_name}' en datapacks/."}
        try:
            src_item.rename(dst_item)
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo renombrar el datapack: {exc}"}

        return {"ok": True, "detail": self.get_world_detail(source, profile_id, world_folder)}

    def delete_datapack(
        self,
        source: str,
        profile_id: str,
        world_folder: str,
        filename: str,
    ) -> Dict[str, Any]:
        import shutil as _shutil

        g_dir, err = self._resolve_content_game_dir(source, profile_id)
        if err or g_dir is None:
            return {"ok": False, "error": err or "Carpeta inv\u00e1lida."}
        world_dir = _safe_child_dir(g_dir / "saves", world_folder)
        if world_dir is None or not world_dir.is_dir():
            return {"ok": False, "error": "No se encontr\u00f3 el mundo."}
        dp_dir = world_dir / "datapacks"
        if not dp_dir.is_dir():
            return {"ok": False, "error": "No existe la carpeta datapacks/."}
        target = _safe_child_dir(dp_dir, filename)
        if target is None or not target.exists():
            return {"ok": False, "error": "No se encontr\u00f3 el datapack."}
        try:
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.is_dir():
                _shutil.rmtree(target)
            else:
                return {"ok": False, "error": "Elemento no compatible."}
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo eliminar el datapack: {exc}"}

        return {"ok": True, "detail": self.get_world_detail(source, profile_id, world_folder)}
