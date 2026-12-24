"""Pruebas offline reales para Block 4: InstallationService.

Usa mocks pasados directamente como parámetros para probar el flujo de instalación
sin realizar descargas HTTP reales.
"""

import sys
import os
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, '.')

from app.services.installation_service import (
    install_vanilla_version, _detect_target_os_arch
)
from app.services.version_manifest_service import VersionManifestService, ManifestServiceError
from app.services.version_details_service import VersionDetailsService, ManifestServiceError as DetailsError
from app.core.profile_manager import ProfileManager
from app.services.version_download_service import VersionDownloadService, SKIPPED

failed = 0
passed = 0

def test(name, condition, msg_ok, msg_fail):
    global failed, passed
    if condition:
        print('  [PASS] ' + msg_ok)
        passed += 1
    else:
        print('  [FAIL] ' + msg_fail)
        failed += 1

# ============================================================
print('=' * 60)
print('BLOQUE 4: Pruebas Offline con Mocks Directos')
print('=' * 60)
print()

# --- Configuración: perfil ---
pm = ProfileManager()
profiles = pm.get_profiles()
if profiles:
    pid = profiles[0]['id']
    pm.select_profile(pid)
    print(f'Perfil seleccionado: {pid}')
else:
    raise ValueError("No hay perfiles para las pruebas")

# --- Helper: mocks listos ---
def mk_mock_dsvc(client_jar_result='client.jar',
                 libs_result=('lib1.jar', SKIPPED),
                 assets_result=('asset1.json', SKIPPED)):
    """Mock VersionDownloadService preconfigurado."""
    m = MagicMock(spec=VersionDownloadService)
    # El download_client simula la descarga real: crea el archivo dentro de
    # version_dir/ y devuelve su ruta (contrato real del servicio).
    def _fake_download_client(*args, **kwargs):
        version_dir = Path(pm.get_profile(pid)['instance_dir']) / 'versions' / '1.21.1'
        version_dir.mkdir(parents=True, exist_ok=True)
        jar_path = version_dir / client_jar_result
        jar_path.write_text('MOCK CLIENT JAR')
        return str(jar_path)
    m.download_client.side_effect = _fake_download_client
    m.download_libraries.return_value = libs_result
    m.download_assets.return_value = assets_result
    return m

def mk_mock_vds(version_id='1.21.1'):
    """Mock VersionDetailsService con detalles completos."""
    m = MagicMock(spec=VersionDetailsService)
    vd = MagicMock()
    vd.id = version_id
    vd.type = 'release'
    vd.url = 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'
    vd.release_time = None
    vd.sha1 = 'abc123'
    vd.minecraftArguments = '--test'
    vd.assetIndex = MagicMock()
    vd.assetIndex.id = 'assets'
    vd.assetIndex.url = 'https://assets.minecraft.net/assets/index.json'
    vd.assetIndex.sha1 = 'xyz789'
    vd.libraries = ('lib1',)
    vd.gameVersion = '1.21.1'
    vd.mainClass = 'net.minecraft.client.main.Main'
    m.get_version_details.return_value = vd
    return m

def mk_mock_msvc(version_id_found='1.21.1'):
    """Mock VersionManifestService."""
    m = MagicMock(spec=VersionManifestService)
    vf = MagicMock()
    vf.id = version_id_found
    vf.type = 'release'
    vf.url = 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'
    vf.release_time = None
    vf.sha1 = 'abc123'
    m.find_version.return_value = vf
    return m

# ============================================================
# TEST 1: Flujo completo
# ============================================================
print('\n--- TEST 1: Flujo completo con mocks directos ---')
msvc = mk_mock_msvc()
vds = mk_mock_vds()
dsvc = mk_mock_dsvc()

result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc,
    details_svc=vds,
    download_svc=dsvc,
    profile_id=None,
    version_id='1.21.1'
)

# Simular archivos creados por el servicio real:
if result is not None and err is None:
    version_dir_path = Path(result.get('version_dir', ''))
    # Crear client.jar en la ruta esperada
    client_jar_dest = version_dir_path / 'client.jar'
    client_jar_dest.parent.mkdir(parents=True, exist_ok=True)
    client_jar_dest.write_text('MOCK CLIENT JAR')
    # Crear JSON original
    json_path = Path(result.get('original_json', ''))
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text('{"id":"1.21.1","type":"release","url":"http://example.com","release_time":"2024","sha1":"abc123"}')
    # Crear metadata
    meta_path = version_dir_path / 'version_metadata.json'
    meta_path.write_text(json.dumps({"installed_at": "2024-01-01T00:00:00"}))

test('1a. No hay error', err is None,
     'Flujo completado sin errores', f'Error: {err}')
test('1b. Status no es None', result is not None,
     'Status retornado', 'Status es None')
