"""
Servicio para obtener y validar detalles de una versión específica de Minecraft.

Consulta la URL de metadatos de una versión obtenida del manifiesto
y devuelve información validada sobre la versión (assets, Java versión,
bibliotecas, etc.) sin descargar archivos.
"""

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Tuple, Dict, Any


# URL oficial del manifiesto v2 de versiones (Piston Meta).
MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"

# Timeout por defecto (segundos) para consultas HTTP.
DEFAULT_TIMEOUT = 15.0


class ManifestServiceError(Exception):
    """Error del servicio de manifiesto: red, HTTP o JSON inválido."""


@dataclass(frozen=True)
class VersionDetails:
    """Metadatos completos y validados de una versión de Minecraft.

    Este dataclass es inmutable (frozen=True): intentar asignar
    atributos lanzará FrozenInstanceError.
    """

    id: str
    type: str  # "release" | "snapshot" | "old_beta" | "old_alpha"
    time: Optional[datetime]
    release_time: Optional[datetime]
    version: str  # nombre de la versión (id)
    uuid: str  # UUID del jugador (vacío si no es sesión)
    minecraftArguments: str  # argumentos de Java
    jvmArguments: str  # argumentos JVM
    mainClass: str
    assetIndex: Optional[Dict[str, Any]]
    assetIndexUrl: Optional[str]
    assetIndexSha1: Optional[str]
    libraries: Tuple[Dict[str, Any], ...]  # dicts crudos de Mojang (name, downloads, rules, natives, extract)
    gameVersion: Optional[str]
    inheritFrom: Optional[str]
    minimumLauncherVersion: int
    clientIcon: Optional[str]
    serverToolable: Optional[bool]
    prerelease: Optional[bool]
    leanLaunch: Optional[bool]
    javaVersion: Optional[Dict[str, Any]]
    complianceLevel: Optional[int]
    authenticationUrl: Optional[str]
    logging: Optional[Dict[str, Any]]
    downloads: Optional[Dict[str, Any]]
    arguments: Optional[Dict[str, Any]] = None  # dict crudo Mojang 1.13+ (game/jvm/default-user-jvm)


@dataclass(frozen=True)
class VersionManifestSummary:
    """Resumen simplificado de una versión para visualización en UI."""

    id: str
    type: str
    time: Optional[datetime]
    release_time: Optional[datetime]
    mainClass: str
    assetIndexName: Optional[str]
    javaVersion: Optional[str]
    prerelease: bool


