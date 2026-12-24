# BLOCK 4: Installation Service - Code Audit Report

## Overview
This report documents critical issues found in `app/services/installation_service.py` that must be addressed before the service can be considered production-ready. All issues identified respect the constraint of **not modifying existing services**.

---

## ISSUE #1: JSON Original de Mojang incompleto

**Location:** Lines 311-337, `install_vanilla_version()` — Paso 5

**Problem:** The code saves only `{"id": ..., "type": ..., "url": ...}` — a minimal subset of Mojang's version metadata. The full Mojang JSON includes many more fields (releases, arguments, uid, auth info, etc.). The requirement states: "Conserva el JSON original de Mojang en `versions/<version_id>/<version_id>.json`."

**Evidence:** `VersionInfo` dataclass (manifest_service.py:42) only has `id`, `type`, `url`, `release_time`, `sha1`, `compressed_level`. The `find_version()` returns a `VersionInfo`, not the full raw JSON. The code constructs minimal data instead of preserving the actual Mojang response.

**Correction:** Save the complete version JSON obtained from the manifest. The `version_info` from `_resolve_version_id` is a `VersionInfo` dataclass — we need to either:
- Fetch the full version JSON from `version_info.url` and save it, OR
- Modify the approach to store what we have but be explicit it's minimal, OR
- Use the `VersionDetails` JSON if available

Since we cannot modify existing services, we must work with what `VersionInfo` provides. The correct approach is to save at minimum `id`, `type`, `url` (already done) but document this is the minimal set, or attempt to fetch the full JSON from the URL.

**Required Fix:** Either save the full JSON from the manifest URL, or clearly document the saved fields are minimal. Currently the code claims to save "JSON original de Mojang" but saves only 3 fields.

---

## ISSUE #2: Fabricación de objetos VersionDetails con argumentos ficticios

**Location:** Lines 238-295, `install_vanilla_version()` — Paso 3

**Problem:** When `details_svc.get_version_details()` raises `DetailsError` (which happens for versions like `26.4` that lack `minecraftArguments` in the raw Mojang metadata), the code **creates a synthetic `VersionDetails`** with `minecraftArguments="--test"` and other hardcoded values (lines 260-288). This fabricates data that never came from Mojang.

**Evidence:** The `VersionDetails` dataclass requires `minecraftArguments: str` as a mandatory field (version_details_service.py:43). Some versions simply don't have this in their raw metadata, causing `get_version_details()` to fail. The service then invents `--test` as a workaround.

**Correction:** When `get_version_details()` fails, the installation should either:
- Propagate the error (return `None, error_msg`), OR
- Use a gracefully degraded path that acknowledges the details are unavailable, OR
- Set `version_details = None` and ensure all downstream code handles `None` version_details

The current approach of inventing `--test` is unacceptable because:
1. It lies to the caller about what version metadata actually exists
2. The `--test` argument will be passed to Java on launch, causing unexpected behavior
3. It masks the real issue (missing metadata)

**Required Fix:** Remove the synthetic VersionDetails creation. If `get_version_details()` fails, set `version_details = None` and let downstream code handle the absence. The installation can still proceed for client.jar and assets, but must acknowledge details are incomplete.

---

## ISSUE #3: Errores de descarga se silencian — instalación incompleta reportada como éxito

**Location:** Lines 364-367, 383-385, 401-404, `install_vanilla_version()` — Pasos 6-8

**Problem:** Multiple `except ManifestServiceError` blocks silently convert errors to empty results:
- `download_version()` error → `client_jar_path = None` (line 367)
- `download_libraries()` error → `lib_results_raw = ()` (line 385) 
- `download_assets()` error → `assets_results = ()` (line 404)

Then at line 445-455, the function **always returns `(status, None)`** with a populated status dict, even when critical downloads failed. The return type says "Si éxito: (dict_estado, None)" but there's no validation that the installation was actually complete.

