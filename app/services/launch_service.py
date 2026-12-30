"""
Motor de preparación y lanzamiento Vanilla para KodaLauncher.

Reutiliza JavaService, VersionManifestService, VersionDetailsService y
VersionDownloadService sin alterar sus contratos existentes.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shlex
import subprocess
import uuid
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.core.profile_manager import get_app_data_dir
from app.services.java_service import JavaRuntime, clean_java_env, select_java
from app.services.version_details_service import (
    ManifestServiceError,
    VersionDetails,
    VersionDetailsService,
)
from app.services.version_download_service import (
    VersionDownloadService,
    _download_to_temp,
    _ensure_dir,
    _extract_library_downloads,
    _extract_native_download,
    _is_library_compatible,
    _verify_file,
)
from app.services.version_manifest_service import VersionManifestService


LAUNCHER_NAME = "KodaLauncher"
LAUNCHER_VERSION = "0.1.0"
_PLACEHOLDER_RE = re.compile(r"\$\{[^}]+\}")


class LaunchError(RuntimeError):
    """Error controlado al preparar o lanzar una instancia de Minecraft."""


@dataclass(frozen=True)
class LaunchPlan:
    version_id: str
    java_runtime: JavaRuntime
    command: List[str]
    game_dir: Path
    runtime_root: Path
    natives_dir: Path
    env: Dict[str, str]
    classpath_count: int
    extracted_natives: int


def make_offline_uuid(username: str) -> str:
    """Genera el UUID v3 estándar de Minecraft para sesiones offline de prueba."""
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30  # version 3
    digest[8] = (digest[8] & 0x3F) | 0x80  # RFC 4122 variant
    return uuid.UUID(bytes=bytes(digest)).hex


def _normalize_os(target_os: str) -> str:
    low = target_os.lower()
    if low in ("darwin", "mac", "macos", "osx"):
        return "osx"
    if low in ("win32", "windows"):
        return "windows"
    return "linux"


def _parse_ver_tuple(ver: str) -> Tuple[int, ...]:
    nums = [int(n) for n in re.findall(r"\d+", ver)]
    return tuple(nums) if nums else (0,)


def _arch_matches(rule_arch: str, target_arch: str) -> bool:
    ra = rule_arch.lower()
    ta = target_arch.lower()
    if ra == "x86":
        return ta in ("x86", "i386", "i686", "32")
    if ra in ("x86_64", "amd64", "x64"):
        return ta in ("x86_64", "amd64", "x64")
    if ra in ("arm64", "aarch64", "aarch_64"):
        return ta in ("arm64", "aarch64", "aarch_64")
    try:
        return re.search(ra, ta) is not None
    except re.error:
        return ra == ta


def _rule_matches(
    rule: Mapping[str, Any],
    target_os: str,
    target_arch: str,
    features: Mapping[str, bool],
    os_version: str,
) -> bool:
    os_cond = rule.get("os")
    if isinstance(os_cond, Mapping):
        req_name = os_cond.get("name")
        if isinstance(req_name, str) and _normalize_os(req_name) != _normalize_os(target_os):
            return False

        req_arch = os_cond.get("arch")
        if isinstance(req_arch, str) and not _arch_matches(req_arch, target_arch):
            return False

        req_ver = os_cond.get("version")
        if isinstance(req_ver, str):
            try:
                if re.search(req_ver, os_version) is None:
                    return False
            except re.error:
                return False

        ver_range = os_cond.get("versionRange")
        if isinstance(ver_range, Mapping):
            cur_v = _parse_ver_tuple(os_version)
            min_v = ver_range.get("min")
            max_v = ver_range.get("max")
            if isinstance(min_v, str) and cur_v < _parse_ver_tuple(min_v):
                return False
            if isinstance(max_v, str) and cur_v > _parse_ver_tuple(max_v):
                return False

    feat_cond = rule.get("features")
    if isinstance(feat_cond, Mapping):
        for key, expected in feat_cond.items():
            if bool(features.get(key, False)) != bool(expected):
                return False

    return True


def _evaluate_rules(
    rules: Any,
    target_os: str = "windows",
    target_arch: str = "x86_64",
    features: Optional[Mapping[str, bool]] = None,
    os_version: Optional[str] = None,
) -> bool:
    if not rules:
        return True
    if not isinstance(rules, list):
        return False
    feats = features or {}
    ver = os_version if os_version is not None else platform.version()
    allowed = False
    for rule in rules:
        if not isinstance(rule, Mapping):
            continue
        if _rule_matches(rule, target_os, target_arch, feats, ver):
            allowed = rule.get("action") == "allow"
    return allowed


def _substitute(token: str, placeholders: Mapping[str, str]) -> str:
    out = token
    for key, val in placeholders.items():
        marker = "${" + key + "}"
        if marker in out:
            out = out.replace(marker, val)
    return out


def _expand_arg_items(
    items: Sequence[Any],
    placeholders: Mapping[str, str],
    target_os: str,
    target_arch: str,
    features: Mapping[str, bool],
) -> List[str]:
    result: List[str] = []
    for entry in items:
        if isinstance(entry, str):
            result.append(_substitute(entry, placeholders))
        elif isinstance(entry, Mapping):
            if not _evaluate_rules(
                entry.get("rules"),
                target_os=target_os,
                target_arch=target_arch,
                features=features,
            ):
                continue
            val = entry.get("value")
            if isinstance(val, str):
                result.append(_substitute(val, placeholders))
            elif isinstance(val, list):
                for sub in val:
                    if isinstance(sub, str):
                        result.append(_substitute(sub, placeholders))
    return result


def _download_file_atomic(
    url: str,
    dest: Path,
    sha1: Optional[str] = None,
    size: Optional[int] = None,
    timeout: float = 30.0,
) -> Path:
    if dest.exists():
        if (not sha1 and size is None) or _verify_file(str(dest), sha1, size):
            return dest

    temp_path = _download_to_temp(url, timeout, str(dest.parent))
    try:
        if (sha1 or size is not None) and not _verify_file(temp_path, sha1, size):
            raise LaunchError(f"Verificación de integridad fallida al descargar {dest.name}")
        _ensure_dir(str(dest))
        os.replace(temp_path, str(dest))
    except Exception:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise
    return dest


def _extract_native_jar(jar_path: Path, natives_dir: Path, exclude_prefixes: Sequence[str]) -> int:
    """Extrae archivos nativos de un jar respetando extract.exclude y evitando zip-slip."""
    natives_resolved = natives_dir.resolve()
    extracted = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if info.is_dir() or name.endswith("/"):
                continue
            norm_name = name.replace("\\", "/")
            if any(norm_name.startswith(pref.replace("\\", "/")) for pref in exclude_prefixes):
                continue
            out_path = (natives_resolved / norm_name).resolve()
            if natives_resolved not in out_path.parents:
                continue
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(out_path, "wb") as dst:
                dst.write(src.read())
            extracted += 1
    return extracted


def _lib_safe_dir(libraries_dir: Path, lib_name: str) -> Path:
    safe_name = lib_name.replace(":", "_").replace("/", "_").replace("-", "_")
    return libraries_dir / safe_name




def _materialize_legacy_assets(
    index_path: Path,
    assets_objects_dir: Path,
    assets_root: Path,
    game_dir: Path,
    asset_index_id: str,
) -> Path:
    """Copia assets hashed a virtual/<id> o game_dir/resources para versiones <= 1.7.2."""
    try:
        idx_data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return assets_root
    if not isinstance(idx_data, dict):
        return assets_root

    objects = idx_data.get("objects")
    if not isinstance(objects, dict) or not objects:
        return assets_root

    if idx_data.get("virtual"):
        target_root = assets_root / "virtual" / asset_index_id
    elif idx_data.get("map_to_resources"):
        target_root = game_dir / "resources"
    else:
        return assets_root

    target_root.mkdir(parents=True, exist_ok=True)
    resolved_root = target_root.resolve()

    for rel_name, info in objects.items():
        if not isinstance(rel_name, str) or not isinstance(info, dict):
            continue
        obj_hash = str(info.get("hash") or "").strip().lower()
        if len(obj_hash) < 3:
            continue
        src = assets_objects_dir / obj_hash[:2] / obj_hash
        if not src.is_file():
            continue
        dest = (target_root / rel_name).resolve()
        try:
            dest.relative_to(resolved_root)
        except ValueError:
            continue
        try:
            if not dest.is_file() or dest.stat().st_size != src.stat().st_size:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
        except OSError:
            continue
    return target_root




def _ensure_legacy_options_lang(game_dir: Path, client_jar: Path) -> None:
    """Ajusta lang: en options.txt para versiones con lang/*.lang dentro del .jar (<= 1.5.2)."""
    options_path = game_dir / "options.txt"
    if not options_path.is_file() or not client_jar.is_file():
        return
    try:
        with zipfile.ZipFile(client_jar, "r") as zf:
            lang_stems = [
                Path(name).stem
                for name in zf.namelist()
                if name.startswith("lang/") and name.endswith(".lang") and "/" not in name[5:]
            ]
    except (OSError, zipfile.BadZipFile):
        return
    if not lang_stems:
        return

    available = set(lang_stems)
    lower_map = {s.lower(): s for s in lang_stems}

    try:
        lines = options_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    except OSError:
        return

    modified = False
    new_lines: List[str] = []
    for line in lines:
        if line.startswith("lang:"):
            newline = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
            cur = line[5:].rstrip("\r\n").strip()
            if cur in available:
                new_lines.append(line)
                continue
            target = lower_map.get(cur.lower())
            if target is None and "_" in cur:
                prefix = cur.split("_", 1)[0].lower()
                if prefix == "es" and "es_es" in lower_map:
                    target = lower_map["es_es"]
                else:
                    target = next((s for s in sorted(lang_stems) if s.lower().startswith(prefix + "_")), None)
            if target is None:
                target = "en_US" if "en_US" in available else lang_stems[0]
            new_lines.append(f"lang:{target}{newline}")
            modified = True
        else:
            new_lines.append(line)

    if modified:
        try:
            options_path.write_text("".join(new_lines), encoding="utf-8")
        except OSError:
            pass


def _resolve_java_for_version(
    details: VersionDetails,
    custom_java_path: Optional[Path | str] = None,
) -> JavaRuntime:
    if custom_java_path:
        from app.services.java_service import probe_java

        rt = probe_java(custom_java_path, source="custom")
        if rt is None:
            raise LaunchError(f"El ejecutable Java indicado no es válido: {custom_java_path}")
        return rt

    jv = details.javaVersion or {}
    req_major = jv.get("majorVersion") if isinstance(jv.get("majorVersion"), int) else 8
    req_comp = jv.get("component") if isinstance(jv.get("component"), str) else None
    if not jv and req_comp is None:
        req_comp = "jre-legacy"

    selected = select_java(required_major=req_major, component=req_comp)
    if selected is None:
        raise LaunchError(
            f"No se encontró un runtime Java compatible para '{details.id}' "
            f"(requiere Java {req_major}, componente={req_comp})."
        )
    return selected


def prepare_and_build_command(
    version_id: str,
    *,
    username: str = "KodaPlayer",
    user_uuid: Optional[str] = None,
    access_token: str = "0",
    user_type: Optional[str] = None,
    client_id: str = "0",
    xuid: str = "0",
    runtime_root: Optional[Path | str] = None,
    game_dir: Optional[Path | str] = None,
    max_memory_mb: int = 2048,
    resolution: Optional[Tuple[int, int]] = None,
    extra_jvm_args: Optional[Sequence[str]] = None,
    custom_java_path: Optional[Path | str] = None,
    manifest_svc: Optional[VersionManifestService] = None,
    details_svc: Optional[VersionDetailsService] = None,
    download_assets: bool = True,
    target_os: str = "windows",
    target_arch: str = "x86_64",
    timeout: float = 30.0,
) -> LaunchPlan:
    """Descarga/verifica los archivos necesarios y construye el LaunchPlan listo para ejecutar."""
    if max_memory_mb < 512:
        raise LaunchError("max_memory_mb debe ser al menos 512 MB.")

    rt_root = Path(runtime_root) if runtime_root else (get_app_data_dir() / "runtime")
    g_dir = Path(game_dir) if game_dir else (rt_root / "instances" / version_id)
    versions_dir = rt_root / "versions" / version_id
    libraries_dir = rt_root / "libraries"
    assets_root = rt_root / "assets"
    assets_indexes_dir = assets_root / "indexes"
    assets_objects_dir = assets_root / "objects"
    natives_dir = rt_root / "natives" / version_id

    for d in (g_dir, versions_dir, libraries_dir, assets_indexes_dir, assets_objects_dir, natives_dir):
        d.mkdir(parents=True, exist_ok=True)
    # Subcarpetas esperadas por versiones modernas (1.19+/26.x)
    for sub in ("java", "jna", "lwjgl", "netty"):
        (natives_dir / sub).mkdir(parents=True, exist_ok=True)

    m_svc = manifest_svc or VersionManifestService()
    d_svc = details_svc or VersionDetailsService()

    try:
        m_svc.fetch_manifest()
        v_info = m_svc.find_version(version_id)
        if v_info is None:
            raise LaunchError(f"Versión '{version_id}' no encontrada en el manifiesto de Mojang.")

        # 1. Guardar JSON completo original de Mojang
        raw_json_path = versions_dir / f"{version_id}.json"
        _download_file_atomic(v_info.url, raw_json_path, sha1=v_info.sha1, timeout=timeout)

        # 2. Metadatos parseados (legacy + moderno)
        details = d_svc.get_version_details(version_id)

        # 3. Cliente (.jar)
        client_dl = (details.downloads or {}).get("client")
        if not isinstance(client_dl, dict) or not client_dl.get("url"):
            raise LaunchError(f"Versión '{version_id}' no tiene descarga de cliente en Mojang.")
        client_jar = versions_dir / f"{version_id}.jar"
        _download_file_atomic(
            client_dl["url"],
            client_jar,
            sha1=client_dl.get("sha1"),
            size=client_dl.get("size"),
            timeout=timeout,
        )

        # 4. Índice de assets y objetos
        asset_index = details.assetIndex or {}
        asset_index_id = str(asset_index.get("id") or version_id)
        asset_index_url = asset_index.get("url")
        game_assets_dir = assets_root
        if asset_index_url:
            idx_path = assets_indexes_dir / f"{asset_index_id}.json"
            _download_file_atomic(
                asset_index_url,
                idx_path,
                sha1=asset_index.get("sha1"),
                size=asset_index.get("size"),
                timeout=timeout,
            )
            if download_assets:
                VersionDownloadService(timeout=timeout, base_dir=str(assets_objects_dir)).download_assets(
                    details, verify=True
                )
            if idx_path.is_file():
                game_assets_dir = _materialize_legacy_assets(
                    idx_path, assets_objects_dir, assets_root, g_dir, asset_index_id
                )

        # 5. Bibliotecas + nativas
        VersionDownloadService(timeout=timeout, base_dir=str(libraries_dir)).download_libraries(
            details, target_os=target_os, target_arch=target_arch, verify=True
        )
    except ManifestServiceError as exc:
        raise LaunchError(str(exc)) from exc

    # 6. Construir classpath y extraer nativas legacy
    classpath_entries: List[str] = []
    seen_cp: set[str] = set()
    extracted_natives = 0

    for lib in details.libraries:
        if not isinstance(lib, dict):
            continue
        if not _is_library_compatible(lib, target_os, target_arch):
            continue

        lib_name = lib.get("name", "")
        lib_dir = _lib_safe_dir(libraries_dir, lib_name)

        dl_info = _extract_library_downloads(lib)
        if dl_info is not None:
            jar_path = lib_dir / dl_info[1]
            if not jar_path.is_file():
                raise LaunchError(f"Falta biblioteca requerida en disco: {jar_path}")
            norm_jar = os.path.normcase(str(jar_path.resolve()))
            if norm_jar not in seen_cp:
                seen_cp.add(norm_jar)
                classpath_entries.append(str(jar_path.resolve()))

        native_info = _extract_native_download(lib, target_os, target_arch)
        if native_info is not None:
            nat_jar = lib_dir / native_info[1]
            if not nat_jar.is_file():
                raise LaunchError(f"Falta jar nativo requerido en disco: {nat_jar}")
            extract_cfg = lib.get("extract")
            excludes = ("META-INF/",)
            if isinstance(extract_cfg, dict) and isinstance(extract_cfg.get("exclude"), list):
                excludes = tuple(str(x) for x in extract_cfg["exclude"])
            extracted_natives += _extract_native_jar(nat_jar, natives_dir, excludes)

    classpath_entries.append(str(client_jar.resolve()))
    classpath = os.pathsep.join(classpath_entries)

    # 7. Selección de Java
    java_rt = _resolve_java_for_version(details, custom_java_path=custom_java_path)

    _ensure_legacy_options_lang(g_dir, client_jar)

    # 8. Placeholders y argumentos
    is_modern = isinstance(details.arguments, dict) and bool(details.arguments.get("game"))
    resolved_uuid = user_uuid or make_offline_uuid(username)
    resolved_user_type = user_type or ("msa" if is_modern else "legacy")

    if access_token and access_token not in ("0", "-"):
        auth_session = f"token:{access_token}:{resolved_uuid}"
    else:
        auth_session = access_token or "-"

    placeholders: Dict[str, str] = {
        "auth_player_name": username,
        "version_name": version_id,
        "game_directory": str(g_dir.resolve()),
        "assets_root": str(assets_root.resolve()),
        "game_assets": str(game_assets_dir.resolve()),
        "assets_index_name": asset_index_id,
        "auth_uuid": resolved_uuid,
        "auth_access_token": access_token,
        "auth_session": auth_session,
        "user_type": resolved_user_type,
        "version_type": details.type or "release",
        "user_properties": "{}",
        "clientid": client_id,
        "auth_xuid": xuid,
        "launcher_name": LAUNCHER_NAME,
        "launcher_version": LAUNCHER_VERSION,
        "natives_directory": str(natives_dir.resolve()),
        "library_directory": str(libraries_dir.resolve()),
        "classpath_separator": os.pathsep,
        "classpath": classpath,
    }

    features: Dict[str, bool] = {
        "is_demo_user": False,
        "has_custom_resolution": resolution is not None,
        "has_quick_plays_support": False,
        "is_quick_play_singleplayer": False,
        "is_quick_play_multiplayer": False,
        "is_quick_play_realms": False,
    }
    if resolution is not None:
        placeholders["resolution_width"] = str(int(resolution[0]))
        placeholders["resolution_height"] = str(int(resolution[1]))

    user_jvm_flags = [f"-Xmx{int(max_memory_mb)}M"]
    if extra_jvm_args:
        user_jvm_flags.extend(str(a) for a in extra_jvm_args)

    if is_modern:
        jvm_raw = details.arguments.get("jvm", []) if details.arguments else []
        game_raw = details.arguments.get("game", []) if details.arguments else []
        jvm_args = _expand_arg_items(jvm_raw, placeholders, target_os, target_arch, features)
        game_args = _expand_arg_items(game_raw, placeholders, target_os, target_arch, features)
        command = [str(java_rt.path)] + user_jvm_flags + jvm_args + [details.mainClass] + game_args
    else:
        legacy_tokens = shlex.split(details.minecraftArguments, posix=True)
        game_args = [_substitute(tok, placeholders) for tok in legacy_tokens]
        jvm_args = [
            f"-Djava.library.path={natives_dir.resolve()}",
            f"-Dminecraft.launcher.brand={LAUNCHER_NAME}",
            f"-Dminecraft.launcher.version={LAUNCHER_VERSION}",
            "-cp",
            classpath,
        ]
        command = [str(java_rt.path)] + user_jvm_flags + jvm_args + [details.mainClass] + game_args

    # Validar que no queden placeholders sin resolver
    leftover = [tok for tok in command if _PLACEHOLDER_RE.search(tok)]
    if leftover:
        raise LaunchError(f"Quedaron placeholders sin resolver en el comando: {leftover[:5]}")

    env = clean_java_env()
    return LaunchPlan(
        version_id=version_id,
        java_runtime=java_rt,
        command=command,
        game_dir=g_dir.resolve(),
        runtime_root=rt_root.resolve(),
        natives_dir=natives_dir.resolve(),
        env=env,
        classpath_count=len(classpath_entries),
        extracted_natives=extracted_natives,
    )


def launch_plan(
    plan: LaunchPlan,
    *,
    log_path: Optional[Path | str] = None,
) -> subprocess.Popen:
    """Ejecuta un LaunchPlan previamente validado devolviendo el proceso Popen."""
    if log_path is not None:
        lp = Path(log_path)
        lp.parent.mkdir(parents=True, exist_ok=True)
        log_file = open(lp, "w", encoding="utf-8", errors="replace")
        return subprocess.Popen(
            plan.command,
            cwd=str(plan.game_dir),
            env=plan.env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=True,
        )
    return subprocess.Popen(
        plan.command,
        cwd=str(plan.game_dir),
        env=plan.env,
    )