class VersionDetailsService:
    """Servicio independiente que consulta y valida detalles de versiones.

    Obtiene el JSON de metadatos de una versión específica desde
    los endpoints de Piston Meta y devuelve estructuras tipadas.
    """

    def __init__(
        self,
        manifest_url: str = MANIFEST_URL,
        timeout: float = DEFAULT_TIMEOUT,
    ):
        self._manifest_url = manifest_url
        self._timeout = timeout

    # -- API pública -------------------------------------------------

    def get_version_details(self, version_id: str) -> VersionDetails:
        """Obtiene y valida los detalles completos de una versión.

        Args:
            version_id: ID de la versión (ej. "1.21.4", "26w01a").

        Returns:
            VersionDetails con todos los campos validados.

        Raises:
            ManifestServiceError: si falla la red, HTTP, timeout,
                JSON inválido o campos obligatorios ausentes.
        """
        # Primero buscamos la versión en el manifiesto para obtener su URL
        from app.services.version_manifest_service import VersionManifestService
        manifest_svc = VersionManifestService()
        manifest = manifest_svc.fetch_manifest()

        version_info = manifest_svc.find_version(version_id)
        if version_info is None:
            raise ManifestServiceError(
                f"El manifiesto no contiene la versión '{version_id}'"
            )

        # Ahora obtenemos el JSON de metadatos desde la URL de la versión
        metadata = self._fetch_version_metadata(version_info.url)

        return self._parse_version_metadata(version_info, metadata)

    def get_version_summary(self, version_id: str) -> VersionManifestSummary:
        """Obtiene un resumen simplificado de una versión para mostrar en UI."""
        from app.services.version_manifest_service import VersionManifestService
        manifest_svc = VersionManifestService()
        manifest = manifest_svc.fetch_manifest()

        version_info = manifest_svc.find_version(version_id)
        if version_info is None:
            raise ManifestServiceError(
                f"El manifiesto no contiene la versión '{version_id}'"
            )

        # Buscamos el metadata JSON
        metadata = self._fetch_version_metadata(version_info.url)
        return self._parse_version_summary(version_info, metadata)

    def get_versions_by_type(self, version_type: str) -> Tuple[VersionManifestSummary, ...]:
        """Obtiene resúmenes de todas las versiones de un tipo dado."""
        from app.services.version_manifest_service import VersionManifestService
        manifest_svc = VersionManifestService()
        manifest = manifest_svc.fetch_manifest()

        versions = manifest_svc.get_versions(version_type)
        return tuple(
            self.get_version_summary(v.id) for v in versions
        )

    # -- Internos ------------------------------------------------------

    def _fetch_version_metadata(self, version_url: str) -> dict:
        """Hace GET a la URL de metadatos de una versión y devuelve JSON.

        La URL típica es:
            https://piston-meta.mojang.com/v1/packages/<sha>/<version>.json
        """
        request = urllib.request.Request(
            version_url,
            headers={
                "User-Agent": "KodaLauncher/1.0",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as e:
            raise ManifestServiceError(
                f"Error HTTP {e.code} al consultar metadatos de {version_url}"
            ) from e
        except urllib.error.URLError as e:
            raise ManifestServiceError(
                f"Error de conexión al consultar metadatos de {version_url}: {e.reason}"
            ) from e
        except (socket.timeout, TimeoutError) as e:
            raise ManifestServiceError(
                f"Timeout ({self._timeout}s) al consultar metadatos de {version_url}"
            ) from e
        except OSError as e:
            raise ManifestServiceError(
                f"Error de red al consultar metadatos de {version_url}: {e}"
            ) from e

        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ManifestServiceError(
                f"Respuesta no es JSON válido de {version_url}: {e}"
            ) from e

        if not isinstance(data, dict):
            raise ManifestServiceError(
                f"Respuesta inesperada de {version_url}: se esperaba un objeto JSON"
            )
        return data

    def _parse_version_metadata(
        self, version_info: VersionInfo, raw: dict
    ) -> VersionDetails:
        """Parsea el JSON crudo y devuelve VersionDetails validado."""

        # Campos obligatorios y extracción segura
        version_id = raw.get("id") or version_info.id
        version_type = raw.get("type") or version_info.type
        time_str = raw.get("time")
        release_time_str = raw.get("releaseTime")

        time = self._parse_iso(time_str)
        release_time = self._parse_iso(release_time_str)

        # UUID (vacío para versiones nuevas; algunos tienen uuid)
        uuid = raw.get("uuid", "") or ""

        # Argumentos: soporta formato legacy ('minecraftArguments' string)
        # y formato moderno 1.13+ ('arguments' dict con listas 'game'/'jvm').
        raw_mc_args = raw.get("minecraftArguments")
        raw_arguments = raw.get("arguments")
        arguments_data: Optional[Dict[str, Any]] = None
        minecraft_args = ""
        jvm_args = raw.get("jvmArguments", "")
        if not isinstance(jvm_args, str):
            jvm_args = ""

        if isinstance(raw_mc_args, str) and raw_mc_args.strip():
            minecraft_args = raw_mc_args
            if isinstance(raw_arguments, dict):
                arguments_data = raw_arguments
        elif isinstance(raw_arguments, dict):
            game_list = raw_arguments.get("game")
            if not isinstance(game_list, list) or not game_list:
                raise ManifestServiceError(
                    f"Versión '{version_id}': 'arguments.game' debe ser una lista no vacía"
                )
            arguments_data = raw_arguments
            # Resumen plano solo con tokens string incondicionales para compatibilidad;
            # el motor de lanzamiento debe evaluar 'arguments' con sus reglas.
            plain_game = [item for item in game_list if isinstance(item, str)]
            minecraft_args = " ".join(plain_game)
            if not minecraft_args.strip():
                raise ManifestServiceError(
                    f"Versión '{version_id}': 'arguments.game' no contiene argumentos base válidos"
                )
            if not jvm_args:
                jvm_list = raw_arguments.get("jvm")
                if isinstance(jvm_list, list):
                    plain_jvm = [item for item in jvm_list if isinstance(item, str)]
                    jvm_args = " ".join(plain_jvm)
        else:
            raise ManifestServiceError(
                f"Versión '{version_id}': falta 'minecraftArguments' (string) o 'arguments' (dict con lista 'game')"
            )

        # Main class
        main_class = raw.get("mainClass", "net.minecraft.client.main.Main")
        if not isinstance(main_class, str):
            main_class = "net.minecraft.client.main.Main"

        # Asset index
        asset_index_raw = raw.get("assetIndex")
        asset_index: Optional[Dict[str, Any]] = None
        asset_index_url: Optional[str] = None
        asset_index_sha1: Optional[str] = None

        if isinstance(asset_index_raw, dict):
            asset_index = asset_index_raw
            asset_index_url = asset_index_raw.get("url")
            asset_index_sha1 = asset_index_raw.get("sha1")
        elif isinstance(asset_index_raw, str):
            # Algunos formatos solo tienen el nombre
            asset_index = {"id": asset_index_raw}
            asset_index_url = None
            asset_index_sha1 = None

        # Libraries - keep the raw Mojang dicts (name, downloads, rules,
        # natives, extract): VersionDownloadService.download_libraries
        # requires dicts, not names, to filter by OS/arch and verify SHA-1.
        libraries_raw = raw.get("libraries", [])
        if not isinstance(libraries_raw, list):
            libraries_raw = []
        libraries = tuple(
            lib for lib in libraries_raw if isinstance(lib, dict)
        )

        # Game version
        game_version = raw.get("gameVersion")

        # inheritFrom
        inherit_from = raw.get("inheritsFrom")

        # minimumLauncherVersion
        min_launcher = raw.get("minimumLauncherVersion", 21)
        if not isinstance(min_launcher, int):
            min_launcher = 21

        # clientIcon
        client_icon = raw.get("clientIcon")

        # serverToolable
        server_toolable = raw.get("serverToolable")
        if not isinstance(server_toolable, bool):
            server_toolable = None

        # prerelease
        prerelease = raw.get("prerelease")
        if not isinstance(prerelease, bool):
            prerelease = None

        # leanLaunch
        lean_launch = raw.get("leanLaunch")
        if not isinstance(lean_launch, bool):
            lean_launch = None

        # javaVersion
        java_version_raw = raw.get("javaVersion")
        java_version: Optional[Dict[str, Any]] = None
        if isinstance(java_version_raw, dict):
            java_version = java_version_raw

        # complianceLevel
        compliance_level = raw.get("complianceLevel")
        if not isinstance(compliance_level, int):
            compliance_level = None

        # authenticationUrl
        authentication_url = raw.get("authenticationUrl")

        # logging
        logging_raw = raw.get("logging")
        logging_data: Optional[Dict[str, Any]] = None
        if isinstance(logging_raw, dict):
            logging_data = logging_raw

        # downloads
        downloads_raw = raw.get("downloads")
        downloads: Optional[Dict[str, Any]] = None
        if isinstance(downloads_raw, dict):
            downloads = downloads_raw

        return VersionDetails(
            id=version_id,
            type=version_type,
            time=time,
            release_time=release_time,
            version=version_id,
            uuid=uuid,
            minecraftArguments=minecraft_args,
            jvmArguments=jvm_args,
            mainClass=main_class,
            assetIndex=asset_index,
            assetIndexUrl=asset_index_url,
            assetIndexSha1=asset_index_sha1,
            libraries=libraries,
            gameVersion=game_version,
            inheritFrom=inherit_from,
            minimumLauncherVersion=min_launcher,
            clientIcon=client_icon,
            serverToolable=server_toolable,
            prerelease=prerelease,
            leanLaunch=lean_launch,
            javaVersion=java_version,
            complianceLevel=compliance_level,
            authenticationUrl=authentication_url,
            logging=logging_data,
            downloads=downloads,
            arguments=arguments_data,
        )

    def _parse_version_summary(
        self, version_info: VersionInfo, raw: dict
    ) -> VersionManifestSummary:
        """Parsea un resumen simplificado para la UI."""
        # Extraer nombre visible (usualmente es el id)
        display_name = raw.get("id") or version_info.id

        # Time
        time_str = raw.get("time")
        time = self._parse_iso(time_str)

        # Release time
        release_time_str = raw.get("releaseTime")
        release_time = self._parse_iso(release_time_str)

        # Main class
        main_class = raw.get("mainClass", "net.minecraft.client.main.Main")
        if not isinstance(main_class, str):
            main_class = "net.minecraft.client.main.Main"

        # Asset index name
        asset_index_raw = raw.get("assetIndex")
        asset_index_name: Optional[str] = None
        if isinstance(asset_index_raw, dict):
            asset_index_name = asset_index_raw.get("id")
        elif isinstance(asset_index_raw, str):
            asset_index_name = asset_index_raw

        # Java version (major version only)
        java_major: Optional[str] = None
        java_raw = raw.get("javaVersion")
        if isinstance(java_raw, dict) and java_raw.get("majorVersion") is not None:
            java_major = str(java_raw.get("majorVersion"))

        # Prerelease
        prerelease = raw.get("prerelease")
        if not isinstance(prerelease, bool):
            prerelease = False

        return VersionManifestSummary(
            id=display_name,
            type=version_info.type,
            time=time,
            release_time=release_time,
            mainClass=main_class,
            assetIndexName=asset_index_name,
            javaVersion=java_major,
            prerelease=prerelease,
        )

    @staticmethod
    def _parse_iso(value: Optional[str]) -> Optional[datetime]:
        """Convierte timestamp ISO-8601 a datetime; None si es inválido."""
        if not isinstance(value, str) or not value:
            return None
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None


# Función de conveniencia para obtener detalles sin instanciar la clase
def fetch_version_details(version_id: str, timeout: float = DEFAULT_TIMEOUT) -> VersionDetails:
    """Convenience function: obtiene detalles de una versión en una sola llamada."""
    svc = VersionDetailsService(timeout=timeout)
    return svc.get_version_details(version_id)


def fetch_version_summary(version_id: str, timeout: float = DEFAULT_TIMEOUT) -> VersionManifestSummary:
    """Convenience function: obtiene resumen de una versión en una sola llamada."""
    svc = VersionDetailsService(timeout=timeout)
    return svc.get_version_summary(version_id)