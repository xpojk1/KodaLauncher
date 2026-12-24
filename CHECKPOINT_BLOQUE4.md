# Checkpoint — Bloque 4 (instalación vanilla por perfil)

**Fecha del checkpoint:** 2026-12-13
**Estado:** BLOQUEADO — decisión pendiente de 2g/6c. Sin autorización para continuar.
**Decisión registrada (2026-12-13):** el usuario optó por **dejar pendiente** la resolución del desajuste 2g/6c (sección 6.1). No se modificó nada hoy: sin cambios en servicios/tests, sin nuevas corridas de pruebas, sin Bloque 5.
**Norma:** No modificar servicios ni ProfileManager sin autorización explícita. No iniciar Bloque 5.

---

## 1. Desajuste detectado (causa raíz de 2g y 6c)

Existe una discrepancia entre la ruta que **declara** `installation_service.py` y la ruta que **realmente escribe** `download_version` en `version_download_service.py`:

- **Ruta declarada** (`installation_service.py`):
  - Línea 226: `version_dir = profile_instance_dir / "versions" / resolved_version_id`
  - Líneas 376–377: `expected_client_jar = version_dir / "client.jar"`
  - Línea 422: el dict de éxito reporta `"client_jar": str(expected_client_jar)`
  - Línea 357: `metadata_data` usa la ruta real `client_jar_path` (consistente)
  - **Comentario erróneo (líneas 374–375):** afirma que "El download_svc coloca el archivo en `version_dir/client.jar` como ruta canónica". Esto es **falso**.

- **Ruta real** (`version_download_service.py`, `download_version`):
  - Líneas 358–362: si `self._base_dir` está definido → `os.path.join(self._base_dir, safe_id, "%s.jar" % comp)` donde `safe_id = version.id.replace("/", "_").replace(":", "_")`
  - Líneas 363–366: si `base_dir` es `None` → `os.path.join(os.getcwd(), "_downloads", version.id, "%s.jar" % comp)`

- **Consecuencia en el test online:** el test usa `base_dir=tmp_root/download_root`, así que el cliente real queda en `tmp_root/download_root/1.4.7/client.jar`, **no** en la ruta declarada `<profile>/versions/1.4.7/client.jar`.
  - 2c pasa (líneas 380–381 confirman existencia por la ruta real alternativa).
  - 2g falla (`size=0`) porque `os.path.isfile` sobre la ruta declarada devuelve False.
  - 6c fallaría igual (requiere `os.path.isfile(status2["client_jar"])`).

---

## 2. Opciones de corrección propuestas

| Opción | Descripción | Toca servicio | Toca test |
|--------|-------------|---------------|-----------|
| **A** | Corregir `installation_service.py` para que la ruta declarada coincida con la real (reportar la ruta real del success dict, o mover/colocar el archivo en la ruta canónica). | Sí (requiere autorización) | No |
| **B** | Adaptar solo el test (2g/6c) para verificar la ruta real `<base_dir>/<safe_id>/<comp>.jar`. | No | Sí |
| **C** | Ambos: corregir el servicio Y hacer el test robusto verificando la ruta real. | Sí | Sí |

---

## 3. Recomendación técnica y motivos

**Recomendación: Opción C (servicio + test), o al menos Opción A.**

Motivos:
1. **Es un bug real del servicio, no solo del test.** El success dict de `install_vanilla_version` expone la clave `client_jar` con una ruta que **no existe** en disco. Cualquier consumidor futuro (GUI, Bloque 5, etc.) que confíe en esa clave recibirá una ruta inexistente. Esto violaría el contrato del servicio.
2. El comentario de las líneas 374–375 codifica una asunción incorrecta; dejarlo tal cual perpetúa el error y confundirá a futuros mantenedores.
3. La Opción B (solo test) enmascararía el bug: el test pasaría, pero el servicio seguiría reportando una ruta inválida, pospuesto el problema a Bloque 5.
4. La Opción A sola es suficiente para que 2g/6c pasen de forma natural; la Opción C añade robustez al test.

**Nota:** Cualquier opción que toque `installation_service.py` requiere autorización explícita del usuario (norma del proyecto). Hasta hoy **no se ha autorizado** ninguna corrección de este desajuste.

---

## 4. Archivos inspeccionados y estado actual

