import json
import statistics
from typing import Dict, List, Optional, Tuple

import aiohttp

from src.utils.httpClient import get_text
from src.utils.pricing import parse_price
from src.utils.rateLimiter import RateLimiter

BREAKER_THRESHOLD: int = 5


class MarketFetcher:
    """
    Récupère les prix des cartes sur le Steam Community Market.
    """
    def __init__(self) -> None:
        self.base_url: str = "https://steamcommunity.com/market/search/render/"
        self.headers: Dict[str, str] = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://steamcommunity.com/market/search?appid=753",
        }
        self.rate_limiter: RateLimiter = RateLimiter(3.0)  # Le Market est plus strict que le Store
        self.consecutive_failures: int = 0

    @property
    def is_blocked(self) -> bool:
        """
        Vrai quand le Market a échoué plusieurs fois d'affilée (blocage IP / endpoint HS) :
        inutile de continuer à le marteler pendant ce scan.
        """
        return self.consecutive_failures >= BREAKER_THRESHOLD

    async def get_average_card_price(self, session: aiohttp.ClientSession, app_id: int) -> Optional[Tuple[float, int]]:
        """
        Renvoie (prix médian d'une carte normale, nombre total de cartes) pour un jeu.
        (0.0, 0) si le jeu n'a aucune carte listée ; None si le Market est injoignable
        (l'appelant ne doit alors rien mettre en cache).
        La médiane est utilisée plutôt que la moyenne pour ignorer les annonces aberrantes.
        """
        if self.is_blocked:
            return None

        params = {
            "appid": "753",  # Steam inventory app
            "category_753_Game[]": f"tag_app_{app_id}",
            "category_753_item_class[]": "tag_item_class_2",  # Trading cards
            "category_753_cardborder[]": "tag_cardborder_0",  # Normal border (exclut les cartes Foil)
            "norender": "1",
            "count": "20",
            "l": "english",
            "currency": "3",  # EUR
        }
        text = await get_text(session, self.base_url, headers=self.headers, params=params,
                              limiter=self.rate_limiter, retries=2,
                              retry_statuses=(404, 429, 500, 502, 503, 504), base_delay=10.0)
        if text is None:
            self.consecutive_failures += 1
            return None
        try:
            data = json.loads(text)
        except ValueError:
            self.consecutive_failures += 1
            return None

        self.consecutive_failures = 0
        results = data.get("results", [])
        total_count = int(data.get("total_count", 0))
        if not results:
            return 0.0, 0

        prices: List[float] = []
        for item in results:
            price = parse_price(str(item.get("sell_price_text", "")))
            if price is not None and price > 0:
                prices.append(price)
        if not prices:
            return 0.0, 0
        return round(statistics.median(prices), 2), total_count
