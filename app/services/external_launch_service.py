"""
Constructor de LaunchPlan para perfiles externos de .minecraft (vanilla y modloaders con inheritsFrom).

- Solo lectura sobre versions/, libraries/, assets/ y launcher_*.json de .minecraft.
- Los nativos extraídos y cualquier JAR faltante se guardan bajo runtime_root de KodaLauncher.
- Soporta bibliotecas con downloads.artifact (Mojang), downloads.classifiers (legacy) y formato Maven (Fabric).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shlex
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from app.core.profile_manager import get_app_data_dir
from app.services.java_service import clean_java_env, discover_javas
from app.services.launch_service import LaunchError, LaunchPlan, make_offline_uuid
from app.services.minecraft_import_service import ExternalProfile


LAUNCHER_NAME = "KodaLauncher"
LAUNCHER_VERSION = "0.1.0"
_PLACEHOLDER_RE = re.compile(r"\$\{([a-zA-Z0-9_]+)\}")


def _normalize_os(target_os: str) -> str:
    low = (target_os or "").strip().lower()
    if low.startswith("win"):
        return "windows"
    if low in ("darwin", "osx", "mac", "macos"):
        return "osx"
    return "linux"


def _normalize_arch(arch: str) -> str:
    low = (arch or "").strip().lower()
    if low in ("amd64", "x86_64", "x64"):
        return "x86_64"
    if low in ("arm64", "aarch64"):
        return "arm64"
    if low in ("x86", "i386", "i686"):
        return "x86"
    return low or "x86_64"


def _arch_matches(rule_arch: str, current_arch: str) -> bool:
    r = _normalize_arch(rule_arch)
    c = _normalize_arch(current_arch)
    return r == c


def _rule_matches(
    rule: Mapping[str, Any],
    *,
    os_name: str,
    os_arch: str,
    os_version: str,
    features: Mapping[str, bool],
) -> bool:
    os_rule = rule.get("os")
    if isinstance(os_rule, dict):
        r_name = os_rule.get("name")
        if r_name and _normalize_os(str(r_name)) != os_name:
            return False
        r_arch = os_rule.get("arch")
        if r_arch and not _arch_matches(str(r_arch), os_arch):
            return False
        r_ver = os_rule.get("version")
        if r_ver:
            try:
                if not re.search(str(r_ver), os_version):
                    return False
            except re.error:
                return False

    feat_rule = rule.get("features")
    if isinstance(feat_rule, dict):
        for k, expected in feat_rule.items():
            if bool(features.get(str(k), False)) != bool(expected):
                return False

    return True


def _evaluate_rules(
    rules: Optional[Sequence[Any]],
    *,
    os_name: str,
    os_arch: str,
    os_version: str,
    features: Mapping[str, bool],
) -> bool:
    if not rules:
        return True
    allowed = False
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        if _rule_matches(rule, os_name=os_name, os_arch=os_arch, os_version=os_version, features=features):
            allowed = rule.get("action") == "allow"
    return allowed


def _substitute(token: str, placeholders: Mapping[str, str]) -> str:
    return _PLACEHOLDER_RE.sub(lambda m: placeholders.get(m.group(1), m.group(0)), token)


def _expand_arg_items(
    items: Sequence[Any],
    placeholders: Mapping[str, str],
    *,
    os_name: str,
    os_arch: str,
    os_version: str,
    features: Mapping[str, bool],
) -> List[str]:
    out: List[str] = []
    for item in items:
        if isinstance(item, str):
            out.append(_substitute(item, placeholders))
        elif isinstance(item, dict):
            if not _evaluate_rules(
                item.get("rules"),
                os_name=os_name,
                os_arch=os_arch,
                os_version=os_version,
                features=features,
            ):
                continue
            val = item.get("value")
            if isinstance(val, str):
                out.append(_substitute(val, placeholders))
            elif isinstance(val, list):
                for sub in val:
                    out.append(_substitute(str(sub), placeholders))
    return out


def _parse_maven_coord(coord: str) -> Optional[Tuple[str, str, str, str, str]]:
    """Parsea group:artifact:version[:classifier][@ext]."""
    if not coord or ":" not in coord:
        return None
    ext = "jar"
    body = coord.strip()
    if "@" in body:
        body, ext = body.split("@", 1)
    parts = body.split(":")
    if len(parts) < 3:
        return None
    group, artifact, version = parts[0], parts[1], parts[2]
    classifier = parts[3] if len(parts) >= 4 else ""
    return group, artifact, version, classifier, ext


def _maven_rel_path(coord: str) -> Optional[str]:
    parsed = _parse_maven_coord(coord)
    if parsed is None:
        return None
    group, artifact, version, classifier, ext = parsed
    group_path = group.replace(".", "/")
    fname = f"{artifact}-{version}-{classifier}.{ext}" if classifier else f"{artifact}-{version}.{ext}"
    return f"{group_path}/{artifact}/{version}/{fname}"


def _sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def _download_atomic(url: str, dest: Path, *, sha1: Optional[str] = None, timeout: float = 30.0) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": f"{LAUNCHER_NAME}/{LAUNCHER_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as out:
            for chunk in iter(lambda: resp.read(65536), b""):
                out.write(chunk)
        if sha1:
            actual = _sha1_file(tmp)
            if actual != sha1.lower():
                tmp.unlink(missing_ok=True)
                raise LaunchError(f"SHA1 inválido descargando {dest.name}: esperado {sha1}, obtenido {actual}")
        tmp.replace(dest)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        tmp.unlink(missing_ok=True)
        raise LaunchError(f"No se pudo descargar {url}: {exc}") from exc


def _extract_native_jar(jar_path: Path, natives_dir: Path, exclude_prefixes: Sequence[str]) -> int:
    extracted = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            for info in zf.infolist():
                name = info.filename.replace("\\", "/")
                if name.endswith("/") or any(name.startswith(pref) for pref in exclude_prefixes):
                    continue
                target = (natives_dir / name).resolve()
                if not str(target).startswith(str(natives_dir.resolve())):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    dst.write(src.read())
                extracted += 1
    except zipfile.BadZipFile as exc:
        raise LaunchError(f"JAR nativo corrupto: {jar_path} ({exc})") from exc
    return extracted


def _load_version_chain(versions_root: Path, version_id: str) -> List[Tuple[str, Dict[str, Any]]]:
    """Carga [hijo, padre, ...] siguiendo inheritsFrom."""
    chain: List[Tuple[str, Dict[str, Any]]] = []
    visited: set[str] = set()
    cur_id: Optional[str] = version_id

    while cur_id:
        if cur_id in visited:
            raise LaunchError(f"Herencia circular detectada en JSON de versión: {cur_id}")
        if len(chain) >= 8:
            raise LaunchError(f"Cadena inheritsFrom demasiado profunda para '{version_id}'.")
        visited.add(cur_id)

        vjson = versions_root / cur_id / f"{cur_id}.json"
        if not vjson.is_file():
            raise LaunchError(f"No existe el JSON requerido: {vjson}")
        try:
            data = json.loads(vjson.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError) as exc:
            raise LaunchError(f"No se pudo leer {vjson}: {exc}") from exc
        if not isinstance(data, dict):
            raise LaunchError(f"Formato JSON inválido en {vjson}")

        chain.append((cur_id, data))
        parent = data.get("inheritsFrom")
        cur_id = parent.strip() if isinstance(parent, str) and parent.strip() else None

    return chain


def _merge_libraries(chain: Sequence[Tuple[str, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Combina librerías dando prioridad al hijo (modloader) sobre el padre (vanilla)
    según coordenada Maven (group, artifact, classifier).
    """
    merged: List[Dict[str, Any]] = []
    seen_main: set[Tuple[str, str, str]] = set()
    seen_raw_names: set[str] = set()

    for _, node in chain:
        libs = node.get("libraries")
        if not isinstance(libs, list):
            continue
        for lib in libs:
            if not isinstance(lib, dict):
                continue
            name = str(lib.get("name") or "").strip()
            downloads = lib.get("downloads") if isinstance(lib.get("downloads"), dict) else {}
            has_classifiers = bool(downloads.get("classifiers") or lib.get("natives"))
            has_artifact = ("artifact" in downloads) or (not has_classifiers)

            if name and has_artifact:
                parsed = _parse_maven_coord(name)
                if parsed is not None:
                    key = (parsed[0], parsed[1], parsed[3])
                    if key in seen_main:
                        if has_classifiers:
                            # Conservar únicamente los clasificadores/nativos del padre
                            clone = {k: v for k, v in lib.items() if k != "downloads"}
                            if downloads.get("classifiers"):
                                clone["downloads"] = {"classifiers": downloads["classifiers"]}
                            merged.append(clone)
                        continue
                    seen_main.add(key)
                elif name in seen_raw_names:
                    continue
                else:
                    seen_raw_names.add(name)

            merged.append(lib)
    return merged


