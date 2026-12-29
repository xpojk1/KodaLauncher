import customtkinter as ctk
from datetime import datetime
import os
import subprocess
import threading
import time
from pathlib import Path
from app.core.profile_manager import ProfileManager, get_app_data_dir
from app.services.auth_service import AuthError, AuthService
from app.services.launch_service import LaunchError, prepare_and_build_command
from app.services.launcher_settings import LauncherSettings
from app.ui.home_view import render_home_view
from app.services.external_launch_service import prepare_external_command
from app.services.minecraft_import_service import ExternalProfile, scan_minecraft_dir
from app.ui.settings_view import render_settings_view


class KodaLauncher(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Configuración de la ventana
        self.title("KodaLauncher")
        self.geometry("1100x700")
        self.minsize(1100, 700)

        # Centrar ventana en pantalla
        self.center_window()

        # Tema oscuro
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # Configurar grid principal
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Gestor de perfiles, configuracion y autenticacion
        self.profile_manager = ProfileManager()
        self.launcher_settings = LauncherSettings()
        self.auth_service = AuthService()
        self.runtime_root = get_app_data_dir() / "runtime"
        self.mc_scan = scan_minecraft_dir()
        self.launch_state = {
            "busy": False,
            "running": False,
            "proc": None,
            "status": "Listo para jugar.",
            "status_error": False,
            "java_info": "",
            "active_version": "",
            "game_dir": None,
            "log_path": None,
            "log_offset": 0,
            "log_lines": [],
        }
        self._home_widgets = None
        self._manifest_versions = None
        self._poll_job = None
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Panel lateral izquierdo (navegación)
        self.create_sidebar()

        # Área principal
        self.create_main_area()

    def center_window(self):
        """Centra la ventana en la pantalla."""
        self.update_idletasks()
        width = 1100
        height = 700
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def create_sidebar(self):
        """Crea el panel lateral de navegación."""
        self.sidebar = ctk.CTkFrame(self, width=240, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(5, weight=1)
        self.sidebar.grid_propagate(False)

        # Título del launcher
        self.logo_label = ctk.CTkLabel(
            self.sidebar,
            text="KodaLauncher",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        self.logo_label.grid(row=0, column=0, padx=20, pady=(30, 10))

        # Separador visual
        self.separator = ctk.CTkFrame(self.sidebar, height=2, fg_color="gray30")
        self.separator.grid(row=1, column=0, padx=20, pady=(0, 20), sticky="ew")

        # Botones de navegación
        self.nav_buttons = []
        nav_items = [
            ("🏠  Inicio", self.show_home),
            ("📦  Instalaciones", self.show_installations),
            ("⚙️  Configuración", self.show_settings),
        ]

        for i, (text, command) in enumerate(nav_items):
            btn = ctk.CTkButton(
                self.sidebar,
                text=text,
                font=ctk.CTkFont(size=14),
                height=44,
                corner_radius=8,
                anchor="w",
                command=command,
                fg_color="transparent",
                hover_color=("gray75", "gray25"),
                text_color=("gray10", "gray90")
            )
            btn.grid(row=i + 2, column=0, padx=16, pady=6, sticky="ew")
            self.nav_buttons.append(btn)

        # Versión en la parte inferior
        self.version_label = ctk.CTkLabel(
            self.sidebar,
            text="v0.1.0",
            font=ctk.CTkFont(size=11),
            text_color="gray50"
        )
        self.version_label.grid(row=5, column=0, padx=20, pady=20, sticky="s")

    def create_main_area(self):
        """Crea el área principal de contenido."""
        self.main_frame = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=40, pady=40)
        self.main_frame.grid_columnconfigure(0, weight=1)
        self.main_frame.grid_rowconfigure(0, weight=1)

        # Contenedor central para el contenido
        self.content_frame = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.content_frame.grid(row=0, column=0, sticky="nsew")
        self.content_frame.grid_columnconfigure(0, weight=1)

        # Mostrar vista inicial (Inicio)
        self.show_home()

    def clear_content(self):
        """Limpia el contenido actual del área principal."""
        for widget in self.content_frame.winfo_children():
            widget.destroy()

    def set_active_button(self, active_index):
        """Resalta el botón activo en la navegación."""
        for i, btn in enumerate(self.nav_buttons):
            if i == active_index:
                btn.configure(fg_color=("gray85", "gray20"), text_color=("gray10", "gray90"))
            else:
                btn.configure(fg_color="transparent", text_color=("gray10", "gray90"))

    def show_home(self):
        """Muestra la vista principal de lanzamiento."""
        self._home_widgets = None
        self.clear_content()
        self.set_active_button(0)
        render_home_view(self)

    def show_installations(self):
        """Muestra el gestor de perfiles."""
        self.clear_content()
        self.set_active_button(1)

        # Verificar error de carga
        if self.profile_manager.load_error:
            self._show_load_error()
            return

        # Configurar grid del content_frame
        self.content_frame.grid_rowconfigure(1, weight=1)
        self.content_frame.grid_columnconfigure(0, weight=1)

        # Encabezado
        header_frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 20))
        header_frame.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(
            header_frame,
            text="Instalaciones",
            font=ctk.CTkFont(size=32, weight="bold")
        )
        title.grid(row=0, column=0, sticky="w")

        subtitle = ctk.CTkLabel(
            header_frame,
            text="Gestiona tus perfiles de Minecraft",
            font=ctk.CTkFont(size=16),
            text_color=("gray40", "gray60")
        )
        subtitle.grid(row=1, column=0, sticky="w", pady=(4, 0))

        # Área principal con lista y formulario
        main_area = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        main_area.grid(row=1, column=0, sticky="nsew")
        main_area.grid_columnconfigure(0, weight=1)
        main_area.grid_rowconfigure(0, weight=1)

        # Panel izquierdo: lista de perfiles
        self._create_profiles_list(main_area)

        # Panel derecho: formulario crear/editar
        self._create_profile_form(main_area)

        # Cargar perfiles iniciales
        self._refresh_profiles_list()

    def _show_load_error(self):
        """Muestra error de carga de perfiles."""
        error_frame = ctk.CTkFrame(self.content_frame, corner_radius=16)
        error_frame.grid(row=0, column=0, sticky="nsew", padx=60, pady=80)
        error_frame.grid_columnconfigure(0, weight=1)
        error_frame.grid_rowconfigure(0, weight=1)

        error_content = ctk.CTkFrame(error_frame, fg_color="transparent")
        error_content.grid(row=0, column=0)

        icon = ctk.CTkLabel(
            error_content,
            text="⚠️",
            font=ctk.CTkFont(size=48)
        )
        icon.grid(row=0, column=0, pady=(0, 16))

        title = ctk.CTkLabel(
            error_content,
            text="Error al cargar perfiles",
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color=("gray10", "gray90")
        )
        title.grid(row=1, column=0, pady=(0, 12))

        msg = ctk.CTkLabel(
            error_content,
            text=self.profile_manager.load_error,
            font=ctk.CTkFont(size=13),
            text_color=("gray40", "gray60"),
            wraplength=400,
            justify="center"
        )
        msg.grid(row=2, column=0, pady=(0, 24))

        btn = ctk.CTkButton(
            error_content,
            text="Reintentar",
            command=self.show_installations,
            width=140,
            height=40
        )
        btn.grid(row=3, column=0)

    def _create_profiles_list(self, parent):
        """Crea la lista de perfiles en el panel izquierdo."""
        list_frame = ctk.CTkFrame(parent, corner_radius=16)
        list_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        list_frame.grid_columnconfigure(0, weight=1)
        list_frame.grid_rowconfigure(1, weight=1)

        # Título de la lista
        list_title = ctk.CTkLabel(
            list_frame,
            text="Perfiles existentes",
            font=ctk.CTkFont(size=18, weight="bold")
        )
        list_title.grid(row=0, column=0, padx=20, pady=(20, 12), sticky="w")

        # Frame contenedor con scroll para la lista
        self.profiles_scroll = ctk.CTkScrollableFrame(list_frame, corner_radius=8)
        self.profiles_scroll.grid(row=1, column=0, padx=16, pady=(0, 16), sticky="nsew")
        self.profiles_scroll.grid_columnconfigure(0, weight=1)

        # Diccionario para rastrear tarjetas por profile_id y actualizarlas sin parpadear
        self._profile_cards = {}

    def _create_profile_form(self, parent):
        """Crea el formulario para crear/editar perfiles en el panel derecho."""
        form_frame = ctk.CTkFrame(parent, corner_radius=16, width=380)
        form_frame.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        form_frame.grid_propagate(False)
        form_frame.grid_columnconfigure(0, weight=1)

        # Título del formulario
        form_title = ctk.CTkLabel(
            form_frame,
            text="Nuevo perfil",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        form_title.grid(row=0, column=0, padx=24, pady=(24, 8), sticky="w")

        form_subtitle = ctk.CTkLabel(
            form_frame,
            text="Crea un perfil para una instalación independiente de Minecraft",
            font=ctk.CTkFont(size=12),
            text_color=("gray40", "gray60"),
            wraplength=330,
            justify="left"
        )
        form_subtitle.grid(row=1, column=0, padx=24, pady=(0, 24), sticky="w")

        # Campo nombre
        name_label = ctk.CTkLabel(
            form_frame,
            text="Nombre del perfil",
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w"
        )
        name_label.grid(row=2, column=0, padx=24, sticky="ew")

        self.profile_name_entry = ctk.CTkEntry(
            form_frame,
            placeholder_text="Mi perfil de supervivencia",
            height=40,
            font=ctk.CTkFont(size=13)
        )
        self.profile_name_entry.grid(row=3, column=0, padx=24, pady=(6, 16), sticky="ew")

        # Botones
        btn_frame = ctk.CTkFrame(form_frame, fg_color="transparent")
        btn_frame.grid(row=4, column=0, padx=24, pady=(0, 24), sticky="ew")
        btn_frame.grid_columnconfigure((0, 1), weight=1)

        self.create_profile_btn = ctk.CTkButton(
            btn_frame,
            text="Crear perfil",
            height=44,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._on_create_profile
        )
        self.create_profile_btn.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.cancel_edit_btn = ctk.CTkButton(
            btn_frame,
            text="Cancelar",
            height=44,
            font=ctk.CTkFont(size=13),
            fg_color="transparent",
            hover_color=("gray75", "gray25"),
            text_color=("gray10", "gray90"),
            command=self._on_cancel_edit,
            state="disabled"
        )
        self.cancel_edit_btn.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # Mensaje de estado
        self.profile_status_label = ctk.CTkLabel(
            form_frame,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=("gray40", "gray60"),
            wraplength=330,
            justify="left"
        )
        self.profile_status_label.grid(row=5, column=0, padx=24, pady=(0, 16), sticky="w")

        # Separador
        separator = ctk.CTkFrame(form_frame, height=1, fg_color="gray30")
        separator.grid(row=6, column=0, padx=24, pady=8, sticky="ew")

        # Perfil seleccionado
        selected_title = ctk.CTkLabel(
            form_frame,
            text="Perfil seleccionado",
            font=ctk.CTkFont(size=16, weight="bold")
        )
        selected_title.grid(row=7, column=0, padx=24, pady=(16, 8), sticky="w")

        self.selected_profile_card = ctk.CTkFrame(form_frame, corner_radius=12)
        self.selected_profile_card.grid(row=8, column=0, padx=24, pady=(0, 16), sticky="ew")
        self.selected_profile_card.grid_columnconfigure(0, weight=1)

        self.selected_profile_label = ctk.CTkLabel(
            self.selected_profile_card,
            text="Ningún perfil seleccionado",
            font=ctk.CTkFont(size=13),
            text_color=("gray50", "gray50")
        )
        self.selected_profile_label.grid(row=0, column=0, padx=16, pady=16)

        self.select_profile_btn = ctk.CTkButton(
            self.selected_profile_card,
            text="Seleccionar este perfil",
            height=36,
            font=ctk.CTkFont(size=13),
            command=self._on_select_current_profile,
            state="disabled"
        )
        self.select_profile_btn.grid(row=1, column=0, padx=16, pady=(0, 16), sticky="ew")

        self.delete_profile_btn = ctk.CTkButton(
            self.selected_profile_card,
            text="Eliminar perfil",
            height=36,
            font=ctk.CTkFont(size=13),
            fg_color=("gray80", "gray30"),
            hover_color=("gray70", "gray40"),
            command=lambda: self._on_delete_profile(self.profile_manager.get_selected_profile_id()),
            state="disabled"
        )
        self.delete_profile_btn.grid(row=2, column=0, padx=16, pady=(0, 16), sticky="ew")

        # Variable para rastrear edición
        self._editing_profile_id: str | None = None

    def _refresh_profiles_list(self):
        """Actualiza la lista de perfiles en el scroll frame."""
        # Limpiar lista actual
        for widget in self.profiles_scroll.winfo_children():
            widget.destroy()

        profiles = self.profile_manager.get_profiles()
        selected_id = self.profile_manager.get_selected_profile_id()

        if not profiles:
            empty_label = ctk.CTkLabel(
                self.profiles_scroll,
                text="No hay perfiles creados.\nCrea tu primer perfil a la derecha.",
                font=ctk.CTkFont(size=13),
                text_color=("gray50", "gray50"),
                justify="center"
            )
            empty_label.grid(row=0, column=0, padx=20, pady=40)
            return

        for i, profile in enumerate(profiles):
            is_selected = profile["id"] == selected_id
            self._create_profile_card(self.profiles_scroll, profile, is_selected, i)

    def _create_profile_card(self, parent, profile: dict, is_selected: bool, index: int):
        """Crea una tarjeta de perfil en la lista."""
        # Color de fondo base y borde para perfil activo
        base_bg = ("gray80", "gray25")
        active_border_color = ("#27ae60", "#2ecc71")  # verde para perfil activo
        border_width = 2 if is_selected else 0

        card = ctk.CTkFrame(
            parent,
            corner_radius=10,
            fg_color=base_bg,
            border_color=active_border_color if is_selected else base_bg,
            border_width=border_width
        )
        card.grid(row=index, column=0, padx=8, pady=6, sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        # Guardar ID del perfil en la tarjeta para referencia
        card.profile_id = profile["id"]
        card.is_selected = is_selected

        # Contenido principal
        content_frame = ctk.CTkFrame(card, fg_color="transparent")
        content_frame.grid(row=0, column=0, padx=16, pady=12, sticky="ew")
        content_frame.grid_columnconfigure(0, weight=1)

        # Nombre e indicador de activo
        name_frame = ctk.CTkFrame(content_frame, fg_color="transparent")
        name_frame.grid(row=0, column=0, sticky="ew")
        name_frame.grid_columnconfigure(0, weight=1)

        name_label = ctk.CTkLabel(
            name_frame,
            text=profile["name"],
            font=ctk.CTkFont(size=15, weight="bold"),
            anchor="w"
        )
        name_label.grid(row=0, column=0, sticky="w")

        if is_selected:
            active_badge = ctk.CTkLabel(
                name_frame,
                text="✓ Activo",
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color=("#1f6aa5", "#3d8bcf")
            )
            active_badge.grid(row=0, column=1, padx=(8, 0))

        # Info: fecha y directorio
        try:
            created_dt = datetime.fromisoformat(profile["created_at"])
            created_str = created_dt.strftime("%d/%m/%Y %H:%M")
        except:
            created_str = profile["created_at"][:16]

        info_label = ctk.CTkLabel(
            content_frame,
            text=f"Creado: {created_str}  •  ID: {profile['id'][:8]}...",
            font=ctk.CTkFont(size=11),
            text_color=("gray40", "gray60"),
            anchor="w"
        )
        info_label.grid(row=1, column=0, sticky="w", pady=(4, 0))

        # Botones de acción
        btn_frame = ctk.CTkFrame(content_frame, fg_color="transparent")
        btn_frame.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        btn_frame.grid_columnconfigure((0, 1), weight=1)

        select_btn = ctk.CTkButton(
            btn_frame,
            text="Seleccionar" if not is_selected else "Activo",
            height=32,
            font=ctk.CTkFont(size=12),
            command=lambda pid=profile["id"]: self._on_select_profile(pid),
            state="disabled" if is_selected else "normal"
        )
        select_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        delete_btn = ctk.CTkButton(
            btn_frame,
            text="Eliminar",
            height=32,
            font=ctk.CTkFont(size=12),
            fg_color=("gray75", "gray35"),
            hover_color=("gray65", "gray45"),
            command=lambda pid=profile["id"]: self._on_delete_profile(pid)
        )
        delete_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Helper: decidir si un widget debe recibir bindings (excluir botones y btn_frame)
        def _should_bind(w):
            return not isinstance(w, ctk.CTkButton)

        # Click recursivo en tarjeta y descendientes (excluyendo botones y btn_frame)
        def _on_card_click(event, p=profile):
            if _should_bind(event.widget):
                self._on_edit_profile(p)

        def _bind_click_recursive(w, skip_widget=None):
            if w is skip_widget:
                return
            if _should_bind(w):
                w.bind("<Button-1>", _on_card_click)
            for child in w.winfo_children():
                _bind_click_recursive(child, skip_widget)

        # Excluir btn_frame completamente del binding de clic
        _bind_click_recursive(card, skip_widget=btn_frame)

        # Hover effect: contorno visible al pasar ratón
        hover_color = ("#3d8bcf", "#1f6aa5")  # azul para hover
        default_border = base_bg
        active_border = active_border_color

        def _on_enter(event):
            if _should_bind(event.widget) and not card.is_selected:
                card.configure(border_color=hover_color, border_width=2)

        def _on_leave(event):
            if _should_bind(event.widget) and not card.is_selected:
                card.configure(border_color=default_border, border_width=0)

        def _bind_hover_recursive(w, skip_widget=None):
            if w is skip_widget:
                return
            if _should_bind(w):
                w.bind("<Enter>", _on_enter)
                w.bind("<Leave>", _on_leave)
            for child in w.winfo_children():
                _bind_hover_recursive(child, skip_widget)

        # Excluir btn_frame completamente del binding de hover
        _bind_hover_recursive(card, skip_widget=btn_frame)

        # Guardar referencia a la tarjeta para actualizarla sin parpadear después
        self._profile_cards[profile["id"]] = card

    def _update_profile_card_selection(self, profile_id: str):
        """Actualiza el indicador visual de selección en las tarjetas existentes."""
        selected_id = self.profile_manager.get_selected_profile_id()

        for card_id, card in self._profile_cards.items():
            is_selected = card_id == profile_id
            card.is_selected = is_selected

            if is_selected:
                # Perfil activo: borde verde
                card.configure(border_color=(("#27ae60", "#2ecc71")),
                               border_width=2)
            else:
                # Perfil no activo: restablecer (0 = sin borde, hover azul activo)
                card.configure(border_color=(("gray80", "gray25")),
                               border_width=0)

    def _on_create_profile(self):
        """Maneja la creación de un nuevo perfil."""
        name = self.profile_name_entry.get().strip()
        if not name:
            self._show_status("El nombre no puede estar vacío", error=True)
            return

        profile, error = self.profile_manager.create_profile(name)
        if error:
            self._show_status(error, error=True)
        elif profile:
            self._show_status(f"Perfil '{name}' creado correctamente", error=False)
            self.profile_name_entry.delete(0, "end")
            self._refresh_profiles_list()
            self._update_selected_display()

    def _on_edit_profile(self, profile: dict):
        """Carga un perfil en el formulario para edición."""
        self._editing_profile_id = profile["id"]
        self.profile_name_entry.delete(0, "end")
        self.profile_name_entry.insert(0, profile["name"])
        self.create_profile_btn.configure(text="Guardar cambios")
        self.cancel_edit_btn.configure(state="normal")
        self._show_status(f"Editando: {profile['name']}", error=False)

    def _on_cancel_edit(self):
        """Cancela la edición y restaura el formulario."""
        self._editing_profile_id = None
        self.profile_name_entry.delete(0, "end")
        self.create_profile_btn.configure(text="Crear perfil")
        self.cancel_edit_btn.configure(state="disabled")
        self._show_status("", error=False)

    def _on_select_profile(self, profile_id: str):
        """Selecciona un perfil como activo."""
        success, error = self.profile_manager.select_profile(profile_id)
        if success:
            # Actualizar bordes de las tarjetas sin reconstruir la lista
            self._update_profile_card_selection(profile_id)
            self._update_selected_display()
            selected = self.profile_manager.get_selected_profile()
            self._show_status(f"Perfil '{selected['name']}' seleccionado", error=False)
        else:
            self._show_status(error, error=True)

    def _on_select_current_profile(self):
        """Selecciona el perfil mostrado en el panel derecho."""
        # Este botón se usa cuando se está editando un perfil
        if self._editing_profile_id:
            self._on_select_profile(self._editing_profile_id)

    def _on_delete_profile(self, profile_id: str):
        """Elimina un perfil con confirmación."""
        profile = self.profile_manager.get_profile(profile_id)
        if not profile:
            return

        # Mostrar indicador rojo temporal en la tarjeta
        card = self._profile_cards.get(profile_id)
        if card:
            card._red_border = card.cget("border_color")
            card.configure(border_color=("#e74c3c", "#c0392b"),
                           border_width=2)

        # Diálogo de confirmación
        dialog = ctk.CTkToplevel(self)
        dialog.title("Confirmar eliminación")
        dialog.geometry("400x200")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()

        # Centrar diálogo
        dialog.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() // 2) - (400 // 2)
        y = self.winfo_y() + (self.winfo_height() // 2) - (200 // 2)
        dialog.geometry(f"+{x}+{y}")

        dialog.grid_columnconfigure(0, weight=1)
        dialog.grid_rowconfigure(1, weight=1)

        msg = ctk.CTkLabel(
            dialog,
            text=f"¿Eliminar el perfil '{profile['name']}'?\n\n"
                 f"Los archivos de juego en su directorio NO se borrarán.\n"
                 f"Esta acción no se puede deshacer.",
            font=ctk.CTkFont(size=13),
            wraplength=360,
            justify="center"
        )
        msg.grid(row=0, column=0, padx=24, pady=(24, 16))

        btn_frame = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_frame.grid(row=1, column=0, pady=(0, 24))
        btn_frame.grid_columnconfigure((0, 1), weight=1)

        cancel_btn = ctk.CTkButton(
            btn_frame,
            text="Cancelar",
            width=120,
            command=lambda: self._cancel_delete(profile_id, dialog, card),
            fg_color="transparent",
            hover_color=("gray75", "gray25"),
            text_color=("gray10", "gray90")
        )
        cancel_btn.grid(row=0, column=0, padx=8)

        confirm_btn = ctk.CTkButton(
            btn_frame,
            text="Eliminar",
            width=120,
            fg_color=("#c0392b", "#a93226"),
            hover_color=("#a93226", "#922b21"),
            command=lambda: self._confirm_delete(profile_id, dialog)
        )
        confirm_btn.grid(row=0, column=1, padx=8)

    def _confirm_delete(self, profile_id: str, dialog):
        """Confirma la eliminación del perfil."""
        dialog.destroy()
        success, error = self.profile_manager.delete_profile(profile_id)
        if success:
            self._show_status("Perfil eliminado", error=False)
            self._refresh_profiles_list()
            self._update_selected_display()
        else:
            self._show_status(error, error=True)

    def _cancel_delete(self, profile_id: str, dialog, card):
        """Restaura el borde de la tarjeta y cierra el diálogo."""
        if card and hasattr(card, '_red_border'):
            card.configure(border_color=card._red_border)
            del card._red_border
        dialog.destroy()

    def _update_selected_display(self):
        """Actualiza el panel de perfil seleccionado en el formulario."""
        selected = self.profile_manager.get_selected_profile()
        if selected:
            self.selected_profile_label.configure(
                text=f"{selected['name']}\nID: {selected['id'][:8]}...",
                text_color=("gray10", "gray90")
            )
            self.select_profile_btn.configure(state="disabled", text="Activo")
            self.delete_profile_btn.configure(state="normal")
        else:
            self.selected_profile_label.configure(
                text="Ningún perfil seleccionado",
                text_color=("gray50", "gray50")
            )
            self.select_profile_btn.configure(state="disabled", text="Seleccionar este perfil")
            self.delete_profile_btn.configure(state="disabled")

    def _show_status(self, message: str, error: bool = False):
        """Muestra un mensaje de estado en el formulario."""
        self.profile_status_label.configure(
            text=message,
            text_color=("#c0392b", "#e74c3c") if error else ("#27ae60", "#2ecc71")
        )

    def show_settings(self):
        """Muestra la vista de Configuración (Java y cuenta Microsoft)."""
        self._home_widgets = None
        self.clear_content()
        self.set_active_button(2)
        render_settings_view(self)

    def _append_launch_log(self, line: str):
        st = self.launch_state
        st["log_lines"].append(line)
        if len(st["log_lines"]) > 400:
            st["log_lines"] = st["log_lines"][-400:]
        w = self._home_widgets
        if w and w.get("log_box") and w["log_box"].winfo_exists():
            box = w["log_box"]
            box.configure(state="normal")
            box.insert("end", line + "\n")
            box.see("end")
            box.configure(state="disabled")

    def _set_launch_status(self, message: str, error: bool = False, java_info: str | None = None):
        st = self.launch_state
        st["status"] = message
        st["status_error"] = error
        if java_info is not None:
            st["java_info"] = java_info
        w = self._home_widgets
        if not w:
            return
        lbl = w.get("status_label")
        if lbl and lbl.winfo_exists():
            lbl.configure(
                text=message,
                text_color=("#c0392b", "#e74c3c") if error else ("gray30", "gray75"),
            )
        jlbl = w.get("java_label")
        if jlbl and jlbl.winfo_exists() and java_info is not None:
            jlbl.configure(text=java_info or "Java: selección automática al iniciar")

    def _sync_launch_buttons(self):
        w = self._home_widgets
        if not w:
            return
        play_btn = w.get("play_btn")
        if not play_btn or not play_btn.winfo_exists():
            return
        st = self.launch_state
        if st["busy"]:
            play_btn.configure(
                state="disabled",
                text="Preparando...",
                fg_color=("#2980b9", "#1f6aa5"),
                hover_color=("#2471a3", "#1a5a8a"),
            )
        elif st["running"]:
            play_btn.configure(
                state="normal",
                text="Detener juego",
                fg_color=("#c0392b", "#a93226"),
                hover_color=("#a93226", "#922b21"),
            )
        else:
            play_btn.configure(
                state="normal",
                text="Jugar",
                fg_color=("#27ae60", "#219653"),
                hover_color=("#229954", "#1e8449"),
            )

    def start_minecraft_launch(
        self,
        *,
        version_id: str,
        username: str,
        max_memory_mb: int,
        resolution: tuple[int, int] | None,
        game_dir: Path | None,
    ):
        st = self.launch_state
        if st["busy"] or st["running"]:
            return
        st["busy"] = True
        st["active_version"] = version_id
        st["game_dir"] = game_dir
        st["log_lines"] = []
        w = self._home_widgets
        if w and w.get("log_box") and w["log_box"].winfo_exists():
            w["log_box"].configure(state="normal")
            w["log_box"].delete("1.0", "end")
            w["log_box"].configure(state="disabled")
        self._sync_launch_buttons()
        self._set_launch_status(f"Preparando Minecraft {version_id}...", java_info="Java: detectando...")
        self._append_launch_log(f"[Koda] Preparando versión {version_id} ({max_memory_mb} MB RAM)...")

        def worker():
            t0 = time.time()
            try:
                auth_kwargs = {"username": username or "KodaPlayer"}
                active_acc = self.auth_service.get_active_account()
                if active_acc is not None:
                    try:
                        valid_acc = self.auth_service.ensure_valid_session(active_acc.uuid)
                        auth_kwargs = self.auth_service.to_launch_kwargs(valid_acc)
                        self.after(0, lambda u=valid_acc.username: self._append_launch_log(f"[Koda] Sesión Microsoft verificada: {u}"))
                    except AuthError as ae:
                        self.after(0, lambda e=ae: self._append_launch_log(f"[Koda] Aviso auth Microsoft: {e}. Usando modo prueba local."))

                plan = prepare_and_build_command(
                    version_id,
                    runtime_root=self.runtime_root,
                    game_dir=game_dir,
                    max_memory_mb=max_memory_mb,
                    resolution=resolution,
                    **auth_kwargs,
                )
                dt = time.time() - t0
                comp = f" ({plan.java_runtime.component})" if plan.java_runtime.component else ""
                bits = "64-bit" if plan.java_runtime.is_64bit else "32-bit"
                jinfo = f"Java {plan.java_runtime.major} ({plan.java_runtime.version_str}) [{bits}]{comp}"
                self.after(0, lambda: self._set_launch_status(f"Iniciando Minecraft {version_id}...", java_info=jinfo))
                self.after(0, lambda: self._append_launch_log(
                    f"[Koda] Listo en {dt:.1f}s | {jinfo} | CP={plan.classpath_count} | Nativos={plan.extracted_natives}"
                ))
                self.after(0, lambda: self._append_launch_log(f"[Koda] Carpeta del juego: {plan.game_dir}"))

                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                log_path = self.runtime_root / "logs" / f"launch_{version_id}_{stamp}.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with open(log_path, "w", encoding="utf-8", errors="replace") as lf:
                    proc = subprocess.Popen(
                        plan.command,
                        cwd=str(plan.game_dir),
                        env=plan.env,
                        stdin=subprocess.DEVNULL,
                        stdout=lf,
                        stderr=subprocess.STDOUT,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                self.after(0, lambda p=proc, gd=plan.game_dir, lp=log_path: self._on_launch_started(version_id, p, gd, lp))
            except (LaunchError, Exception) as exc:
                msg = str(exc)
                self.after(0, lambda m=msg: self._on_launch_failed(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_launch_started(self, version_id: str, proc, game_dir: Path, log_path: Path):
        st = self.launch_state
        st["busy"] = False
        st["running"] = True
        st["proc"] = proc
        st["game_dir"] = game_dir
        st["log_path"] = log_path
        st["log_offset"] = 0
        self._sync_launch_buttons()
        self._set_launch_status(f"Minecraft {version_id} en ejecución (PID {proc.pid})")
        self._append_launch_log(f"[Koda] Proceso iniciado (PID {proc.pid}). Esperando salida del juego...")
        self._schedule_process_poll()

    def _on_launch_failed(self, msg: str):
        st = self.launch_state
        st["busy"] = False
        st["running"] = False
        st["proc"] = None
        self._sync_launch_buttons()
        self._set_launch_status(f"Error: {msg}", error=True)
        self._append_launch_log(f"[ERROR] {msg}")

    def _tail_log_file(self):
        st = self.launch_state
        lp = st.get("log_path")
        if not lp or not Path(lp).is_file():
            return
        try:
            with open(lp, "rb") as f:
                f.seek(st["log_offset"])
                chunk = f.read()
                st["log_offset"] = f.tell()
            if chunk:
                text = chunk.decode("utf-8", errors="replace")
                for line in text.splitlines():
                    self._append_launch_log(line)
        except OSError:
            pass

    def _schedule_process_poll(self):
        if self._poll_job:
            try:
                self.after_cancel(self._poll_job)
            except Exception:
                pass
        self._poll_job = self.after(300, self._poll_process)

    def _poll_process(self):
        self._poll_job = None
        st = self.launch_state
        proc = st.get("proc")
        self._tail_log_file()
        if proc is None:
            return
        rc = proc.poll()
        if rc is None:
            self._schedule_process_poll()
            return
        st["running"] = False
        st["proc"] = None
        self._sync_launch_buttons()
        if rc == 0:
            self._set_launch_status(f"Minecraft {st['active_version']} se cerró normalmente (código 0).")
            self._append_launch_log("[Koda] Proceso finalizado (código 0).")
        else:
            self._set_launch_status(f"Minecraft {st['active_version']} salió con código {rc}.", error=True)
            self._append_launch_log(f"[Koda] Proceso finalizado con código {rc}.")

    def stop_minecraft(self):
        proc = self.launch_state.get("proc")
        if proc and proc.poll() is None:
            self._append_launch_log("[Koda] Deteniendo proceso de Minecraft...")
            try:
                proc.terminate()
            except OSError as exc:
                self._append_launch_log(f"[ERROR] No se pudo terminar: {exc}")

    def open_game_dir(self, path: Path | None = None):
        target = path or self.launch_state.get("game_dir")
        if not target:
            selected = self.profile_manager.get_selected_profile()
            if selected and selected.get("instance_dir"):
                target = Path(selected["instance_dir"])
            else:
                target = self.runtime_root / "instances"
        target = Path(target)
        target.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(target))

    def refresh_minecraft_scan(self):
        self.mc_scan = scan_minecraft_dir()
        return self.mc_scan

    def start_external_launch(
        self,
        *,
        profile: ExternalProfile,
        username: str,
        max_memory_mb: int,
        resolution: tuple[int, int] | None,
    ):
        st = self.launch_state
        if st["busy"] or st["running"]:
            return
        if profile.status in ("missing_version", "missing_parent"):
            self._on_launch_failed(profile.notes)
            return
        if profile.status == "dynamic":
            # Resolver latest-release / latest-snapshot vía catálogo Mojang y lanzar sobre .minecraft
            def resolve_and_go():
                import json, urllib.request
                try:
                    req = urllib.request.Request(
                        "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json",
                        headers={"User-Agent": "KodaLauncher/0.1.0"},
                    )
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                    latest = data.get("latest", {})
                    key = "snapshot" if profile.profile_type == "latest-snapshot" or profile.version_id == "latest-snapshot" else "release"
                    vid = latest.get(key)
                    if not vid:
                        raise RuntimeError(f"No se encontró latest.{key} en el manifiesto de Mojang.")
                    self.after(0, lambda v=vid: self.start_minecraft_launch(
                        version_id=v,
                        username=username,
                        max_memory_mb=max_memory_mb,
                        resolution=resolution,
                        game_dir=profile.game_dir,
                    ))
                except Exception as exc:
                    msg = str(exc)
                    self.after(0, lambda m=msg: self._on_launch_failed(f"No se pudo resolver {profile.name}: {m}"))
            threading.Thread(target=resolve_and_go, daemon=True).start()
            return

        st["busy"] = True
        st["active_version"] = profile.version_id
        st["game_dir"] = profile.game_dir
        st["log_lines"] = []
        w = self._home_widgets
        if w and w.get("log_box") and w["log_box"].winfo_exists():
            w["log_box"].configure(state="normal")
            w["log_box"].delete("1.0", "end")
            w["log_box"].configure(state="disabled")
        self._sync_launch_buttons()
        self._set_launch_status(f"Preparando {profile.name} ({profile.version_id})...", java_info="Java: detectando...")
        self._append_launch_log(f"[Koda] Perfil .minecraft: {profile.name} | versión={profile.version_id} | {max_memory_mb} MB RAM")

        def worker():
            t0 = time.time()
            try:
                auth_kwargs = {"username": username or "KodaPlayer"}
                active_acc = self.auth_service.get_active_account()
                if active_acc is not None:
                    try:
                        valid_acc = self.auth_service.ensure_valid_session(active_acc.uuid)
                        auth_kwargs = self.auth_service.to_launch_kwargs(valid_acc)
                        self.after(0, lambda u=valid_acc.username: self._append_launch_log(f"[Koda] Sesión Microsoft verificada: {u}"))
                    except AuthError as ae:
                        self.after(0, lambda e=ae: self._append_launch_log(f"[Koda] Aviso auth Microsoft: {e}. Usando modo prueba local."))

                plan = prepare_external_command(
                    profile,
                    self.mc_scan.mc_dir,
                    runtime_root=self.runtime_root,
                    max_memory_mb=max_memory_mb,
                    resolution=resolution,
                    **auth_kwargs,
                )
                dt = time.time() - t0
                comp = f" ({plan.java_runtime.component})" if plan.java_runtime.component else ""
                bits = "64-bit" if plan.java_runtime.is_64bit else "32-bit"
                jinfo = f"Java {plan.java_runtime.major} ({plan.java_runtime.version_str}) [{bits}]{comp}"
                self.after(0, lambda: self._set_launch_status(f"Iniciando {profile.name}...", java_info=jinfo))
                self.after(0, lambda: self._append_launch_log(
                    f"[Koda] Listo en {dt:.1f}s | {jinfo} | CP={plan.classpath_count} | Nativos={plan.extracted_natives}"
                ))
                self.after(0, lambda: self._append_launch_log(f"[Koda] game_dir: {plan.game_dir}"))

                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                safe_ver = profile.version_id.replace("/", "_")
                log_path = self.runtime_root / "logs" / f"ext_{safe_ver}_{stamp}.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with open(log_path, "w", encoding="utf-8", errors="replace") as lf:
                    proc = subprocess.Popen(
                        plan.command,
                        cwd=str(plan.game_dir),
                        env=plan.env,
                        stdin=subprocess.DEVNULL,
                        stdout=lf,
                        stderr=subprocess.STDOUT,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                self.after(0, lambda p=proc, gd=plan.game_dir, lp=log_path: self._on_launch_started(profile.name, p, gd, lp))
            except (LaunchError, Exception) as exc:
                msg = str(exc)
                self.after(0, lambda m=msg: self._on_launch_failed(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_close(self):
        if self._poll_job:
            try:
                self.after_cancel(self._poll_job)
            except Exception:
                pass
        self.destroy()


def main():
    app = KodaLauncher()
    app.mainloop()


if __name__ == "__main__":
    main()