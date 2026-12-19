"""Lecture de la liste des dispositifs via l'API JSON HTTP de Domoticz."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

# L'API historique (type=devices) puis la forme « command » des versions récentes
_QUERIES = (
    "type=devices&filter=all&used=true&order=Name",
    "type=command&param=getdevices&filter=all&used=true&order=Name",
)
_TIMEOUT = aiohttp.ClientTimeout(total=20)


class DomoticzError(Exception):
    """Erreur de base."""


class DomoticzConnectionError(DomoticzError):
    """Domoticz injoignable."""


class DomoticzAuthError(DomoticzError):
    """Identifiants refusés."""


class DomoticzResponseError(DomoticzError):
    """Réponse inattendue."""


def normalize_url(url: str) -> str:
    """'192.168.1.10:8080/' -> 'http://192.168.1.10:8080'."""
    url = (url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = f"http://{url}"
    return url


async def async_fetch_devices(
    session: aiohttp.ClientSession,
    base_url: str,
    username: str | None = None,
    password: str | None = None,
) -> list[dict[str, Any]]:
    """Retourne la liste des dispositifs utilisés de Domoticz (champ 'result' de l'API)."""
    base = normalize_url(base_url)
    if not base:
        raise DomoticzConnectionError("URL vide")
    auth = aiohttp.BasicAuth(username, password or "") if username else None
    last_error: DomoticzError = DomoticzResponseError("réponse inattendue")
    for query in _QUERIES:
        try:
            async with session.get(f"{base}/json.htm?{query}", auth=auth, timeout=_TIMEOUT) as resp:
                if resp.status in (401, 403):
                    raise DomoticzAuthError(f"HTTP {resp.status}")
                if resp.status != 200:
                    last_error = DomoticzResponseError(f"HTTP {resp.status}")
                    continue
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise DomoticzConnectionError(str(err)) from err
        except ValueError:  # JSON invalide (page HTML de connexion, par exemple)
            last_error = DomoticzResponseError("réponse non JSON")
            continue
        if isinstance(data, dict) and data.get("status") == "OK":
            result = data.get("result", [])
            if isinstance(result, list):
                return [device for device in result if isinstance(device, dict)]
        last_error = DomoticzResponseError("statut différent de OK")
    raise last_error
