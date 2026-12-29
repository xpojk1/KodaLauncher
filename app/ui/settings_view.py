"""Vista de Configuración: cuentas Microsoft, enlace .minecraft y runtimes Java."""

from __future__ import annotations

import threading
import webbrowser

import customtkinter as ctk

from app.services.auth_service import AuthError
from app.services.java_service import discover_javas


def render_settings_view(app) -> None:
    cf = app.content_frame
    for r in range(6):
        cf.grid_rowconfigure(r, weight=0)
    cf.grid_columnconfigure(0, weight=1)
    cf.grid_rowconfigure(3, weight=1)

    header = ctk.CTkFrame(cf, fg_color="transparent")
    header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
    ctk.CTkLabel(header, text="Configuración", font=ctk.CTkFont(size=30, weight="bold")).grid(
        row=0, column=0, sticky="w"
    )
    ctk.CTkLabel(
        header,
        text="Cuentas Microsoft, enlace .minecraft y runtimes Java detectados",
        font=ctk.CTkFont(size=14),
        text_color=("gray40", "gray60"),
    ).grid(row=1, column=0, sticky="w")

    # Tarjeta de autenticación Microsoft
    auth_card = ctk.CTkFrame(cf, corner_radius=14)
    auth_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
    auth_card.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(
        auth_card,
        text="Autenticación Microsoft (OAuth 2.0 Device Code)",
        font=ctk.CTkFont(size=15, weight="bold"),
    ).grid(row=0, column=0, padx=20, pady=(14, 4), sticky="w")

    ctk.CTkLabel(
        auth_card,
        text=f"Client ID: {app.auth_service.client_id}  |  Archivo local: {app.auth_service.accounts_path}",
        font=ctk.CTkFont(size=11),
        text_color=("gray40", "gray60"),
    ).grid(row=1, column=0, padx=20, pady=(0, 8), sticky="w")

    accounts_frame = ctk.CTkFrame(auth_card, fg_color="transparent")
    accounts_frame.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 8))
    accounts_frame.grid_columnconfigure(0, weight=1)

    auth_status = ctk.CTkLabel(auth_card, text="", font=ctk.CTkFont(size=12), wraplength=760, justify="left")
    auth_status.grid(row=4, column=0, padx=20, pady=(0, 12), sticky="w")

    def rebuild_accounts() -> None:
        for w in accounts_frame.winfo_children():
            w.destroy()
        accs = app.auth_service.list_accounts()
        active = app.auth_service.get_active_account()
        if not accs:
            ctk.CTkLabel(
                accounts_frame,
                text="No hay cuentas Microsoft guardadas todavía. Mientras Mojang aprueba el AppID puedes lanzar en modo prueba local desde Inicio.",
                font=ctk.CTkFont(size=12),
                text_color=("gray40", "gray60"),
                wraplength=740,
                justify="left",
            ).grid(row=0, column=0, sticky="w")
            return
        for idx, acc in enumerate(accs):
            is_act = active is not None and active.uuid == acc.uuid
            row = ctk.CTkFrame(accounts_frame, fg_color=("gray85", "gray18"), corner_radius=8)
            row.grid(row=idx, column=0, sticky="ew", pady=3)
            row.grid_columnconfigure(0, weight=1)
            tag = " (Activa)" if is_act else ""
            ctk.CTkLabel(row, text=f"{acc.username}{tag}  —  {acc.uuid}", font=ctk.CTkFont(size=12)).grid(
                row=0, column=0, padx=12, pady=8, sticky="w"
            )
            if not is_act:
                ctk.CTkButton(
                    row,
                    text="Usar",
                    width=70,
                    height=26,
                    command=lambda u=acc.uuid: (app.auth_service.set_active_account(u), rebuild_accounts()),
                ).grid(row=0, column=1, padx=4)
            ctk.CTkButton(
                row,
                text="Quitar",
                width=70,
                height=26,
                fg_color=("#c0392b", "#a93226"),
                hover_color=("#a93226", "#922b21"),
                command=lambda u=acc.uuid: (app.auth_service.remove_account(u), rebuild_accounts()),
            ).grid(row=0, column=2, padx=(4, 10))

    rebuild_accounts()

    def start_ms_login() -> None:
        cancel_flag = {"cancelled": False}
        dlg = ctk.CTkToplevel(app)
        dlg.title("Iniciar sesión con Microsoft")
        dlg.geometry("460x250")
        dlg.transient(app)
        dlg.grab_set()
        dlg.grid_columnconfigure(0, weight=1)

        info_lbl = ctk.CTkLabel(dlg, text="Solicitando código de dispositivo a Microsoft...", wraplength=420, justify="center")
        info_lbl.grid(row=0, column=0, padx=20, pady=(24, 10))

        code_lbl = ctk.CTkLabel(dlg, text="", font=ctk.CTkFont(family="Consolas", size=24, weight="bold"))
        code_lbl.grid(row=1, column=0, pady=(0, 12))

        btns = ctk.CTkFrame(dlg, fg_color="transparent")
        btns.grid(row=2, column=0, pady=(0, 16))
        copy_btn = ctk.CTkButton(btns, text="Copiar código", width=130, state="disabled")
        copy_btn.grid(row=0, column=0, padx=6)

        def on_cancel() -> None:
            cancel_flag["cancelled"] = True
            if dlg.winfo_exists():
                dlg.destroy()

        ctk.CTkButton(btns, text="Cancelar", width=110, fg_color="transparent", border_width=1, command=on_cancel).grid(
            row=0, column=1, padx=6
        )
        dlg.protocol("WM_DELETE_WINDOW", on_cancel)

        def on_code(uri: str, code: str, msg: str) -> None:
            def show() -> None:
                if not dlg.winfo_exists():
                    return
                info_lbl.configure(text=f"Se abrirá tu navegador en:\n{uri}\nIngresa el código y confirma el acceso:")
                code_lbl.configure(text=code)

                def do_copy() -> None:
                    app.clipboard_clear()
                    app.clipboard_append(code)
                    copy_btn.configure(text="Copiado")

                copy_btn.configure(state="normal", command=do_copy)
                webbrowser.open(uri)

            app.after(0, show)

        def worker() -> None:
            try:
                acc = app.auth_service.login_with_device_code(
                    on_code=on_code,
                    should_cancel=lambda: cancel_flag["cancelled"],
                )

                def ok() -> None:
                    if dlg.winfo_exists():
                        dlg.destroy()
                    if auth_status.winfo_exists():
                        auth_status.configure(
                            text=f"Sesión iniciada correctamente: {acc.username}",
                            text_color=("#27ae60", "#2ecc71"),
                        )
                    rebuild_accounts()

                app.after(0, ok)
            except AuthError as exc:
                err_txt = str(exc)

                def fail() -> None:
                    if dlg.winfo_exists():
                        dlg.destroy()
                    if auth_status.winfo_exists():
                        auth_status.configure(text=err_txt, text_color=("#c0392b", "#e74c3c"))

                app.after(0, fail)

        threading.Thread(target=worker, daemon=True).start()

    ctk.CTkButton(
        auth_card,
        text="Iniciar sesión Microsoft (Device Code)",
        width=260,
        height=34,
        command=start_ms_login,
    ).grid(row=3, column=0, padx=20, pady=(0, 6), sticky="w")

    # Tarjeta de enlace .minecraft (solo lectura)
    mc_card = ctk.CTkFrame(cf, corner_radius=14)
    mc_card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
    mc_card.grid_columnconfigure(0, weight=1)

    scan = app.mc_scan
    ctk.CTkLabel(
        mc_card,
        text="Carpeta .minecraft detectada (solo lectura)",
        font=ctk.CTkFont(size=15, weight="bold"),
    ).grid(row=0, column=0, padx=20, pady=(14, 4), sticky="w")

    if scan and scan.exists:
        refs = ", ".join(scan.reference_usernames) if scan.reference_usernames else "ninguna"
        ready_cnt = sum(1 for p in scan.profiles if p.status in ("ready_modded", "ready_vanilla"))
        desc = (
            f"Ruta: {scan.mc_dir}\n"
            f"Perfiles: {len(scan.profiles)} ({ready_cnt} listos para lanzar)  |  "
            f"Mundos: {scan.saves_count}  |  Mods .jar: {scan.mods_count}\n"
            f"Usuario detectado (solo referencia, sin importar tokens cifrados): {refs}"
        )
    else:
        desc = "No se encontró ninguna instalación estándar de .minecraft."

    ctk.CTkLabel(
        mc_card,
        text=desc,
        font=ctk.CTkFont(size=12),
        text_color=("gray35", "gray70"),
        justify="left",
    ).grid(row=1, column=0, padx=20, pady=(0, 12), sticky="w")

    mc_btns = ctk.CTkFrame(mc_card, fg_color="transparent")
    mc_btns.grid(row=0, column=1, rowspan=2, padx=20, pady=12, sticky="e")
    ctk.CTkButton(
        mc_btns,
        text="Re-escanear",
        width=110,
        height=30,
        command=lambda: (app.refresh_minecraft_scan(), app.show_settings()),
    ).grid(row=0, column=0, pady=(0, 6))
    ctk.CTkButton(
        mc_btns,
        text="Abrir carpeta",
        width=110,
        height=30,
        fg_color=("gray80", "gray22"),
        hover_color=("gray70", "gray30"),
        text_color=("gray10", "gray90"),
        command=lambda: app.open_game_dir(scan.mc_dir if scan else None),
    ).grid(row=1, column=0)

    # Tarjeta de runtimes Java
    java_card = ctk.CTkFrame(cf, corner_radius=14)
    java_card.grid(row=3, column=0, sticky="nsew")
    java_card.grid_columnconfigure(0, weight=1)
    java_card.grid_rowconfigure(1, weight=1)

    j_hdr = ctk.CTkFrame(java_card, fg_color="transparent")
    j_hdr.grid(row=0, column=0, sticky="ew", padx=20, pady=(12, 6))
    j_hdr.grid_columnconfigure(0, weight=1)

    ctk.CTkLabel(j_hdr, text="Runtimes Java detectados", font=ctk.CTkFont(size=15, weight="bold")).grid(
        row=0, column=0, sticky="w"
    )

    java_box = ctk.CTkTextbox(java_card, font=ctk.CTkFont(family="Consolas", size=11), state="disabled")
    java_box.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 14))

    scan_btn = ctk.CTkButton(j_hdr, text="Volver a escanear", width=130, height=28)
    scan_btn.grid(row=0, column=1, sticky="e")

    def run_scan() -> None:
        scan_btn.configure(state="disabled", text="Escaneando...")
        java_box.configure(state="normal")
        java_box.delete("1.0", "end")
        java_box.insert("end", "Buscando instalaciones de Java...\n")
        java_box.configure(state="disabled")

        def worker() -> None:
            rts = discover_javas()
            lines = []
            for r in rts:
                bits = "64-bit" if r.is_64bit else "32-bit"
                comp = r.component or "-"
                lines.append(f"Java {r.major:<2} ({r.version_str}) [{bits}] comp={comp} src={r.source}\n  -> {r.path}")
            txt = "\n\n".join(lines) if lines else "No se encontraron runtimes Java válidos."

            def done() -> None:
                if java_box.winfo_exists():
                    java_box.configure(state="normal")
                    java_box.delete("1.0", "end")
                    java_box.insert("end", txt + "\n")
                    java_box.configure(state="disabled")
                if scan_btn.winfo_exists():
                    scan_btn.configure(state="normal", text="Volver a escanear")

            app.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    scan_btn.configure(command=run_scan)
    run_scan()