def _select_java(required_major: int, custom_java_dir: Optional[str] = None):
    runtimes = discover_javas()
    if custom_java_dir:
        cand = Path(custom_java_dir)
        if cand.is_dir():
            for exe in ("javaw.exe", "java.exe"):
                if (cand / "bin" / exe).is_file():
                    cand = cand / "bin" / exe
                    break
                if (cand / exe).is_file():
                    cand = cand / exe
                    break
        if cand.is_file():
            for rt in runtimes:
                try:
                    if rt.path.resolve() == cand.resolve():
                        return rt
                except OSError:
                    pass

    if not runtimes:
        raise LaunchError("No se encontró ningún runtime Java instalado en el equipo.")

    # Preferir 64-bit
    pool = [r for r in runtimes if r.is_64bit] or list(runtimes)

    exact = [r for r in pool if r.major == required_major]
    if exact:
        exact.sort(key=lambda r: (0 if "mojang" in (r.source or "").lower() or "runtime" in (r.source or "").lower() else 1, -len(r.version_str or "")))
        return exact[0]

    if required_major <= 8:
        raise LaunchError(f"Esta versión requiere Java 8 (64-bit), pero no se encontró ninguno disponible.")

    newer = sorted((r for r in pool if r.major > required_major), key=lambda r: r.major)
    if newer:
        return newer[0]

    avail = ", ".join(sorted({str(r.major) for r in pool}))
    raise LaunchError(f"Esta versión requiere Java {required_major}+. Detectados: {avail}.")


