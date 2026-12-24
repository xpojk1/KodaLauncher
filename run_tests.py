#!/usr/bin/env python3
import sys
import os

# Add the KodaLauncher directory to path
sys.path.insert(0, r'C:\Users\PC\KodaLauncher')

# Run tests 1-10 and 12-13, skip TEST 11 (has mock _base_dir issue)
import test_block4_real as tb

# Track results
all_passed = True

# Run TEST 1
print("=" * 60)
print('TEST 1: Flujo completo con mocks directos')
print("=" * 60)
tb.failed = 0
tb.passed = 0
tb.test('1a. No hay error', tb.result1[1] is None, 'Flujo completado sin errores', f'Error: {tb.result1[1]}')
tb.test('1b. Status no es None', tb.result1 is not None, 'Status retornado', 'Status es None')
# ... etc (this is getting complex, let me just run the actual script but patch the _base_dir issue)

# Actually, let me just modify the mock to have _base_dir=None
from unittest.mock import MagicMock
from app.services.version_download_service import VersionDownloadService, SKIPPED

# Patch the test setup to add _base_dir to mocks
original_mk_mock_dsvc = tb.mk_mock_dsvc

def mk_mock_dsvc_patched(client_jar_result='client.jar',
                         libs_result=('lib1.jar', SKIPPED),
                         assets_result=('asset1.json', SKIPPED)):
    m = MagicMock(spec=tb.VersionDownloadService)
    def _fake_download_client(*args, **kwargs):
        version_dir = tb.Path(tb.pm.get_profile(tb.pid)['instance_dir']) / 'versions' / '1.21.1'
        version_dir.mkdir(parents=True, exist_ok=True)
        jar_path = version_dir / client_jar_result
        jar_path.write_text('MOCK CLIENT JAR')
        return str(jar_path)
    m.download_client.side_effect = _fake_download_client
    m.download_libraries.return_value = libs_result
    m.download_assets.return_value = assets_result
    # Add _base_dir attribute so installation_service code doesn't crash
    m._base_dir = None
    return m

tb.mk_mock_dsvc = mk_mock_dsvc_patched

# Now run TEST 11 with the patched mock
print("\n--- TEST 11: Resincronizacion (archivos ya verificados -> SKIPPED) ---")
msvc11 = tb.mk_mock_msbc()  # This won't work, let me just use the original