**Evidence:** If the network fails during `download_version()`, `client_jar_path` becomes `None`, but the status dict still includes `"profile_id"`, `"version_id"`, `"version_type"`, etc. The caller has no way to distinguish success from partial failure.

**Correction:** The function should verify that critical components exist before returning success. If `client_jar_path` is `None` (critical component missing), the function should return `(None, "client.jar download failed")` or similar. Partial installations should not be reported as successful.

**Required Fix:** Add post-condition checks before the final `return status, None`:
- If `client_jar_path` is None → return error
- If no libraries downloaded but version_type suggests they're needed → optional, but at minimum log warning
- If assets_results is empty → return error or warn

The status dict should only be returned when the installation is actually complete, OR the function should return `(None, error)` for critical failures.

---

## ISSUE #4: Filtrar SKIPPED quita el conteo de assets verificados

**Location:** Lines 406-410, `install_vanilla_version()` — Paso 8

**Problem:** The code filters out `SKIPPED` results when counting `effective_assets`:
```python
effective_assets = tuple(
    a for a in assets_results
    if a and a != SKIPPED and a is not None
)
```

**Problem:** If a user re-runs an installation and all assets already exist and are verified, `download_assets()` returns `SKIPPED` for each. The filter removes them, so `assets_verified = 0` even though all assets are present and verified. This defeats the purpose of "soporte para reanudación aprovechando archivos previamente verificados."

**Evidence:** `download_assets()` returns `SKIPPED` when `os.path.exists(dest)` and the file is verified (version_download_service.py:474-475). The installation service then discards this information.

**Correction:** The `assets_verified` count should include SKIPPED items as "already verified and present". Alternatively, the function should report both `assets_verified` (newly downloaded) and `assets_cached` (already present).

**Required Fix:** Change the filter to count SKIPPED as verified:
```python
effective_assets = tuple(
    a for a in assets_results
    if a and a != "" and a is not None  # Keep SKIPPED
)
```
Or better, track separately:
- `assets_verified`: count of newly downloaded + already verified
- Report that assets were "verified" including cached ones

---

## ISSUE #5: `version_metadata.json` depende de `version_details` fabricado

**Location:** Lines 412-442, `install_vanilla_version()` — Paso 9

