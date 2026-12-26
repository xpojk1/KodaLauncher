"""Pruebas EN LINEA del Bloque 4 (instalación Vanilla real contra Mojang).

Requisitos reales:
  * Internet saliente hacia piston-meta.mojang.com, piston-data.mojang.com y
    resources.download.minecraft.net.
  * Sin dependencias de terceros: solo stdlib (urllib, json, tempfile, platform).
  * Aislamiento total: los perfiles y assets se descargan en directorios
    temporales del sistema; el repositorio no se ensucia.

Qué se verifica:
  A. Instalación real y COMPLETA de una versión estable vía
     install_vanilla_version(): manifiesto real -> detalles reales ->
     client.jar real -> bibliotecas reales filtradas por SO -> assets reales
     vía split endpoint -> JSON original reconstruido -> metadata -> validación.
  B. Comparación del contenido del <id>.json guardado contra el JSON REAL de
     Mojang. Nota: el JSON guardado es una reconstrucción de 5 claves
     (id, type, url, release_time, sha1) feita por installation_service, no un
     volcado byte a byte de Mojang; por eso la comparación es semántica sobre
     las claves reconstruidas, no de bytes.
  C. Filtrado nativo correcto: toda biblioteca con reglas de SO que excluyan
     windows/x86_64 debe quedar fuera ("" en el resultado) en Windows x64.
  D. Descarga real de assets vía split endpoint
     resources.download.minecraft.net/<hash[0:2]>/<hash>, con SHA-1 verificado.
  E. Un segundo perfil con otra versión vanilla instala de forma limpia.

Las fallas de red se reportan como [FAIL]; no se ocultan ni se aprueban.
"""

import sys
import os
import json
import time
import platform
import tempfile
import urllib.request
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.core.profile_manager import ProfileManager
from app.services.version_manifest_service import VersionManifestService
from app.services.version_details_service import VersionDetailsService
from app.services.version_download_service import (
    VersionDownloadService,
    SKIPPED,
    _is_library_compatible,
    _extract_library_downloads,
)
from app.services.installation_service import install_vanilla_version

passed = 0
failed = 0
failures = []


def test(name, condition, detail=""):
    """Reporta un resultado en ASCII seguro para consolas Windows."""
    global passed, failed
    if condition:
        passed += 1
        print("[PASS] " + name)
    else:
        failed += 1
        line = "[FAIL] " + name
        if detail:
            line += " :: " + str(detail)
        print(line)
        failures.append(name)


