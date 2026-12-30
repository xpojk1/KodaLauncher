# Koda Launcher

**Koda Launcher** is an independent, minimalist, portable desktop launcher for **Minecraft: Java Edition** on Windows, built with Python, pywebview (WebView2), and a lightweight HTML/CSS/JavaScript interface packaged with PyInstaller.

## Download
- Grab the latest Windows preview build (`KodaLauncher.exe`) from the [Releases](https://github.com/xpojk1/KodaLauncher/releases) page (current preview: `v0.1.4-preview`).
- Portable setup: run `KodaLauncher.exe` directly—no installer required. Local preferences and account data are saved under `data/`.

## Overview
- **Platform:** Windows desktop (public client application).
- **Authentication:** Uses official **Microsoft OAuth 2.0 Device Code flow** (`/consumers`, scope `XboxLive.signin offline_access`) with no embedded client secret. Players must sign in with their own Microsoft account that owns a valid license of Minecraft: Java Edition.
- **No redistribution:** Koda Launcher does not host, bundle, or redistribute Minecraft game binaries, assets, or proprietary Mojang/Microsoft files. All game files are downloaded directly from official Mojang endpoints upon launch.
- **Core features:**
  - **English / Spanish localization:** Built-in `Auto`, `English`, and `Español` selector under **Settings → Launcher**, persisted across restarts.
  - **Dual profile sources:** Launch existing `.minecraft` profiles or create isolated **KodaLauncher** instances (Vanilla & Fabric via Fabric Meta).
  - **Wide version support:** Modern (1.13+ / 26.x) and legacy (e.g., 1.4.7, 1.12.2) versions, with optional snapshots and historical `old_beta` / `old_alpha` toggles.
  - **Worlds & Packs manager:** Inspect world metadata (created date, last played, play time, world size), manage `.zip` world backups (create, restore by replacing or as a copy, delete), toggle or delete datapacks, and open `shaders/` and `resourcepacks/` folders directly.
  - **Modrinth integration:** Browse and filter Modrinth modpacks by Minecraft version, loader, and category. Modrinth management inside AppData `.minecraft` is locked by default for safety (opt-in under Settings).
  - **Customizable interface:** *Dark acrylic* and *Matte dark* visual modes, custom accent colors, Quick Play favorites, adjustable profile card sizes, and a configurable 3D skin head avatar.
  - **Java & performance:** Automatic detection of local 64-bit Java runtimes (Java 8, 17, 21, and 25), global or per-profile RAM allocation, and resolution presets (1.13+).
  - **Multi-account quick switching:** Locally stored refresh tokens with per-account colors (excluded from version control).
  - **Reliable local persistence:** Atomic JSON writes with thread locking and retry handling on Windows to prevent concurrent write conflicts (`WinError 32`).

## Screenshots
> Updated English screenshots will be added to `docs/screenshots/` soon.

## Microsoft App Registration
- **Application Name:** Koda Launcher
- **Application (Client) ID:** `fc3fad20-f2a9-4b75-bad5-8865fc5fe864`
- **Status:** Pending Mojang AppID approval for Minecraft Services.

## Security & Privacy
Tokens and local configuration/profile data (`data/accounts.json`, `data/profiles.json`, `data/launcher_config.json`, `runtime/`) are stored strictly on the user's machine and excluded via `.gitignore`. Koda Launcher never collects credentials or sends account data to third-party servers.

## Disclaimer
**Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft.**
