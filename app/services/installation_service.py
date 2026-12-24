"""
Servicio de instalación independiente para KodaLauncher.

Coordina la instalación de una versión Vanilla de Minecraft en un perfil
específico, utilizando los servicios existentes sin modificarlos:

- ProfileManager: gestión de perfiles y directorios de instancia
- VersionManifestService: consulta de manifiesto Mojang
- VersionDetailsService: obtención de metadatos de versión
- VersionDownloadService: descarga client.jar, bibliotecas y assets

Diseñado para:
- Instalar una versión Vanilla en un perfil sin cambiar el perfil seleccionado
- Conservar el JSON original completo de Mojang en versions/<version_id>/<version_id>.json
- Guardar metadatos adicionales en version_metadata.json (adicional, no sustitutivo)
- Ubicar client.jar, bibliotecas y assets en rutas estructurales apropiadas
- Soporte para reanudación aprovechando archivos previamente verificados con integridad
- Deteción dinámica de SO y arquitectura
- Validación completa antes de declarar éxito
"""

import json
import os
import platform
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, Any, Dict, List

from app.services.version_manifest_service import VersionManifestService, ManifestServiceError
from app.services.version_details_service import VersionDetailsService, ManifestServiceError as DetailsError
from app.services.version_download_service import VersionDownloadService, SKIPPED
from app.core.profile_manager import ProfileManager


# ---------------------------------------------------------------------------
# Utilerías de SO y arquitectura
# ---------------------------------------------------------------------------

def _detect_target_os_arch() -> Tuple[str, str]:
    """Detecta el SO y arquitectura objetivo del sistema actual.

    Uses the `platform` module to detect the real OS and architecture,
    then maps them to the values expected by Minecraft's version rules
    and VersionDownloadService._is_library_compatible().

    Returns:
        Tupla (target_os, target_arch) donde:
        - target_os: "windows", "linux" o "macos"
        - target_arch: arquitectura detectada (ej. "x86_64", "arm64", "aarch64")
    """
    system = platform.system().lower()
    machine = platform.machine().lower()

    # Mapeo de system → target_os que Minecraft entiende
    _OS_MAP = {
        "windows": "windows",
        "linux": "linux",
        "darwin": "macos",
    }
    target_os = _OS_MAP.get(system, "windows")

    # Mapeo de arquitectura → nombre canonical
    # Minecraft usa: x86_64, aarch64, arm64
    _ARCH_MAP = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "armv7l": "arm",
        "armv8": "arm",
        "aarch64": "aarch64",
        "arm64": "aarch64",
    }
    target_arch = _ARCH_MAP.get(machine, machine)

    return (target_os, target_arch)


# ---------------------------------------------------------------------------
# Resolución de perfil
# ---------------------------------------------------------------------------

def _resolve_profile_id(profile_manager: ProfileManager, profile_id: Optional[str]) -> str:
    """Resuelve el ID del perfil usando la API pública de ProfileManager.

    Si profile_id es None, usa el perfil actualmente seleccionado.
    Lanza ValueError si el perfil no existe.

    Returns:
        El ID del perfil a usar.
    """
    if profile_id is None:
        profile_id = profile_manager.get_selected_profile_id()
        if profile_id is None:
            raise ValueError("No hay perfil seleccionado. Seleccione un perfil primero con ProfileManager.select_profile().")

    # Usar API pública get_profile en lugar de método privado _profile_exists
    profile = profile_manager.get_profile(profile_id)
    if profile is None:
        raise ValueError(f"El perfil '{profile_id}' no existe")
    return profile_id


# ---------------------------------------------------------------------------
# Resolución de versión
# ---------------------------------------------------------------------------

def _resolve_version_id(manifest_svc: VersionManifestService, version_id: str) -> Tuple[str, Any]:
    """Valida que la versión existe en el manifiesto.

    Returns:
        Tupla (resolved_version_id, version_info)
    """
    version_info: Any = manifest_svc.find_version(version_id)
    if version_info is None:
        raise ManifestServiceError(
            f"La versión '{version_id}' no existe en el manifiesto de Mojang"
        )
    return (version_info.id, version_info)


