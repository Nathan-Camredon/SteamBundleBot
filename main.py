import os
import time
from typing import Optional, Set
import schedule
import asyncio
import aiohttp
from dotenv import load_dotenv

from src.storeFetcher import StoreFetcher
from src.humbleFetcher import HumbleFetcher
from src.marketFetcher import MarketFetcher
from src.profitCalculator import ProfitCalculator
from src.databaseManager import DatabaseManager
from src.game import Game
from src.bundle import Bundle
from src import config
from src.appInfo import AppInfoService
from src.utils.notifier import DiscordNotifier
from src.utils.safeLog import redact

class SteamScannerBot:
    """
    Orchestrateur principal du bot SteamBundleBot.
    """
    def __init__(self) -> None:
        self.store_fetcher = StoreFetcher()
        self.humble_fetcher = HumbleFetcher()
        self.market_fetcher = MarketFetcher()
        self.calculator = ProfitCalculator()
        self.db = DatabaseManager()
        self.notifier = DiscordNotifier()
        self.app_info = AppInfoService(self.store_fetcher, self.market_fetcher, self.db)

    def _classify(self, profit: float, price: float) -> Optional[str]:
        """
        Renvoie "profitable", "near_free" ou None selon le profit net et le ROI.
        """
        roi = self.calculator.roi_percent(profit, price)
        if profit >= config.min_profit():
            return "profitable"
        if roi >= config.near_free_roi():
            return "near_free"
        return None

    async def process_game(self, g_data: dict, owned_games: Set[int], session: aiohttp.ClientSession) -> Optional[dict]:
        app_id = g_data["app_id"]
        name = g_data["name"]
        price = g_data["price"]

        print(f"\n🎮 Analyse du Jeu: {name} (Prix d'achat: {price}€)")

        if app_id in owned_games:
            print(f"   ⏩ Jeu {app_id} ignoré (déjà possédé).")
            return None

        info = await self.app_info.get_card_info(session, app_id)
        if info is None:
            print(f"   ⚠️ {name} : infos indisponibles (réseau/Market/quota), ignoré sans mise en cache.")
            return None
        if not info.has_cards:
            print(f"   ❌ {name} n'a pas de cartes Steam.")
            return None

        game = Game(app_id=app_id, title=name, total_card=info.total_cards)
        print(f"   🃏 {name} : carte médiane {info.card_price}€ (Total cartes: {info.total_cards})")

        profit = self.calculator.is_solo_game_profitable(game, info.card_price, price)
        roi = self.calculator.roi_percent(profit, price)
        kind = self._classify(profit, price)
        if kind is None:
            print(f"   📉 Jeu non rentable (profit {profit}€, ROI {roi:.1f}%)")
            return None

        item_id = f"game_{app_id}"
        if not self.db.should_notify(item_id, profit, config.renotify_days()):
            print(f"   💸 JEU ({profit}€ / ROI {roi:.1f}%) déjà notifié récemment.")
            return None

        label = "Jeu Unique" if kind == "profitable" else "Jeu Unique (Presque Gratuit)"
        print(f"   💰 {label} ! Profit estimé net : {profit}€ (ROI {roi:.1f}%)")
        return {"title": name, "type": label, "profit": profit, "roi": roi, "url": g_data.get("url", ""),
                "db_type": "game", "item_id": item_id}

    async def process_bundle(self, b_data: dict, owned_games: Set[int], session: aiohttp.ClientSession) -> Optional[dict]:
        bundle_id = b_data["bundle_id"]
        name = b_data["name"]
        price = b_data["price"]

        print(f"\n📦 Analyse du Bundle: {name} (Prix d'achat: {price}€)")

        games = []
        card_prices = {}
        for app_id in dict.fromkeys(b_data["app_ids"]):
            if app_id in owned_games:
                continue
            info = await self.app_info.get_card_info(session, app_id)
            if info is None or not info.has_cards:
                continue
            game = Game(app_id=app_id, title=f"App_{app_id}", total_card=info.total_cards)
            games.append(game)
            card_prices[game.app_id] = info.card_price

        if not games:
            print(f"   📉 Bundle '{name}' ignoré (aucun jeu valide non-possédé).")
            return None

        bundle = Bundle(bundle_id=bundle_id, name=name, total_price=price, list_of_games=games)
        if not bundle.get_valid_games()[0]:
            print(f"   📉 Bundle '{name}' ignoré (aucun drop disponible).")
            return None

        profit = self.calculator.is_bundle_profitable(bundle, card_prices)
        roi = self.calculator.roi_percent(profit, price)
        kind = self._classify(profit, price)
        if kind is None:
            print(f"   📉 Bundle non rentable (profit {profit}€, ROI {roi:.1f}%)")
            return None

        if not self.db.should_notify(bundle_id, profit, config.renotify_days()):
            print(f"   💸 BUNDLE ({profit}€ / ROI {roi:.1f}%) déjà notifié récemment.")
            return None

        label = "Bundle" if kind == "profitable" else "Bundle (Presque Gratuit)"
        print(f"   💰 {label} ! Profit estimé net : {profit}€ (ROI {roi:.1f}%)")
        return {"title": name, "type": label, "profit": profit, "roi": roi, "url": b_data.get("url", ""),
                "db_type": "bundle", "item_id": bundle_id, "bundle": bundle}

    @staticmethod
    def _collect(results: list, label: str) -> list:
        """
        Garde les résultats valides d'un gather(return_exceptions=True) et logge les exceptions.
        """
        offers = []
        for res in results:
            if isinstance(res, BaseException):
                print(f"❌ Erreur pendant l'analyse ({label}) : {redact(res)}")
            elif res:
                offers.append(res)
        return offers

    async def run_daily_batch(self) -> None:
        """
        Exécute le workflow principal:
        1. Fetch jeux possédés (pour les exclure)
        2. Fetch jeux en promo et bundles (Steam + Humble)
        3. Analyse (cache -> Store -> Market) et calcul du profit
        4. Notification Discord puis sauvegarde des offres notifiées
        """
        print("\n🚀 Lancement du Batch SteamScannerBot...")

        steam_api_key = os.getenv("STEAM_API_KEY", "")
        steam_id = os.getenv("STEAM_ID", "")

        profitable_offers: list = []

        async with aiohttp.ClientSession() as session:
            owned_games = set(await self.store_fetcher.get_owned_games(session, steam_api_key, steam_id))
            print(f"✅ {len(owned_games)} jeux possédés récupérés (seront exclus de l'analyse).")

            print("🔍 Récupération des jeux uniques en promotion sur le store...")
            single_games_data = await self.store_fetcher.fetch_single_games(session)

            print("🔍 Récupération des bundles sur le store...")
            bundles_data = await self.store_fetcher.fetch_bundles(session)

            print("🔍 Récupération des bundles sur Humble Bundle...")
            # HumbleFetcher est synchrone : on l'exécute dans un thread pour ne pas bloquer la boucle
            humble_bundles = await asyncio.to_thread(self.humble_fetcher.fetch_bundles)
            bundles_data.extend(humble_bundles)

            nb_bundles = len(bundles_data)
            nb_single_games = len(single_games_data)

            print(f"📦 {nb_bundles} bundles et {nb_single_games} jeux uniques récupérés.")
            self.notifier.send_startup_stats(nb_bundles, nb_single_games)

            game_results = await asyncio.gather(
                *[self.process_game(g, owned_games, session) for g in single_games_data],
                return_exceptions=True)
            profitable_offers += self._collect(game_results, "jeux")

            bundle_results = await asyncio.gather(
                *[self.process_bundle(b, owned_games, session) for b in bundles_data],
                return_exceptions=True)
            profitable_offers += self._collect(bundle_results, "bundles")

        if self.market_fetcher.is_blocked:
            print("🚫 Steam Market injoignable pendant ce scan : résultats incomplets.")
            self.notifier.send_alert("Le Steam Market est injoignable depuis ce serveur (blocage IP ou endpoint modifié). "
                                     "Le scan est incomplet : aucune offre n'a pu être évaluée.")

        profitable_offers.sort(key=lambda o: o["profit"], reverse=True)

        # Les offres ne sont marquées "notifiées" qu'après un envoi Discord réussi,
        # sinon elles seraient perdues définitivement en cas d'échec d'envoi.
        if self.notifier.send_recap(profitable_offers):
            for offer in profitable_offers:
                if "bundle" in offer:
                    self.db.save_bundle(offer["bundle"])
                self.db.save_profitable_offer(offer["db_type"], offer["item_id"], offer["profit"])
        else:
            print("⚠️ Récapitulatif non envoyé : les offres seront re-proposées au prochain scan.")
        print("✅ Batch terminé.")


def job() -> None:
    """
    Lance un batch. Toute exception est loggée pour ne pas tuer le processus
    (sinon boucle de redémarrage Docker avec un nouveau batch à chaque fois).
    """
    try:
        bot = SteamScannerBot()
        asyncio.run(bot.run_daily_batch())
    except Exception as e:
        print(f"❌ Batch échoué : {redact(e)}")

def main() -> None:
    load_dotenv()
    print("🤖 Bot démarré. Planification du job tous les jours à 21h00.")
    # Planification
    schedule.every().day.at("21:00").do(job)
    
    # Exécution immédiate au lancement du script
    print("⚙️ Exécution immédiate du batch à l'initialisation...")
    job()
    print("\n⏳ En attente des prochaines exécutions programmées... (Ctrl+C pour quitter)")

    while True:
        schedule.run_pending()
        time.sleep(60)

if __name__ == "__main__":
    main()
