"""
Gestor de perfiles para KodaLauncher.

Maneja la creación, carga, selección y eliminación de perfiles de juego.
Cada perfil tiene su propio directorio independiente en data/instances/.
"""

import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional


def get_app_data_dir() -> Path:
    """
    Obtiene el directorio base de datos de la aplicación.

    Funciona tanto en desarrollo (directorio del proyecto) como
    en producción con PyInstaller (directorio del ejecutable).
    """
    if getattr(sys, "frozen", False):
        # Ejecutándose como ejecutable empaquetado (PyInstaller)
        return Path(sys.executable).parent
    # Ejecutándose desde código fuente
    return Path(__file__).parent.parent.parent


class ProfileManager:
    """Gestiona los perfiles de juego de KodaLauncher."""

    def __init__(
        self,
        profiles_file: Optional[str] = None,
        instances_dir: Optional[str] = None
    ):
        """
        Inicializa el gestor de perfiles.

        Args:
            profiles_file: Ruta al archivo JSON de perfiles.
                           Si es None, usa la ruta por defecto absoluta.
            instances_dir: Directorio base para las instancias de juego.
                           Si es None, usa la ruta por defecto absoluta.
        """
        # Resolver rutas absolutas basadas en la ubicación de la aplicación
        base_dir = get_app_data_dir()

        if profiles_file is None:
            self.profiles_path = base_dir / "data" / "profiles.json"
        else:
            self.profiles_path = Path(profiles_file)
            if not self.profiles_path.is_absolute():
                self.profiles_path = base_dir / self.profiles_path

        if instances_dir is None:
            self.instances_path = base_dir / "data" / "instances"
        else:
            self.instances_path = Path(instances_dir)
            if not self.instances_path.is_absolute():
                self.instances_path = base_dir / self.instances_path

        self._profiles: list[dict] = []
        self._selected_profile_id: Optional[str] = None
        self._load_error: Optional[str] = None

        # Asegurar que existe el directorio de instancias
        self.instances_path.mkdir(parents=True, exist_ok=True)

        # Cargar perfiles existentes
        self.load_profiles()

    @property
    def load_error(self) -> Optional[str]:
        """
        Retorna el error de carga si ocurrió, None si la carga fue exitosa.

        Returns:
            Mensaje de error o None.
        """
        return self._load_error

    def load_profiles(self) -> None:
        """
        Carga los perfiles desde el archivo JSON.

        Si el archivo no existe, crea uno vacío.
        Si hay error de lectura, marca el error y NO sobrescribe el archivo.
        """
        self._load_error = None

        try:
            if self.profiles_path.exists():
                with open(self.profiles_path, "r", encoding="utf-8") as f:
                    data = json.load(f)

                if isinstance(data, dict):
                    # Formato nuevo con metadatos (selected_profile_id)
                    self._profiles = data.get("profiles", [])
                    selected_id = data.get("selected_profile_id")
                    if selected_id and self._profile_exists(selected_id):
                        self._selected_profile_id = selected_id
                    else:
                        self._selected_profile_id = None
                elif isinstance(data, list):
                    # Formato legacy (solo lista de perfiles)
                    self._profiles = data
                    self._selected_profile_id = None
                else:
                    self._profiles = []
                    self._selected_profile_id = None
            else:
                # Crear archivo vacío si no existe
                self._profiles = []
                self._selected_profile_id = None
                self.save_profiles()

        except json.JSONDecodeError as e:
            self._load_error = f"JSON inválido en {self.profiles_path}: {e}"
            self._profiles = []
            self._selected_profile_id = None
        except OSError as e:
            self._load_error = f"Error leyendo {self.profiles_path}: {e}"
            self._profiles = []
            self._selected_profile_id = None

    def _profile_exists(self, profile_id: str) -> bool:
        """Verifica si un perfil existe por ID."""
        return any(p["id"] == profile_id for p in self._profiles)

    def _save_data(self) -> dict:
        """Prepara la estructura de datos para guardar."""
        return {
            "profiles": self._profiles,
            "selected_profile_id": self._selected_profile_id
        }

    def _try_save(self, data: dict) -> bool:
        """
        Intenta guardar los datos dados sin modificar el estado interno.

        Args:
            data: Diccionario con "profiles" y "selected_profile_id".

        Returns:
            True si se guardó correctamente, False si hubo error
            o si hay un error de carga previo (archivo corrupto).
        """
        # NO guardar si hubo error de carga previo (archivo corrupto)
        if self._load_error is not None:
            return False

        try:
            # Asegurar que existe el directorio padre
            self.profiles_path.parent.mkdir(parents=True, exist_ok=True)

            # Escribir de forma atómica: escribir a temporal y renombrar
            temp_path = self.profiles_path.with_suffix(".tmp")
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

            # Reemplazar archivo original (atómico en la mayoría de sistemas)
            temp_path.replace(self.profiles_path)
            return True
        except OSError:
            # Error de escritura: no propagar excepción, retornar False
            return False

    def save_profiles(self) -> bool:
        """
        Guarda el estado actual en el archivo JSON.

        Returns:
            True si se guardó correctamente, False si hubo error
            o si hay un error de carga previo (archivo corrupto).
        """
        return self._try_save(self._save_data())

    def recover_corrupted_file(self) -> tuple[Optional[Path], Optional[str]]:
        """
        Recupera de forma segura un profiles.json corrupto o vacío.

        Respalda el archivo dañado en la misma carpeta, crea un profiles.json
        limpio de forma atómica y solo entonces limpia _load_error para
        desbloquear el guardado.

        Returns:
            (backup_path, None) si se recuperó (backup_path es None si no existía).
            (None, error_msg) si no había error de carga o falló respaldo/escritura.
        """
        if self._load_error is None:
            return None, "No hay ningún error de carga pendiente por recuperar."

        import shutil
        from datetime import datetime

        backup_path: Optional[Path] = None
        if self.profiles_path.exists():
            ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup_path = self.profiles_path.with_name(
                f"{self.profiles_path.stem}.corrupt-{ts}{self.profiles_path.suffix}"
            )
            try:
                shutil.copy2(self.profiles_path, backup_path)
            except OSError as e:
                return None, f"No se pudo respaldar {self.profiles_path}: {e}"

        empty_data = {"profiles": [], "selected_profile_id": None}
        temp_path = self.profiles_path.with_suffix(".tmp")
        try:
            self.profiles_path.parent.mkdir(parents=True, exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(empty_data, f, indent=2, ensure_ascii=False)
            temp_path.replace(self.profiles_path)
        except OSError as e:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            return None, f"No se pudo recrear {self.profiles_path}: {e}"

        self._profiles = []
        self._selected_profile_id = None
        self._load_error = None
        return backup_path, None

    def create_profile(self, name: str) -> tuple[Optional[dict], Optional[str]]:
        """
        Crea un nuevo perfil con el nombre dado.

        Args:
            name: Nombre del perfil (no vacío, único).

        Returns:
            Tupla (perfil_creado, error_msg). Si éxito: (dict, None).
            Si falla validación: (None, "mensaje_específico").
            Si falla guardado: (None, "Error al guardar: ...").
        """
        # Validar nombre
        name = name.strip()
        if not name:
            return None, "El nombre no puede estar vacío"

        # Verificar duplicados (case-insensitive)
        for profile in self._profiles:
            if profile["name"].lower() == name.lower():
                return None, "Ya existe un perfil con ese nombre"

        # Generar ID único y rutas
        profile_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        instance_dir = self.instances_path / profile_id

        # Crear directorio de la instancia
        try:
            instance_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return None, f"No se pudo crear el directorio: {e}"

        # Crear perfil (en memoria temporal)
        new_profile = {
            "id": profile_id,
            "name": name,
            "created_at": now,
            "instance_dir": str(instance_dir)
        }

        # Preparar nuevo estado y tentar guardado
        test_profiles = self._profiles + [new_profile]
        test_data = {"profiles": test_profiles, "selected_profile_id": self._selected_profile_id}

        if not self._try_save(test_data):
            # Limpiar directorio creado si falló el guardado
            try:
                instance_dir.rmdir()
            except OSError:
                pass
            return None, "Error al guardar los perfiles (¿disco lleno o sin permisos?)"

        # Guardado exitoso: confirmar en memoria
        self._profiles = test_profiles
        return new_profile, None

    def get_profiles(self) -> list[dict]:
        """
        Obtiene la lista de todos los perfiles.

        Returns:
            Lista de diccionarios con los perfiles (copia para seguridad).
        """
        return [p.copy() for p in self._profiles]

    def get_profile(self, profile_id: str) -> Optional[dict]:
        """
        Obtiene un perfil por su ID.

        Args:
            profile_id: ID del perfil a buscar.

        Returns:
            Diccionario del perfil o None si no existe.
        """
        for profile in self._profiles:
            if profile["id"] == profile_id:
                return profile.copy()
        return None

    def select_profile(self, profile_id: str) -> tuple[bool, Optional[str]]:
        """
        Selecciona un perfil como activo y persiste la selección.

        Args:
            profile_id: ID del perfil a seleccionar.

        Returns:
            Tupla (éxito, error_msg). Si éxito: (True, None).
            Si falla: (False, "mensaje_específico").
        """
        if not self.get_profile(profile_id):
            return False, "El perfil no existe"

        # Preparar nuevo estado y tentar guardado
        test_data = {
            "profiles": self._profiles,
            "selected_profile_id": profile_id
        }

        if not self._try_save(test_data):
            return False, "Error al guardar la selección (¿disco lleno o sin permisos?)"

        # Guardado exitoso: confirmar en memoria
        self._selected_profile_id = profile_id
        return True, None

    def get_selected_profile(self) -> Optional[dict]:
        """
        Obtiene el perfil actualmente seleccionado.

        Returns:
            Diccionario del perfil seleccionado o None si no hay selección.
        """
        if self._selected_profile_id:
            return self.get_profile(self._selected_profile_id)
        return None

    def get_selected_profile_id(self) -> Optional[str]:
        """
        Obtiene el ID del perfil actualmente seleccionado.

        Returns:
            ID del perfil seleccionado o None.
        """
        return self._selected_profile_id

    def delete_profile(self, profile_id: str) -> tuple[bool, Optional[str]]:
        """
        Elimina un perfil de la lista.

        NO elimina el directorio de la instancia (datos de juego se conservan).
        Si era el perfil seleccionado, limpia la selección.

        Args:
            profile_id: ID del perfil a eliminar.

        Returns:
            Tupla (éxito, error_msg). Si éxito: (True, None).
            Si falla: (False, "mensaje_específico").
        """
        # Buscar el perfil
        profile_idx = None
        for i, profile in enumerate(self._profiles):
            if profile["id"] == profile_id:
                profile_idx = i
                break

        if profile_idx is None:
            return False, "El perfil no existe"

        # Preparar nuevo estado y tentar guardado
        test_profiles = self._profiles[:profile_idx] + self._profiles[profile_idx+1:]
        test_selected_id = None if self._selected_profile_id == profile_id else self._selected_profile_id
        test_data = {
            "profiles": test_profiles,
            "selected_profile_id": test_selected_id
        }

        if not self._try_save(test_data):
            return False, "Error al guardar la eliminación (¿disco lleno o sin permisos?)"

        # Guardado exitoso: confirmar en memoria
        self._profiles = test_profiles
        self._selected_profile_id = test_selected_id
        return True, None

    def update_profile_name(self, profile_id: str, new_name: str) -> tuple[bool, Optional[str]]:
        """
        Actualiza el nombre de un perfil existente.

        Args:
            profile_id: ID del perfil a actualizar.
            new_name: Nuevo nombre (no vacío, único).

        Returns:
            Tupla (éxito, error_msg). Si éxito: (True, None).
            Si falla: (False, "mensaje_específico").
        """
        new_name = new_name.strip()
        if not new_name:
            return False, "El nombre no puede estar vacío"

        # Verificar duplicados (excluyendo el propio perfil)
        for profile in self._profiles:
            if profile["id"] != profile_id and profile["name"].lower() == new_name.lower():
                return False, "Ya existe un perfil con ese nombre"

        # Buscar y preparar nuevo estado
        profile_found = False
        test_profiles = []
        for profile in self._profiles:
            if profile["id"] == profile_id:
                test_profiles.append({**profile, "name": new_name})
                profile_found = True
            else:
                test_profiles.append(profile)

        if not profile_found:
            return False, "El perfil no existe"

        test_data = {
            "profiles": test_profiles,
            "selected_profile_id": self._selected_profile_id
        }

        if not self._try_save(test_data):
            return False, "Error al guardar el cambio de nombre (¿disco lleno o sin permisos?)"

        # Guardado exitoso: confirmar en memoria
        self._profiles = test_profiles
        return True, None