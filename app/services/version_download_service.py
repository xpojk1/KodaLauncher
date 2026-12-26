"""
Servicio para descargar archivos de una versión de Minecraft.

Utiliza los metadatos obtenidos por VersionDetailsService para descargar:
- El cliente (client.jar).
- El servidor (server.jar).
- Las bibliotecas (incluyendo nativas compatibles).

Verifica SHA-1 y tamaño cuando estén disponibles.
Omite descargas existentes y completas.
Soporte reglas allow/disallow de Mojang por SO y arquitectura.
"""

import hashlib
import json
import os
import socket
import urllib.error
import urllib.request
from typing import Optional, Tuple, Dict, Any, List

from app.services.version_details_service import VersionDetails, ManifestServiceError

# Timeout por defecto (segundos) para las descargas.
DEFAULT_TIMEOUT = 30.0

# Indicador de que la descarga se omitió porque el archivo ya existe y es válido.
SKIPPED = "skipped"


# --- Mejoras de escritura segura -------------------------------------------------

def _sha1_file(path):
    """Devuelve el hash SHA-1 de un archivo, o None si no puede leerse."""
    try:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except (OSError, IOError):
        return None


def _size_file(path):
    """Devuelve el tamaño en bytes de un archivo, o None si no puede leerse."""
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _verify_file(downloaded_path, expected_sha1, expected_size):
    """Verifica que el archivo descargado coincida con SHA-1 y tamaño esperados."""
    if not expected_sha1 and not expected_size:
        return True  # nada que verificar
    actual_sha1 = _sha1_file(downloaded_path)
    actual_size = _size_file(downloaded_path)
    sha_ok = expected_sha1 is None or actual_sha1 == expected_sha1
    size_ok = expected_size is None or actual_size == expected_size
    return sha_ok and size_ok


def _ensure_dir(path):
    """Crea el directorio padre si no existe."""
    d = os.path.dirname(path)
    if d and not os.path.exists(d):
        os.makedirs(d, exist_ok=True)


def _download_to_temp(url, timeout=DEFAULT_TIMEOUT, dest_dir=""):
    """Descarga un archivo a un archivo temporal y devuelve la ruta del temporal.

    El archivo temporal se crea en dest_dir con un nombre único.
    Retorna la ruta completa del archivo temporal.
    Lanza ManifestServiceError en fallos de red/HTTP.
    """
    # Asegurar directorio
    if dest_dir and not os.path.exists(dest_dir):
        os.makedirs(dest_dir, exist_ok=True)

    # Nombre temporal único basado en URL hash
    url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    temp_name = "_temp_" + url_hash + ".download"
    temp_path = os.path.join(dest_dir, temp_name)

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "KodaLauncher/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            data = resp.read()
    except urllib.error.HTTPError as e:
        # Limpiar temp si parcialmente escrito
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise ManifestServiceError(
            "Error HTTP %d al descargar %s" % (e.code, url)
        ) from e
    except urllib.error.URLError as e:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise ManifestServiceError(
            "Error de conexión al descargar %s: %s" % (url, e.reason)
        ) from e
    except (socket.timeout, TimeoutError) as e:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise ManifestServiceError(
            "Timeout (%ds) al descargar %s" % (timeout, url)
        ) from e
    except OSError as e:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise ManifestServiceError(
            "Error de red al descargar %s: %s" % (url, e)
        ) from e

    # Escribir datos al archivo temporal
    with open(temp_path, "wb") as f:
        f.write(data)

    return temp_path


# --- Lógica de reglas Mojang (OS/arquitectura) -------------------------------

def _parse_os_name(os_dict):
    """Extrae el nombre del SO de un diccionario de regla, ej. 'osx', 'linux', 'windows'."""
    if not isinstance(os_dict, dict):
        return None
    name = os_dict.get("name")
    if name:
        n = name.lower()
        if n == "osx":
            return "macos"
        return n
    return None


