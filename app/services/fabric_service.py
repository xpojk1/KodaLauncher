"""Soporte de listado y lanzamiento de Fabric Loader para instancias de KodaLauncher."""

from __future__ import annotations

import json
import os
import platform
import re
import shlex
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.profile_manager import get_app_data_dir
from app.services.external_launch_service import (
    _download_atomic,
    _evaluate_rules,
    _expand_arg_items,
    _extract_native_jar,
    _load_version_chain,
    _maven_rel_path,
    _merge_libraries,
    _normalize_arch,
    _normalize_os,
    _select_java,
)
from app.services import launch_service as _ls
from app.services.launch_service import (
    LaunchError,
    LaunchPlan,
    make_offline_uuid,
    prepare_and_build_command,
)

FABRIC_META_BASE = "https://meta.fabricmc.net/v2"
LAUNCHER_NAME = getattr(_ls, "LAUNCHER_NAME", "KodaLauncher")
LAUNCHER_VERSION = getattr(_ls, "LAUNCHER_VERSION", "0.1.0")
_PLACEHOLDER_RE = re.compile(r"\$\{[A-Za-z0-9_]+\}")


def _clean_env() -> Dict[str, str]:
    try:
        from app.services.java_service import clean_java_env

        return clean_java_env()
    except Exception:
        fn = getattr(_ls, "clean_java_env", None)
        if callable(fn):
            return fn()
        return dict(os.environ)


