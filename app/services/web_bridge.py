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
            "resolution": str(self._settings.get("resolution") or "1280x720"),
            "show_snapshots": bool(self._settings.get("show_snapshots", False)),
            "use_profile_dir": bool(self._settings.get("use_profile_dir", True)),
            "theme_mode": str(self._settings.get("theme_mode") or "acrylic"),
            "accent_color": str(self._settings.get("accent_color") or "#7c5cff"),
            "show_skin_head": bool(self._settings.get("show_skin_head", True)),
            "skin_head_size": max(50, min(110, int(self._settings.get("skin_head_size") or 74))),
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
            return out

    def clear_log(self) -> Dict[str, Any]:
        with self._lock:
            self._log_lines = []
        return {"ok": True}

    def set_profile_source(self, source: str) -> Dict[str, Any]:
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
        self._settings.save()
        return {"ok": True, "state": self._build_state_dict()}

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

        ram_mb = max(512, int(self._settings.get("max_memory_mb") or 4096))
        res_tuple = _parse_resolution(str(self._settings.get("resolution") or "1280x720"))

        if src == "minecraft":
            prof = self._find_mc_profile(str(self._settings.get("last_mc_profile_id") or ""))
            if prof is None:
                return {"ok": False, "error": "No hay perfil seleccionado en .minecraft."}
            if prof.status in ("missing_version", "missing_parent"):
                self._set_status(prof.notes, error=True)
                return {"ok": False, "error": prof.notes}
            display_name = prof.name
        else:
            sel = None if self._pm.load_error else self._pm.get_selected_profile()
            sel_id = sel.get("id") if sel else None
            vid = self._settings.get_version_for_profile(sel_id)
            prof = None
            display_name = sel.get("name") if sel else vid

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
                self._append_log(f"[Koda] Perfil: {display_name} | RAM global: {ram_mb} MB")

                if prof is not None and prof.status != "dynamic":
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
                    if prof is not None and prof.status == "dynamic":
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

                    plan = prepare_and_build_command(
                        target_vid,
                        runtime_root=self._runtime_root,
                        game_dir=target_dir,
                        max_memory_mb=ram_mb,
                        resolution=res_tuple,
                        **auth_kwargs,
                    )
                    safe_ver = target_vid.replace("/", "_")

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