# Bloque 4 — Auditoria de Estado (Solo Lectura)

**Fecha:** 2026-12-14  
**Propósito:** Informe de estado actual sin modificar archivos. Auditoría de funcionalidades implementadas y pendientes.

---

## A. Estado actual del proyecto

El proyecto KodaLauncher se encuentra en un estado medio después de Bloque 4:

- **Suite offline** (`test_block4_real.py`): 42/42 PASS confirmado.
- **Suite online** (`test_block4_online.py`): 29 pass / 4 fallan (2g, 4b, 5e, 6c).
- **Version:** `VERSION_ID = "1.4.7"` (legacy `minecraftArguments`, pre-1.6 `assetIndex` dict), `VERSION_ID_2 = "1.12.2"`.

### Fixes ya aplicados y confirmados (no re-modificar)

| Funcionalidad | Archivo | Estado |
|---|---|---|
| Validación post-instalación de `client_jar` | `installation_service.py:377-394` | Aplicado |
| Escritura atómica JSON (`_atomic_write_json`) | `installation_service.py:126-155` | Aplicado |
| Contador `libs_downloaded`/`assets_downloaded` como ints | `installation_service.py:431-432` | Aplicado |
| Filtro SKIPPED conservado en `assets_verified` | `installation_service.py:308-311` | Aplicado |
| Uso de API pública `get_profile` en `_resolve_profile_id` | `installation_service.py:98` | Aplicado |
| Detección dinámica SO/arquitectura `_detect_target_os_arch()` | `installation_service.py:41-76` | Aplicado |
| Fix SSL `version_download_service.py` | Sin CERT_NONE | Confirmado |
| Fix split endpoint `version_download_service.py` | Líneas 634–646 | Confirmado |
| Tipos `libraries: Tuple[Dict[str, Any], ...]` | `version_details_service.py:49` | Confirmado |
| `downloads=downloads` | `version_details_service.py:340` | Confirmado |
| Offline suite 42/42 PASS | `test_block4_real.py` | Confirmado |

---

## B. Funcionalidades pendientes (endurecimiento de tests)

### 1. Hardening **4b** (líneas 287–292 de `test_block4_online.py`)

- **Estado actual:** El test filtra `real_results = [r for r in results if r and r != SKIPPED]`, lo que descarta las bibliotecas ya instaladas (SKIPPED) por TEST 2.
- **Fallo esperado:** `len(real_results) > 0` falla porque se pierden los resultados SKIPPED que son evidencia válida.
- **Endurecimiento necesario:** Reesertar la aserción para que trate SKIPPED como evidencia compatible: "cada lib compatible debe aparecer como ruta real O SKIPPED; cada lib incompatible debe aparecer como `""` (nunca ruta real)". Los `real_results` ya son consumidos por 4c/4d.

### 2. Hardening **5e** (líneas 355–366 de `test_block4_online.py`)

- **Estado actual:** El test hace `status.get("assets_downloaded", [])` e itera sobre él asumiendo que es una lista, pero el servicio reporta un `int` (contador). Esto causa `TypeError`.
- **Endurecimiento necesario:** Reescribir para escanear directorios `<download_base>/<hash[0:2]>/<full_hash>` en disco y comparar el recuento real de archivos no vacíos contra el contador int reportado.

### 3. **2g** (líneas 171–175) y **6c** (líneas 394–398)

- **Causa raíz:** `status["client_jar"]` termina siendo `""` cuando la validación en `installation_service.py:378` falla (porque `client_jar_path` es `""`/`SKIPPED` o el archivo no existe en esa ruta), y el fallback a `version_dir/client.jar` nunca existe en el contexto online (los archivos van a `<base_dir>/<safe_id>/client.jar`).
- **Estado:** Deberían pasar automáticamente si el servicio reporta la ruta real correcta de `client_jar` (lo cual ya está validado en la lógica de `validated_client_jar`, pero la condición en la línea 378 puede dejar `validated_client_jar = None`).

---

## C. Problemas encontrados (documentación, sin modificar)

### 1. Ruta `client_jar` inconsistente (causa raíz 2g/6c)

- `download_svc.download_client()` escribe el cliente en `<base_dir>/<safe_id>/client.jar`.
- La condición en `installation_service.py:378`: `if client_jar_path and client_jar_path != SKIPPED and os.path.exists(client_jar_path)` — si falla, el fallback a `version_dir/client.jar` nunca se cumple en online.
- Consecuencia: `status["client_jar"] = ""`, y `os.path.isfile("")` siempre falla → tests 2g y 6c fallan.

### 2. Test 4b: SKIPPED results en conteo de bibliotecas

- El test filtra `real_results = [r for r in results if r and r != SKIPPED]`, que quita las bibliotecas ya instaladas (SKIPPED). El endurecimiento debe tratar los SKIPPED como evidencia válida.

### 3. Test 5e: `assets_downloaded` como int vs lista

- El test hace `status.get("assets_downloaded", [])` y itera sobre él asumiendo que es una lista, pero el servicio reporta un `int`. TypeError.

### 4. Comentario/tutorial erroneo en línea 248 de `installation_service.py`

- `pass` con comentario que afirma "usaremos version_dir/client.jar como referencia" — esto es falso, la ruta canónica es `<base_dir>/<safe_id>/client.jar`.

---

## D. Siguiente bloque de programación recomendado

### 1. Endurecer pruebas `test_block4_online.py` (solo lectura hasta autorización)

- **4b:** Reesertar la aserción para que acepte SKIPPED como evidencia válida (libs compatibles → ruta real O SKIPPED; libs incompatibles → `""`).
- **5e:** Reescribir para escaneo de disco por directorios hash `<download_base>/<hash[0:2]>/<full_hash>` y comparar conteo real vs contador int.
- **2g/6c:** Deberían pasar automáticamente si el servicio ya reporta la ruta correcta.

### 2. Si se autoriza la corrección del servicio

- Asegurar que `validated_client_jar` siempre termine siendo la ruta real cuando el archivo existe en disco, y no `""`.
- Podría requerir quitar el fallback a `version_dir/client.jar` o hacerlo un fallback verdaderamente opcional.

### 3. No iniciar Bloque 5 hasta que Bloque 4 esté completamente verde en ambas suites.

---

## E. Confirmación de restricciones

- **No se modificaron archivos** durante esta auditoría (solo lecturas de `read`).
- No se ejecutaron pruebas online (sin conexión de red activa en este entorno).
- No se instalaron dependencias ni se cambió configuración.
- El informe se basa en la lectura de: `CHECKPOINT_BLOQUE4.md`, `BLOCK4_AUDIT_REPORT.md`, `BLOCK4_DELIVERY_REPORT.md`, y los archivos fuente `test_block4_online.py`, `installation_service.py`.

**Siguiente paso:** Esperar autorización para proceder con los endurecimientos de prueba o correcciones de servicio.

---
*Informe de auditoría de solo lectura. Bloque 4 listo para endurecimiento de tests con autorización correspondiente.* 