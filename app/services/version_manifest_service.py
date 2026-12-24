"""
Servicio de manifiesto de versiones para KodaLauncher.

Consulta el manifiesto oficial de Mojang (Piston Meta) para identificar
las versiones de Minecraft Java disponibles, la última versión estable,
la última snapshot y los metadatos de cada versión.

Diseño:
- Sin dependencias externas: usa urllib (stdlib).
- Errores: ManifestServiceError (fail-fast con causa clara).
- Síncrono y sin UI: la interfaz lo invocará desde un hilo.
"""

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


# URL oficial del manifiesto v2 de versiones (Piston Meta).
MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"

# Identificador de cliente enviado a Mojang.
USER_AGENT = "KodaLauncher/1.0"

# Timeout por defecto (segundos) para la consulta HTTP.
DEFAULT_TIMEOUT = 15.0

# Tipos de versión conocidos en el manifiesto.
VERSION_TYPE_RELEASE = "release"
VERSION_TYPE_SNAPSHOT = "snapshot"


class ManifestServiceError(Exception):
    """Error del servicio de manifiesto: red, HTTP o JSON inválido."""


@dataclass(frozen=True)
class VersionInfo:
    """Metadatos de una versión de Minecraft."""

    id: str
    type: str  # "release" | "snapshot" | "old_beta" | "old_alpha"
    url: str
    release_time: Optional[datetime]
    sha1: str
    compressed_level: Optional[bool] = None


@dataclass(frozen=True)
class VersionManifest:
    """Manifiesto de versiones ya parseado y validado."""

    latest_release_id: str
    latest_snapshot_id: str
    versions: tuple  # tuple[VersionInfo, ...] orden nuevo -> antiguo


def _parse_iso_timestamp(value: Optional[str]) -> Optional[datetime]:
    """Convierte un timestamp ISO-8601 a datetime; None si es inválido."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


class VersionManifestService:
    """Servicio independiente que consulta el manifiesto oficial de Mojang.

    Ejemplo de uso (desde un hilo de la UI):
        service = VersionManifestService()
        manifest = service.fetch_manifest()
        latest = service.get_latest_release()
    """

    def __init__(
        self,
        manifest_url: str = MANIFEST_URL,
        timeout: float = DEFAULT_TIMEOUT,
        user_agent: str = USER_AGENT,
    ):
        self._manifest_url = manifest_url
        self._timeout = timeout
        self._user_agent = user_agent

    # -- API pública -------------------------------------------------

    def fetch_manifest(self) -> VersionManifest:
        """Obtiene el manifiesto oficial y lo valida.

        Raises:
            ManifestServiceError: si falla la red, el HTTP, el timeout
                o el JSON es inválido/inesperado.
        """
        data = self._http_get_json(self._manifest_url)
        return self._parse_manifest(data)

    def get_latest_release(self) -> VersionInfo:
        """Metadatos de la última versión estable."""
        return self._find_version(self.fetch_manifest().latest_release_id)

    def get_latest_snapshot(self) -> VersionInfo:
        """Metadatos de la última snapshot."""
        return self._find_version(self.fetch_manifest().latest_snapshot_id)

    def get_versions(self, version_type: Optional[str] = None) -> list:
        """Lista de versiones; opcionalmente filtradas por tipo."""
        manifest = self.fetch_manifest()
        if version_type is None:
            return list(manifest.versions)
        return [v for v in manifest.versions if v.type == version_type]

    def find_version(self, version_id: str) -> Optional[VersionInfo]:
        """Busca una versión por su id; None si no existe."""
        for version in self.fetch_manifest().versions:
            if version.id == version_id:
                return version
        return None

    # -- Internos ------------------------------------------------------

    def _find_version(self, version_id: str) -> VersionInfo:
        version = self.find_version(version_id)
        if version is None:
            raise ManifestServiceError(
                f"El manifiesto no contiene la versión '{version_id}'"
            )
        return version

    def _http_get_json(self, url: str) -> dict:
        """Hace GET y devuelve el JSON decodificado; lanza errores tipados."""
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as e:
            raise ManifestServiceError(
                f"Error HTTP {e.code} al consultar {url}"
            ) from e
        except urllib.error.URLError as e:
            raise ManifestServiceError(
                f"Error de conexión al consultar {url}: {e.reason}"
            ) from e
        except (socket.timeout, TimeoutError) as e:
            raise ManifestServiceError(
                f"Timeout ({self._timeout}s) al consultar {url}"
            ) from e
        except OSError as e:
            raise ManifestServiceError(
                f"Error de red al consultar {url}: {e}"
            ) from e

        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ManifestServiceError(
                f"Respuesta no es JSON válido de {url}: {e}"
            ) from e

        if not isinstance(data, dict):
            raise ManifestServiceError(
                f"Respuesta inesperada de {url}: se esperaba un objeto JSON"
            )
        return data

    def _parse_manifest(self, data: dict) -> VersionManifest:
        """Valida y convierte el JSON crudo en VersionManifest."""
        latest = data.get("latest")
        if not isinstance(latest, dict):
            raise ManifestServiceError(
                "Manifiesto inválido: falta el objeto 'latest'"
            )

        latest_release_id = latest.get("release")
        latest_snapshot_id = latest.get("snapshot")
        if not isinstance(latest_release_id, str) or not latest_release_id:
            raise ManifestServiceError(
                "Manifiesto inválido: 'latest.release' ausente o vacío"
            )
        if not isinstance(latest_snapshot_id, str) or not latest_snapshot_id:
            raise ManifestServiceError(
                "Manifiesto inválido: 'latest.snapshot' ausente o vacío"
            )

        raw_versions = data.get("versions")
        if not isinstance(raw_versions, list):
            raise ManifestServiceError(
                "Manifiesto inválido: falta la lista 'versions'"
            )

        versions = tuple(self._parse_version(v, i) for i, v in enumerate(raw_versions))
        return VersionManifest(
            latest_release_id=latest_release_id,
            latest_snapshot_id=latest_snapshot_id,
            versions=versions,
        )

    def _parse_version(self, raw, index: int) -> VersionInfo:
        """Valida una entrada de 'versions' y devuelve VersionInfo."""
        if not isinstance(raw, dict):
            raise ManifestServiceError(
                f"Manifiesto inválido: versions[{index}] no es un objeto"
            )

        version_id = raw.get("id")
        version_type = raw.get("type")
        url = raw.get("url")
        if not isinstance(version_id, str) or not version_id:
            raise ManifestServiceError(
                f"Manifiesto inválido: versions[{index}] sin 'id' válido"
            )
        if not isinstance(version_type, str) or not version_type:
            raise ManifestServiceError(
                f"Manifiesto inválido: versions[{index}] sin 'type' válido"
            )
        if not isinstance(url, str) or not url:
            raise ManifestServiceError(
                f"Manifiesto inválido: versions[{index}] sin 'url' válida"
            )

        sha1 = raw.get("sha1")
        if not isinstance(sha1, str):
            sha1 = ""

        compressed_level = raw.get("compressedLevel")
        if not isinstance(compressed_level, bool):
            compressed_level = None

        return VersionInfo(
            id=version_id,
            type=version_type,
            url=url,
            release_time=_parse_iso_timestamp(raw.get("releaseTime")),
            sha1=sha1,
            compressed_level=compressed_level,
        )