- **`app/services/installation_service.py`** (433 líneas) — entregable del Bloque 4.
  - `install_vanilla_version()` línea 162; firma `(profile_manager, manifest_svc, details_svc, download_svc, *, profile_id=None, version_id)` → `(status, error)`.
  - `version_dir` línea 226; manejo de client.jar líneas 229–250 (sin movimiento forzado).
  - `expected_client_jar` líneas 376–377; comentario erróneo líneas 374–375.
  - Dict de éxito líneas 418–431: `client_jar` (422, usa `expected_client_jar`), `libs_downloaded`/`assets_downloaded` (428–429, **enteros**, no listas).
  - **No modificar sin autorización.**

- **`app/services/version_download_service.py`**
  - Fix ssl Opción A aplicado (sin `CERT_NONE`/`check_hostname`/`import ssl`). **No re-modificar.**
  - Fix `obj_url` endpoint split clásico líneas 634–646. **No re-modificar.**
  - `download_version` línea 311; escribe cliente en `<base_dir>/<safe_id>/<comp>.jar` (358–366).
  - `download_libraries` 420, `download_client` 522, `download_assets` 536, `download_libraries_with_os` 738.
  - **Bug preexistente:** `fetch_version_download` (línea 743) referencia `vi.assetIndex` sobre `VersionInfo` (no existe). **No usar en tests; documentar como issue pendiente.**

- **`app/services/version_details_service.py`**
  - Fix Opción A aplicado: `libraries: Tuple[Dict[str, Any], ...]` línea 49; `downloads=downloads` línea 340. **No modificar más allá de fixes autorizados.**

- **`app/services/version_manifest_service.py`** — `VersionManifestService`, `VersionInfo` (frozen dataclass), `fetch_manifest()`/`find_version()`. Sin cambios.

- **`app/core/profile_manager.py`** — API pública (`create_profile`, `select_profile`, `get_profile`, `instances_path`). **No modificar.**

- **`main.py`** — punto de entrada; **no** conecta `VersionDownloadService`/`base_dir`. El desajuste 2g no se resuelve inspeccionando el wiring de la app; requiere decisión del usuario.

- **`test_block4_online.py`** — suite online. Fix de perfil aplicado (`b4-online-test`); fix 2h/2i (conteos int) aplicado. Checks 2g (158–160, 171–174) y 6c (394–398) dependen de la decisión pendiente.

- **`test_block4_real.py`** — suite offline. 42/42 pasando.

- **Tests legacy en la raíz** (`test_block4_comprehensive.py`, `test_block4_simple.py`, `test_block4_offline.py`, `test_block4_final.py`): construyen `VersionDownloadService()` con `base_dir` por defecto; no forman parte de la verificación actual de dos suites.

---

## 5. Resultados de pruebas ejecutadas hasta ahora

- **Suite offline** (`test_block4_real.py`): **42/42 PASS**, exit 0. Reconfirmado tras el fix ssl.
- **Suite online** (`test_block4_online.py`), última corrida en vivo:
  - `[PASS]` 0a, 0b, 1a, 1b.
  - `[PASS]` 2a, 2b, 2c, 2d, 2e, 2f.
  - `[FAIL]` **2g** (size=0) — causa raíz documentada arriba (desajuste de ruta).
  - 6c: no alcanzado / fallaría por el mismo desajuste.
- **Manifiesto real verificado:** versión más reciente `26.4`, 104 releases.
- **URLs verificadas:** JSON 1.4.7 (13 libs, 6 con OS rules; assetIndex `pre-1.6`); client.jar 26.4 (42,626,456 bytes); libs en `libraries.minecraft.net` (200).
- **Endpoints de assets:**路径 plano `piston-data.mojang.com/v1/objects/<hash>` muerto (BlobNotFound); split `resources.download.minecraft.net/<hash[0:2]>/<hash>` funciona. 1.4.7 descartado como objetivo de assets legacy; assets vía endpoint split clásico.

---

## 6. Decisiones pendientes (para retomar mañana)

1. **Resolver el desajuste 2g/6c** eligiendo Opción A, B o C (ver sección 2). Recomendación: C.
2. **`fetch_version_download` (línea 743):** bug preexistente `vi.assetIndex`; decidir si se corrige (requiere autorización) o se deja documentado.
3. **Decisión de diseño:** ¿el `base_dir` del `VersionDownloadService` debería apuntar al directorio de versiones del perfil en producción? Actualmente `main.py` no lo conecta.

---

## 7. Estado de autorización

- **NO autorizado:** modificar `installation_service.py`, `version_download_service.py`, `version_details_service.py`, `profile_manager.py`, `main.py` más allá de los fixes ya aplicados y confirmados.
- **NO iniciado:** Bloque 5.
- **Retomar:** mañana, desde la decisión de la sección 6.1.