"""
Servicio de descubrimiento y selección de runtimes Java para KodaLauncher.

Evita depender exclusivamente del PATH (que puede apuntar a JREs de 32 bits)
y elimina _JAVA_OPTIONS del entorno al sondear/lanzar para que la memoria
configurada por el launcher no entre en conflicto con límites del sistema.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Mapping, Optional, Tuple


_VERSION_RE = re.compile(r'version\s+"([^"]+)"')


@dataclass(frozen=True)
class JavaRuntime:
    path: Path
    major: int
    version_str: str
    is_64bit: bool
    component: Optional[str] = None
    source: str = "system"

    @property
    def patch_key(self) -> Tuple[int, ...]:
        nums = [int(n) for n in re.findall(r"\d+", self.version_str)]
        return tuple(nums) if nums else (self.major,)


def clean_java_env(base_env: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    """Devuelve una copia del entorno sin _JAVA_OPTIONS (insensible a mayúsculas)."""
    src = os.environ if base_env is None else base_env
    return {k: v for k, v in src.items() if k.upper() != "_JAVA_OPTIONS"}


def _parse_major(version_str: str) -> Optional[int]:
    if not version_str:
        return None
    if version_str.startswith("1."):
        parts = version_str.split(".")
        if len(parts) >= 2 and parts[1].isdigit():
            return int(parts[1])
        return None
    m = re.match(r"(\d+)", version_str)
    return int(m.group(1)) if m else None


def _extract_component(java_exe: Path) -> Optional[str]:
    """Extrae el nombre del runtime oficial de Mojang si aplica."""
    parts = java_exe.parts
    lower_parts = [p.lower() for p in parts]
    if "runtime" in lower_parts:
        idx = lower_parts.index("runtime")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return None


def _candidate_roots() -> List[Tuple[Path, str]]:
    roots: List[Tuple[Path, str]] = []
    local_app = os.environ.get("LOCALAPPDATA", "")
    app_data = os.environ.get("APPDATA", "")
    if local_app:
        roots.append((
            Path(local_app)
            / "Packages"
            / "Microsoft.4297127D64EC6_8wekyb3d8bbwe"
            / "LocalCache"
            / "Local"
            / "runtime",
            "mojang_msstore",
        ))
    if app_data:
        roots.append((Path(app_data) / ".minecraft" / "runtime", "mojang_legacy"))

    for base in (r"C:\Program Files", r"C:\Program Files (x86)"):
        b = Path(base)
        for vendor in (
            "Java",
            "Eclipse Adoptium",
            "Microsoft",
            "BellSoft",
            "Azul",
            "Amazon Corretto",
            "Zulu",
        ):
            roots.append((b / vendor, "system"))
    return roots


def probe_java(java_exe: Path | str, source: str = "system", timeout: float = 5.0) -> Optional[JavaRuntime]:
    """Sondea un ejecutable java.exe y devuelve su metadata real o None si falla."""
    exe = Path(java_exe)
    if not exe.is_file():
        return None

    env = clean_java_env()
    try:
        proc = subprocess.run(
            [str(exe), "-version"],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None

    output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    if proc.returncode != 0:
        return None

    m = _VERSION_RE.search(output)
    if not m:
        return None
    version_str = m.group(1)
    major = _parse_major(version_str)
    if major is None:
        return None

    is_64bit = "64-bit" in output.lower() or "64-bit" in str(exe).lower()
    if not is_64bit:
        release_file = exe.parent.parent / "release"
        if release_file.is_file():
            try:
                rel_txt = release_file.read_text(encoding="utf-8", errors="ignore").lower()
                if "amd64" in rel_txt or "x86_64" in rel_txt or "aarch64" in rel_txt:
                    is_64bit = True
            except OSError:
                pass

    return JavaRuntime(
        path=exe.resolve(),
        major=major,
        version_str=version_str,
        is_64bit=is_64bit,
        component=_extract_component(exe),
        source=source,
    )


def discover_javas(extra_paths: Optional[Iterable[Path | str]] = None) -> List[JavaRuntime]:
    """Descubre y deduplica runtimes Java válidos en Windows."""
    candidates: List[Tuple[Path, str]] = []

    if extra_paths:
        for p in extra_paths:
            candidates.append((Path(p), "custom"))

    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append((Path(java_home) / "bin" / "java.exe", "java_home"))

    for root, source in _candidate_roots():
        if root.exists():
            try:
                for exe in root.rglob("java.exe"):
                    if exe.parent.name.lower() == "bin":
                        candidates.append((exe, source))
            except OSError:
                continue

    which_java = shutil.which("java")
    if which_java:
        candidates.append((Path(which_java), "path"))

    seen: set[str] = set()
    runtimes: List[JavaRuntime] = []
    for exe, source in candidates:
        try:
            key = os.path.normcase(str(exe.resolve()))
        except OSError:
            key = os.path.normcase(str(exe))
        if key in seen:
            continue
        seen.add(key)
        rt = probe_java(exe, source=source)
        if rt is not None:
            runtimes.append(rt)

    runtimes.sort(key=lambda r: (not r.is_64bit, r.major, r.patch_key), reverse=False)
    return runtimes


def select_java(
    required_major: Optional[int] = None,
    component: Optional[str] = None,
    runtimes: Optional[List[JavaRuntime]] = None,
    prefer_64bit: bool = True,
) -> Optional[JavaRuntime]:
    """
    Elige el mejor runtime Java compatible.

    Reglas:
    - Prioriza runtimes de 64 bits.
    - Si Mojang pide un 'component' concreto y coincide con major requerido, gana ese.
    - Para Java 8 exige coincidencia exacta con major 8 (evita romper LWJGL 2).
    - Para Java >= 9 prefiere exacto y, si falta, el menor major >= requerido.
    """
    pool = discover_javas() if runtimes is None else list(runtimes)
    if not pool:
        return None

    x64_pool = [r for r in pool if r.is_64bit]
    search_pool = x64_pool if (prefer_64bit and x64_pool) else pool

    if component:
        comp_matches = [
            r for r in search_pool
            if r.component and r.component.lower() == component.lower()
            and (required_major is None or r.major == required_major)
        ]
        if comp_matches:
            comp_matches.sort(key=lambda r: (r.is_64bit, r.patch_key), reverse=True)
            return comp_matches[0]

    if required_major is None:
        search_pool.sort(key=lambda r: (r.is_64bit, r.major, r.patch_key), reverse=True)
        return search_pool[0]

    exact = [r for r in search_pool if r.major == required_major]
    if exact:
        exact.sort(key=lambda r: (r.is_64bit, r.patch_key), reverse=True)
        return exact[0]

    if required_major == 8:
        # Si no hay Java 8 x64, probar 32-bit solo si no quedaba ninguno en pool inicial
        exact_any = [r for r in pool if r.major == 8]
        if exact_any:
            exact_any.sort(key=lambda r: (r.is_64bit, r.patch_key), reverse=True)
            return exact_any[0]
        return None

    higher = [r for r in search_pool if r.major > required_major]
    if higher:
        higher.sort(key=lambda r: (r.major, not r.is_64bit))
        return higher[0]

    return None