def http_get_bytes(url, timeout=60):
    """Descarga binarios reales de Mojang (para verificar contenido)."""
    req = urllib.request.Request(url, headers={"User-Agent": "KodaLauncher-Test"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_get_json(url, timeout=60):
    """Descarga JSON real de Mojang."""
    raw = http_get_bytes(url, timeout=timeout)
    return json.loads(raw.decode("utf-8"))


def sha1_of_bytes(data):
    """SHA-1 hex en minúsculas (stdlib)."""
    import hashlib
    return hashlib.sha1(data).hexdigest()


# ---------------------------------------------------------------------------
# Preparación: servicios reales hacia Mojang
# ---------------------------------------------------------------------------
print("=" * 72)
print("Bloque 4 - Pruebas EN LINEA (Mojang real)")
print("=" * 72)

tmp_root = tempfile.mkdtemp(prefix="koda_b4_online_")
profiles_file = os.path.join(tmp_root, "profiles.json")
instances_dir = os.path.join(tmp_root, "instances")
download_base = os.path.join(tmp_root, "download_root")

print(f"Directorio temporal de pruebas: {tmp_root}")
print(f"SO detectado: {platform.system()} {platform.machine()}")
print()

# Versiones objetivo: una estable clásica (con minecraftArguments legacy y
# assetIndex pre-1.6) y una estable moderna.
VERSION_ID = "1.4.7"
VERSION_ID_2 = "1.12.2"

pm = ProfileManager(profiles_file=profiles_file, instances_dir=instances_dir)

# El ProfileManager aislado no tiene perfil seleccionado: se crea y selecciona
# uno de pruebas vía API pública (create_profile / select_profile). Sin esto,
# install_vanilla_version() falla en Paso 1 con "No hay perfil seleccionado".
prof, perr = pm.create_profile("b4-online-test")
test("0a. create_profile() de pruebas exitoso", prof is not None, perr)
if prof is not None:
    ok_sel, serr = pm.select_profile(prof["id"])
    test("0b. select_profile() de pruebas exitoso", ok_sel, serr)

msvc = VersionManifestService()
dsvc = VersionDetailsService()
vds = VersionDownloadService(base_dir=download_base)

# ---------------------------------------------------------------------------
# TEST 1: manifiesto real accesible y versión objetivo presente
# ---------------------------------------------------------------------------
print("- TEST 1: manifiesto real de Mojang")
try:
    manifest = msvc.fetch_manifest()
    v_info = msvc.find_version(VERSION_ID)
    test("1a. fetch_manifest() devuelve versiones reales",
         len(manifest.versions) > 0,
         f"versiones={len(manifest.versions) if manifest else 'None'}")
    test("1b. find_version('1.4.7') existe en el manifiesto real",
         v_info is not None and v_info.id == VERSION_ID,
         f"v_info={v_info}")
except Exception as exc:
    test("1a. fetch_manifest() devuelve versiones reales", False, exc)
    test("1b. find_version('1.4.7') existe en el manifiesto real", False, exc)

# ---------------------------------------------------------------------------
# TEST 2: instalación real COMPLETA de 1.4.7
# ---------------------------------------------------------------------------
print("- TEST 2: install_vanilla_version() con 1.4.7 (real)")
t0 = time.time()
status, error = install_vanilla_version(
    pm, msvc, dsvc, vds, version_id=VERSION_ID,
)
elapsed = time.time() - t0

ok_install = status is not None
test("2a. install_vanilla_version() no retorna error", ok_install, error)

if ok_install:
    test("2b. success dict arranca con la clave 'version_id'",
         "version_id" in status and status["version_id"] == VERSION_ID,
         f"keys={list(status.keys())}")
    test("2c. client_jar existe en disco",
         status.get("client_jar_exists") is True,
         status.get("client_jar"))
    test("2d. version_dir no está vacío",
         bool(os.listdir(status["version_dir"])),
         status.get("version_dir"))
    test("2e. original_json_saved=True",
         status.get("original_json_saved") is True,
         status.get("original_json"))
    test("2f. metadata_saved=True",
         status.get("metadata_saved") is True,
         status.get("metadata"))

    # 2g: tamaño real del client.jar descargado
    cj = status["client_jar"]
    cj_size = os.path.getsize(cj) if os.path.isfile(cj) else 0
    test("2g. client.jar descargado tiene tamaño > 1 MB", cj_size > 1_000_000,
         f"size={cj_size}")

    # 2h: bibliotecas descargadas — el servicio reporta un CONTADOR int
    # (installation_service.py líneas 428-429), no una lista de rutas.
    libs_count = status.get("libs_downloaded", 0)
    test("2h. hay bibliotecas reales descargadas",
         isinstance(libs_count, int) and libs_count > 0,
         f"libs_downloaded={libs_count!r}")

    # 2i: assets descargados — también contador int.
    assets_count = status.get("assets_downloaded", 0)
    test("2i. hay assets descargados",
         isinstance(assets_count, int) and assets_count > 0,
         f"assets_downloaded={assets_count!r}")

    # 2j: no quedan .tmp residuales en el directorio de la versión
    tmp_leftovers = []
    for root_dir, _dirs, files in os.walk(status["version_dir"]):
        for f in files:
            if f.endswith(".tmp"):
                tmp_leftovers.append(os.path.join(root_dir, f))
    test("2j. no hay archivos .tmp residuales", not tmp_leftovers,
         tmp_leftovers[:3])

    print(f"    Instalación completada en {elapsed:.1f}s")
else:
    test("2b. success dict arranca con la clave 'version_id'", False, error)
    test("2c. client_jar existe en disco", False, error)
    test("2d. version_dir no está vacío", False, error)
    test("2e. original_json_saved=True", False, error)
    test("2f. metadata_saved=True", False, error)
    test("2g. client.jar descargado tiene tamaño > 1 MB", False, error)
    test("2h. hay bibliotecas reales descargadas", False, error)
    test("2i. hay assets descargados", False, error)
    test("2j. no hay archivos .tmp residuales", False, error)

# ---------------------------------------------------------------------------
# TEST 3: comparación del JSON guardado contra el JSON REAL de Mojang
# ---------------------------------------------------------------------------
# El JSON guardado por installation_service es una RECONSTRUCCIÓN de 5 claves
# (id, type, url, release_time, sha1), no un volcado byte a byte de Mojang.
# Por eso se compara el contenido PARSEADO contra los metadatos oficiales.
print("- TEST 3: JSON guardado vs JSON real de Mojang")
if ok_install:
    saved_json_path = status["original_json"]
    try:
        with open(saved_json_path, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        test("3a. el JSON guardado se lee y parsea", True)
        test("3b. contiene exactamente las 5 claves reconstruidas",
             set(saved.keys()) == {"id", "type", "url", "release_time", "sha1"},
             f"keys={sorted(saved.keys())}")
        test("3c. 'id' coincide con la versión instalada",
             saved.get("id") == VERSION_ID, saved.get("id"))
        test("3d. 'url' coincide con la URL oficial del manifiesto",
             saved.get("url") == (v_info.url if v_info else None),
             saved.get("url"))
        test("3e. 'sha1' coincide con el sha1 oficial",
             saved.get("sha1") == (v_info.sha1 if v_info else None),
             saved.get("sha1"))
        test("3f. 'type' coincide con el tipo oficial",
             saved.get("type") == (v_info.type if v_info else None),
             saved.get("type"))
    except Exception as exc:
        test("3a. el JSON guardado se lee y parsea", False, exc)
        for n in "bcdef":
            test(f"3{n}. (no evaluado por error de lectura)", False, exc)
else:
    for n in "abcdef":
        test(f"3{n}. (instalación fallida, no evaluado)", False, "ver TEST 2")

# ---------------------------------------------------------------------------
# TEST 4: filtrado nativo correcto para Windows x64
# ---------------------------------------------------------------------------
print("- TEST 4: filtrado de bibliotecas nativas (windows/x86_64)")
if ok_install:
    try:
        details = dsvc.get_version_details(VERSION_ID)
    except Exception as exc:
        details = None
        test("4a. get_version_details() en línea", False, exc)

    if details is not None:
        test("4a. get_version_details() en línea", True)
        libs_raw = list(details.libraries)
        print(f"    Bibliotecas totales de {VERSION_ID}: {len(libs_raw)}")

        # 4b: bibliotecas compatibles y con artefacto descargable
        valid_libraries = [
            lib for lib in libs_raw if isinstance(lib, dict)
        ]

        results = vds.download_libraries(
            details,
            target_os="windows",
            target_arch="x86_64",
            verify=True,
        )

        pairs = list(zip(valid_libraries, results))

        expected_downloadable = [
            lib for lib in valid_libraries
            if (
                _is_library_compatible(lib, "windows", "x86_64")
                and _extract_library_downloads(lib) is not None
            )
        ]

        downloadable_pairs = [
            (lib, result)
            for lib, result in pairs
            if (
                _is_library_compatible(lib, "windows", "x86_64")
                and _extract_library_downloads(lib) is not None
            )
        ]

        valid_download_results = all(
            result == SKIPPED
            or (
                isinstance(result, str)
                and bool(result)
                and os.path.isfile(result)
            )
            for _, result in downloadable_pairs
        )

        test(
            "4b. bibliotecas compatibles descargables verificadas",
            bool(expected_downloadable)
            and len(downloadable_pairs) == len(expected_downloadable)
            and valid_download_results,
            f"esperadas={len(expected_downloadable)}, "
            f"resultados={len(downloadable_pairs)}",
        )

        # 4c: las bibliotecas incompatibles deben quedar excluidas
        incompatible_pairs = [
            (lib, result)
            for lib, result in pairs
            if not _is_library_compatible(lib, "windows", "x86_64")
        ]

        leaked = [
            lib.get("name", "<sin nombre>")
            for lib, result in incompatible_pairs
            if result != ""
        ]

        test(
            "4c. bibliotecas incompatibles excluidas",
            not leaked,
            leaked[:5],
        )

        # 4d: un resultado por cada biblioteca diccionario
        test(
            "4d. correspondencia entre bibliotecas y resultados",
            len(results) == len(valid_libraries),
            f"resultados={len(results)}, "
            f"bibliotecas_validas={len(valid_libraries)}",
        )
    else:
        for n in "bcd":
            test(f"4{n}. (sin detalles, no evaluado)", False, "ver 4a")
else:
    for n in "abcd":
        test(f"4{n}. (instalación fallida, no evaluado)", False, "ver TEST 2")

# ---------------------------------------------------------------------------
# TEST 5: descarga real de assets vía split endpoint
# ---------------------------------------------------------------------------
print("- TEST 5: assets reales vía split endpoint")
if ok_install:
    try:
        details = dsvc.get_version_details(VERSION_ID)
        ai = details.assetIndex or {}
        ai_url = ai.get("url")
        ai_sha1 = ai.get("sha1")
        test("5a. assetIndex resuelto con url", bool(ai_url), ai_url)

        if ai_url:
            ai_data = http_get_json(ai_url)
            objects = ai_data.get("objects") or {}
            test("5b. índice de assets descargado y parseado",
                 len(objects) > 0, f"objetos={len(objects)}")

            # Tomar el objeto más pequeño para descargar rápido.
            smallest = None
            for name, meta in objects.items():
                size = meta.get("size", 0)
                if smallest is None or size < smallest[1]:
                    smallest = (name, size, meta)
            if smallest:
                name, size, meta = smallest
                h = meta.get("hash")
                url = (f"https://resources.download.minecraft.net/"
                       f"{h[0:2]}/{h}")
                data = http_get_bytes(url)
                test("5c. objeto de assets descargado vía split endpoint",
                     len(data) == size, f"size={len(data)} esperado={size}")
                test("5d. SHA-1 del objeto coincide con el del índice",
                     sha1_of_bytes(data) == h, sha1_of_bytes(data))
            else:
                test("5c. objeto de assets descargado vía split endpoint",
                     False, "índice sin objetos")
                test("5d. SHA-1 del objeto coincide con el del índice",
                     False, "índice sin objetos")

            # 5e: comprobar el contador de assets descargados
            assets_count = status.get("assets_downloaded", 0)
            test(
                "5e. assets descargados correctamente",
                isinstance(assets_count, int) and assets_count > 0,
                f"assets_downloaded={assets_count!r}",
            )
        else:
            test("5a. assetIndex resuelto con url", False, "sin url")
            test("5b. índice de assets descargado y parseado", False, "sin url")
            test("5c. objeto de assets descargado vía split endpoint",
                 False, "sin url")
            test("5d. SHA-1 del objeto coincide con el del índice",
                 False, "sin url")
            test("5e. assets en disco no vacíos", False, "sin url")
    except Exception as exc:
        test("5a. assetIndex resuelto con url", False, exc)
else:
    for n in "abcde":
        test(f"5{n}. (instalación fallida, no evaluado)", False, "ver TEST 2")

# ---------------------------------------------------------------------------
# TEST 6: segunda instalación independiente (1.12.2) en el mismo ProfileManager
# ---------------------------------------------------------------------------
print("- TEST 6: segunda instalación independiente (1.12.2)")
try:
    status2, error2 = install_vanilla_version(
        pm, msvc, dsvc, vds, version_id=VERSION_ID_2,
    )
    ok2 = status2 is not None
    test("6a. segunda instalación sin error", ok2, error2)
    if ok2:
        test("6b. version_id correcto", status2.get("version_id") == VERSION_ID_2,
             status2.get("version_id"))
        prev_jar = status.get("client_jar") if status else None
        test("6c. client_jar distinto y presente",
             status2.get("client_jar") != prev_jar
             and os.path.isfile(status2.get("client_jar", "")),
             status2.get("client_jar"))
        test("6d. metadata guardada", status2.get("metadata_saved") is True,
             status2.get("metadata"))
    else:
        for n in "bcd":
            test(f"6{n}. (segunda instalación fallida)", False, error2)
except Exception as exc:
    test("6a. segunda instalación sin error", False, exc)
    for n in "bcd":
        test(f"6{n}. (excepción)", False, exc)

# ---------------------------------------------------------------------------
# Resumen
# ---------------------------------------------------------------------------
print()
print("=" * 72)
print(f"RESULTADO: {passed} pass / {failed} fail")
if failures:
    print("Pruebas fallidas:")
    for f in failures:
        print(f"  - {f}")
print("=" * 72)
sys.exit(0 if failed == 0 else 1)