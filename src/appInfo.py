import asyncio
from dataclasses import dataclass
from datetime import timedelta
from typing import Dict, Optional

import aiohttp

from src import config
from src.databaseManager import DatabaseManager
from src.marketFetcher import MarketFetcher
from src.storeFetcher import StoreFetcher


@dataclass
class CardInfo:
    """
    Informations de revente des cartes d'un jeu.
    """
    app_id: int
    has_cards: bool
    total_cards: int = 0
    card_price: float = 0.0


class AppInfoService:
    """
    Combine Store + Market + cache SQLite pour obtenir les infos cartes d'un jeu
    en limitant au maximum les appels réseau.
    """
    def __init__(self, store: StoreFetcher, market: MarketFetcher, db: DatabaseManager) -> None:
        self.store = store
        self.market = market
        self.db = db
        self.new_lookups: int = 0  # Appels réseau « frais » effectués pendant ce scan
        self._inflight: Dict[int, "asyncio.Task[Optional[CardInfo]]"] = {}

    @property
    def budget_exhausted(self) -> bool:
        """
        Vrai quand le quota d'analyses non cachées de ce scan est atteint.
        """
        return self.new_lookups >= config.max_new_apps_per_run()

    async def get_card_info(self, session: aiohttp.ClientSession, app_id: int) -> Optional[CardInfo]:
        """
        Comme _resolve, mais mutualise les demandes simultanées pour un même jeu
        (un jeu présent à la fois en solo et dans plusieurs bundles n'est analysé qu'une fois).
        """
        task = self._inflight.get(app_id)
        if task is None:
            task = asyncio.ensure_future(self._resolve(session, app_id))
            self._inflight[app_id] = task
        return await task

    async def _resolve(self, session: aiohttp.ClientSession, app_id: int) -> Optional[CardInfo]:
        """
        Renvoie les infos cartes d'un jeu, ou None si elles sont indisponibles
        (échec réseau, Market bloqué ou quota de scan atteint) : l'offre est alors ignorée
        sans rien mettre en cache de faux.
        """
        cached = self.db.get_app_cache(
            app_id,
            cards_ttl=timedelta(days=config.cards_cache_days()),
            price_ttl=timedelta(hours=config.price_cache_hours()),
        )

        has_cards = cached["has_cards"]
        if has_cards is None:
            if self.budget_exhausted:
                return None
            self.new_lookups += 1
            has_cards = await self.store.has_card(session, app_id)
            if has_cards is None:
                return None
            self.db.save_has_cards(app_id, has_cards)
        if not has_cards:
            return CardInfo(app_id=app_id, has_cards=False)

        if cached["card_price"] is not None:
            return CardInfo(app_id, True, int(cached["total_cards"] or 0), float(cached["card_price"]))

        market = await self.market.get_average_card_price(session, app_id)
        if market is None:
            return None
        card_price, total_cards = market
        self.db.save_card_price(app_id, card_price, total_cards)
        return CardInfo(app_id, True, total_cards, card_price)
