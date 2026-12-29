"""Vista principal (Inicio) con selector de cuenta compacto y perfiles KodaLauncher / .minecraft."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk

from app.services.minecraft_import_service import ExternalProfile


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


def _format_mc_profile_label(p: ExternalProfile) -> str:
    if p.status == "ready_modded":
        return f"{p.name}  ·  Fabric ({p.inherits_from})"
    if p.status == "ready_vanilla":
        return f"{p.name}  ·  Vanilla ({p.version_id})"
    if p.status == "dynamic":
        return f"{p.name}  ·  Dinámico"
    if p.status == "missing_parent":
        return f"{p.name}  ·  Falta base {p.inherits_from}"
    return f"{p.name}  ·  Falta versión"


def _is_descendant(widget, ancestor) -> bool:
    if ancestor is None or widget is None or isinstance(widget, str):
        return False
    cur = widget
    while cur is not None:
        if cur is ancestor:
            return True
        cur = getattr(cur, "master", None)
    return False


def _ensure_popup_listeners(app) -> None:
    if getattr(app, "_acct_listeners_bound", False):
        return
    app._acct_listeners_bound = True
    app._acct_popup_ref = None
    app._acct_trigger_ref = None
    app._acct_last_geom = None

    def close_popup(_event=None) -> None:
        pop = getattr(app, "_acct_popup_ref", None)
        app._acct_popup_ref = None
        if pop is not None:
            try:
                if pop.winfo_exists():
                    pop.destroy()
            except Exception:
                pass

    def on_global_click(event) -> None:
        pop = getattr(app, "_acct_popup_ref", None)
        if pop is None:
            return
        trig = getattr(app, "_acct_trigger_ref", None)
        if _is_descendant(event.widget, pop) or _is_descendant(event.widget, trig):
            return
        close_popup()

    def on_configure(event) -> None:
        if event.widget is not app:
            return
        pop = getattr(app, "_acct_popup_ref", None)
        if pop is None:
            return
        cur_geom = (app.winfo_x(), app.winfo_y(), app.winfo_width(), app.winfo_height())
        if cur_geom != getattr(app, "_acct_last_geom", None):
            close_popup()

    app._close_acct_popup = close_popup
    app.bind("<Button-1>", on_global_click, add="+")
    app.bind("<Escape>", close_popup, add="+")
    app.bind("<Configure>", on_configure, add="+")


def _bind_recursive(widget, event_name: str, callback) -> None:
    widget.bind(event_name, callback, add="+")
    for child in widget.winfo_children():
        _bind_recursive(child, event_name, callback)


def _build_account_switcher(app, parent, accounts: list, active_acc) -> ctk.CTkBaseClass:
    _ensure_popup_listeners(app)
    if getattr(app, "_close_acct_popup", None):
        app._close_acct_popup()

    if not accounts:
        return ctk.CTkButton(
            parent,
            text="Iniciar sesión",
            width=140,
            height=34,
            corner_radius=8,
            command=app.show_settings,
        )

    current_acc = active_acc or accounts[0]
    base_bg = ("gray88", "#232326")
    hover_bg = ("gray82", "#2d2d32")
    border_col = ("gray75", "#38383f")

    pill = ctk.CTkFrame(
        parent,
        width=210,
        height=34,
        corner_radius=8,
        fg_color=base_bg,
        border_width=1,
        border_color=border_col,
        cursor="hand2",
    )
    pill.grid_propagate(False)
    pill.grid_columnconfigure(1, weight=1)
    pill.grid_rowconfigure(0, weight=1)

    dot = ctk.CTkFrame(pill, width=8, height=8, corner_radius=4, fg_color="#2ecc71", border_width=0)
    dot.grid(row=0, column=0, padx=(12, 8))

    name_lbl = ctk.CTkLabel(
        pill,
        text=current_acc.username,
        font=ctk.CTkFont(size=12, weight="bold"),
        text_color=("gray10", "gray92"),
        anchor="w",
    )
    name_lbl.grid(row=0, column=1, sticky="ew")

    caret_lbl = ctk.CTkLabel(
        pill,
        text="▾",
        font=ctk.CTkFont(size=12),
        text_color=("gray40", "gray65"),
    )
    caret_lbl.grid(row=0, column=2, padx=(6, 11))

    app._acct_trigger_ref = pill

    def on_enter(_e=None) -> None:
        if pill.winfo_exists():
            pill.configure(fg_color=hover_bg)

    def on_leave(_e=None) -> None:
        if pill.winfo_exists() and getattr(app, "_acct_popup_ref", None) is None:
            pill.configure(fg_color=base_bg)

    def select_account(acc) -> None:
        app.auth_service.set_active_account(acc.uuid)
        if name_lbl.winfo_exists():
            name_lbl.configure(text=acc.username)
        app._close_acct_popup()
        if pill.winfo_exists():
            pill.configure(fg_color=base_bg)

    def toggle_popup(_e=None) -> None:
        existing = getattr(app, "_acct_popup_ref", None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    app._close_acct_popup()
                    pill.configure(fg_color=base_bg)
                    return
            except Exception:
                pass

        app.update_idletasks()
        try:
            scale = float(app._get_widget_scaling())
        except Exception:
            scale = 1.0
        if scale <= 0:
            scale = 1.0

        trig_w = max(pill.winfo_width(), 210)
        logical_w = max(210, int(round(trig_w / scale)))
        rel_x = pill.winfo_rootx() - app.winfo_rootx()
        rel_y = pill.winfo_rooty() - app.winfo_rooty() + pill.winfo_height() + 6

        popup = ctk.CTkFrame(
            app,
            width=logical_w,
            corner_radius=10,
            fg_color=("gray94", "#1f1f22"),
            border_width=1,
            border_color=("gray72", "#3a3a42"),
        )
        inner = ctk.CTkFrame(popup, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=6, pady=6)
        inner.grid_columnconfigure(0, weight=1)

        cur_active = app.auth_service.get_active_account()
        cur_uuid = cur_active.uuid if cur_active else accounts[0].uuid

        for idx, acc in enumerate(accounts):
            is_act = acc.uuid == cur_uuid
            row_base = ("gray86", "#2b2b30") if is_act else "transparent"
            row_hover = ("gray80", "#33333a")
            row = ctk.CTkFrame(inner, height=34, corner_radius=7, fg_color=row_base, cursor="hand2")
            row.grid(row=idx, column=0, sticky="ew", pady=1)
            row.grid_propagate(False)
            row.grid_columnconfigure(1, weight=1)
            row.grid_rowconfigure(0, weight=1)

            r_dot = ctk.CTkFrame(
                row,
                width=7,
                height=7,
                corner_radius=4,
                fg_color="#2ecc71" if is_act else "transparent",
                border_width=0,
            )
            r_dot.grid(row=0, column=0, padx=(10, 8))

            r_lbl = ctk.CTkLabel(
                row,
                text=acc.username,
                font=ctk.CTkFont(size=12, weight="bold" if is_act else "normal"),
                text_color=("gray10", "gray92") if is_act else ("gray30", "gray78"),
                anchor="w",
            )
            r_lbl.grid(row=0, column=1, sticky="ew", padx=(0, 10))

            def _mk_enter(r=row, h=row_hover):
                return lambda _ev=None: r.configure(fg_color=h) if r.winfo_exists() else None

            def _mk_leave(r=row, b=row_base):
                return lambda _ev=None: r.configure(fg_color=b) if r.winfo_exists() else None

            def _mk_click(a=acc):
                return lambda _ev=None: select_account(a)

            _bind_recursive(row, "<Enter>", _mk_enter())
            _bind_recursive(row, "<Leave>", _mk_leave())
            _bind_recursive(row, "<Button-1>", _mk_click())

        sep = ctk.CTkFrame(inner, height=1, fg_color=("gray78", "#34343b"))
        sep.grid(row=len(accounts), column=0, sticky="ew", padx=6, pady=5)

        manage_btn = ctk.CTkButton(
            inner,
            text="Administrar cuentas...",
            height=30,
            corner_radius=6,
            anchor="w",
            font=ctk.CTkFont(size=11),
            fg_color="transparent",
            hover_color=("gray84", "#2e2e34"),
            text_color=("gray35", "gray68"),
            command=lambda: (app._close_acct_popup(), app.show_settings()),
        )
        manage_btn.grid(row=len(accounts) + 1, column=0, sticky="ew")

        app._acct_popup_ref = popup
        app._acct_last_geom = (app.winfo_x(), app.winfo_y(), app.winfo_width(), app.winfo_height())
        pill.configure(fg_color=hover_bg)
        popup.place(x=rel_x, y=rel_y)
        popup.lift()

    _bind_recursive(pill, "<Enter>", on_enter)
    _bind_recursive(pill, "<Leave>", on_leave)
    _bind_recursive(pill, "<Button-1>", toggle_popup)
    pill.bind("<Destroy>", lambda _e: app._close_acct_popup(), add="+")
    return pill


def render_home_view(app) -> None:
    cf = app.content_frame
    for r in range(6):
        cf.grid_rowconfigure(r, weight=0)
    cf.grid_columnconfigure(0, weight=1)
    cf.grid_rowconfigure(3, weight=1)

    settings = app.launcher_settings
    mc_scan = app.mc_scan
    has_mc_profiles = bool(mc_scan and mc_scan.exists and mc_scan.profiles)
    saved_source = str(settings.get("profile_source") or "minecraft")
    if saved_source == "minecraft" and not has_mc_profiles:
        saved_source = "koda"
    source_var = ctk.StringVar(value=".minecraft" if saved_source == "minecraft" else "KodaLauncher")

    selected_koda_profile = None if app.profile_manager.load_error else app.profile_manager.get_selected_profile()
    koda_profile_id = selected_koda_profile.get("id") if selected_koda_profile else None
    koda_profile_name = selected_koda_profile.get("name") if selected_koda_profile else "Sin perfil"
    koda_profile_dir = (
        Path(selected_koda_profile["instance_dir"])
        if (selected_koda_profile and selected_koda_profile.get("instance_dir"))
        else None
    )

    # Encabezado compacto: titulo | selector de cuenta | fuente de perfiles
    header = ctk.CTkFrame(cf, fg_color="transparent")
    header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
    header.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        header,
        text="KodaLauncher",
        font=ctk.CTkFont(size=30, weight="bold"),
        text_color=("gray10", "gray90"),
    ).grid(row=0, column=0, sticky="w")

    accounts = app.auth_service.list_accounts()
    active_acc = app.auth_service.get_active_account()
    sub_text = "Minecraft: Java Edition" if active_acc else "Sin cuenta Microsoft vinculada"
    sub_color = ("gray40", "gray60") if active_acc else ("#b7950b", "#f1c40f")
    ctk.CTkLabel(
        header,
        text=sub_text,
        font=ctk.CTkFont(size=12),
        text_color=sub_color,
    ).grid(row=1, column=0, sticky="w", pady=(2, 0))

    account_widget = _build_account_switcher(app, header, accounts, active_acc)
    account_widget.grid(row=0, column=1, rowspan=2, sticky="e", padx=(12, 10))

    def on_source_switch(choice: str) -> None:
        settings.set("profile_source", "minecraft" if choice == ".minecraft" else "koda")
        app.show_home()

    src_seg = ctk.CTkSegmentedButton(
        header,
        values=[".minecraft", "KodaLauncher"] if has_mc_profiles else ["KodaLauncher"],
        variable=source_var,
        command=on_source_switch,
        height=34,
    )
    src_seg.grid(row=0, column=2, rowspan=2, sticky="e")

    # Tarjeta principal de lanzamiento (2 columnas balanceadas: RAM y Resolucion)
    card = ctk.CTkFrame(cf, corner_radius=14)
    card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
    card.grid_columnconfigure((0, 1), weight=1)

    is_mc_mode = source_var.get() == ".minecraft" and has_mc_profiles

    mc_map: Dict[str, ExternalProfile] = {}
    mc_var = ctk.StringVar(value="")
    mc_note_lbl = None
    ver_map: Dict[str, str] = {}
    ver_var = ctk.StringVar(value="")
    use_prof_var = ctk.BooleanVar(value=bool(settings.get("use_profile_dir", True)))

    if is_mc_mode:
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 10))
        top_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(top_row, text="Perfil .minecraft:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=(0, 10), sticky="w"
        )

        labels: List[str] = []
        for prof in mc_scan.profiles:
            lbl = _format_mc_profile_label(prof)
            if lbl in mc_map:
                lbl = f"{lbl} [{prof.raw_id[:6]}]"
            labels.append(lbl)
            mc_map[lbl] = prof

        last_mc_id = str(settings.get("last_mc_profile_id") or "")
        initial_lbl = next((lbl for lbl, p in mc_map.items() if p.raw_id == last_mc_id), labels[0])
        mc_var.set(initial_lbl)

        mc_note_lbl = ctk.CTkLabel(
            top_row,
            text="",
            font=ctk.CTkFont(size=11),
            text_color=("gray40", "gray60"),
            anchor="w",
        )
        mc_note_lbl.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        def update_mc_note() -> None:
            prof = mc_map.get(mc_var.get())
            if not prof or mc_note_lbl is None or not mc_note_lbl.winfo_exists():
                return
            info = f"{mc_scan.mc_dir}  |  {mc_scan.saves_count} mundos · {mc_scan.mods_count} mods .jar  |  {prof.notes}"
            color = ("#c0392b", "#e74c3c") if prof.status in ("missing_version", "missing_parent") else ("gray40", "gray60")
            mc_note_lbl.configure(text=info, text_color=color)

        def on_mc_select(choice: str) -> None:
            prof = mc_map.get(choice)
            if prof:
                settings.set("last_mc_profile_id", prof.raw_id)
            update_mc_note()

        mc_menu = ctk.CTkOptionMenu(top_row, values=labels, variable=mc_var, height=34, command=on_mc_select)
        mc_menu.grid(row=0, column=1, sticky="ew", padx=(0, 10))

        def on_rescan() -> None:
            app.refresh_minecraft_scan()
            app.show_home()

        ctk.CTkButton(top_row, text="Re-escanear", width=110, height=32, command=on_rescan).grid(row=0, column=2)
        update_mc_note()
    else:
        ver_frame = ctk.CTkFrame(card, fg_color="transparent")
        ver_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 10))
        ver_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(ver_frame, text="Versión:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=(0, 10), sticky="w"
        )

        snap_var = ctk.BooleanVar(value=bool(settings.get("show_snapshots", False)))
        labels, ver_map = _build_version_choices(app, snap_var.get())
        preferred_vid = settings.get_version_for_profile(koda_profile_id)
        initial_label = next((lbl for lbl, vid in ver_map.items() if vid == preferred_vid), labels[0])
        ver_var.set(initial_label)

        ver_menu = ctk.CTkOptionMenu(ver_frame, values=labels, variable=ver_var, height=34)
        ver_menu.grid(row=0, column=1, sticky="ew", padx=(0, 10))

        def on_version_selected(choice: str) -> None:
            vid = ver_map.get(choice, choice)
            settings.set_version_for_profile(koda_profile_id, vid)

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

    # Fila 1 y 2: Memoria RAM y Resolucion
    ctk.CTkLabel(card, text="Memoria RAM", font=ctk.CTkFont(size=12), text_color=("gray35", "gray65")).grid(
        row=1, column=0, padx=(20, 8), pady=(0, 4), sticky="w"
    )
    ctk.CTkLabel(card, text="Resolución (versiones 1.13+)", font=ctk.CTkFont(size=12), text_color=("gray35", "gray65")).grid(
        row=1, column=1, padx=(8, 20), pady=(0, 4), sticky="w"
    )

    ram_saved = f"{int(settings.get('max_memory_mb') or 4096)} MB"
    ram_values = RAM_OPTIONS if ram_saved in RAM_OPTIONS else [ram_saved] + RAM_OPTIONS
    ram_var = ctk.StringVar(value=ram_saved)
    ctk.CTkOptionMenu(
        card,
        values=ram_values,
        variable=ram_var,
        height=34,
        command=lambda val: settings.set("max_memory_mb", _parse_ram_mb(val)),
    ).grid(row=2, column=0, padx=(20, 8), pady=(0, 12), sticky="ew")

    res_saved = str(settings.get("resolution") or "1280x720")
    res_values = RES_OPTIONS if res_saved in RES_OPTIONS else [res_saved] + RES_OPTIONS
    res_var = ctk.StringVar(value=res_saved)
    ctk.CTkOptionMenu(
        card,
        values=res_values,
        variable=res_var,
        height=34,
        command=lambda val: settings.set("resolution", val),
    ).grid(row=2, column=1, padx=(8, 20), pady=(0, 12), sticky="ew")

    # Fila 3: Opcion inferior + Java info
    opt_row = ctk.CTkFrame(card, fg_color="transparent")
    opt_row.grid(row=3, column=0, columnspan=2, sticky="ew", padx=20, pady=(0, 16))
    opt_row.grid_columnconfigure(1, weight=1)

    if is_mc_mode:
        ctk.CTkLabel(
            opt_row,
            text="Solo lectura en .minecraft (no modifica launcher_profiles.json ni credenciales cifradas)",
            font=ctk.CTkFont(size=11),
            text_color=("gray45", "gray55"),
        ).grid(row=0, column=0, sticky="w")
    else:
        prof_box = ctk.CTkFrame(opt_row, fg_color="transparent")
        prof_box.grid(row=0, column=0, sticky="w")
        prof_cb = ctk.CTkCheckBox(
            prof_box,
            text=f"Usar carpeta del perfil Koda ({koda_profile_name})",
            variable=use_prof_var,
            command=lambda: settings.set("use_profile_dir", bool(use_prof_var.get())),
            checkbox_width=18,
            checkbox_height=18,
            font=ctk.CTkFont(size=12),
        )
        prof_cb.grid(row=0, column=0, padx=(0, 8))
        if koda_profile_dir is None:
            prof_cb.configure(state="disabled")
        ctk.CTkButton(
            prof_box,
            text="Cambiar",
            width=68,
            height=24,
            font=ctk.CTkFont(size=11),
            command=app.show_installations,
        ).grid(row=0, column=1)

    java_label = ctk.CTkLabel(
        opt_row,
        text=app.launch_state.get("java_info") or "Java: selección automática al iniciar",
        font=ctk.CTkFont(size=12),
        text_color=("gray40", "gray60"),
    )
    java_label.grid(row=0, column=1, sticky="e")

    # Fila de acciones
    action_row = ctk.CTkFrame(cf, fg_color="transparent")
    action_row.grid(row=2, column=0, sticky="ew", pady=(0, 12))
    action_row.grid_columnconfigure(2, weight=1)

    def on_play_click() -> None:
        if app.launch_state["running"]:
            app.stop_minecraft()
            return
        curr_acc = app.auth_service.get_active_account()
        if curr_acc is None:
            app._set_launch_status(
                "Inicia sesión con tu cuenta Microsoft en Configuración antes de jugar.",
                error=True,
            )
            return
        ram_mb = _parse_ram_mb(ram_var.get())
        res_tuple = _parse_resolution(res_var.get())
        settings.set("max_memory_mb", ram_mb, auto_save=False)
        settings.set("resolution", res_var.get(), auto_save=False)

        if is_mc_mode:
            prof = mc_map.get(mc_var.get())
            if prof is None:
                return
            settings.set("last_mc_profile_id", prof.raw_id)
            app.start_external_launch(
                profile=prof,
                username=curr_acc.username,
                max_memory_mb=ram_mb,
                resolution=res_tuple,
            )
        else:
            vid = ver_map.get(ver_var.get(), ver_var.get().split(" ", 1)[0])
            settings.set("use_profile_dir", bool(use_prof_var.get()), auto_save=False)
            settings.set_version_for_profile(koda_profile_id, vid)
            target_dir = koda_profile_dir if (use_prof_var.get() and koda_profile_dir is not None) else None
            app.start_minecraft_launch(
                version_id=vid,
                username=curr_acc.username,
                max_memory_mb=ram_mb,
                resolution=res_tuple,
                game_dir=target_dir,
            )

    play_btn = ctk.CTkButton(
        action_row,
        text="Jugar",
        width=210,
        height=46,
        corner_radius=10,
        font=ctk.CTkFont(size=16, weight="bold"),
        command=on_play_click,
    )
    play_btn.grid(row=0, column=0, padx=(0, 10))

    def on_open_dir() -> None:
        if is_mc_mode:
            prof = mc_map.get(mc_var.get())
            app.open_game_dir(prof.game_dir if prof else mc_scan.mc_dir)
        else:
            vid = ver_map.get(ver_var.get(), ver_var.get().split(" ", 1)[0])
            if use_prof_var.get() and koda_profile_dir is not None:
                app.open_game_dir(koda_profile_dir)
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

    # Registro en vivo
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

    tb = log_box._textbox
    tb.configure(
        selectbackground="#3a404c",
        selectforeground="#f0f2f5",
        inactiveselectbackground="#2c313a",
        highlightthickness=0,
        exportselection=False,
        insertwidth=0,
        cursor="arrow",
    )

    def _clear_empty_selection(_event=None) -> None:
        if not tb.winfo_exists() or not tb.tag_ranges("sel"):
            return
        try:
            sel_txt = tb.get("sel.first", "sel.last")
        except Exception:
            return
        if not sel_txt or not sel_txt.strip():
            tb.tag_remove("sel", "1.0", "end")

    def _block_if_empty(_event=None):
        if not tb.winfo_exists():
            return None
        if not tb.get("1.0", "end-1c"):
            tb.tag_remove("sel", "1.0", "end")
            return "break"
        return None

    for ev in ("<Button-1>", "<B1-Motion>", "<Double-Button-1>", "<Triple-Button-1>"):
        tb.bind(ev, _block_if_empty, add="+")
    tb.bind("<<Selection>>", lambda _e: tb.after_idle(_clear_empty_selection), add="+")
    tb.bind("<ButtonRelease-1>", lambda _e: tb.after_idle(_clear_empty_selection), add="+")
    tb.bind("<FocusOut>", lambda _e: _clear_empty_selection(), add="+")

    def _on_log_motion(_event=None) -> None:
        if tb.winfo_exists():
            tb.configure(cursor="xterm" if tb.get("1.0", "end-1c") else "arrow")

    tb.bind("<Motion>", _on_log_motion, add="+")

    def clear_log() -> None:
        app.launch_state["log_lines"] = []
        log_box.configure(state="normal")
        log_box.delete("1.0", "end")
        tb.tag_remove("sel", "1.0", "end")
        tb.configure(cursor="arrow")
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
