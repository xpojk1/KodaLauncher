import sys, os, json
sys.path.insert(0, '.')
from app.services.installation_service import install_vanilla_version
from app.services.version_manifest_service import VersionManifestService, ManifestServiceError
from app.services.version_details_service import VersionDetailsService, ManifestServiceError as DetailsError
from app.core.profile_manager import ProfileManager
from app.services.version_download_service import VersionDownloadService, SKIPPED

print('=' * 60)
print('BLOQUE 4: Pruebas Offline de InstallationService')
print('=' * 60)

# Setup
pm = ProfileManager()
manifest_svc = VersionManifestService()
details_svc = VersionDetailsService()

failed = 0
passed = 0

def test(name, condition, msg_ok, msg_fail):
    global failed, passed
    if condition:
        print('  [OK] ' + msg_ok)
        passed += 1
    else:
        print('  [FAIL] ' + msg_fail)
        failed += 1

print()
print('--- Test 1: Perfil inexistente (explicit) ---')
result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=manifest_svc,
    details_svc=details_svc,
    download_svc=VersionDownloadService(),
    profile_id='nonexistent-profile-id',
    version_id='26.4'
)
test("1. Perfil inexistente returns error",
     err is not None,
     "Error retornado para perfil inexistente",
     "No error retornado para perfil inexistente")
test("1b. Error message mentions perfil",
     err is not None and 'nonexistent' in err.lower(),
     "Message mentions profile issue",
     "Message doesn't mention profile issue")

print()
print('--- Test 2: Versión inexistente ---')
result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=manifest_svc,
    details_svc=details_svc,
    download_svc=VersionDownloadService(),
    profile_id=None,
    version_id='versión_que_no_existe_99999'
)
test("2. Versión inexistente returns ManifestServiceError",
     err is not None,
     "Error retornado para versión inexistente",
     "No error retornado para versión inexistente")
test("2b. Error message mentions versión",
     err is not None and 'no encontrada' in err.lower(),
     "Message mentions version issue",
     "Message doesn't mention version issue")

print()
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
test("3. Perfil conserved",
     selected_before == selected_after,
     "Perfil seleccionado conserved",
     "Perfil seleccionado was modified")

print()
print('--- Test 4: Escritura atómica de metadatos (version_metadata.json) ---')
result, err = install_vanilla_version(
    profile_manager=pm,
    manifest_svc=manifest_svc,
    details_svc=details_svc,
    download_svc=VersionDownloadService(),
    profile_id=None,
    version_id='26.4'
)

selected_id = pm.get_selected_profile_id()
inst_base = pm.instances_path
version_dir = inst_base / 'versions' / '26.4'

v_json = version_dir / '26.4.json'
meta_json = version_dir / 'version_metadata.json'

test("4a. version_dir existe",
     version_dir.exists(),
     "Directorio de versión creado",
     "Directorio de versión no creado")

test("4b. mojang JSON original existe",
     v_json.exists(),
     "JSON original de Mojang guardado",
     "JSON original de Mojang no guardado")

test("4c. version_metadata.json existe",
     meta_json.exists(),
     "version_metadata.json creado",
     "version_metadata.json no creado")

if v_json.exists():
    with open(v_json, 'r', encoding='utf-8') as f:
        data = json.load(f)
    test("4d. JSON Mojang tiene id",
         'id' in data,
         "JSON tiene field id",
         "JSON no tiene field id")
    test("4e. JSON Mojang tiene type",
         'type' in data,
         "JSON tiene field type",
         "JSON no tiene field type")

if meta_json.exists():
    with open(meta_json, 'r', encoding='utf-8') as f:
        data = json.load(f)
    test("4f. metadata JSON tiene version_id",
         'version_id' in data,
         "metadata tiene version_id",
         "metadata no tiene version_id")
    test("4g. metadata JSON tiene profile_id",
         'profile_id' in data,
         "metadata tiene profile_id",
         "metadata no tiene profile_id")
else:
    test("4f. metadata JSON tiene version_id", False,
         "metadata tiene version_id", "metadata no tiene version_id")
    test("4g. metadata JSON tiene profile_id", False,
         "metadata tiene profile_id", "metadata no tiene profile_id")

print()
print('--- Test 5: JSON original de Mojang conservado ---')
if v_json.exists():
    with open(v_json, 'r', encoding='utf-8') as f:
        data = json.load(f)
    test("5a. JSON Mojang tiene id",
         'id' in data,
         "JSON original tiene field id",
         "JSON original no tiene field id")
    test("5b. JSON Mojang tiene type",
         'type' in data,
         "JSON original tiene field type",
         "JSON original no tiene field type")
else:
    test("5a. JSON Mojang tiene id", False,
         "JSON original tiene field id", "JSON original no tiene field id")
    test("5b. JSON Mojang tiene type", False,
         "JSON original tiene field type", "JSON original no tiene field type")

print()
print('--- Test 6: Estructura de directorios ---')
if os.path.exists(version_dir):
    items = os.listdir(version_dir)
    test("6a. Directorio tiene contenido",
         len(items) > 0,
         "Directorio tiene archivos",
         "Directorio vacío")
    for item in sorted(items):
        print('    -', item)
else:
    test("6a. Directorio existe", False,
         "Directorio versions/26.4/ existe",
         "Directorio versions/26.4/ no existe")

print()
print('=' * 60)
print('RESUMEN PRUEBAS OFFLINE')
print('=' * 60)
print('  Aprobados:', passed)
print('  Fallados:', failed)
print('  Total:', passed + failed)
if failed == 0:
    print('  Todas las pruebas pasaron')
else:
    print('  Algunas pruebas fallaron')
print('=' * 60)