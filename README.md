# Koda Launcher

**Koda Launcher** is an independent, minimalist, portable desktop launcher for **Minecraft: Java Edition** on Windows, built with Python and CustomTkinter.

## Overview
- **Platform:** Windows desktop (public client application).
- **Authentication:** Uses official **Microsoft OAuth 2.0 Device Code flow** (`/consumers`, scope `XboxLive.signin offline_access`) with no embedded client secret. Players must sign in with their own Microsoft account that owns a valid license of Minecraft: Java Edition.
- **No redistribution:** Koda Launcher does not host, bundle, or redistribute Minecraft game binaries, assets, or proprietary Mojang/Microsoft files. All game files are downloaded directly from official Mojang endpoints upon launch.
- **Core features:**
  - Support for both legacy (e.g., 1.4.7, 1.12.2) and modern (1.13+ / 26.x) Minecraft versions.
  - Automatic detection of local 64-bit Java runtimes (Java 8, 17, 21, and 25).
  - Profile and instance management with atomic JSON persistence and recovery.
  - Multi-account quick switching using locally stored refresh tokens (excluded from version control).

## Microsoft App Registration
- **Application Name:** Koda Launcher
- **Application (Client) ID:** `fc3fad20-f2a9-4b75-bad5-8865fc5fe864`
- **Status:** Pending Mojang AppID approval for Minecraft Services.

## Security & Privacy
Tokens and local profile data (`data/accounts.json`, `data/profiles.json`, `runtime/`) are stored strictly on the user's machine and excluded via `.gitignore`. Koda Launcher never collects credentials or sends account data to third-party servers.

## Disclaimer
**Not an official Minecraft product. Not approved by or associated with Mojang or Microsoft.**