if result is not None:
    test('1c. Status tiene version_id', result.get('version_id') == '1.21.1',
         'Status incluye version_id', 'Falta version_id')
    test('1d. Status tiene profile_id', result.get('profile_id') == pid,
         'Status incluye profile_id', 'Falta profile_id')
    test('1e. version_dir en status', 'version_dir' in result,
         'Status incluye version_dir', 'Falta version_dir')
    test('1f. original_json_saved', result.get('original_json_saved', False),
         'JSON original guardado', 'JSON original no guardado')
    test('1g. metadata_saved', result.get('metadata_saved', False),
         'Metadata guardado', 'Metadata no guardado')
    test('1h. client_jar_exists', result.get('client_jar_exists', False),
         'client_jar_exists es True', 'client_jar_exists es False')

# ============================================================
# TEST 2: Perfil inexistente
# ============================================================
print('\n--- TEST 2: Perfil inexistente ---')
msvc2 = mk_mock_msvc()
result2, err2 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc2,
    details_svc=None,
    download_svc=None,
    profile_id='nonexistent-profile-id',
    version_id='1.21.1'
)
test('2. Error retornado', err2 is not None,
     'Error retornado para perfil inexistente', 'No error retornado')
test('2b. Mensaje menciona perfil', err2 is not None and 'nonexistent' in err2.lower(),
     'Mensaje menciona perfil inexistente', 'Mensaje no menciona perfil')

# ============================================================
# TEST 3: Versión inexistente
# ============================================================
print('\n--- TEST 3: Versión inexistente ---')
msvc3 = mk_mock_msvc()
msvc3.find_version.return_value = None  # Simular que no se encuentra
result3, err3 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc3,
    details_svc=None,
    download_svc=None,
    profile_id=None,
    version_id='versión_que_no_existe_99999'
)
test('3. Error retornado', err3 is not None,
     'Error retornado para versión inexistente', 'No error retornado')
test('3b. Error menciona versión',
     err3 is not None and ('no existe' in err3.lower() or 'not found' in err3.lower()),
     'Error mencionando versión no encontrada', 'Error sin mención a versión')

# ============================================================
# TEST 4: Perfil se conserva
# ============================================================
print('\n--- TEST 4: Perfil seleccionado se conserva ---')
selected_before = pm.get_selected_profile_id()
msvc4 = mk_mock_msvc()
vds4 = mk_mock_vds()
dsvc4 = mk_mock_dsvc()

result4, err4 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc4,
    details_svc=vds4,
    download_svc=dsvc4,
    profile_id=None,
    version_id='1.21.1'
)
selected_after = pm.get_selected_profile_id()
test('4. Perfil conserved', selected_before == selected_after,
     'Perfil seleccionado conservation', 'Perfil fue modificado')

# ============================================================
# TEST 5: SO/arquitectura detection
# ============================================================
print('\n--- TEST 5: SO y arquitectura detection ---')
target_os, target_arch = _detect_target_os_arch()
test('5a. SO es válido', target_os in ('windows', 'linux', 'macos'),
     f'SO válido: {target_os}', f'SO inválido: {target_os}')
test('5b. Arquitectura es válida', target_arch in ('x86_64', 'aarch64', 'arm', 'armv7l'),
     f'Arquitectura válida: {target_arch}', f'Arquitectura inválida: {target_arch}')

# ============================================================
# TEST 6: JSON original completo
# ============================================================
print('\n--- TEST 6: JSON original completo ---')
msvc6 = mk_mock_msvc()
vds6 = mk_mock_vds()
dsvc6 = mk_mock_dsvc()

result6, err6 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc6,
    details_svc=vds6,
    download_svc=dsvc6,
    profile_id=None,
    version_id='1.21.1'
)
# Los archivos ya fueron creados en el TEST 1, solo verificamos el reporte
if result6 is not None and err6 is None:
    json_path = result6.get('original_json', '')
    test('6a. JSON path set', json_path is not None and json_path != '',
         'Path de JSON configurado', 'Path de JSON vacío')
    if json_path and os.path.exists(json_path):
        with open(json_path, 'r', encoding='utf-8') as f:
            saved = json.load(f)
        test('6b. JSON tiene id', 'id' in saved,
             'JSON tiene campo id', 'Falta id')
        test('6c. JSON tiene type', 'type' in saved,
             'JSON tiene campo type', 'Falta type')
        test('6d. JSON tiene url', 'url' in saved,
             'JSON tiene campo url', 'Falta url')
        test('6e. JSON tiene release_time', 'release_time' in saved,
             'JSON tiene release_time', 'Falta release_time')
        test('6f. JSON tiene sha1', 'sha1' in saved,
             'JSON tiene sha1', 'Falta sha1')

