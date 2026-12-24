import sys, os, json
sys.path.insert(0, '.')
from app.services.installation_service import install_vanilla_version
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

print('BLOQUE 4: Pruebas Offline de InstallationService')
print('')

pm = ProfileManager()
manifest_svc = VersionManifestService()
details_svc = VersionDetailsService()

# Test 1: Perfil inexistente
print('--- Test 1: Perfil inexistente ---')
result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=manifest_svc,
    details_svc=details_svc,
    download_svc=VersionDownloadService(),
    profile_id='nonexistent-profile-id',
    version_id='26.4'
)
test("1. Error retornado", err is not None, "Error retornado para perfil inexistente", "No error retornado")
test("1b. Menciona perfil", err is not None and 'nonexistent' in err.lower(), "Message mentions profile", "No mention")

# Test 2: Versión inexistente
print('--- Test 2: Versión inexistente ---')
result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=manifest_svc,
    details_svc=details_svc,
    download_svc=VersionDownloadService(),
    profile_id=None,
    version_id='versión_que_no_existe_99999'
)
test("2. Error retornado", err is not None, "Error retornado para versión inexistente", "No error retornado")
test("2b. Menciona versión", err is not None and 'no encontrada' in err.lower(), "Message mentions version", "No mention")

# Test 3: Perfil seleccionado se conserva
print('--- Test 3: Perfil seleccionado se conserva ---')
selected_before = pm.get_selected_profile_id()
print('  Perfil seleccionado antes:', selected_before)
result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=manifest_svc,
    details_svc=details_svc,
    download_svc=VersionDownloadService(),
    profile_id=None,
    version_id='versión_que_no_existe_99999'
)
selected_after = pm.get_selected_profile_id()
print('  Perfil seleccionado después:', selected_after)
test("3. Perfil conserved", selected_before == selected_after, "Perfil conserved", "Perfil modified")

# Test 4: Escritura de metadatos (fallback path)
print('--- Test 4: Escritura de metadatos ---')
# Usar versión 26.4 que falla en get_version_details pero debería manejarse
result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=manifest_svc,
    details_svc=details_svc,
    download_svc=VersionDownloadService(),
    profile_id=None,
    version_id='26.4'
)
# Verificar directorios creados independientemente
inst_base = pm.instances_path
version_dir = inst_base / 'versions' / '26.4'
v_json = version_dir / '26.4.json'
meta_json = version_dir / 'version_metadata.json'
test("4a. version_dir existe", version_dir.exists(), "Directorio creado", "No creado")
test("4b. mojang JSON", v_json.exists(), "JSON Mojang guardado", "No guardado")
test("4c. metadata JSON", meta_json.exists(), "version_metadata.json creado", "No creado")

# Test 5: JSON original de Mojang
print('--- Test 5: JSON original de Mojang ---')
if v_json.exists():
    with open(v_json, 'r', encoding='utf-8') as f:
        data = json.load(f)
    test("5a. Tiene id", 'id' in data, "JSON tiene field id", "No tiene id")
    test("5b. Tiene type", 'type' in data, "JSON tiene field type", "No tiene type")
else:
    test("5a. Tiene id", False, "JSON original tiene field id", "No tiene field id")
    test("5b. Tiene type", False, "JSON original tiene field type", "No tiene field type")

# Test 6: Estructura de directorios
print('--- Test 6: Estructura de directorios ---')
test("6a. Directorio existe", version_dir.exists(), "versions/26.4/ existe", "No existe")

print()
print('RESUMEN')
print('  Aprobados:', passed)
print('  Fallados:', failed)
print('  Total:', passed + failed)
if failed == 0:
    print('  ¡Todas las pruebas pasaron!')
else:
    print('  Algunas pruebas fallaron')
sys.exit(0 if failed == 0 else 1)