def fetch_fabric_game_versions(*, timeout: float = 12.0) -> List[str]:
    """Consulta en Fabric Meta la lista de versiones de Minecraft compatibles con Fabric."""
    url = f"{FABRIC_META_BASE}/versions/game"
    req = urllib.request.Request(url, headers={"User-Agent": f"KodaLauncher/{LAUNCHER_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return []
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise LaunchError(f"No se pudo consultar las versiones compatibles con Fabric: {exc}") from exc

    if not isinstance(data, list):
        return []

    out: List[str] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        ver = str(item.get("version") or "").strip()
        if ver and ver not in seen:
            seen.add(ver)
            out.append(ver)
    return out


def fetch_fabric_loaders(mc_version: str, *, timeout: float = 12.0) -> List[Dict[str, Any]]:
    """Consulta en Fabric Meta las versiones de loader compatibles con mc_version."""
    ver = str(mc_version or "").strip()
    if not ver:
        return []
    url = f"{FABRIC_META_BASE}/versions/loader/{urllib.request.quote(ver, safe='')}"
    req = urllib.request.Request(url, headers={"User-Agent": f"KodaLauncher/{LAUNCHER_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return []
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 404):
            return []
        raise LaunchError(f"Error consultando Fabric Meta (HTTP {exc.code}).") from exc
    except Exception as exc:
        raise LaunchError(f"No se pudo conectar con Fabric Meta: {exc}") from exc

    if not isinstance(data, list):
        return []

    out: List[Dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        loader = item.get("loader")
        if not isinstance(loader, dict):
            continue
        lver = str(loader.get("version") or "").strip()
        if not lver:
            continue
        out.append({"version": lver, "stable": bool(loader.get("stable", False))})
    return out


def _ensure_fabric_profile_json(
    versions_root: Path,
    mc_version: str,
    loader_version: str,
    *,
    timeout: float = 20.0,
) -> str:
    """Descarga/verifica el JSON del perfil Fabric en runtime/versions/ y devuelve su id."""
    expected_id = f"fabric-loader-{loader_version}-{mc_version}"
    expected_path = versions_root / expected_id / f"{expected_id}.json"
    if expected_path.is_file():
        try:
            cached = json.loads(expected_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("id") and cached.get("mainClass"):
                return str(cached["id"])
        except Exception:
            pass

    url = (
        f"{FABRIC_META_BASE}/versions/loader/"
        f"{urllib.request.quote(mc_version, safe='')}/"
        f"{urllib.request.quote(loader_version, safe='')}/profile/json"
    )
    req = urllib.request.Request(url, headers={"User-Agent": f"KodaLauncher/{LAUNCHER_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_bytes = resp.read()
    except Exception as exc:
        raise LaunchError(f"No se pudo descargar el perfil Fabric {loader_version} para {mc_version}: {exc}") from exc

    try:
        profile_data = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise LaunchError(f"JSON inv\u00e1lido desde Fabric Meta para {mc_version} / {loader_version}.") from exc

    if not isinstance(profile_data, dict) or not profile_data.get("mainClass"):
        raise LaunchError("El perfil devuelto por Fabric Meta no contiene mainClass.")

    ver_id = str(profile_data.get("id") or expected_id)
    if not profile_data.get("inheritsFrom"):
        profile_data["inheritsFrom"] = mc_version

    dest_dir = versions_root / ver_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{ver_id}.json"
    tmp_path = dest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(profile_data, indent=2), encoding="utf-8")
    os.replace(tmp_path, dest_path)
    return ver_id


def _resolve_native_classifier(
    lib: Dict[str, Any],
    norm_os: str,
    norm_arch: str,
) -> Optional[Dict[str, Any]]:
    natives = lib.get("natives")
    if not isinstance(natives, dict):
        return None
    tmpl = natives.get(norm_os)
    if not tmpl:
        return None
    arch_bits = "32" if norm_arch == "x86" else "64"
    key = str(tmpl).replace("${arch}", arch_bits)
    downloads = lib.get("downloads")
    if not isinstance(downloads, dict):
        return None
    classifiers = downloads.get("classifiers")
    if not isinstance(classifiers, dict):
        return None
    entry = classifiers.get(key)
    return entry if isinstance(entry, dict) else None


def prepare_fabric_command(
    mc_version: str,
    loader_version: str,
    *,
    username: str = "KodaPlayer",
    user_uuid: Optional[str] = None,
    access_token: str = "0",
    user_type: Optional[str] = None,
    client_id: str = "0",
    xuid: str = "0",
    runtime_root: Optional[Path | str] = None,
    game_dir: Optional[Path | str] = None,
    max_memory_mb: int = 4096,
    resolution: Optional[Tuple[int, int]] = None,
    extra_jvm_args: Optional[Sequence[str]] = None,
    download_assets: bool = True,
    target_os: str = "windows",
    target_arch: str = "x86_64",
    timeout: float = 30.0,
) -> LaunchPlan:
    """Asegura Minecraft base + Fabric Loader en runtime_root y construye el LaunchPlan."""
    if max_memory_mb < 512:
        raise LaunchError("max_memory_mb debe ser al menos 512 MB.")

    rt_root = Path(runtime_root) if runtime_root else (get_app_data_dir() / "runtime")
    g_dir = Path(game_dir) if game_dir else (rt_root / "instances" / f"fabric-{mc_version}")
    versions_root = rt_root / "versions"
    rt_libs_root = rt_root / "libraries"
    assets_root = rt_root / "assets"
    g_dir.mkdir(parents=True, exist_ok=True)
    versions_root.mkdir(parents=True, exist_ok=True)
    rt_libs_root.mkdir(parents=True, exist_ok=True)

    # 1. Asegurar JSON, client.jar, assets y librerias vanilla usando la logica existente
    prepare_and_build_command(
        mc_version,
        username=username,
        user_uuid=user_uuid,
        access_token=access_token,
        user_type=user_type,
        client_id=client_id,
        xuid=xuid,
        runtime_root=rt_root,
        game_dir=g_dir,
        max_memory_mb=max_memory_mb,
        resolution=resolution,
        download_assets=download_assets,
        target_os=target_os,
        target_arch=target_arch,
        timeout=timeout,
    )

    # 2. Asegurar JSON de Fabric y cargar cadena [fabric, vanilla]
    fabric_ver_id = _ensure_fabric_profile_json(
        versions_root,
        mc_version,
        loader_version,
        timeout=timeout,
    )
    chain = _load_version_chain(versions_root, fabric_ver_id)
    if len(chain) < 2:
        raise LaunchError(f"La cadena de herencia de '{fabric_ver_id}' est\u00e1 incompleta.")

    main_class = next((str(n["mainClass"]) for _, n in chain if n.get("mainClass")), "")
    if not main_class:
        raise LaunchError(f"'{fabric_ver_id}' no define mainClass.")

    client_jar = versions_root / mc_version / f"{mc_version}.jar"
    if not client_jar.is_file():
        raise LaunchError(f"Falta el cliente base de '{mc_version}' en {client_jar}.")

    natives_dir = rt_root / "natives" / fabric_ver_id
    natives_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("java", "jna", "lwjgl", "netty"):
        (natives_dir / sub).mkdir(parents=True, exist_ok=True)

    norm_os = _normalize_os(target_os)
    norm_arch = _normalize_arch(target_arch)
    os_ver = platform.version()

    features: Dict[str, bool] = {
        "is_demo_user": False,
        "has_custom_resolution": resolution is not None,
        "has_quick_plays_support": False,
        "is_quick_play_singleplayer": False,
        "is_quick_play_multiplayer": False,
        "is_quick_play_realms": False,
    }

    # 3. Resolver librerias fusionadas (Fabric + Vanilla) y nativas
    merged_libs = _merge_libraries(chain)
    classpath_entries: List[str] = []
    seen_cp: set[str] = set()
    extracted_natives = 0

    for lib in merged_libs:
        if not isinstance(lib, dict):
            continue
        if not _evaluate_rules(
            lib.get("rules"),
            os_name=norm_os,
            os_arch=norm_arch,
            os_version=os_ver,
            features=features,
        ):
            continue

        dl_obj = lib.get("downloads") if isinstance(lib.get("downloads"), dict) else {}
        art = dl_obj.get("artifact") if isinstance(dl_obj.get("artifact"), dict) else None
        if art and art.get("path") and art.get("url"):
            jar_path = rt_libs_root / str(art["path"])
            if not jar_path.is_file():
                _download_atomic(str(art["url"]), jar_path, sha1=art.get("sha1"), timeout=timeout)
            norm = os.path.normcase(str(jar_path.resolve()))
            if norm not in seen_cp:
                seen_cp.add(norm)
                classpath_entries.append(str(jar_path.resolve()))
        elif lib.get("name"):
            rel = _maven_rel_path(str(lib["name"]))
            if rel:
                jar_path = rt_libs_root / rel
                if not jar_path.is_file():
                    base_url = str(lib.get("url") or "https://libraries.minecraft.net/")
                    if not base_url.endswith("/"):
                        base_url += "/"
                    _download_atomic(base_url + rel, jar_path, sha1=lib.get("sha1"), timeout=timeout)
                norm = os.path.normcase(str(jar_path.resolve()))
                if norm not in seen_cp:
                    seen_cp.add(norm)
                    classpath_entries.append(str(jar_path.resolve()))

        nat_entry = _resolve_native_classifier(lib, norm_os, norm_arch)
        if nat_entry and nat_entry.get("path") and nat_entry.get("url"):
            nat_path = rt_libs_root / str(nat_entry["path"])
            if not nat_path.is_file():
                _download_atomic(str(nat_entry["url"]), nat_path, sha1=nat_entry.get("sha1"), timeout=timeout)
            extract_cfg = lib.get("extract")
            excludes = ("META-INF/",)
            if isinstance(extract_cfg, dict) and isinstance(extract_cfg.get("exclude"), list):
                excludes = tuple(str(x) for x in extract_cfg["exclude"])
            extracted_natives += _extract_native_jar(nat_path, natives_dir, excludes)

    classpath_entries.append(str(client_jar.resolve()))
    classpath = os.pathsep.join(classpath_entries)

    # 4. Seleccion de Java desde cadena
    java_major = next(
        (
            int(n["javaVersion"]["majorVersion"])
            for _, n in chain
            if isinstance(n.get("javaVersion"), dict) and n["javaVersion"].get("majorVersion")
        ),
        8,
    )
    java_rt = _select_java(java_major, custom_java_dir=None)

    # 5. Argumentos modernos o legacy (padre -> hijo)
    asset_index = next((n["assetIndex"] for _, n in chain if isinstance(n.get("assetIndex"), dict)), {})
    asset_index_id = str(asset_index.get("id") or mc_version)
    version_type = next((str(n["type"]) for _, n in chain if n.get("type")), "release")
    has_modern_game_args = any(
        isinstance(n.get("arguments"), dict) and bool(n["arguments"].get("game"))
        for _, n in chain
    )

    resolved_uuid = user_uuid or make_offline_uuid(username)
    resolved_user_type = user_type or ("msa" if has_modern_game_args else "legacy")

    placeholders: Dict[str, str] = {
        "auth_player_name": username,
        "version_name": fabric_ver_id,
        "game_directory": str(g_dir.resolve()),
        "assets_root": str(assets_root.resolve()),
        "game_assets": str(assets_root.resolve()),
        "assets_index_name": asset_index_id,
        "auth_uuid": resolved_uuid,
        "auth_access_token": access_token,
        "user_type": resolved_user_type,
        "version_type": version_type,
        "user_properties": "{}",
        "clientid": client_id,
        "auth_xuid": xuid,
        "launcher_name": LAUNCHER_NAME,
        "launcher_version": LAUNCHER_VERSION,
        "natives_directory": str(natives_dir.resolve()),
        "library_directory": str(rt_libs_root.resolve()),
        "classpath_separator": os.pathsep,
        "classpath": classpath,
    }
    if resolution is not None:
        placeholders["resolution_width"] = str(int(resolution[0]))
        placeholders["resolution_height"] = str(int(resolution[1]))

    user_jvm_flags = [f"-Xmx{int(max_memory_mb)}M"]
    if extra_jvm_args:
        user_jvm_flags.extend(str(a) for a in extra_jvm_args)

    jvm_args: List[str] = []
    game_args: List[str] = []
    if has_modern_game_args:
        for _, node in reversed(chain):
            args_obj = node.get("arguments")
            if not isinstance(args_obj, dict):
                continue
            if isinstance(args_obj.get("jvm"), list):
                jvm_args.extend(
                    _expand_arg_items(
                        args_obj["jvm"],
                        placeholders,
                        os_name=norm_os,
                        os_arch=norm_arch,
                        os_version=os_ver,
                        features=features,
                    )
                )
            if isinstance(args_obj.get("game"), list):
                game_args.extend(
                    _expand_arg_items(
                        args_obj["game"],
                        placeholders,
                        os_name=norm_os,
                        os_arch=norm_arch,
                        os_version=os_ver,
                        features=features,
                    )
                )
        if "-cp" not in jvm_args and "-classpath" not in jvm_args:
            jvm_args.extend(["-cp", classpath])
    else:
        legacy_raw = next((str(n["minecraftArguments"]) for _, n in chain if n.get("minecraftArguments")), "")
        if not legacy_raw:
            raise LaunchError(f"'{fabric_ver_id}' no define arguments.game ni minecraftArguments.")
        for tok in shlex.split(legacy_raw, posix=True):
            for k, v in placeholders.items():
                tok = tok.replace("${" + k + "}", v)
            game_args.append(tok)
        jvm_args = [
            f"-Djava.library.path={natives_dir.resolve()}",
            f"-Dminecraft.launcher.brand={LAUNCHER_NAME}",
            f"-Dminecraft.launcher.version={LAUNCHER_VERSION}",
            "-cp",
            classpath,
        ]
        for _, node in reversed(chain):
            args_obj = node.get("arguments")
            if isinstance(args_obj, dict) and isinstance(args_obj.get("jvm"), list):
                jvm_args.extend(
                    _expand_arg_items(
                        args_obj["jvm"],
                        placeholders,
                        os_name=norm_os,
                        os_arch=norm_arch,
                        os_version=os_ver,
                        features=features,
                    )
                )

    command = [str(java_rt.path)] + user_jvm_flags + jvm_args + [main_class] + game_args
    leftover = [tok for tok in command if _PLACEHOLDER_RE.search(tok)]
    if leftover:
        raise LaunchError(f"Quedaron placeholders sin resolver en Fabric: {leftover[:5]}")

    return LaunchPlan(
        version_id=fabric_ver_id,
        java_runtime=java_rt,
        command=command,
        game_dir=g_dir.resolve(),
        runtime_root=rt_root.resolve(),
        natives_dir=natives_dir.resolve(),
        env=_clean_env(),
        classpath_count=len(classpath_entries),
        extracted_natives=extracted_natives,
    )