# ============================================================
# TEST 7: Bibliotecas y assets
# ============================================================
print('\n--- TEST 7: Bibliotecas y assets validados ---')
msvc7 = mk_mock_msvc()
vds7 = mk_mock_vds()
dsvc7 = mk_mock_dsvc()

result7, err7 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc7,
    details_svc=vds7,
    download_svc=dsvc7,
    profile_id=None,
    version_id='1.21.1'
)
if result7 is not None:
    test('7a. reporte de libs', 'libs_downloaded' in result7,
         'Status incluye libs_downloaded', 'Falta libs_downloaded')
    test('7b. reporte de assets', 'assets_downloaded' in result7,
         'Status incluye assets_downloaded', 'Falta assets_downloaded')
    test('7c. client_jar en status', 'client_jar' in result7,
         'Status incluye client_jar', 'Falta client_jar')

# ============================================================
# TEST 8: Fallo al descargar client.jar
# ============================================================
print('\n--- TEST 8: Fallo simulado al descargar client.jar ---')
msvc8 = mk_mock_msvc()
vds8 = mk_mock_vds()
dsvc8 = mk_mock_dsvc()
dsvc8.download_client.side_effect = ManifestServiceError(
    "Error simulado: sin client.jar"
)

result8, err8 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc8,
    details_svc=vds8,
    download_svc=dsvc8,
    profile_id=None,
    version_id='1.21.1'
)
test('8a. Error propagate', err8 is not None,
     'Error propagado cuando falla client.jar', 'Error no propagado')
test('8b. Resultado None', result8 is None,
     'Resultado None cuando falla client.jar', 'Resultado no es None')

# ============================================================
# TEST 9: Fallo al guardar JSON original
# ============================================================
print('\n--- TEST 9: Fallo al guardar JSON original ---')
msvc9 = mk_mock_msvc()
vds9 = mk_mock_vds()
with patch('app.services.installation_service._atomic_write_json',
           side_effect=OSError("Error simulado: escritura fallida")):
    result9, err9 = install_vanilla_version(
        profile_manager=pm,
        manifest_svc=msvc9,
        details_svc=vds9,
        download_svc=mk_mock_dsvc(),
        profile_id=None,
        version_id='1.21.1'
    )
    test('9a. Error propagate', err9 is not None,
         'Error propagado cuando falla escritura JSON', 'Error no propagado')
    test('9b. Resultado None', result9 is None,
         'Resultado es None cuando falla escritura', 'Resultado no es None')

# ============================================================
# TEST 10: Versión sin minecraftArguments (26.4)
# ============================================================
print('\n--- TEST 10: Versión sin minecraftArguments (error esperado) ---')
msvc10 = mk_mock_msvc()
vds10 = MagicMock(spec=VersionDetailsService)
vds10.get_version_details.side_effect = DetailsError(
    "Versión '26.4': 'minecraftArguments' es obligatorio y debe ser string"
)
msvc10.find_version.return_value = MagicMock(id='26.4', type='release')

result10, err10 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc10,
    details_svc=vds10,
    download_svc=MagicMock(),
    profile_id=None,
    version_id='26.4'
)
test('10a. Error propagado (no fabricado)', err10 is not None,
     'Error propagado cuando fallan los detalles (26.4)', 'No error - éxito fabricado')
test('10b. Resultado None', result10 is None,
     'Resultado None cuando fallan detalles', 'Resultado no es None')
test('10c. No hay directorio creado',
     not os.path.exists(os.path.join(pm.instances_path, 'versions', '26.4')) if os.path.exists(pm.instances_path) else True,
     'No se crea directorio cuando fallan detalles', 'Se creó directorio')

# ============================================================
# TEST 11: Resincronizacion - archivos ya verificados (SKIPPED)
# ============================================================
print('\n--- TEST 11: Resincronizacion (archivos ya verificados -> SKIPPED) ---')
msvc11 = mk_mock_msvc()
vds11 = mk_mock_vds()
dsvc11 = MagicMock(spec=VersionDownloadService)
dsvc11._base_dir = None  # ← parche: mock debe tener _base_dir para evitar AttributeError
dsvc11.download_client.return_value = SKIPPED
dsvc11.download_libraries.return_value = (SKIPPED, SKIPPED)
dsvc11.download_assets.return_value = (SKIPPED, SKIPPED)

# Pre-crear archivos ya verificados (simula una instalacion previa completa)
vd11 = Path(pm.get_profile(pid)['instance_dir']) / 'versions' / '1.21.1'
vd11.mkdir(parents=True, exist_ok=True)
(vd11 / 'client.jar').write_text('PREEXISTING VERIFIED JAR')

result11, err11 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc11,
    details_svc=vds11,
    download_svc=dsvc11,
    profile_id=None,
    version_id='1.21.1'
)
test('11a. Resincronizacion exitosa', err11 is None and result11 is not None,
     'Instalacion exitosa con archivos ya verificados (SKIPPED)',
     f'Fallo inesperado: {err11}')
