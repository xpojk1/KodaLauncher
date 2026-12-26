"""Vista principal (Inicio) con lanzamiento funcional conectado a launch_service."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk


MOJANG_MANIFEST_URL = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"
RAM_OPTIONS = ["1024 MB", "2048 MB", "3072 MB", "4096 MB", "6144 MB", "8192 MB", "12288 MB"]
RES_OPTIONS = ["1280x720", "1600x900", "1920x1080", "2560x1440", "Por defecto"]


def _get_installed_versions(runtime_root: Path) -> List[str]:
    vdir = runtime_root / "versions"
    if not vdir.is_dir():
        return []
    found: List[str] = []
    for p in vdir.iterdir():
        if p.is_dir() and (p / f"{p.name}.jar").is_file() and (p / f"{p.name}.json").is_file():
            found.append(p.name)
    # Orden descendente simple para mostrar las más nuevas primero
    found.sort(reverse=True)
    return found


def _parse_ram_mb(label: str) -> int:
    digits = "".join(ch for ch in label if ch.isdigit())
    val = int(digits) if digits else 4096
    return max(512, val)


def _parse_resolution(label: str) -> Optional[Tuple[int, int]]:
    if not label or "x" not in label.lower():
        return None
    parts = label.lower().split("x", 1)
    if parts[0].strip().isdigit() and parts[1].strip().isdigit():
        return int(parts[0].strip()), int(parts[1].strip())
    return None


def _build_version_choices(app, include_snapshots: bool) -> Tuple[List[str], Dict[str, str]]:
    installed = _get_installed_versions(app.runtime_root)
    installed_set = set(installed)
    labels: List[str] = []
    mapping: Dict[str, str] = {}

    for vid in installed:
        lbl = f"{vid} (Instalada)"
        labels.append(lbl)
        mapping[lbl] = vid

    manifest = app._manifest_versions or []
    for entry in manifest:
        vid = entry.get("id")
        vtype = entry.get("type")
        if not vid or vid in installed_set:
            continue
        if vtype == "release" or (include_snapshots and vtype == "snapshot"):
            lbl = vid if vtype == "release" else f"{vid} (snapshot)"
            labels.append(lbl)
            mapping[lbl] = vid

    if not labels:
        fallback = "26.4"
        labels = [fallback]
        mapping = {fallback: fallback}
    return labels, mapping


def render_home_view(app) -> None:
    cf = app.content_frame
    # Resetear pesos heredados de otras vistas (ej. show_installations)
    for r in range(6):
        cf.grid_rowconfigure(r, weight=0)
    cf.grid_columnconfigure(0, weight=1)
    cf.grid_rowconfigure(3, weight=1)

    settings = app.launcher_settings
    selected_profile = None if app.profile_manager.load_error else app.profile_manager.get_selected_profile()
    profile_id = selected_profile.get("id") if selected_profile else None
    profile_name = selected_profile.get("name") if selected_profile else "Sin perfil (instancia por versión)"
    profile_dir = Path(selected_profile["instance_dir"]) if (selected_profile and selected_profile.get("instance_dir")) else None

    # Encabezado compacto
    header = ctk.CTkFrame(cf, fg_color="transparent")
    header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
    header.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        header,
        text="KodaLauncher",
        font=ctk.CTkFont(size=30, weight="bold"),
        text_color=("gray10", "gray90"),
    ).grid(row=0, column=0, sticky="w")

    active_acc = app.auth_service.get_active_account()
    acc_text = (
        f"Cuenta Microsoft: {active_acc.username}"
        if active_acc
        else "Modo prueba local (AppID Microsoft pendiente de aprobación)"
    )
    acc_color = ("#27ae60", "#2ecc71") if active_acc else ("#b7950b", "#f1c40f")
    ctk.CTkLabel(
        header,
        text=acc_text,
        font=ctk.CTkFont(size=12),
        text_color=acc_color,
    ).grid(row=1, column=0, sticky="w", pady=(2, 0))

    # Perfil activo
    prof_badge = ctk.CTkFrame(header, fg_color=("gray85", "gray18"), corner_radius=10)
    prof_badge.grid(row=0, column=1, rowspan=2, sticky="e")
    ctk.CTkLabel(
        prof_badge,
        text=f"Perfil: {profile_name}",
        font=ctk.CTkFont(size=12, weight="bold"),
    ).grid(row=0, column=0, padx=(12, 8), pady=8)
    ctk.CTkButton(
        prof_badge,
        text="Cambiar",
        width=74,
        height=26,
        font=ctk.CTkFont(size=11),
        command=app.show_installations,
    ).grid(row=0, column=1, padx=(0, 8), pady=6)

    # Tarjeta de configuración de lanzamiento
    card = ctk.CTkFrame(cf, corner_radius=14)
    card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
    card.grid_columnconfigure((0, 1, 2), weight=1)

    # Fila 0: Versión + botón cargar catálogo + Snapshots
    ver_frame = ctk.CTkFrame(card, fg_color="transparent")
    ver_frame.grid(row=0, column=0, columnspan=3, sticky="ew", padx=20, pady=(16, 10))
    ver_frame.grid_columnconfigure(1, weight=1)

    ctk.CTkLabel(ver_frame, text="Versión:", font=ctk.CTkFont(size=13, weight="bold")).grid(
        row=0, column=0, padx=(0, 10), sticky="w"
    )

    snap_var = ctk.BooleanVar(value=bool(settings.get("show_snapshots", False)))
    labels, ver_map = _build_version_choices(app, snap_var.get())
    preferred_vid = settings.get_version_for_profile(profile_id)
    initial_label = next((lbl for lbl, vid in ver_map.items() if vid == preferred_vid), labels[0])
    ver_var = ctk.StringVar(value=initial_label)

    ver_menu = ctk.CTkOptionMenu(ver_frame, values=labels, variable=ver_var, height=34)
    ver_menu.grid(row=0, column=1, sticky="ew", padx=(0, 10))

    def on_version_selected(choice: str) -> None:
        vid = ver_map.get(choice, choice)
        settings.set_version_for_profile(profile_id, vid)

    ver_menu.configure(command=on_version_selected)

    def refresh_version_menu() -> None:
        nonlocal ver_map
        cur_vid = ver_map.get(ver_var.get(), preferred_vid)
        new_labels, new_map = _build_version_choices(app, snap_var.get())
        ver_map = new_map
        if ver_menu.winfo_exists():
            ver_menu.configure(values=new_labels)
            match = next((lbl for lbl, vid in ver_map.items() if vid == cur_vid), new_labels[0])
            ver_var.set(match)

    def on_snap_toggle() -> None:
        settings.set("show_snapshots", bool(snap_var.get()))
        refresh_version_menu()

    ctk.CTkCheckBox(
        ver_frame,
        text="Snapshots",
        variable=snap_var,
        command=on_snap_toggle,
        width=90,
        checkbox_width=18,
        checkbox_height=18,
        font=ctk.CTkFont(size=12),
    ).grid(row=0, column=2, padx=(0, 10))

    catalog_btn = ctk.CTkButton(ver_frame, text="Cargar catálogo", width=128, height=32)
    catalog_btn.grid(row=0, column=3)

    def load_catalog() -> None:
        catalog_btn.configure(state="disabled", text="Cargando...")

        def worker() -> None:
            err_msg = None
            versions = None
            try:
                req = urllib.request.Request(MOJANG_MANIFEST_URL, headers={"User-Agent": "KodaLauncher/0.1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                versions = data.get("versions", [])
            except Exception as exc:
                err_msg = str(exc)

            def done() -> None:
                if versions is not None:
                    app._manifest_versions = versions
                    refresh_version_menu()
                    app._append_launch_log(f"[Koda] Catálogo Mojang cargado ({len(versions)} versiones).")
                elif err_msg:
                    app._append_launch_log(f"[ERROR] No se pudo cargar el catálogo Mojang: {err_msg}")
                if catalog_btn.winfo_exists():
                    catalog_btn.configure(state="normal", text="Cargar catálogo")

            app.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    catalog_btn.configure(command=load_catalog)

    # Fila 1: Usuario local, RAM, Resolución
    ctk.CTkLabel(card, text="Usuario local (prueba)", font=ctk.CTkFont(size=12), text_color=("gray35", "gray65")).grid(
        row=1, column=0, padx=(20, 8), pady=(0, 4), sticky="w"
    )
    ctk.CTkLabel(card, text="Memoria RAM", font=ctk.CTkFont(size=12), text_color=("gray35", "gray65")).grid(
        row=1, column=1, padx=8, pady=(0, 4), sticky="w"
    )
    ctk.CTkLabel(card, text="Resolución (versiones 1.13+)", font=ctk.CTkFont(size=12), text_color=("gray35", "gray65")).grid(
        row=1, column=2, padx=(8, 20), pady=(0, 4), sticky="w"
    )

    user_var = ctk.StringVar(value=str(settings.get("username") or "KodaPlayer"))
    user_entry = ctk.CTkEntry(card, textvariable=user_var, height=34, placeholder_text="KodaPlayer")
    user_entry.grid(row=2, column=0, padx=(20, 8), pady=(0, 12), sticky="ew")
    if active_acc:
        user_var.set(active_acc.username)
        user_entry.configure(state="disabled")

    ram_saved = f"{int(settings.get('max_memory_mb') or 4096)} MB"
    ram_values = RAM_OPTIONS if ram_saved in RAM_OPTIONS else [ram_saved] + RAM_OPTIONS
    ram_var = ctk.StringVar(value=ram_saved)
    ram_menu = ctk.CTkOptionMenu(
        card,
        values=ram_values,
        variable=ram_var,
        height=34,
        command=lambda val: settings.set("max_memory_mb", _parse_ram_mb(val)),
    )
    ram_menu.grid(row=2, column=1, padx=8, pady=(0, 12), sticky="ew")

    res_saved = str(settings.get("resolution") or "1280x720")
    res_values = RES_OPTIONS if res_saved in RES_OPTIONS else [res_saved] + RES_OPTIONS
    res_var = ctk.StringVar(value=res_saved)
    res_menu = ctk.CTkOptionMenu(
        card,
        values=res_values,
        variable=res_var,
        height=34,
        command=lambda val: settings.set("resolution", val),
    )
    res_menu.grid(row=2, column=2, padx=(8, 20), pady=(0, 12), sticky="ew")

    # Fila 2: Checkbox carpeta de perfil + info Java
    opt_row = ctk.CTkFrame(card, fg_color="transparent")
    opt_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 16))
    opt_row.grid_columnconfigure(1, weight=1)

    use_prof_var = ctk.BooleanVar(value=bool(settings.get("use_profile_dir", True)))
    prof_cb = ctk.CTkCheckBox(
        opt_row,
        text="Usar carpeta aislada del perfil seleccionado",
        variable=use_prof_var,
        command=lambda: settings.set("use_profile_dir", bool(use_prof_var.get())),
        checkbox_width=18,
        checkbox_height=18,
        font=ctk.CTkFont(size=12),
    )
    prof_cb.grid(row=0, column=0, sticky="w")
    if profile_dir is None:
        prof_cb.configure(state="disabled")

    java_label = ctk.CTkLabel(
        opt_row,
        text=app.launch_state.get("java_info") or "Java: selección automática al iniciar",
        font=ctk.CTkFont(size=12),
        text_color=("gray40", "gray60"),
    )
    java_label.grid(row=0, column=1, sticky="e")

    # Fila de acciones (Jugar / Abrir carpeta / Estado)
    action_row = ctk.CTkFrame(cf, fg_color="transparent")
    action_row.grid(row=2, column=0, sticky="ew", pady=(0, 12))
    action_row.grid_columnconfigure(2, weight=1)

    def on_play_click() -> None:
        if app.launch_state["running"]:
            app.stop_minecraft()
            return
        vid = ver_map.get(ver_var.get(), ver_var.get().split(" ", 1)[0])
        uname = user_var.get().strip() or "KodaPlayer"
        ram_mb = _parse_ram_mb(ram_var.get())
        res_tuple = _parse_resolution(res_var.get())

        settings.set("username", uname, auto_save=False)
        settings.set("max_memory_mb", ram_mb, auto_save=False)
        settings.set("resolution", res_var.get(), auto_save=False)
        settings.set("use_profile_dir", bool(use_prof_var.get()), auto_save=False)
        settings.set_version_for_profile(profile_id, vid)

        target_dir = profile_dir if (use_prof_var.get() and profile_dir is not None) else None
        app.start_minecraft_launch(
            version_id=vid,
            username=uname,
            max_memory_mb=ram_mb,
            resolution=res_tuple,
            game_dir=target_dir,
        )

    play_btn = ctk.CTkButton(
        action_row,
        text="▶  Jugar",
        width=210,
        height=46,
        corner_radius=10,
        font=ctk.CTkFont(size=16, weight="bold"),
        command=on_play_click,
    )
    play_btn.grid(row=0, column=0, padx=(0, 10))

    def on_open_dir() -> None:
        vid = ver_map.get(ver_var.get(), ver_var.get().split(" ", 1)[0])
        if use_prof_var.get() and profile_dir is not None:
            app.open_game_dir(profile_dir)
        else:
            app.open_game_dir(app.runtime_root / "instances" / vid)

    ctk.CTkButton(
        action_row,
        text="Abrir carpeta",
        width=126,
        height=46,
        corner_radius=10,
        fg_color=("gray80", "gray22"),
        hover_color=("gray70", "gray30"),
        text_color=("gray10", "gray90"),
        command=on_open_dir,
    ).grid(row=0, column=1, padx=(0, 14))

    status_label = ctk.CTkLabel(
        action_row,
        text=app.launch_state.get("status", "Listo para jugar."),
        font=ctk.CTkFont(size=13),
        text_color=("#c0392b", "#e74c3c") if app.launch_state.get("status_error") else ("gray30", "gray75"),
        anchor="w",
        wraplength=460,
        justify="left",
    )
    status_label.grid(row=0, column=2, sticky="ew")

    # Área de log en vivo
    log_card = ctk.CTkFrame(cf, corner_radius=12)
    log_card.grid(row=3, column=0, sticky="nsew")
    log_card.grid_columnconfigure(0, weight=1)
    log_card.grid_rowconfigure(1, weight=1)

    log_hdr = ctk.CTkFrame(log_card, fg_color="transparent")
    log_hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
    log_hdr.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        log_hdr,
        text="Registro de lanzamiento",
        font=ctk.CTkFont(size=12, weight="bold"),
        text_color=("gray35", "gray65"),
    ).grid(row=0, column=0, sticky="w")

    log_box = ctk.CTkTextbox(
        log_card,
        font=ctk.CTkFont(family="Consolas", size=11),
        wrap="word",
        state="disabled",
    )
    log_box.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

    def clear_log() -> None:
        app.launch_state["log_lines"] = []
        log_box.configure(state="normal")
        log_box.delete("1.0", "end")
        log_box.configure(state="disabled")

    ctk.CTkButton(
        log_hdr,
        text="Limpiar",
        width=70,
        height=24,
        font=ctk.CTkFont(size=11),
        fg_color="transparent",
        hover_color=("gray80", "gray25"),
        text_color=("gray30", "gray70"),
        command=clear_log,
    ).grid(row=0, column=1, sticky="e")

    existing = app.launch_state.get("log_lines", [])
    if existing:
        log_box.configure(state="normal")
        log_box.insert("end", "\n".join(existing) + "\n")
        log_box.see("end")
        log_box.configure(state="disabled")

    app._home_widgets = {
        "play_btn": play_btn,
        "status_label": status_label,
        "java_label": java_label,
        "log_box": log_box,
    }
    app._sync_launch_buttons()