def _check_rules(version_rules, target_os, target_arch):
    """Evalúa las reglas allow/disallow de una versión.

    Args:
        version_rules: Lista de diccionarios de reglas del manifiesto.
        target_os: Nombre del SO ('windows', 'linux', 'macos').
        target_arch: Arquitectura ('x86_64', 'aarch_64', 'arm64').

    Returns:
        True si la versión es compatible, False si está disallow.
    """
    if not version_rules:
        # Si no hay reglas, se asume compatible
        return True

    # Trackear la última acción que aplicó a nuestro SO
    last_action = None  # None, 'allow', o 'disallow'

    for rule in version_rules:
        if not isinstance(rule, dict):
            continue
        action = rule.get("action")
        if action not in ("allow", "disallow"):
            continue

        # Verificar condiciones SO
        os_cond = rule.get("os")
        if os_cond:
            os_name = _parse_os_name(os_cond)
            if os_name is not None and os_name != target_os:
                # Esta regla no aplica a nuestro SO; continuar a siguiente regla
                continue

        # Esta regla aplica a nuestro SO; recordar su acción
        last_action = action

    # Si no hubo ninguna regla que aplicara a nuestro SO
    if last_action is None:
        return True  # compatible por defecto

    # La última acción que aplicó a nuestro SO determina la compatibilidad
    return last_action == "allow"


def _is_library_compatible(lib, target_os, target_arch):
    """Determina si una biblioteca es compatible con el SO/arquitectura actual.

    Lógica de reglas Mojang:
    1. Si rules está vacío o no existe → compatible (True).
    2. Si rules tiene elementos → estado inicial NO compatible (False).
    3. Solo reglas cuyas condiciones coincidan con el SO/arch actual
       pueden modificar ese estado.
    4. Si coinciden varias reglas, prevalece la última regla coincidente.
    5. Si ninguna regla coincide con el SO/arch actual → False.

    Args:
        lib: Diccionario de la biblioteca con campo opcional 'rules'.
        target_os: Nombre del SO objetivo ('windows', 'linux', 'macos').
        target_arch: Arquitectura objetivo ('x86_64', 'aarch_64', 'arm64').

    Returns:
        True si la biblioteca es compatible, False si está disallow o ninguna
        regla coincide con la plataforma actual.
    """
    rules = lib.get("rules")
    # Caso 1: Sin reglas o rules vacío → compatible por defecto
    if not rules:
        return True

    # Caso 2: rules existe pero no es lista → compatible (defensivo)
    if not isinstance(rules, list):
        return True

    # Estado inicial: NO compatible (según nueva lógica)
    compatible = False

    # Evaluar reglas: solo las que coinciden con SO/arch pueden cambiar el estado
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        action = rule.get("action")
        if action not in ("allow", "disallow"):
            continue

        # Verificar condiciones SO
        os_cond = rule.get("os")
        matches_os = True
        if os_cond:
            os_name = _parse_os_name(os_cond)
            if os_name is not None and os_name != target_os:
                # Esta regla no aplica a nuestro SO; no modificar estado
                matches_os = False

        # Verificar condiciones de arquitectura (si están presentes)
        arch_cond = rule.get("arch")
        matches_arch = True
        if arch_cond:
            arch_target = arch_cond.lower()
            if arch_target != target_arch.lower():
                matches_arch = False

        # Solo si la regla coincide con SO y arquitectura, aplicar su acción
        if matches_os and matches_arch:
            compatible = (action == "allow")

    # Retornar resultado final
    # Si al menos una regla coincidió, 'compatible' refleja la última acción
    # Si ninguna coincidió, 'compatible' sigue siendo False (estado inicial)
    return compatible


# --- Extraer rutas de descarga de bibliotecas -------------------------------

def _extract_library_downloads(lib):
    """Extrae la URL, nombre de archivo y checksums de una biblioteca.

    Retorna (url, filename, sha1, size) o None si no hay downloads.
    """
    downloads = lib.get("downloads")
    if not downloads or not isinstance(downloads, dict):
        return None

    # Buscar artifact (formato moderno)
    artifact = downloads.get("artifact")
    if isinstance(artifact, dict):
        url = artifact.get("url")
        sha1 = artifact.get("sha1")
        size = artifact.get("size")
        if url:
            filename = url.split("/")[-1]
            if not filename.endswith(".jar"):
                filename = filename + ".jar"
            return (url, filename, sha1, size)

    # Formato antiguo: no tener artifact pero sí otros downloads
    # Por ahora retornamos None; el servicio principal decidirá
    return None