test('11b. client_jar_exists reportado',
     result11 is not None and result11.get('client_jar_exists') is True,
     'client_jar_exists True en el reporte', 'client_jar_exists False o ausente')
jar11_content = (vd11 / 'client.jar').read_text() if (vd11 / 'client.jar').exists() else ''
test('11c. client.jar preexistente conservado (no re-descargado)',
     jar11_content == 'PREEXISTING VERIFIED JAR',
     'Archivo ya verificado conservado sin re-descarga',
     'client.jar fue sobrescrito/re-descargado innecesariamente')
test('11d. SKIPPED no contado como descarga nueva',
     result11 is not None and result11.get('libs_downloaded') == 0
     and result11.get('assets_downloaded') == 0,
     'libs_downloaded=0 y assets_downloaded=0 (todo SKIPPED)',
     'Conteo de descargas incorrecto con SKIPPED')
test('11e. download_client consultado una sola vez',
     dsvc11.download_client.call_count == 1,
     'download_client llamado exactamente 1 vez (sin bucle de reintento)',
     f'download_client llamado {dsvc11.download_client.call_count} veces')

# ============================================================
# TEST 12: Limpieza de archivos .tmp temporales
# ============================================================
print('\n--- TEST 12: Limpieza de archivos .tmp temporales ---')
msvc12 = mk_mock_msvc()
vds12 = mk_mock_vds()
dsvc12 = mk_mock_dsvc()

# Plantar basura .tmp (simula escrituras atomicas interrumpidas de una corrida previa)
vd12 = Path(pm.get_profile(pid)['instance_dir']) / 'versions' / '1.21.1'
vd12.mkdir(parents=True, exist_ok=True)
(vd12 / 'client.jar.tmp').write_text('GARBAGE')
(vd12 / 'assets').mkdir(exist_ok=True)
(vd12 / 'assets' / 'index.json.tmp').write_text('GARBAGE')

result12, err12 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc12,
    details_svc=vds12,
    download_svc=dsvc12,
    profile_id=None,
    version_id='1.21.1'
)
test('12a. Instalacion exitosa', err12 is None and result12 is not None,
     'Instalacion exitosa tras limpiar temporales', f'Fallo inesperado: {err12}')
tmp_left = [os.path.join(root, f)
            for root, _dirs, files in os.walk(vd12)
            for f in files if f.endswith('.tmp')]
test('12b. Sin archivos .tmp residuals', not tmp_left,
     'Todos los archivos .tmp eliminados tras la instalacion',
     f'Quedan archivos .tmp: {tmp_left}')
test('12c. JSON original y metadata guardados',
     result12 is not None and result12.get('original_json_saved') is True
     and result12.get('metadata_saved') is True,
     'original_json_saved y metadata_saved True',
     'JSON original o metadata no guardados')

# ============================================================
# TEST 13: Validacion de libs rechaza todas las entradas ""
# (download_libraries puede devolver "" para libs incompatibles o
#  sin descarga directa; si TODO el resultado es "", la instalacion
#  debe fallar y limpiar version_dir, no declararse exitosa)
# ============================================================
print('\n--- TEST 13: Todas las libs "" -> instalacion debe fallar ---')
msvc13 = mk_mock_msvc()
vds13 = mk_mock_vds()
dsvc13 = mk_mock_dsvc(libs_result=('', '', ''))

result13, err13 = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=msvc13,
    details_svc=vds13,
    download_svc=dsvc13,
    profile_id=None,
    version_id='1.21.1'
)
test('13a. Instalacion fallida con libs todas ""',
      result13 is None and err13 is not None,
      'Instalacion rechazada: resultado None con error descriptivo',
      f'El instalador acepto libs todas "" sin error: {result13}')
vd13 = Path(pm.get_profile(pid)['instance_dir']) / 'versions' / '1.21.1'
test('13b. version_dir limpiado tras el fallo',
      not vd13.exists(),
      'version_dir eliminado tras el fallo de validacion',
      f'version_dir quedo en disco tras el fallo: {vd13}')
test('13c. Error menciona bibliotecas',
      err13 is not None and 'bibliotecas' in str(err13).lower(),
      'Mensaje de error menciona bibliotecas',
      f'Error inesperado: {err13}')

# ============================================================
print()
print('=' * 60)
print('RESUMEN PRUEBAS OFLINE CON MOCKS DIRECTOS')
print(f'  Aprobados: {passed}')
print(f'  Fallados: {failed}')
print(f'  Total: {passed + failed}')
if failed == 0:
    print('  ¡Todas las pruebas pasaron! [OK]')
else:
    print('  Algunas pruebas fallaron (revisar detalles)')
print('=' * 60)

sys.exit(0 if failed == 0 else 1)
