"""Punto de entrada alternativo de KodaLauncher usando pywebview (WebView2)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import webview

from app.core.profile_manager import ProfileManager, get_app_data_dir
from app.services.auth_service import AuthService
from app.services.launcher_settings import LauncherSettings
from app.services.web_bridge import WebBridge

WINDOW_TITLE = "KodaLauncher"
WINDOW_BG = "#0b0d14"


def _resolve_web_index() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_dir = Path(sys._MEIPASS)
    else:
        base_dir = Path(__file__).resolve().parent
    return base_dir / "web" / "index.html"


def _apply_dark_titlebar(window: webview.Window) -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        hwnd = 0
        native = getattr(window, "native", None)
        handle = getattr(native, "Handle", None)
        if handle is not None:
            hwnd = int(handle.ToInt64())
        if not hwnd:
            hwnd = ctypes.windll.user32.FindWindowW(None, WINDOW_TITLE)
        if not hwnd:
            return

        dark = ctypes.c_int(1)
        dwmapi = ctypes.windll.dwmapi
        # DWMWA_USE_IMMERSIVE_DARK_MODE (20 en Win10 20H1+ / Win11)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
    except Exception:
        pass


def main() -> None:
    index_path = _resolve_web_index()
    if not index_path.is_file():
        raise FileNotFoundError(f"No se encontro la interfaz web en: {index_path}")

    runtime_root = get_app_data_dir() / "runtime"
    profile_manager = ProfileManager()
    launcher_settings = LauncherSettings()
    auth_service = AuthService()

    bridge = WebBridge(
        auth_service=auth_service,
        profile_manager=profile_manager,
        launcher_settings=launcher_settings,
        runtime_root=runtime_root,
    )

    window = webview.create_window(
        title=WINDOW_TITLE,
        url=str(index_path.resolve()),
        js_api=bridge,
        width=1160,
        height=740,
        min_size=(940, 620),
        background_color=WINDOW_BG,
        text_select=True,
    )
    window.events.shown += lambda: _apply_dark_titlebar(window)

    gui = "edgechromium" if os.name == "nt" else None
    webview.start(gui=gui, http_server=True)


if __name__ == "__main__":
    main()