def _extract_native_download(lib, target_os="windows", target_arch="x86_64"):
    """Extrae la descarga nativa (downloads.classifiers) usando lib['natives'].

    Retorna (url, filename, sha1, size) o None si no aplica.
    """
    downloads = lib.get("downloads")
    natives = lib.get("natives")
    if not isinstance(downloads, dict) or not isinstance(natives, dict):
        return None

    classifiers = downloads.get("classifiers")
    if not isinstance(classifiers, dict):
        return None

    # Mojang usa 'osx' en lugar de 'macos'
    os_keys = ("osx", "macos") if target_os == "macos" else (target_os,)
    classifier_key = None
    for k in os_keys:
        if k in natives:
            classifier_key = natives[k]
            break

    if not isinstance(classifier_key, str) or not classifier_key:
        return None

    # Resolver ${arch} en manifiestos antiguos (ej. 'natives-windows-${arch}')
    if "${arch}" in classifier_key:
        arch_bits = "32" if target_arch in ("x86", "i386", "i686", "32") else "64"
        classifier_key = classifier_key.replace("${arch}", arch_bits)

    cfg = classifiers.get(classifier_key)
    if not isinstance(cfg, dict):
        return None

    url = cfg.get("url")
    if not url:
        return None

    sha1 = cfg.get("sha1")
    size = cfg.get("size")
    filename = url.split("/")[-1]
    if not filename.endswith(".jar"):
        filename = filename + ".jar"
    return (url, filename, sha1, size)


# --- Clase principal ---------------------------------------------------------

