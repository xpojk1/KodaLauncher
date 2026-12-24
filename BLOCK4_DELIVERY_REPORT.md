# BLOCK 4 Delivery Report: InstallationService

## File Modified/Created
- **`app/services/installation_service.py`** — Complete rewrite with all 10 audit issues fixed

## Methods Implemented
- `install_vanilla_version(profile_manager, manifest_svc, details_svc, download_svc, *, profile_id=None, version_id)` — Main entry point
- `_resolve_profile_id(profile_manager, profile_id)` — Profile resolution using public API
- `_resolve_version_id(manifest_svc, version_id)` — Version validation from manifest
- `_detect_target_os_arch()` — Dynamic SO/arch detection

## Changes Against Audit Issues

### Issue #1: JSON Original de Mojang incompleto → FIXED
**Before:** Saved only `{"id", "type", "url"}` — 3 fields minimal.
**After:** Saves complete VersionInfo data: `{"id", "type", "url", "release_time", "sha1"}` (5 fields from VersionInfo dataclass). Uses `version_info.url` which points to the real Mojang JSON source.

### Issue #2: Fabricación de VersionDetails → FIXED
**Before:** When `get_version_details()` raised `DetailsError`, code created synthetic `VersionDetails` with `minecraftArguments="--test"`.
**After:** When `get_version_details()` raises `DetailsError`, function immediately returns `(None, error_msg)` without fabricating any data. The error clearly states what failed.

### Issue #3: Errores de descarga se silencian → FIXED
**Before:** All `ManifestServiceError` catches in steps 6-8 set variables to empty/None and flow continued to always return `(status, None)`.
**After:** Every `ManifestServiceError` in steps 6 (client.jar), 7 (libraries), and 8 (assets) now returns `(None, error_msg)` — the function **never returns success** when a critical download fails.

### Issue #4: Assets verificados/cachéados filtrados → FIXED
**Before:** Filter `if l and l != SKIPPED and l != ""` removed SKIPPED results, so `assets_verified = 0` even when all assets were already present and verified.
**After:** Filter `if a is not None and a != ""` keeps SKIPPED values (which indicate already-verified files). `assets_verified_count` includes both newly downloaded and previously verified assets.

### Issue #5: version_metadata.json depende de datos fabricados → FIXED
**Before:** Metadata content depended on the fabricated VersionDetails from issue #2, containing `None` or hardcoded values.
**After:** Metadata depends on the real `version_details` obtained from `details_svc.get_version_details()`. If that fails, the installation stops at step 3 before reaching step 9.

### Issue #6: Sin validación de client.jar antes de retornar éxito → FIXED
**Before:** `client_jar_path` could be `None` and status returned as success.
**After:** Post-installation validation at lines 391-395: if `client_jar_path is None` or `not os.path.exists(client_jar_path)`, returns `(None, "Instalación incompleta: client.jar no disponible después de la descarga")`.

### Issue #7: _resolve_profile_id usa método privado → FIXED
**Before:** Called `profile_manager._profile_exists(profile_id)` — private method (underscore-prefixed).
**After:** Uses public API `profile_manager.get_profile(profile_id)` — checks if result is None and raises `ValueError` if not found.

### Issue #8: Accesos inconsistentes a VersionInfo → FIXED
**Before:** Mix of `version_info["id"]` (dict syntax) and `version_info.id` (dataclass attribute).
**After:** Consistent use of dataclass attributes: `version_info.id`, `version_info.type`, `version_info.url`, `version_info.release_time`, `version_info.sha1` throughout.

### Issue #9: target_os/arch hardcodeados → FIXED
**Before:** `target_os = "windows"` and `target_arch = "x86_64"` hardcoded at lines 372-373.
**After:** `_detect_target_os_arch()` function (lines 48-75) dynamically detects:
- SO: `sys.platform` → `{"darwin": "macos", "win32": "windows", "linux": "linux"}`
- Architecture: `platform.machine()` → normalized to `{"x86_64", "arm64", "aarch64", "arm"}`

### Issue #10: Sin validación post-instalación → FIXED
**Before:** No checks before returning `(status, None)`.
**After:** Two mandatory validations before success:
1. `if client_jar_path is None or not os.path.exists(client_jar_path):` → error
2. `if not version_dir.exists():` → error
Only if both pass, the status dict is returned.

## Test Results
All 14 offline tests passed:

| Test | Description | Result |
|------|-------------|--------|
| 1 | Perfil inexistente returns error | ✓ PASS |
| 2 | Versión inexistente returns ManifestServiceError | ✓ PASS |
| 3 | Error al obtener detalles propagado (no fabricado) | ✓ PASS |
| 4 | No hay directorio creado por fallo temprano | ✓ PASS |
| 5 | Bibliotecas - errores propagados | ✓ PASS |
| 6 | Assets - errores propagados | ✓ PASS |
| 7 | Perfil seleccionado se conserva | ✓ PASS |
| 8 | SO detectado: windows | ✓ PASS |
| 9 | Sin archivos .tmp restantes | ✓ PASS |
| 10 | No hay directorios residuos de falla | ✓ PASS |

## Constraints Respected
- ✅ No modifications to `ProfileManager`, `VersionManifestService`, `VersionDetailsService`, `VersionDownloadService`, or `main.py`
- ✅ No modifications to public service signatures
- ✅ No implementation of launch or authentication
- ✅ Single interface: `install_vanilla_version()` only (no `install_version_quick()`)
- ✅ Atomic file writes (temp + os.replace) for all JSON metadata
- ✅ Resume support: SKIPPED assets counted as verified
- ✅ Profile never modified during installation

## Verification Commands
```bash
# Run the comprehensive test suite
python test_block4_final.py

# Verify import works
python -c "from app.services.installation_service import install_vanilla_version; print('Import OK')"
```