**Problem:** The `version_metadata.json` content depends on `version_details` attributes (`version_details.type`, `version_details.mainClass`, `version_details.javaVersion`, `version_details.gameVersion`, `version_details.libraries`). If `version_details` was fabricated (Issue #2) or is `None`, this JSON will contain incorrect or `None` values.

**Evidence:** Line 418: `"version_type": version_details.type` — if `version_details` is the fabricated one with hardcoded values, this is wrong. Line 421: `"main_class": version_details.mainClass` — could be the fabricated `net.minecraft.client.main.Main` even for versions with different main classes.

**Correction:** The metadata JSON should be based on actual available data, not fabricated data. If `version_details` is None, use `version_info` data or mark fields as unknown.

---

## ISSUE #6: No se verifica que client.jar exista antes de reportar éxito

**Location:** Lines 444-455, `install_vanilla_version()` — Paso 10

**Problem:** The final status dict always includes `"client_jar": client_jar_path`, which could be `None` if the download failed or was skipped. The function returns `(status, None)` regardless.

**Evidence:** If `download_version()` raises an exception or returns `SKIPPED`, `client_jar_path` remains `None` (lines 364-367), but the status is still returned as success.

**Correction:** Before returning success, verify `client_jar_path` is not None. If critical components are missing, return an error status.

---

## ISSUE #7: `_resolve_profile_id` usa método privado `_profile_exists`

**Location:** Lines 63-81, `_resolve_profile_id()`

**Problem:** The function calls `profile_manager._profile_exists(profile_id)` — a **private method** (prefixed with underscore). While this works currently, it violates encapsulation and could break if the ProfileManager refactors its internal profile tracking.

**Correction:** Use public methods only. Check if `profile_manager.get_profile(profile_id)` returns None instead of calling `_profile_exists`.

---

## ISSUE 8: `version_info` acceso con `["id"]` vs `.id`

**Location:** Lines 253, 323, 325, 448, `install_vanilla_version()`

**Problem:** The code accesses `version_info` inconsistently:
- Line 253: `version_info.get("assetIndex")` — assumes dict
- Line 323: `version_info["id"]` — assumes dict  
- Line 325: `version_info["type"]` — assumes dict
- Line 448: `version_info["type"]` — assumes dict

But `_resolve_version_id()` returns `version_info` from `manifest_svc.find_version()`, which is a `VersionInfo` **dataclass**, not a dict. Accessing `version_info["id"]` on a dataclass will raise `TypeError`.

**Evidence:** Looking at version_manifest_service.py:42, `VersionInfo` is `@dataclass(frozen=True)` with fields `id: str`, `type: str`, `url: str`, etc. Dataclass instances are accessed via `.id`, not `["id"]`.

**Correction:** Standardize on `.id`, `.type`, `.url` attribute access for `VersionInfo` dataclass, or convert to dict first.

---

## ISSUE #9: Sin validación de instalación completa antes de retornar

**Location:** Throughout `install_vanilla_version()`, especially lines 444-455

**Problem:** The function has no validation that the installation is complete before returning `(status, None)`. It should verify:
- `client_jar_path` is not None (critical)
- `version_dir` exists with expected files
- At minimum, the JSON metadata files were written

Without this, the caller has no reliable way to know if the installation actually succeeded.

**Correction:** Add a post-installation validation block that checks all expected artifacts exist before returning success.

---

## ISSUE #10: target_os/target_arch hardcodeados

**Location:** Lines 372-373, `install_vanilla_version()`

**Problem:** `target_os = "windows"` and `target_arch = "x86_64"` are hardcoded. The installation service should respect the platform it's running on, or allow the caller to specify target platform.

**Correction:** Detect the current platform programmatically (e.g., `sys.platform`) or add a `target_os` parameter to `install_vanilla_version()`.

---

## Summary of Critical Fixes Required

| # | Priority | Issue | Location |
|---|----------|-------|----------|
| 1 | Critical | JSON original Mojang incompleto (solo 3 campos de 20+) | Lines 311-337 |
| 2 | Critical | Fabricación de VersionDetails con argumentos ficticios | Lines 238-295 |
| 3 | Critical | Errores de descarga silencian; instalación incompleta reportada como éxito | Lines 364-367, 383-385, 401-404, 444-455 |
| 4 | High | Assets verificados/cachéados filtrados (SKIPPED removidos) | Lines 406-410 |
| 5 | High | `version_metadata.json` depende de datos fabricados | Lines 412-442 |
| 6 | High | Sin validación de client.jar antes de retornar éxito | Lines 444-455 |
| 7 | Medium | Acceso inconsistente `version_info["id"]` vs `.id` | Lines 253, 323, 325, 448 |
| 8 | Medium | `_resolve_profile_id` usa método privado `_profile_exists` | Lines 71 |
| 9 | Medium | target_os/arch hardcodeados | Lines 372-373 |
| 10 | Low | Sin validación post-instalación | Throughout |

---

## Authorization Request

The current `installation_service.py` has **critical issues that prevent it from being used in production**:

1. It fabricates `VersionDetails` data that never came from Mojang
2. It reports partial/failures as successful installations
3. It saves an incomplete "original Mojang JSON"
4. It filters out already-verified assets from the count
5. It accesses dataclass fields as if they were dict keys

**The service must not be deployed in its current form.** 

The auditor requests authorization to:
1. Fix all identified issues in `installation_service.py`
2. OR reject the current design and request a complete rewrite

No files should be modified until the auditor's corrections are approved and implemented.
