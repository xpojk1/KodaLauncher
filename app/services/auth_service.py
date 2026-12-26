"""
Servicio de autenticación Microsoft/Xbox/Minecraft (OAuth2 Device Code)
con soporte multi-cuenta y renovación automática de tokens.

Solo usa biblioteca estándar de Python. No requiere Client Secret.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.core.profile_manager import get_app_data_dir


DEFAULT_CLIENT_ID = "fc3fad20-f2a9-4b75-bad5-8865fc5fe864"
OAUTH_SCOPE = "XboxLive.signin offline_access"

MS_DEVICE_CODE_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode"
MS_TOKEN_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
XBL_AUTH_URL = "https://user.auth.xboxlive.com/user/authenticate"
XSTS_AUTH_URL = "https://xsts.auth.xboxlive.com/xsts/authorize"
MC_LOGIN_URL = "https://api.minecraftservices.com/authentication/login_with_xbox"
MC_ENTITLEMENTS_URL = "https://api.minecraftservices.com/entitlements/mcstore"
MC_PROFILE_URL = "https://api.minecraftservices.com/minecraft/profile"

APP_APPROVAL_HELP_URL = "https://help.minecraft.net/hc/en-us/articles/16254801392141"
USER_AGENT = "KodaLauncher/0.1.0"

_XSTS_ERROR_MAP = {
    2148916233: "Esta cuenta Microsoft no tiene perfil de Xbox creado. Inicia sesión una vez en xbox.com.",
    2148916235: "Xbox Live no está disponible en la región de esta cuenta.",
    2148916236: "La cuenta requiere verificación de edad adulta en Xbox.",
    2148916237: "La cuenta requiere verificación de edad adulta en Xbox.",
    2148916238: "Cuenta infantil: debe agregarse a un grupo familiar de Microsoft para acceder.",
}


class AuthError(RuntimeError):
    """Error controlado en el flujo de autenticación Microsoft/Minecraft."""


@dataclass
class AccountSession:
    uuid: str
    username: str
    mc_access_token: str
    mc_expires_at: float
    ms_refresh_token: str
    xuid: str = "0"
    added_at: float = 0.0

    def is_expired(self, margin_seconds: int = 300) -> bool:
        return time.time() >= (self.mc_expires_at - margin_seconds)


def _http_form_post(url: str, form: Dict[str, str], timeout: float = 20.0) -> Tuple[int, Dict[str, Any]]:
    data = urllib.parse.urlencode(form).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw.strip() else {}
        except ValueError:
            body = {"raw": raw}
        return e.code, body
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise AuthError(f"Error de red contactando {url}: {e}") from e


def _http_json(
    url: str,
    *,
    method: str = "POST",
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 20.0,
) -> Tuple[int, Dict[str, Any]]:
    req_headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw.strip() else {}
        except ValueError:
            body = {"raw": raw}
        return e.code, body
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise AuthError(f"Error de red contactando {url}: {e}") from e


class AuthService:
    """Gestiona inicio de sesión, renovación y cambio entre múltiples cuentas."""

    def __init__(
        self,
        client_id: Optional[str] = None,
        accounts_file: Optional[Path | str] = None,
        timeout: float = 20.0,
    ) -> None:
        self.client_id = (
            client_id
            or os.environ.get("KODA_AZURE_CLIENT_ID")
            or DEFAULT_CLIENT_ID
        ).strip()
        self.accounts_path = Path(accounts_file) if accounts_file else (get_app_data_dir() / "accounts.json")
        self.timeout = timeout
        self._accounts: Dict[str, AccountSession] = {}
        self._active_uuid: Optional[str] = None
        self._load()

    # --- Persistencia local multi-cuenta ---

    def _load(self) -> None:
        if not self.accounts_path.is_file():
            self._accounts = {}
            self._active_uuid = None
            return
        try:
            data = json.loads(self.accounts_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._accounts = {}
            self._active_uuid = None
            return

        loaded: Dict[str, AccountSession] = {}
        for item in data.get("accounts", []):
            if not isinstance(item, dict) or not item.get("uuid"):
                continue
            try:
                acc = AccountSession(
                    uuid=str(item["uuid"]),
                    username=str(item.get("username", "")),
                    mc_access_token=str(item.get("mc_access_token", "")),
                    mc_expires_at=float(item.get("mc_expires_at", 0.0)),
                    ms_refresh_token=str(item.get("ms_refresh_token", "")),
                    xuid=str(item.get("xuid", "0")),
                    added_at=float(item.get("added_at", 0.0)),
                )
                loaded[acc.uuid] = acc
            except (TypeError, ValueError):
                continue

        self._accounts = loaded
        active = data.get("active_uuid")
        self._active_uuid = active if active in self._accounts else (next(iter(self._accounts), None))

    def _save(self) -> None:
        self.accounts_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active_uuid": self._active_uuid,
            "accounts": [asdict(acc) for acc in self._accounts.values()],
        }
        tmp = self.accounts_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        tmp.replace(self.accounts_path)

    def list_accounts(self) -> List[AccountSession]:
        return list(self._accounts.values())

    def get_active_account(self) -> Optional[AccountSession]:
        if self._active_uuid and self._active_uuid in self._accounts:
            return self._accounts[self._active_uuid]
        return None

    def set_active_account(self, account_uuid: str) -> AccountSession:
        if account_uuid not in self._accounts:
            raise AuthError(f"No existe la cuenta con UUID '{account_uuid}'.")
        self._active_uuid = account_uuid
        self._save()
        return self._accounts[account_uuid]

    def remove_account(self, account_uuid: str) -> bool:
        if account_uuid not in self._accounts:
            return False
        del self._accounts[account_uuid]
        if self._active_uuid == account_uuid:
            self._active_uuid = next(iter(self._accounts), None)
        self._save()
        return True

    def to_launch_kwargs(self, account: AccountSession) -> Dict[str, str]:
        """Devuelve argumentos listos para pasar a launch_service.prepare_and_build_command()."""
        return {
            "username": account.username,
            "user_uuid": account.uuid,
            "access_token": account.mc_access_token,
            "user_type": "msa",
            "client_id": self.client_id,
            "xuid": account.xuid or "0",
        }

    # --- Flujo OAuth2 Device Code + cadena Xbox/Minecraft ---

    def start_device_login(self) -> Dict[str, Any]:
        """Solicita código de dispositivo a Microsoft (/consumers)."""
        status, body = _http_form_post(
            MS_DEVICE_CODE_URL,
            {"client_id": self.client_id, "scope": OAUTH_SCOPE},
            timeout=self.timeout,
        )
        if status != 200 or "device_code" not in body:
            err = body.get("error_description") or body.get("error") or body
            raise AuthError(f"No se pudo iniciar Device Code flow (HTTP {status}): {err}")
        return body

    def poll_device_login(
        self,
        device_flow: Dict[str, Any],
        *,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> AccountSession:
        """Espera a que el usuario autorice el código y completa toda la cadena de auth."""
        device_code = str(device_flow["device_code"])
        interval = max(1, int(device_flow.get("interval", 5)))
        expires_in = int(device_flow.get("expires_in", 900))
        deadline = time.time() + expires_in

        ms_tokens: Optional[Dict[str, Any]] = None
        while time.time() < deadline:
            if should_cancel and should_cancel():
                raise AuthError("Inicio de sesión cancelado por el usuario.")
            time.sleep(interval)

            status, body = _http_form_post(
                MS_TOKEN_URL,
                {
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "client_id": self.client_id,
                    "device_code": device_code,
                },
                timeout=self.timeout,
            )
            if status == 200 and "access_token" in body:
                ms_tokens = body
                break

            code = body.get("error", "")
            if code == "authorization_pending":
                continue
            if code == "slow_down":
                interval += 5
                continue
            desc = body.get("error_description") or code or body
            raise AuthError(f"Fallo en autorización Microsoft (HTTP {status}): {desc}")

        if ms_tokens is None:
            raise AuthError("El código de inicio de sesión expiró antes de confirmarse.")

        session = self._complete_minecraft_chain(
            ms_access_token=str(ms_tokens["access_token"]),
            ms_refresh_token=str(ms_tokens.get("refresh_token", "")),
        )
        self._accounts[session.uuid] = session
        self._active_uuid = session.uuid
        self._save()
        return session

    def login_with_device_code(
        self,
        *,
        on_code: Optional[Callable[[str, str, str], None]] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
    ) -> AccountSession:
        flow = self.start_device_login()
        uri = str(flow.get("verification_uri", "https://www.microsoft.com/link"))
        code = str(flow.get("user_code", ""))
        msg = str(flow.get("message", f"Ve a {uri} e ingresa el código: {code}"))
        if on_code:
            on_code(uri, code, msg)
        return self.poll_device_login(flow, should_cancel=should_cancel)

    def refresh_account(self, account_uuid: str) -> AccountSession:
        if account_uuid not in self._accounts:
            raise AuthError(f"No existe la cuenta '{account_uuid}'.")
        old = self._accounts[account_uuid]
        if not old.ms_refresh_token:
            raise AuthError(f"La cuenta '{old.username}' no tiene refresh_token. Vuelve a iniciar sesión.")

        status, body = _http_form_post(
            MS_TOKEN_URL,
            {
                "grant_type": "refresh_token",
                "client_id": self.client_id,
                "refresh_token": old.ms_refresh_token,
                "scope": OAUTH_SCOPE,
            },
            timeout=self.timeout,
        )
        if status != 200 or "access_token" not in body:
            err = body.get("error_description") or body.get("error") or body
            raise AuthError(f"No se pudo renovar el token Microsoft (HTTP {status}): {err}")

        updated = self._complete_minecraft_chain(
            ms_access_token=str(body["access_token"]),
            ms_refresh_token=str(body.get("refresh_token") or old.ms_refresh_token),
        )
        self._accounts[updated.uuid] = updated
        if self._active_uuid == old.uuid:
            self._active_uuid = updated.uuid
        self._save()
        return updated

    def ensure_valid_session(self, account_uuid: Optional[str] = None, margin_seconds: int = 300) -> AccountSession:
        acc = self._accounts.get(account_uuid) if account_uuid else self.get_active_account()
        if acc is None:
            raise AuthError("No hay ninguna cuenta Microsoft activa.")
        if acc.is_expired(margin_seconds=margin_seconds):
            return self.refresh_account(acc.uuid)
        return acc

    def _complete_minecraft_chain(self, *, ms_access_token: str, ms_refresh_token: str) -> AccountSession:
        # 1. Xbox Live (XBL)
        st, xbl = _http_json(
            XBL_AUTH_URL,
            headers={"x-xbl-contract-version": "1"},
            payload={
                "Properties": {
                    "AuthMethod": "RPS",
                    "SiteName": "user.auth.xboxlive.com",
                    "RpsTicket": f"d={ms_access_token}",
                },
                "RelyingParty": "http://auth.xboxlive.com",
                "TokenType": "JWT",
            },
            timeout=self.timeout,
        )
        if st != 200 or "Token" not in xbl:
            raise AuthError(f"Fallo autenticando con Xbox Live (HTTP {st}): {xbl}")
        xbl_token = str(xbl["Token"])

        # 2. XSTS para Minecraft Services
        st, xsts = _http_json(
            XSTS_AUTH_URL,
            payload={
                "Properties": {
                    "SandboxId": "RETAIL",
                    "UserTokens": [xbl_token],
                },
                "RelyingParty": "rp://api.minecraftservices.com/",
                "TokenType": "JWT",
            },
            timeout=self.timeout,
        )
        if st != 200 or "Token" not in xsts:
            xerr = xsts.get("XErr")
            if isinstance(xerr, int) and xerr in _XSTS_ERROR_MAP:
                raise AuthError(f"Xbox XSTS rechazado ({xerr}): {_XSTS_ERROR_MAP[xerr]}")
            raise AuthError(f"Fallo obteniendo token XSTS (HTTP {st}): {xsts}")
        xsts_token = str(xsts["Token"])
        uhs = str(xsts["DisplayClaims"]["xui"][0]["uhs"])

        # 2b. XUID opcional (best-effort) para clientes modernos
        xuid = "0"
        try:
            st_x, xsts_xbl = _http_json(
                XSTS_AUTH_URL,
                payload={
                    "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
                    "RelyingParty": "http://xboxlive.com",
                    "TokenType": "JWT",
                },
                timeout=self.timeout,
            )
            if st_x == 200:
                xid = xsts_xbl.get("DisplayClaims", {}).get("xui", [{}])[0].get("xid")
                if xid:
                    xuid = str(xid)
        except AuthError:
            pass

        # 3. Login en Minecraft Services
        st, mc_login = _http_json(
            MC_LOGIN_URL,
            payload={"identityToken": f"XBL3.0 x={uhs};{xsts_token}"},
            timeout=self.timeout,
        )
        if st == 403:
            raise AuthError(
                f"Minecraft Services rechazó el Client ID (HTTP 403): {mc_login}. "
                f"Si dice 'Invalid app registration', solicita aprobación de tu Client ID en {APP_APPROVAL_HELP_URL}"
            )
        if st != 200 or "access_token" not in mc_login:
            raise AuthError(f"Fallo en login_with_xbox (HTTP {st}): {mc_login}")

        mc_token = str(mc_login["access_token"])
        mc_expires_in = int(mc_login.get("expires_in", 86400))
        auth_header = {"Authorization": f"Bearer {mc_token}"}

        # 4. Verificar propiedad de Minecraft Java
        st, entitlements = _http_json(
            MC_ENTITLEMENTS_URL, method="GET", headers=auth_header, timeout=self.timeout
        )
        if st != 200:
            raise AuthError(f"Fallo verificando propiedad de Minecraft (HTTP {st}): {entitlements}")
        items = entitlements.get("items", [])
        owns_java = any(
            isinstance(i, dict) and i.get("name") in ("product_minecraft", "game_minecraft")
            for i in items
        )
        if not owns_java:
            raise AuthError("Esta cuenta Microsoft no posee licencia activa de Minecraft: Java Edition.")

        # 5. Perfil (UUID y username reales)
        st, profile = _http_json(
            MC_PROFILE_URL, method="GET", headers=auth_header, timeout=self.timeout
        )
        if st == 404:
            raise AuthError("Esta cuenta no tiene perfil de Minecraft Java configurado.")
        if st != 200 or "id" not in profile or "name" not in profile:
            raise AuthError(f"Fallo obteniendo perfil de Minecraft (HTTP {st}): {profile}")

        return AccountSession(
            uuid=str(profile["id"]),
            username=str(profile["name"]),
            mc_access_token=mc_token,
            mc_expires_at=time.time() + mc_expires_in,
            ms_refresh_token=ms_refresh_token,
            xuid=xuid,
            added_at=time.time(),
        )
