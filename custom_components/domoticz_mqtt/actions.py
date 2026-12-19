"""Actions HTTP associées aux entités (reprise des « actions » On/Off et de niveaux de Domoticz).

Module indépendant de Home Assistant (aiohttp n'est importé qu'à l'exécution) : testable seul.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any

_TIMEOUT_S = 10  # délai maximal d'un appel
# valeurs sensibles masquées dans les messages d'erreur et les journaux
_SECRET = re.compile(r"(?i)((?:password|passwd|pwd|pass|token|apikey|api_key|key|secret)=)[^&\s]*")
_USERINFO = re.compile(r"(?i)(https?://)[^/@\s]+@")


class ActionError(Exception):
    """Échec d'une action HTTP (le message ne contient jamais de secret)."""


def valid_action_url(url: Any) -> bool:
    """Seules les adresses http:// et https:// sont reprises (script:// reste propre à Domoticz)."""
    text = str(url or "").strip().lower()
    return text.startswith(("http://", "https://")) and len(text) > 8 and "\n" not in text


def mask_url(url: str) -> str:
    """URL sans mot de passe, jeton ni identifiant (pour journaux et erreurs)."""
    return _USERINFO.sub(r"\1***@", _SECRET.sub(r"\1***", str(url)))


def parse_action_lines(text: Any) -> list[str]:
    """Une action par ligne, dans l'ordre des niveaux ; ligne vide = aucune action ; fins de liste vides retirées."""
    lines = [line.strip() for line in str(text or "").splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def count_actions(actions: dict[str, Any] | None) -> int:
    """Nombre d'URL renseignées (On, Off et niveaux)."""
    if not actions:
        return 0
    count = sum(1 for key in ("on", "off") if actions.get(key))
    return count + sum(1 for url in actions.get("levels") or [] if url)


async def async_run_http_action(session: Any, url: str) -> int:
    """Appelle l'URL en GET ; retourne le code HTTP, lève ActionError en cas d'échec.

    L'URL est envoyée telle quelle (caractères déjà encodés comme %20 ou %3B conservés).
    """
    import aiohttp  # import tardif : le reste du module n'en dépend pas
    from yarl import URL

    target = str(url).strip().replace(" ", "%20")
    if not valid_action_url(target):
        raise ActionError("adresse d'action non HTTP")
    try:
        async with session.get(
            URL(target, encoded=True), timeout=aiohttp.ClientTimeout(total=_TIMEOUT_S)
        ) as resp:
            if resp.status >= 400:
                raise ActionError(f"réponse HTTP {resp.status} de {mask_url(target)}")
            return resp.status
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        raise ActionError(f"{type(err).__name__} pour {mask_url(target)}") from err