class VersionDownloadService:
    """Servicio independiente que descarga los archivos de una versión de Minecraft.

    Usa las URLs y checksums de los metadatos (VersionDetails) para descargar
    client.jar, server.jar y bibliotecas, verificando integridad y saltándose
    descargas ya completas y verificadas.

    Soporta reglas allow/disallow de Mojang por SO y arquitectura.
    Maneja bibliotecas nativas.
    """

    def __init__(self, timeout=DEFAULT_TIMEOUT, base_dir=None):
        self._timeout = timeout
        self._base_dir = base_dir

    # -- API pública -------------------------------------------------

    def download_version(self, version, *, components=("client", "server"), verify=True):
        """Descarga los componentes de una versión de Minecraft.

        Args:
            version: VersionDetails con los metadatos.
            components: ("client", "server") — qué descargar.
            verify: Si True, verificar SHA-1 y tamaño después de descargar.

        Returns:
            Tupla de rutas de archivos descargados (o SKIPPED si ya existía).
        """
        downloads = version.downloads
        if downloads is None:
            raise ManifestServiceError(
                "Versión '%s': no hay datos de descarga disponibles" % version.id
            )

        results = list()

        for comp in components:
            if comp not in ("client", "server"):
                raise ManifestServiceError(
                    "Componente '%s' no soportado; use 'client' o 'server'"
                    % comp
                )

            dl = downloads.get(comp)
            if dl is None:
                results.append(SKIPPED)
                continue

            if not isinstance(dl, dict):
                raise ManifestServiceError(
                    "Versión '%s': datos de descarga '%s' no son un objeto"
                    % (version.id, comp)
                )

            url = dl.get("url")
            sha1 = dl.get("sha1")
            size = dl.get("size")

            if not url:
                raise ManifestServiceError(
                    "Versión '%s': URL de descarga '%s' ausente" % (version.id, comp)
                )

            # Determinar ruta de destino
            if self._base_dir:
                safe_id = version.id.replace("/", "_").replace(":", "_")
                dest = os.path.join(
                    self._base_dir, safe_id, "%s.jar" % comp
                )
            else:
                dest = os.path.join(
                    os.getcwd(), "_downloads", version.id, "%s.jar" % comp
                )

            # Si el archivo ya existe y (verify=False o verificado), saltar
            if os.path.exists(dest):
                if not verify or _verify_file(dest, sha1, size):
                    results.append(SKIPPED)
                    continue

            # Descargar a archivo temporal primero
            temp_dir = os.path.dirname(dest)
            temp_path = _download_to_temp(url, self._timeout, temp_dir)

            # Verificar el archivo temporal antes de sustituir
            temp_verified = _verify_file(temp_path, sha1, size)

            # Sustitución atómica: mover temporal al definitivo
            try:
                _ensure_dir(dest)
                # Usar os.replace para sustituir atómicamente
                os.replace(temp_path, dest)
            except OSError as e:
                # Limpiar temporal en caso de error
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                raise ManifestServiceError(
                    "Error al sustituir %s: %s" % (dest, e)
                ) from e

            # Verificar integridad del archivo definitivo
            if verify:
                ok = _verify_file(dest, sha1, size)
                if not ok:
                    # Intentar limpiar el archivo dañado
                    try:
                        os.remove(dest)
                    except OSError:
                        pass
                    # Intentar restaurar el temporal si era mejor
                    try:
                        os.replace(temp_path, dest)
                    except OSError:
                        pass
                    raise ManifestServiceError(
                        "Fallo la verificación de integridad de %s para "
                        "versión '%s'"
                        % (comp, version.id)
                    )

            results.append(dest)

        return tuple(results)

    def download_libraries(self, version, *, target_os="windows", target_arch="x86_64", verify=True):
        """Descarga las bibliotecas compatibles de una versión de Minecraft.

        Analiza las reglas allow/disallow de Mojang por SO y arquitectura,
        maneja bibliotecas nativas y omite las existentes verificadas.

        Args:
            version: VersionDetails con los metadatos.
            target_os: SO objetivo ('windows', 'linux', 'macos').
            target_arch: Arquitectura objetivo ('x86_64', 'aarch_64', 'arm64').
            verify: Si True, verificar SHA-1 y tamaño.

        Returns:
            Tupla de rutas de bibliotecas descargadas (o SKIPPED/None).
        """
        libraries = version.libraries
        if not libraries:
            return tuple()

        results = list()

        for lib in libraries:
            if not isinstance(lib, dict):
                continue

            lib_name = lib.get("name", "")

            # Verificar compatibilidad con reglas SO/arquitectura
            if not _is_library_compatible(lib, target_os, target_arch):
                # Biblioteca no compatible con el SO/arch actual; skip
                results.append("")
                continue

            # Extraer descarga principal (artifact) y nativa (classifiers)
            downloads_to_fetch = []
            dl_info = _extract_library_downloads(lib)
            if dl_info is not None:
                downloads_to_fetch.append(dl_info)
            native_info = _extract_native_download(lib, target_os, target_arch)
            if native_info is not None:
                downloads_to_fetch.append(native_info)

            if not downloads_to_fetch:
                results.append("")
                continue

            safe_name = lib_name.replace(":", "_").replace("/", "_").replace("-", "_")
            if self._base_dir:
                lib_dir = os.path.join(self._base_dir, safe_name)
            else:
                lib_dir = os.path.join(os.getcwd(), "_lib_downloads", safe_name)

            for url, filename, sha1, size in downloads_to_fetch:
                dest = os.path.join(lib_dir, filename)

                # Si el archivo ya existe y está verificado, saltar
                if os.path.exists(dest):
                    if not verify or _verify_file(dest, sha1, size):
                        results.append(SKIPPED)
                        continue

                # Descargar a temporal
                temp_dir = os.path.dirname(dest)
                temp_path = _download_to_temp(url, self._timeout, temp_dir)

                # Sustitución atómica
                try:
                    _ensure_dir(dest)
                    os.replace(temp_path, dest)
                except OSError as e:
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass
                    raise ManifestServiceError(
                        "Error al sustituir biblioteca %s: %s" % (dest, e)
                    ) from e

                # Verificar integridad definitiva
                if verify:
                    ok = _verify_file(dest, sha1, size)
                    if not ok:
                        try:
                            os.remove(dest)
                        except OSError:
                            pass
                        raise ManifestServiceError(
                            "Fallo verificación de integridad de biblioteca "
                            "'%s' para versión '%s'"
                            % (lib_name, version.id)
                        )

                results.append(dest)

        return tuple(results)

    # -- Funciones de conveniencia ---------------------------------

    def download_client(self, version):
        """Descarga solo el cliente; alias de download_version con solo client."""
        results = self.download_version(version, components=("client",))
        if results[0] == SKIPPED:
            return results[0]
        return results[0]

    def download_server(self, version):
        """Descarga solo el servidor; alias de download_version con solo server."""
        results = self.download_version(version, components=("server",))
        if results[0] == SKIPPED:
            return results[0]
        return results[0]

    def download_assets(self, version, verify=True, max_workers=8):
        """Descarga y valida los assets de una versión de Minecraft.

        Usa descargas concurrentes con conexiones HTTPS persistentes,
        deduplica por hash SHA-1 y verifica integridad antes de sustituir.
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import http.client
        import threading
        import urllib.parse

        asset_index = version.assetIndex
        if not asset_index:
            raise ManifestServiceError(
                "Versión '%s': no hay índice de assets disponible" % version.id
            )

        asset_url = asset_index.get("url")
        if not asset_url:
            raise ManifestServiceError(
                "Versión '%s': URL de índice de assets ausente" % version.id
            )

        try:
            with urllib.request.urlopen(asset_url, timeout=self._timeout) as resp:
                asset_data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise ManifestServiceError(
                "Error HTTP %d al descargar índice de assets %s" % (e.code, asset_url)
            ) from e
        except urllib.error.URLError as e:
            raise ManifestServiceError(
                "Error de conexión al descargar índice de assets %s: %s" % (asset_url, e.reason)
            ) from e
        except (socket.timeout, TimeoutError) as e:
            raise ManifestServiceError(
                "Timeout (%ds) al descargar índice de assets %s" % (self._timeout, asset_url)
            ) from e
        except OSError as e:
            raise ManifestServiceError(
                "Error de red al descargar índice de assets %s: %s" % (asset_url, e)
            ) from e

        if not isinstance(asset_data, dict):
            raise ManifestServiceError(
                "Respuesta inesperada de índice de assets: se esperaba un objeto JSON"
            )

        objects = asset_data.get("objects", {})
        if not isinstance(objects, dict):
            raise ManifestServiceError(
                "Índice de assets '%s': no se encontraron objetos" % asset_url
            )

        if self._base_dir:
            assets_base = self._base_dir
        else:
            assets_base = os.path.join(os.getcwd(), ".minecraft", "assets", "objects")

        os.makedirs(assets_base, exist_ok=True)

        results = []
        seen_hashes = set()
        to_download = []

        for obj_name, obj_data in objects.items():
            if not isinstance(obj_data, dict):
                continue

            obj_hash = obj_data.get("hash")
            obj_size = obj_data.get("size")
            if not isinstance(obj_hash, str) or not obj_hash:
                continue

            h_lower = obj_hash.lower()
            if h_lower in seen_hashes:
                results.append(SKIPPED)
                continue
            seen_hashes.add(h_lower)

            obj_dir_path = os.path.join(assets_base, h_lower[:2])
            obj_path = os.path.join(obj_dir_path, h_lower)

            if os.path.exists(obj_path):
                if not verify or _verify_file(obj_path, obj_hash, obj_size):
                    results.append(SKIPPED)
                    continue

            to_download.append((obj_name, obj_hash, h_lower, obj_size, obj_dir_path, obj_path))

        if not to_download:
            return tuple(results)

        host = "resources.download.minecraft.net"
        thread_local = threading.local()
        all_conns = []
        conns_lock = threading.Lock()
        cancel_event = threading.Event()

        def _get_conn():
            conn = getattr(thread_local, "conn", None)
            if conn is None:
                conn = http.client.HTTPSConnection(host, timeout=self._timeout)
                thread_local.conn = conn
                with conns_lock:
                    all_conns.append(conn)
            return conn

        def _reset_conn():
            conn = getattr(thread_local, "conn", None)
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
                thread_local.conn = None

        def _fetch_one(item):
            obj_name, obj_hash, h_lower, obj_size, obj_dir_path, obj_path = item
            if cancel_event.is_set():
                return None

            path_part = "/" + obj_hash[:2] + "/" + obj_hash
            obj_url = "https://" + host + path_part
            data = None

            for attempt in range(2):
                try:
                    conn = _get_conn()
                    conn.request("GET", path_part, headers={"User-Agent": "KodaLauncher/1.0"})
                    resp = conn.getresponse()
                    status = resp.status
                    body = resp.read()
                    if status == 200:
                        data = body
                        break
                    if status in (301, 302, 303, 307, 308):
                        loc = resp.getheader("Location")
                        if not loc:
                            raise ManifestServiceError(
                                "Error HTTP %d sin Location al descargar objeto %s" % (status, obj_url)
                            )
                        req = urllib.request.Request(
                            urllib.parse.urljoin(obj_url, loc),
                            headers={"User-Agent": "KodaLauncher/1.0"},
                        )
                        with urllib.request.urlopen(req, timeout=self._timeout) as r2:
                            data = r2.read()
                        break
                    raise ManifestServiceError(
                        "Error HTTP %d al descargar objeto %s" % (status, obj_url)
                    )
                except ManifestServiceError:
                    raise
                except (http.client.HTTPException, ConnectionError, TimeoutError, socket.timeout, OSError) as e:
                    _reset_conn()
                    if attempt == 0 and not cancel_event.is_set():
                        continue
                    raise ManifestServiceError(
                        "Error de red al descargar objeto %s: %s" % (obj_url, e)
                    ) from e

            os.makedirs(obj_dir_path, exist_ok=True)
            temp_name = "_temp_%s_%d.download" % (h_lower, threading.get_ident())
            temp_path = os.path.join(obj_dir_path, temp_name)

            try:
                with open(temp_path, "wb") as f:
                    f.write(data)
            except OSError as e:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                raise ManifestServiceError(
                    "Error al escribir asset temporal %s: %s" % (temp_path, e)
                ) from e

            # Verificar temporal ANTES de reemplazar el archivo definitivo
            if verify and not _verify_file(temp_path, obj_hash, obj_size):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                raise ManifestServiceError(
                    "Fallo la verificación de integridad de asset '%s' para versión '%s'"
                    % (obj_name, version.id)
                )

            try:
                _ensure_dir(obj_path)
                os.replace(temp_path, obj_path)
            except OSError as e:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                raise ManifestServiceError(
                    "Error al sustituir asset %s: %s" % (obj_path, e)
                ) from e

            return obj_path

        try:
            with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(to_download)))) as ex:
                futures = [ex.submit(_fetch_one, item) for item in to_download]
                try:
                    for fut in as_completed(futures):
                        res = fut.result()
                        if res is not None:
                            results.append(res)
                except Exception:
                    cancel_event.set()
                    raise
        finally:
            with conns_lock:
                for conn in all_conns:
                    try:
                        conn.close()
                    except OSError:
                        pass

        return tuple(results)

    def download_libraries_with_os(self, version, target_os="windows", target_arch="x86_64", verify=True):
        """Alias de download_libraries con SO/arch por defecto windows/x86_64."""
        return self.download_libraries(version, target_os=target_os, target_arch=target_arch, verify=verify)


def fetch_version_download(version_id, *, timeout=DEFAULT_TIMEOUT, base_dir=None, components=("client", "server"), target_os="windows", target_arch="x86_64"):
    """Convenience function: descarga los componentes y bibliotecas de una versión por ID."""
    from app.services.version_manifest_service import VersionManifestService

    manifest_svc = VersionManifestService()
    details_svc = VersionDetailsService(timeout=timeout)
    dsvc = VersionDownloadService(timeout=timeout, base_dir=base_dir)

    # Buscar versión en el manifiesto
    manifest = manifest_svc.fetch_manifest()
    vi = manifest_svc.find_version(version_id)
    if vi is None:
        raise ManifestServiceError("Versión '%s' no encontrada en el manifiesto" % version_id)

    # Obtener detalles
    metadata = details_svc._fetch_version_metadata(vi.url)

    # Crear VersionDetails mínima
    from app.services.version_details_service import VersionDetails
    v = VersionDetails(
        id=vi.id,
        type=vi.type,
        time=None,
        release_time=None,
        version=vi.id,
        uuid="",
        minecraftArguments="",
        jvmArguments="",
        mainClass="",
        assetIndex=vi.assetIndex,
        assetIndexUrl=vi.assetIndex.url if vi.assetIndex else None,
        assetIndexSha1=vi.assetIndex.sha1 if vi.assetIndex else None,
        libraries=metadata.get("libraries", []),
        gameVersion=None,
        inheritFrom=None,
        minimumLauncherVersion=21,
        clientIcon=None,
        serverToolable=None,
        prerelease=None,
        leanLaunch=None,
        javaVersion=None,
        complianceLevel=None,
        authenticationUrl=None,
        logging=None,
        downloads=metadata.get("downloads"),
    )

    # Descargar cliente/servidor
    client_result = dsvc.download_client(v)
    server_result = dsvc.download_server(v)

    # Descargar bibliotecas compatibles con el SO actual
    lib_results = dsvc.download_libraries_with_os(v, target_os=target_os, target_arch=target_arch, verify=True)

    # Retornar todo combinado
    all_results = []
    for r in [client_result, server_result] + list(lib_results):
        if r and r != SKIPPED:
            all_results.append(r)

    return tuple(all_results)