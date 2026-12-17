from typing import Dict

from src import config
from src.bundle import Bundle
from src.game import Game
from src.utils.pricing import seller_net_cents


class ProfitCalculator:
    """
    Calcule la rentabilité d'un achat par rapport à la vente des cartes sur le marché Steam.
    """

    def calculate_net_fee(self, gross_price: float) -> float:
        """
        Argent réellement reçu après les frais Steam (5 % + 10 % éditeur, minimum 1 centime chacun)
        quand une carte se vend `gross_price` € à l'acheteur.
        """
        return seller_net_cents(int(round(gross_price * 100))) / 100

    def _calculate_game_ev(self, game: Game, avg_card_price: float) -> float:
        """
        Valeur espérée des drops d'un jeu : cartes obtenues x prix net, avec une décote
        (MARKET_SLIPPAGE) car mettre plusieurs cartes en vente fait baisser le prix.
        Aucun bonus « foil » spéculatif : les cartes foil sont exclues de l'estimation.
        """
        net_card_price = self.calculate_net_fee(avg_card_price)
        ev = net_card_price * game.drop_available() * (1 - config.slippage())
        return round(ev, 3)

    def is_solo_game_profitable(self, game: Game, avg_card_price: float, game_cost: float) -> float:
        """
        Renvoie le profit net d'un jeu individuel (positif si rentable).
        """
        ev = self._calculate_game_ev(game, avg_card_price)
        return round(ev - game_cost, 2)

    def is_bundle_profitable(self, bundle: Bundle, dict_card_prices: Dict[int, float]) -> float:
        """
        Calcule le profit total généré par les jeux valides d'un bundle.
        """
        valid_games, _ = bundle.get_valid_games()
        total_ev = 0.0

        for game in valid_games:
            avg_price = dict_card_prices.get(game.app_id, 0.0)
            total_ev += self._calculate_game_ev(game, avg_price)

        return round(total_ev - bundle.total_price, 2)

    @staticmethod
    def roi_percent(profit: float, cost: float) -> float:
        """
        Retour sur investissement en % (100 = on récupère exactement la mise).
        """
        if cost <= 0:
            return 100.0
        return ((profit + cost) / cost) * 100
