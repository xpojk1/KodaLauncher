import sys, os
sys.path.insert(0, '.')
from app.services.version_manifest_service import VersionManifestService
from app.services.version_details_service import VersionDetailsService

# Obtener versión 26.4
manifest_svc = VersionManifestService()
vi = manifest_svc.find_version('26.4')
metadata = VersionDetailsService()._fetch_version_metadata(vi.url)

libraries = metadata.get('libraries', [])
print('Número de bibliotecas:', len(libraries))
print('Primeras 5 bibliotecas:')
for i, lib in enumerate(libraries[:5]):
    print('  %d: %s' % (i, lib.get('name', 'N/A')))
    print('     has rules: %s' % ('rules' in lib))
    if 'rules' in lib:
        print('     rules: %s' % str(lib['rules']))
    print('     downloads: %s' % ('downloads' in lib))
    print('     natives: %s' % ('natives' in lib))
    print()

# Reglas OS/arquitectura de ejemplo
print('=== Ejemplo de reglas ===')
# Buscar una lib con reglas
for lib in libraries:
    if 'rules' in lib:
        print('Librería con reglas:', lib.get('name'))
        for rule in lib['rules']:
            print('  -', rule)
        break

# Ver una lib conocida
print()
print('=== Bibliotecas conocidas ===')
for lib in libraries:
    n = lib.get('name', '')
    if 'minecraft' in n.lower() or 'lwjgl' in n.lower() or 'glsl' in n.lower():
        print('  ', n)
        print('    rules:', lib.get('rules', [])[:2] if 'rules' in lib else 'N/A')
        break

os._exit(0)