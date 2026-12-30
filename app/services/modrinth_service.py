"""Cliente ligero de Modrinth API v2 (exploracion de modpacks) y lector de contenido local."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

MODRINTH_API = "https://api.modrinth.com/v2"
USER_AGENT = "KodaLauncher/0.1.0 (https://github.com/KodaLauncher)"
KNOWN_LOADERS = ("fabric", "neoforge", "forge", "quilt")
ALLOWED_SORTS = ("relevance", "downloads", "follows", "newest", "updated")


class ModrinthError(RuntimeError):
    """Error controlado al consultar Modrinth."""


def _http_get_json(url: str, *, timeout: float = 15.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                raise ModrinthError(f"Modrinth respondi\u00f3 con HTTP {resp.status}.")
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ModrinthError("No se encontr\u00f3 el proyecto en Modrinth.") from exc
        if exc.code == 429:
            raise ModrinthError("Demasiadas solicitudes a Modrinth. Espera unos segundos.") from exc
        raise ModrinthError(f"Error de Modrinth (HTTP {exc.code}).") from exc
    except ModrinthError:
        raise
    except Exception as exc:
        raise ModrinthError(f"No se pudo conectar con Modrinth: {exc}") from exc


def fetch_modpack_filters(*, timeout: float = 12.0) -> Dict[str, Any]:
    """Obtiene categorias, loaders y versiones de Minecraft para explorar modpacks."""
    raw_cats = _http_get_json(f"{MODRINTH_API}/tag/category", timeout=timeout)
    raw_loaders = _http_get_json(f"{MODRINTH_API}/tag/loader", timeout=timeout)
    raw_versions = _http_get_json(f"{MODRINTH_API}/tag/game_version", timeout=timeout)

    categories: List[str] = []
    if isinstance(raw_cats, list):
        seen_c: set[str] = set()
        for item in raw_cats:
            if not isinstance(item, dict):
                continue
            if str(item.get("project_type") or "") != "modpack":
                continue
            name = str(item.get("name") or "").strip().lower()
            if name and name not in KNOWN_LOADERS and name not in seen_c:
                seen_c.add(name)
                categories.append(name)

    loaders: List[str] = []
    if isinstance(raw_loaders, list):
        seen_l: set[str] = set()
        for item in raw_loaders:
            if not isinstance(item, dict):
                continue
            supported = item.get("supported_project_types") or []
            if "modpack" not in supported:
                continue
            name = str(item.get("name") or "").strip().lower()
            if name and name not in seen_l:
                seen_l.add(name)
                loaders.append(name)
    if not loaders:
        loaders = list(KNOWN_LOADERS)

    game_versions: List[str] = []
    if isinstance(raw_versions, list):
        for item in raw_versions:
            if not isinstance(item, dict):
                continue
            if str(item.get("version_type") or "") == "release":
                ver = str(item.get("version") or "").strip()
                if ver:
                    game_versions.append(ver)

    return {
        "categories": sorted(categories),
        "loaders": loaders,
        "game_versions": game_versions,
    }


def _extract_loaders(raw_cats: Any) -> List[str]:
    if not isinstance(raw_cats, list):
        return []
    found = [str(c).lower() for c in raw_cats if str(c).lower() in KNOWN_LOADERS]
    out: List[str] = []
    for l in KNOWN_LOADERS:
        if l in found:
            out.append(l)
    return out


def search_modpacks(
    query: str = "",
    version: str = "",
    loader: str = "",
    category: str = "",
    sort: str = "downloads",
    limit: int = 20,
    offset: int = 0,
    *,
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """Busca modpacks en Modrinth con filtros por version, loader, categoria y orden."""
    safe_sort = sort if sort in ALLOWED_SORTS else "downloads"
    safe_limit = max(1, min(50, int(limit or 20)))
    safe_offset = max(0, int(offset or 0))

    facets: List[List[str]] = [["project_type:modpack"]]
    ver = str(version or "").strip()
    ldr = str(loader or "").strip().lower()
    cat = str(category or "").strip().lower()
    if ver:
        facets.append([f"versions:{ver}"])
    if ldr:
        facets.append([f"categories:{ldr}"])
    if cat:
        facets.append([f"categories:{cat}"])

    params = {
        "query": str(query or "").strip(),
        "facets": json.dumps(facets, separators=(",", ":")),
        "index": safe_sort,
        "limit": str(safe_limit),
        "offset": str(safe_offset),
    }
    url = f"{MODRINTH_API}/search?{urllib.parse.urlencode(params)}"
    data = _http_get_json(url, timeout=timeout)
    if not isinstance(data, dict):
        raise ModrinthError("Respuesta inesperada de Modrinth.")

    hits_out: List[Dict[str, Any]] = []
    for h in data.get("hits") or []:
        if not isinstance(h, dict):
            continue
        raw_cats = h.get("display_categories") or h.get("categories") or []
        all_cats = h.get("categories") or raw_cats
        vers = [str(v) for v in (h.get("versions") or []) if v]
        hits_out.append(
            {
                "project_id": str(h.get("project_id") or ""),
                "slug": str(h.get("slug") or ""),
                "title": str(h.get("title") or "Sin t\u00edtulo"),
                "description": str(h.get("description") or ""),
                "author": str(h.get("author") or ""),
                "icon_url": str(h.get("icon_url") or ""),
                "downloads": int(h.get("downloads") or 0),
                "follows": int(h.get("follows") or 0),
                "loaders": _extract_loaders(all_cats),
                "categories": [
                    str(c).lower()
                    for c in raw_cats
                    if str(c).lower() not in KNOWN_LOADERS
                ][:5],
                "versions": vers[-6:],
                "latest_mc_version": vers[-1] if vers else "",
                "date_modified": str(h.get("date_modified") or ""),
                "client_side": str(h.get("client_side") or ""),
                "server_side": str(h.get("server_side") or ""),
            }
        )

    return {
        "hits": hits_out,
        "offset": int(data.get("offset") or safe_offset),
        "limit": int(data.get("limit") or safe_limit),
        "total_hits": int(data.get("total_hits") or len(hits_out)),
    }


def get_project_detail(
    project_id_or_slug: str,
    version: str = "",
    loader: str = "",
    *,
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """Obtiene el detalle de un modpack y sus versiones recientes."""
    pid = str(project_id_or_slug or "").strip()
    if not pid:
        raise ModrinthError("ID de proyecto inv\u00e1lido.")
    quoted = urllib.parse.quote(pid, safe="")
    proj = _http_get_json(f"{MODRINTH_API}/project/{quoted}", timeout=timeout)
    if not isinstance(proj, dict):
        raise ModrinthError("No se pudo leer el detalle del proyecto.")

    v_params: Dict[str, str] = {}
    ver = str(version or "").strip()
    ldr = str(loader or "").strip().lower()
    if ver:
        v_params["game_versions"] = json.dumps([ver], separators=(",", ":"))
    if ldr:
        v_params["loaders"] = json.dumps([ldr], separators=(",", ":"))

    v_url = f"{MODRINTH_API}/project/{quoted}/version"
    if v_params:
        v_url += f"?{urllib.parse.urlencode(v_params)}"

    raw_vers = _http_get_json(v_url, timeout=timeout)
    versions_out: List[Dict[str, Any]] = []
    if isinstance(raw_vers, list):
        for v in raw_vers[:25]:
            if not isinstance(v, dict):
                continue
            files = v.get("files") or []
            primary = next((f for f in files if isinstance(f, dict) and f.get("primary")), None)
            if primary is None and files and isinstance(files[0], dict):
                primary = files[0]
            versions_out.append(
                {
                    "id": str(v.get("id") or ""),
                    "name": str(v.get("name") or v.get("version_number") or ""),
                    "version_number": str(v.get("version_number") or ""),
                    "version_type": str(v.get("version_type") or "release"),
                    "date_published": str(v.get("date_published") or "")[:10],
                    "downloads": int(v.get("downloads") or 0),
                    "game_versions": [str(g) for g in (v.get("game_versions") or [])],
                    "loaders": [str(l).lower() for l in (v.get("loaders") or [])],
                    "filename": str(primary.get("filename") or "") if primary else "",
                    "size": int(primary.get("size") or 0) if primary else 0,
                }
            )

    slug = str(proj.get("slug") or pid)
    lic = proj.get("license")
    lic_id = str(lic.get("id") or lic.get("name") or "") if isinstance(lic, dict) else ""

    return {
        "project": {
            "id": str(proj.get("id") or pid),
            "slug": slug,
            "title": str(proj.get("title") or slug),
            "description": str(proj.get("description") or ""),
            "icon_url": str(proj.get("icon_url") or ""),
            "downloads": int(proj.get("downloads") or 0),
            "followers": int(proj.get("followers") or 0),
            "categories": [str(c).lower() for c in (proj.get("categories") or []) if str(c).lower() not in KNOWN_LOADERS],
            "loaders": [str(l).lower() for l in (proj.get("loaders") or [])],
            "game_versions": [str(g) for g in (proj.get("game_versions") or [])],
            "license": lic_id,
            "client_side": str(proj.get("client_side") or ""),
            "server_side": str(proj.get("server_side") or ""),
            "web_url": f"https://modrinth.com/modpack/{urllib.parse.quote(slug, safe='-_.')}",
        },
        "versions": versions_out,
        "filtered": bool(ver or ldr),
    }


def _scan_dir_entries(folder: Path, extensions: tuple[str, ...], *, allow_dirs: bool = False) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = []
    if not folder.is_dir():
        return {"count": 0, "disabled": 0, "items": []}
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return {"count": 0, "disabled": 0, "items": []}

    disabled = 0
    for p in entries:
        name = p.name
        if name.startswith("."):
            continue
        is_disabled = name.lower().endswith(".disabled")
        base_name = name[:-9] if is_disabled else name
        lower = base_name.lower()
        try:
            is_valid_file = p.is_file() and lower.endswith(extensions)
            is_valid_dir = allow_dirs and p.is_dir()
        except OSError:
            continue
        if not (is_valid_file or is_valid_dir):
            continue
        if is_disabled:
            disabled += 1
        items.append({"name": base_name, "enabled": not is_disabled})

    return {
        "count": len(items) - disabled,
        "disabled": disabled,
        "items": items[:120],
    }


def scan_instance_content_summary(game_dir: Path) -> Dict[str, Any]:
    """Escaneo de solo lectura del contenido actual de una instancia."""
    mods = _scan_dir_entries(game_dir / "mods", (".jar",), allow_dirs=False)
    rpacks = _scan_dir_entries(game_dir / "resourcepacks", (".zip",), allow_dirs=True)
    spacks = _scan_dir_entries(game_dir / "shaderpacks", (".zip",), allow_dirs=True)

    has_iris = any(
        ("iris" in it["name"].lower() or "oculus" in it["name"].lower()) and it["enabled"]
        for it in mods["items"]
    )

    worlds: List[Dict[str, Any]] = []
    saves_dir = game_dir / "saves"
    if saves_dir.is_dir():
        try:
            for p in sorted(saves_dir.iterdir(), key=lambda x: x.name.lower()):
                if not p.is_dir() or not (p / "level.dat").is_file():
                    continue
                dp = _scan_dir_entries(p / "datapacks", (".zip",), allow_dirs=True)
                worlds.append({"name": p.name, "datapacks": dp["count"]})
        except OSError:
            pass

    return {
        "game_dir": str(game_dir),
        "mods": mods,
        "resourcepacks": rpacks,
        "shaderpacks": spacks,
        "worlds": worlds,
        "has_iris": has_iris,
    }