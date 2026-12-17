import asyncio
from typing import Any, Dict, Optional, Tuple

import aiohttp

from src.utils.rateLimiter import RateLimiter
from src.utils.safeLog import redact

DEFAULT_RETRY_STATUSES: Tuple[int, ...] = (429, 500, 502, 503, 504)


async def get_text(
    session: aiohttp.ClientSession,
    url: str,
    *,
    limiter: Optional[RateLimiter] = None,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    retries: int = 3,
    retry_statuses: Tuple[int, ...] = DEFAULT_RETRY_STATUSES,
    base_delay: float = 5.0,
    timeout: float = 20.0,
) -> Optional[str]:
    """
    GET avec limitation de débit et réessais (backoff exponentiel, Retry-After respecté).
    Renvoie le corps de la réponse, ou None si toutes les tentatives échouent.
    """
    client_timeout = aiohttp.ClientTimeout(total=timeout)
    for attempt in range(retries + 1):
        if limiter is not None:
            await limiter.wait()
        try:
            async with session.get(url, params=params, headers=headers, timeout=client_timeout) as response:
                if response.status == 200:
                    return await response.text()
                if response.status in retry_statuses and attempt < retries:
                    retry_after = response.headers.get("Retry-After", "")
                    delay = float(retry_after) if retry_after.isdigit() else base_delay * (2 ** attempt)
                    print(f"⏳ HTTP {response.status} sur {redact(url)}, nouvel essai dans {delay:.0f}s")
                    await asyncio.sleep(min(delay, 120.0))
                    continue
                print(f"❌ HTTP {response.status} sur {redact(url)}")
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            if attempt < retries:
                await asyncio.sleep(base_delay * (2 ** attempt))
                continue
            print(f"❌ Erreur réseau sur {redact(url)} : {redact(e)}")
            return None
    return None