def _strip_heap_flags(raw_args: str) -> List[str]:
    """Filtra -Xmx/-Xms de javaArgs del perfil para respetar la RAM seleccionada en KodaLauncher."""
    try:
        tokens = shlex.split(raw_args, posix=False)
    except ValueError:
        return []
    return [t for t in tokens if not re.match(r"^-Xm[xs]\d+[kKmMgG]?$", t)]


def prepare_external_command(
    profile: ExternalProfile,
    mc_dir: Path | str,
    *,
    username: str = "KodaPlayer",
    user_uuid: Optional[str] = None,
    access_token: str = "0",
    user_type: Optional[str] = None,
    client_id: str = "0",
    xuid: str = "0",
    runtime_root: Optional[Path | str] = None,
    max_memory_mb: int = 4096,
    resolution: Optional[Tuple[int, int]] = None,
    allow_download: bool = True,
    target_os: str = "windows",
    target_arch: str = "x86_64",
    timeout: float = 30.0,
) -> LaunchPlan:
    """Construye el LaunchPlan para un perfil existente en .minecraft (solo lectura sobre .minecraft)."""
    if max_memory_mb < 512:
        raise LaunchError("max_memory_mb debe ser al menos 512 MB.")

    mc_root = Path(mc_dir)
    rt_root = Path(runtime_root) if runtime_root else (get_app_data_dir() / "runtime")
    versions_root = mc_root / "versions"
    mc_libs_root = mc_root / "libraries"
    rt_libs_root = rt_root / "libraries"
    assets_root = mc_root / "assets"
    natives_dir = rt_root / "natives" / f"ext_{profile.version_id}"
    game_dir = Path(profile.game_dir)

    if not mc_root.is_dir():
        raise LaunchError(f"No existe la carpeta .minecraft: {mc_root}")

    if profile.status == "missing_version":
        raise LaunchError(
            f"Falta la versión '{profile.version_id}' en .minecraft/versions/. "
            f"Usa otro perfil instalado o reinstala esa versión."
        )
    if profile.status == "missing_parent":
        raise LaunchError(f"Falta la versión base '{profile.inherits_from}' requerida por '{profile.version_id}'.")

    chain = _load_version_chain(versions_root, profile.version_id)
    # Metadatos efectivos (hijo tiene prioridad)
    main_class = next((str(n["mainClass"]) for _, n in chain if n.get("mainClass")), "")
    if not main_class:
        raise LaunchError(f"El perfil '{profile.version_id}' no define mainClass.")
    version_type = next((str(n["type"]) for _, n in chain if n.get("type")), "release")
    asset_index = next((n["assetIndex"] for _, n in chain if isinstance(n.get("assetIndex"), dict)), {})
    asset_index_id = str(asset_index.get("id") or next((n["assets"] for _, n in chain if n.get("assets")), chain[-1][0]))

    java_ver_dict = next((n["javaVersion"] for _, n in chain if isinstance(n.get("javaVersion"), dict) and n["javaVersion"].get("majorVersion")), None)
    required_java_major = int(java_ver_dict["majorVersion"]) if java_ver_dict else 8

    # Client JAR: buscar el primer nodo con downloads.client o .jar existente
    client_dl = next(
        (n["downloads"]["client"] for _, n in chain if isinstance(n.get("downloads"), dict) and isinstance(n["downloads"].get("client"), dict)),
        None,
    )
    client_jar: Optional[Path] = None
    jar_owner_id = chain[-1][0]
    for vid, n in chain:
        has_dl = isinstance(n.get("downloads"), dict) and isinstance(n["downloads"].get("client"), dict)
        cand_jar = versions_root / vid / f"{vid}.jar"
        if has_dl and cand_jar.is_file():
            client_jar = cand_jar
            jar_owner_id = vid
            break
    if client_jar is None:
        # Fallback: cualquier jar en la cadena (preferencia al padre)
        for vid, _ in reversed(chain):
            cand_jar = versions_root / vid / f"{vid}.jar"
            if cand_jar.is_file() and cand_jar.stat().st_size > 0:
                client_jar = cand_jar
                jar_owner_id = vid
                break
    if client_jar is None:
        rt_jar = rt_root / "versions" / jar_owner_id / f"{jar_owner_id}.jar"
        if rt_jar.is_file():
            client_jar = rt_jar
        elif allow_download and client_dl and client_dl.get("url"):
            _download_atomic(client_dl["url"], rt_jar, sha1=client_dl.get("sha1"), timeout=timeout)
            client_jar = rt_jar
        else:
            raise LaunchError(f"No se encontró el archivo cliente {jar_owner_id}.jar en .minecraft/versions/.")

    # Preparar directorios propios de KodaLauncher para nativos
    natives_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("java", "jna", "lwjgl", "netty"):
        (natives_dir / sub).mkdir(parents=True, exist_ok=True)
    game_dir.mkdir(parents=True, exist_ok=True)

    os_name = _normalize_os(target_os)
    os_arch = _normalize_arch(target_arch)
    os_version = platform.version() if os_name == "windows" else platform.release()
    arch_bits = "64" if os_arch in ("x86_64", "arm64") else "32"
    no_features: Dict[str, bool] = {}

    merged_libs = _merge_libraries(chain)
    classpath_entries: List[str] = []
    seen_cp: set[str] = set()
    extracted_natives = 0

    for lib in merged_libs:
        if not _evaluate_rules(lib.get("rules"), os_name=os_name, os_arch=os_arch, os_version=os_version, features=no_features):
            continue

        downloads = lib.get("downloads") if isinstance(lib.get("downloads"), dict) else {}
        artifact = downloads.get("artifact") if isinstance(downloads.get("artifact"), dict) else None
        lib_name = str(lib.get("name") or "")

        # 1. JAR de biblioteca (artifact o Maven)
        has_classifiers = bool(downloads.get("classifiers") or lib.get("natives"))
        if artifact is not None or not has_classifiers:
            rel_path = str(artifact.get("path")) if (artifact and artifact.get("path")) else _maven_rel_path(lib_name)
            if rel_path:
                rel_norm = rel_path.replace("\\", "/")
                mc_jar = mc_libs_root / rel_norm
                rt_jar = rt_libs_root / rel_norm
                chosen: Optional[Path] = None
                if mc_jar.is_file():
                    chosen = mc_jar
                elif rt_jar.is_file():
                    chosen = rt_jar
                elif allow_download:
                    dl_url = None
                    dl_sha1 = None
                    if artifact and artifact.get("url"):
                        dl_url = str(artifact["url"])
                        dl_sha1 = artifact.get("sha1")
                    elif lib.get("url"):
                        dl_url = str(lib["url"]).rstrip("/") + "/" + rel_norm
                        dl_sha1 = lib.get("sha1")
                    if dl_url:
                        _download_atomic(dl_url, rt_jar, sha1=dl_sha1, timeout=timeout)
                        chosen = rt_jar
                if chosen is None:
                    raise LaunchError(f"Falta biblioteca requerida en disco: {mc_jar}")
                norm_str = os.path.normcase(str(chosen.resolve()))
                if norm_str not in seen_cp:
                    seen_cp.add(norm_str)
                    classpath_entries.append(str(chosen.resolve()))

        # 2. Clasificadores nativos legacy (ej. 1.12.2 y anteriores)
        natives_map = lib.get("natives")
        classifiers = downloads.get("classifiers")
        if isinstance(natives_map, dict) and isinstance(classifiers, dict):
            cls_key = natives_map.get(os_name)
            if isinstance(cls_key, str):
                cls_key = cls_key.replace("${arch}", arch_bits)
                nat_art = classifiers.get(cls_key)
                if isinstance(nat_art, dict) and nat_art.get("path"):
                    nrel = str(nat_art["path"]).replace("\\", "/")
                    n_mc = mc_libs_root / nrel
                    n_rt = rt_libs_root / nrel
                    nat_chosen: Optional[Path] = None
                    if n_mc.is_file():
                        nat_chosen = n_mc
                    elif n_rt.is_file():
                        nat_chosen = n_rt
                    elif allow_download and nat_art.get("url"):
                        _download_atomic(str(nat_art["url"]), n_rt, sha1=nat_art.get("sha1"), timeout=timeout)
                        nat_chosen = n_rt
                    if nat_chosen is None:
                        raise LaunchError(f"Falta jar nativo requerido en disco: {n_mc}")
                    excludes: Tuple[str, ...] = ("META-INF/",)
                    ex_cfg = lib.get("extract")
                    if isinstance(ex_cfg, dict) and isinstance(ex_cfg.get("exclude"), list):
                        excludes = tuple(str(x) for x in ex_cfg["exclude"])
                    extracted_natives += _extract_native_jar(nat_chosen, natives_dir, excludes)

    # Añadir JAR del cliente al final
    c_norm = os.path.normcase(str(client_jar.resolve()))
    if c_norm not in seen_cp:
        classpath_entries.append(str(client_jar.resolve()))
    classpath = os.pathsep.join(classpath_entries)

    # Selección de Java
    java_rt = _select_java(required_java_major, custom_java_dir=profile.java_dir)

    # Argumentos (moderno si algún nodo del chain trae arguments.game/jvm)
    is_modern = any(isinstance(n.get("arguments"), dict) and (n["arguments"].get("game") or n["arguments"].get("jvm")) for _, n in chain)
    resolved_uuid = user_uuid or make_offline_uuid(username)
    resolved_user_type = user_type or ("msa" if is_modern else "legacy")

    eff_resolution = resolution if resolution is not None else profile.resolution
    placeholders: Dict[str, str] = {
        "auth_player_name": username,
        "version_name": profile.version_id,
        "game_directory": str(game_dir.resolve()),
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
        "library_directory": str(mc_libs_root.resolve()),
        "classpath_separator": os.pathsep,
        "classpath": classpath,
    }

    # Koda legacy fix (auth_session + assets + lang)
    if "auth_session" not in placeholders:
        _k_at = str(placeholders.get("auth_access_token") or "")
        _k_au = str(placeholders.get("auth_uuid") or "")
        placeholders["auth_session"] = (
            f"token:{_k_at}:{_k_au}" if (_k_at and _k_at not in ("0", "-")) else (_k_at or "-")
        )
    try:
        from app.services.launch_service import (
            _ensure_legacy_options_lang as _k_fix_lang,
            _materialize_legacy_assets as _k_mat_assets,
        )
        _k_gdir = Path(placeholders["game_directory"])
        _k_assets = Path(placeholders["assets_root"])
        _k_idx_id = str(placeholders.get("assets_index_name") or "")
        _k_idx_path = _k_assets / "indexes" / f"{_k_idx_id}.json"
        if _k_idx_id and _k_idx_path.is_file():
            _k_ga = _k_mat_assets(_k_idx_path, _k_assets / "objects", _k_assets, _k_gdir, _k_idx_id)
            placeholders["game_assets"] = str(_k_ga.resolve())
        _k_cp = [x for x in str(placeholders.get("classpath") or "").split(os.pathsep) if x]
        if _k_cp:
            _k_jar = Path(_k_cp[-1])
            if _k_jar.suffix.lower() == ".jar" and _k_jar.is_file():
                _k_fix_lang(_k_gdir, _k_jar)
    except Exception:
        pass
    features: Dict[str, bool] = {
        "is_demo_user": False,
        "has_custom_resolution": eff_resolution is not None,
        "has_quick_plays_support": False,
        "is_quick_play_singleplayer": False,
        "is_quick_play_multiplayer": False,
        "is_quick_play_realms": False,
    }
    if eff_resolution is not None:
        placeholders["resolution_width"] = str(int(eff_resolution[0]))
        placeholders["resolution_height"] = str(int(eff_resolution[1]))

    user_jvm_flags = [f"-Xmx{int(max_memory_mb)}M"]
    if profile.java_args:
        user_jvm_flags.extend(_strip_heap_flags(profile.java_args))

    if is_modern:
        jvm_raw: List[Any] = []
        game_raw: List[Any] = []
        # Orden padre -> hijo para respetar overrides/anexos de Fabric
        for _, node in reversed(chain):
            args_dict = node.get("arguments")
            if isinstance(args_dict, dict):
                if isinstance(args_dict.get("jvm"), list):
                    jvm_raw.extend(args_dict["jvm"])
                if isinstance(args_dict.get("game"), list):
                    game_raw.extend(args_dict["game"])
        jvm_args = _expand_arg_items(jvm_raw, placeholders, os_name=os_name, os_arch=os_arch, os_version=os_version, features=features)
        game_args = _expand_arg_items(game_raw, placeholders, os_name=os_name, os_arch=os_arch, os_version=os_version, features=features)
        # Seguridad: si ningún nodo agregó -cp, añadirlo
        if "-cp" not in jvm_args and "-classpath" not in jvm_args:
            jvm_args.extend(["-cp", classpath])
        command = [str(java_rt.path)] + user_jvm_flags + jvm_args + [main_class] + game_args
    else:
        mc_args_str = next((str(n["minecraftArguments"]) for _, n in chain if n.get("minecraftArguments")), "")
        if not mc_args_str:
            raise LaunchError(f"El perfil legacy '{profile.version_id}' no define minecraftArguments.")
        legacy_tokens = shlex.split(mc_args_str, posix=True)
        game_args = [_substitute(tok, placeholders) for tok in legacy_tokens]
        jvm_args = [
            f"-Djava.library.path={natives_dir.resolve()}",
            f"-Dminecraft.launcher.brand={LAUNCHER_NAME}",
            f"-Dminecraft.launcher.version={LAUNCHER_VERSION}",
            "-cp",
            classpath,
        ]
        command = [str(java_rt.path)] + user_jvm_flags + jvm_args + [main_class] + game_args

    leftover = [tok for tok in command if _PLACEHOLDER_RE.search(tok)]
    if leftover:
        raise LaunchError(f"Quedaron placeholders sin resolver en el comando: {leftover[:5]}")

    return LaunchPlan(
        version_id=profile.version_id,
        java_runtime=java_rt,
        command=command,
        game_dir=game_dir.resolve(),
        runtime_root=rt_root.resolve(),
        natives_dir=natives_dir.resolve(),
        env=clean_java_env(),
        classpath_count=len(classpath_entries),
        extracted_natives=extracted_natives,
    )
