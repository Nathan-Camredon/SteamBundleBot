import json
from typing import Any, Dict, List, Optional

import aiohttp
from bs4 import BeautifulSoup, Tag

from src import config
from src.utils.httpClient import get_text
from src.utils.pricing import parse_price
from src.utils.rateLimiter import RateLimiter
from src.utils.safeLog import redact

SEARCH_RESULTS_URL: str = "https://store.steampowered.com/search/results/"
PAGE_SIZE: int = 50


class StoreFetcher:
    """
    Module responsable des appels vers l'API Steam Store et Steam Web API.
    """
    def __init__(self) -> None:
        self.url_store: str = "https://store.steampowered.com/api/featuredcategories"
        self.url_app: str = "https://store.steampowered.com/api/appdetails"
        self.url_player_service: str = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v0001/"
        self.headers: Dict[str, str] = {"User-Agent": "SteamBundleBot/1.0"}
        self.rate_limiter: RateLimiter = RateLimiter(1.5)  # Respect du rate-limit Steam

    async def get_owned_games(self, session: aiohttp.ClientSession, api_key: str, steam_id: str) -> List[int]:
        """
        Récupère la liste des app_id possédés par l'utilisateur via la Steam Web API.
        """
        if not api_key or not steam_id:
            print("⚠️ Clés Steam manquantes pour récupérer les jeux possédés.")
            return []

        params = {
            'key': api_key,
            'steamid': steam_id,
            'format': 'json',
            'include_played_free_games': 'true'
        }
        text = await get_text(session, self.url_player_service, params=params, retries=1)
        if text is None:
            return []
        try:
            games = json.loads(text).get("response", {}).get("games", [])
        except (ValueError, AttributeError) as e:
            print(f"❌ Réponse GetOwnedGames illisible : {redact(e)}")
            return []
        if not games:
            print("⚠️ Aucun jeu possédé renvoyé : profil Steam privé ? (les jeux possédés ne seront pas exclus)")
        return [g["appid"] for g in games]

    async def fetch_store(self, session: aiohttp.ClientSession) -> Optional[Dict[str, Any]]:
        """
        Récupère les données de la page d'accueil (featuredcategories).
        """
        text = await get_text(session, self.url_store, headers=self.headers, retries=1)
        if text is None:
            return None
        try:
            return json.loads(text)
        except ValueError:
            return None

    @staticmethod
    def _parse_rows(results_html: str) -> List[Dict[str, Any]]:
        """
        Extrait les entrées d'une page de résultats de recherche Steam.
        Chaque entrée contient : kind ("App", "Sub" ou "Bundle"), id, name, url, price, app_ids.
        Les entrées sans prix exploitable (gratuit, indisponible) sont ignorées.
        """
        soup = BeautifulSoup(results_html, 'html.parser')
        entries: List[Dict[str, Any]] = []
        for row in soup.find_all('a', {'class': 'search_result_row'}):
            if not isinstance(row, Tag):
                continue
            item_key = str(row.get('data-ds-itemkey', ''))
            kind, _, raw_id = item_key.partition('_')
            if kind not in ("App", "Sub", "Bundle") or not raw_id.isdigit():
                continue

            price_div = row.find('div', {'class': 'discount_final_price'})
            price = parse_price(price_div.text) if price_div else None
            if price is None or price <= 0:
                continue

            title_span = row.find('span', {'class': 'title'})
            app_ids = [int(i) for i in str(row.get('data-ds-appid', '')).split(',') if i.isdigit()]
            if not app_ids:
                continue
            entries.append({
                "kind": kind,
                "id": raw_id,
                "name": title_span.text.strip() if title_span else f"{kind}_{raw_id}",
                "url": str(row.get('href', '')),
                "price": price,
                "app_ids": app_ids,
            })
        return entries

    async def _fetch_search_page(self, session: aiohttp.ClientSession, start: int, extra: Dict[str, str]) -> Optional[List[Dict[str, Any]]]:
        """
        Télécharge une page de résultats (JSON "infinite scroll") triée par prix croissant.
        Renvoie None en cas d'échec, [] si la page est vide.
        """
        params = {
            "query": "", "start": str(start), "count": str(PAGE_SIZE),
            "specials": "1", "sort_by": "Price_ASC",
            "cc": "fr", "l": "french", "infinite": "1", "force_infinite": "1",
            **extra,
        }
        text = await get_text(session, SEARCH_RESULTS_URL, params=params, headers=self.headers,
                              limiter=self.rate_limiter, retries=2)
        if text is None:
            return None
        try:
            html = json.loads(text).get("results_html", "")
        except ValueError:
            print("❌ Réponse de recherche Steam illisible (JSON invalide).")
            return None
        return self._parse_rows(html)

    async def fetch_single_games(self, session: aiohttp.ClientSession) -> List[Dict[str, Any]]:
        """
        Parcourt les jeux en promotion (category1=998) du moins cher au plus cher,
        et s'arrête dès que le prix dépasse MAX_SINGLE_PRICE (au-delà, les cartes ne remboursent pas).
        """
        max_price = config.max_single_price()
        games: Dict[int, Dict[str, Any]] = {}
        for page in range(config.max_pages()):
            entries = await self._fetch_search_page(session, page * PAGE_SIZE, {"category1": "998"})
            if not entries:
                break
            for e in entries:
                if e["kind"] == "App" and e["price"] <= max_price:
                    games.setdefault(e["app_ids"][0], {
                        "name": e["name"], "url": e["url"], "price": e["price"], "app_id": e["app_ids"][0],
                    })
            if entries[-1]["price"] > max_price:
                break
        return list(games.values())

    async def fetch_bundles(self, session: aiohttp.ClientSession) -> List[Dict[str, Any]]:
        """
        Récupère les packages et bundles (Sub_/Bundle_) en promotion.
        Steam n'a plus de filtre de recherche dédié aux bundles : on les repère dans les
        résultats via leur clé d'objet et on ne garde que ceux qui contiennent au moins 2 jeux.
        """
        bundles: Dict[str, Dict[str, Any]] = {}
        for page in range(max(2, config.max_pages() // 2)):
            entries = await self._fetch_search_page(session, page * PAGE_SIZE, {})
            if not entries:
                break
            for e in entries:
                if e["kind"] in ("Sub", "Bundle") and len(e["app_ids"]) >= 2:
                    key = f"{e['kind'].lower()}_{e['id']}"
                    bundles.setdefault(key, {
                        "name": e["name"], "url": e["url"], "price": e["price"],
                        "app_ids": e["app_ids"], "bundle_id": key,
                    })
        return list(bundles.values())

    async def has_card(self, session: aiohttp.ClientSession, app_id: int) -> Optional[bool]:
        """
        Vérifie si un jeu possède des cartes Steam (catégorie 29).
        Renvoie None quand la réponse est inexploitable (ne pas confondre avec « pas de cartes »).
        """
        text = await get_text(session, self.url_app, headers=self.headers, limiter=self.rate_limiter,
                              params={'appids': str(app_id), 'filters': 'categories', 'cc': 'fr'}, retries=2)
        if text is None:
            return None
        try:
            app_data = json.loads(text).get(str(app_id), {})
        except ValueError:
            return None
        if not app_data.get('success'):
            return False
        categories = app_data.get('data', {}).get('categories', [])
        return any(cat.get('id') == 29 for cat in categories)