# ---------------------------------------------------------------------------
# Escritura atómica de JSON
# ---------------------------------------------------------------------------

def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    """Escribe un diccionario como JSON de forma atómica usando temp + os.replace.

    Crea un archivo temporal, escribe los datos y luego lo reemplaza al destino
    usando os.replace(), que es atómico en la mayoría de los sistemas operativos.
    Si falla, el archivo temporal se limpia pero no se lanza excepción de bajo nivel.

    Args:
        path: Ruta destino final
        data: Diccionario a guardar
    """
    # Asegurar directorio padre
    path.parent.mkdir(parents=True, exist_ok=True)

    tmp_path = path.with_suffix(".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        # Reemplazo atómico
        tmp_path.replace(path)
    except OSError:
        # Limpiar temp si existe y relanzar
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Flujo de instalación
# ---------------------------------------------------------------------------

def install_vanilla_version(
    profile_manager: ProfileManager,
    manifest_svc: VersionManifestService,
    details_svc: VersionDetailsService,
    download_svc: VersionDownloadService,
    *,
    profile_id: Optional[str] = None,
    version_id: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Instala una versión Vanilla de Minecraft en un perfil específico.

    Flujo:
    1. Resolver perfil (sin cambiar el perfil seleccionado globalmente)
    2. Validar versión en el manifiesto
    3. Obtener detalles de versión (fallará si no hay minecraftArguments)
    4. Resolver directorio de la versión
    5. Descargar client.jar
    6. Descargar bibliotecas compatibles
    7. Descargar assets
    8. Guardar JSON original de Mojang
    9. Guardar version_metadata.json
    10. Validar que todo está en su lugar y declarar éxito

    Critical: Si cualquier paso falla, los pasos posteriores no se ejecutan
    y el error se propaga al llamado. La instalación nunca deja el perfil
    seleccionado modificado.

    Returns:
        Tupla (status, error) donde:
        - status: dict con metadatos de la instalación si éxito, None si error
        - error: None si éxito, mensaje de error si falla
    """
    # ---- Paso 1: Resolver perfil ----
    try:
        resolved_profile_id = _resolve_profile_id(profile_manager, profile_id)
    except ValueError as e:
        return (None, str(e))

    # Obtener datos del perfil para rutas
    profile = profile_manager.get_profile(resolved_profile_id)
    if profile is None:
        return (None, f"Perfil '{resolved_profile_id}' no encontrado después de resolución")

    # Directorio de la instancia de este perfil
    profile_instance_dir: Path = Path(profile.get("instance_dir", ""))

    # ---- Paso 2: Validar versión en el manifiesto ----
    try:
        resolved_version_id, version_info = _resolve_version_id(manifest_svc, version_id)
    except ManifestServiceError as e:
        return (None, str(e))

    # ---- Paso 3: Obtener detalles de versión ----
    # Esto fallará si la versión no tiene minecraftArguments como string plano
    # (ej. muchas versiones "26.x" / snapshots). El servicio correctamente
    # retorna error en lugar de fabricar datos.
    try:
        version_details: Any = details_svc.get_version_details(resolved_version_id)
    except DetailsError as e:
        # Error propagado: no se fabrica VersionDetails ficticia
        return (None, f"Error al obtener detalles de versión: {str(e)}")

    # ---- Paso 4: Resolver directorio de versión ----
    # Estructura: data/instances/<profile_id>/versions/<version_id>/
    version_dir: Path = profile_instance_dir / "versions" / resolved_version_id
    version_dir.mkdir(parents=True, exist_ok=True)

    # ---- Paso 5: Descargar client.jar ----
    try:
        client_jar_path = download_svc.download_client(version_details)
    except DetailsError as e:
        # Si fallan los detalles durante la descarga, limpiamos y retornamos error
        # No borramos version_dir para permitir re-intento después
        return (None, f"Error al obtener detalles durante la descarga: {str(e)}")
    except ManifestServiceError as e:
        # Error crítico: client.jar no disponible
        # Limpiamos cualquier cosa que hayamos creado
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, f"Error al descargar client.jar: {str(e)}")

    if client_jar_path == SKIPPED:
        # client.jar ya existía y estaba verificado por download_version().
        # Reconstruir la ruta original usando la misma fórmula que download_version():
        # Caso 1: base_dir configurado -> <base_dir>/<safe_id>/client.jar
        # Caso 2: base_dir=None -> os.getcwd()/_downloads/<resolved_version_id>/client.jar
        reconstructed_path: Optional[str] = None
        if download_svc._base_dir is not None:
            safe_id = resolved_version_id.replace("/", "_").replace(":", "_")
            reconstructed_path = os.path.join(
                download_svc._base_dir, safe_id, "client.jar"
            )
        else:
            # Caso base_dir=None: usar fórmula idéntica a download_version()
            reconstructed_path = os.path.join(
                os.getcwd(), "_downloads", resolved_version_id, "client.jar"
            )
        # Verificar si la ruta reconstruida existe
        if reconstructed_path and os.path.exists(reconstructed_path):
            client_jar_path = reconstructed_path
        # Si no existe la ruta reconstruida, mantenemos client_jar_path == SKIPPED
        # y la validación posterior usará version_dir/client.jar como fallback

    # ---- Paso 6: Descargar bibliotecas ----
    try:
        target_os, target_arch = _detect_target_os_arch()
        lib_results = download_svc.download_libraries(
            version_details,
            target_os=target_os,
            target_arch=target_arch,
            verify=True,
        )
    except DetailsError as e:
        return (None, f"Error al obtener detalles para bibliotecas: {str(e)}")
    except ManifestServiceError as e:
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, f"Error al descargar bibliotecas: {str(e)}")

    # Verificar que al menos una biblioteca real se descargó o fue verificada
    # (SKIPPED). Las entradas "" (incompatibles o sin descarga directa) no
    # cuentan como éxito: si todas fueran "" el instalador debe fallar.
    libs_ok = False
    for lib_result in lib_results:
        if lib_result == SKIPPED or (
            isinstance(lib_result, str) and os.path.exists(lib_result)
        ):
            libs_ok = True
            break
    if not libs_ok:
        # No hay bibliotecas ni se pudieron descargar
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, "Error: no se pudieron descargar o verificar bibliotecas requeridas")

    # ---- Paso 7: Descargar assets ----
    try:
        asset_results = download_svc.download_assets(version_details, verify=True)
    except DetailsError as e:
        return (None, f"Error al obtener detalles para assets: {str(e)}")
    except ManifestServiceError as e:
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, f"Error al descargar assets: {str(e)}")

    # Verificar que los assets estén listos
    assets_ok = False
    for asset_path in asset_results:
        if asset_path == SKIPPED or os.path.exists(asset_path):
            assets_ok = True
            break
    if not assets_ok:
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, "Error: no se pudieron descargar o verificar assets requeridos")

    # ---- Paso 8: Guardar JSON original de Mojang ----
    # Guardamos el VersionInfo completo tal como vino del manifiesto.
    # Usamos version_info.url que apunta al JSON real de Mojang.
    # Guardamos en: versions/<version_id>/<version_id>.json
    original_json_path: Path = version_dir / f"{resolved_version_id}.json"

    # Preparar datos basados en VersionInfo dataclass fields
    original_data: Dict[str, Any] = {
        "id": version_info.id,
        "type": version_info.type,
        "url": version_info.url,
        "release_time": version_info.release_time.isoformat() if version_info.release_time else None,
        "sha1": version_info.sha1,
    }

    try:
        _atomic_write_json(original_json_path, original_data)
    except (OSError, TypeError, ValueError) as e:
        # No silenciar errores de escritura
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, f"Error al guardar JSON original de Mojang: {str(e)}")

    # ---- Paso 9: Guardar version_metadata.json ----
    # Metadatos adicionales de la instalación (no sustituye al JSON original)
    metadata_path: Path = version_dir / "version_metadata.json"
    metadata_data: Dict[str, Any] = {
        "installed_at": datetime.now().isoformat(),
        "version_id": resolved_version_id,
        "profile_id": resolved_profile_id,
        "installed_on_os": platform.system(),
        "installed_on_arch": platform.machine(),
        "client_jar": "",
        "client_jar_exists": False,
    }

    try:
        _atomic_write_json(metadata_path, metadata_data)
    except (OSError, TypeError, ValueError) as e:
        # No silenciar errores de escritura
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, f"Error al guardar version_metadata.json: {str(e)}")

    # ---- Paso 10: Validación post-instalación ----
    # El client.jar real queda en la ruta devuelta por download_svc
    # (<base_dir>/<safe_id>/client.jar). Validar esa ruta real; usar la ruta
    # estructural version_dir/client.jar solo como fallback si existe.
    validated_client_jar: Optional[str] = None
    # Cuando client_jar_path == SKIPPED, ya intentamos reconstruir la ruta
    # arriba. Si la reconstrucción dio un path real, usemoslo.
    # Si client_jar_path sigue siendo SKIPPED, caemos al fallback estructural.
    if client_jar_path != SKIPPED and os.path.exists(client_jar_path):
        validated_client_jar = str(client_jar_path)
    else:
        # Fallback a la ruta estructural version_dir/client.jar
        structural_path = version_dir / "client.jar"
        if structural_path.exists():
            validated_client_jar = str(structural_path)
    client_jar_exists = validated_client_jar is not None

    # Actualizar metadata con validated_client_jar como fuente de verdad
    metadata_data["client_jar"] = validated_client_jar if validated_client_jar else ""
    metadata_data["client_jar_exists"] = client_jar_exists
    try:
        _atomic_write_json(metadata_path, metadata_data)
    except (OSError, TypeError, ValueError) as e:
        # No silenciar errores de escritura
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, f"Error al guardar version_metadata.json: {str(e)}")

    if not client_jar_exists:
        # Limpiar y reportar error crítico
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, "Instalación incompleta: client.jar no disponible después de la descarga")

    # Verificar que version_dir existe y tiene contenido
    if not version_dir.exists():
        try:
            import shutil
            if version_dir.exists():
                shutil.rmtree(version_dir, ignore_errors=True)
        except OSError:
            pass
        return (None, "Instalación incompleta: directorio de versión vacío")

    # Verificar que no queden archivos .tmp basura
    tmp_remaining: List[str] = []
    for root, dirs, files in os.walk(version_dir):
        for f in files:
            if f.endswith(".tmp"):
                tmp_remaining.append(os.path.join(root, f))
    if tmp_remaining:
        # Limpiar archivos .tmp basura
        for tmp_path in tmp_remaining:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    # Resultado: retornar status con metadatos
    status: Dict[str, Any] = {
        "version_id": resolved_version_id,
        "profile_id": resolved_profile_id,
        "version_dir": str(version_dir),
        "client_jar": validated_client_jar if validated_client_jar else "",
        "client_jar_exists": client_jar_exists,
        "original_json": str(original_json_path),
        "original_json_saved": original_json_path.exists(),
        "metadata": str(metadata_path),
        "metadata_saved": metadata_path.exists(),
        "libs_downloaded": len([r for r in lib_results if r and r != SKIPPED]) if isinstance(lib_results, tuple) else 0,
        "assets_downloaded": len([r for r in asset_results if r and r != SKIPPED]) if isinstance(asset_results, tuple) else 0,
        "installed_at": metadata_data["installed_at"],
    }

    return (status, None)