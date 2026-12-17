from src.bundle import Bundle
from src.game import Game
from src.profitCalculator import ProfitCalculator


def test_net_fee_small_amount_uses_minimum_fees():
    # 0,05 € acheteur -> 0,03 € vendeur (et non 0,04 avec /1.15)
    assert ProfitCalculator().calculate_net_fee(0.05) == 0.03


def test_solo_game_profit(monkeypatch):
    monkeypatch.setenv("MARKET_SLIPPAGE", "0")
    game = Game(app_id=1, title="x", total_card=8)  # 4 drops
    # carte 0,10 € -> net 0,08 € -> EV 0,32 € ; coût 0,10 € -> +0,22 €
    assert ProfitCalculator().is_solo_game_profitable(game, 0.10, 0.10) == 0.22


def test_slippage_reduces_ev(monkeypatch):
    game = Game(app_id=1, title="x", total_card=8)
    monkeypatch.setenv("MARKET_SLIPPAGE", "0")
    full = ProfitCalculator().is_solo_game_profitable(game, 0.10, 0.0)
    monkeypatch.setenv("MARKET_SLIPPAGE", "0.5")
    half = ProfitCalculator().is_solo_game_profitable(game, 0.10, 0.0)
    assert half < full


def test_bundle_profit_ignores_games_without_drops(monkeypatch):
    monkeypatch.setenv("MARKET_SLIPPAGE", "0")
    games = [Game(1, "a", 8), Game(2, "b", 1)]  # b : 0 drop
    bundle = Bundle("b1", "bundle", 0.30, games)
    assert ProfitCalculator().is_bundle_profitable(bundle, {1: 0.10, 2: 5.0}) == 0.02


def test_roi_percent():
    assert ProfitCalculator.roi_percent(0.0, 1.0) == 100.0
    assert ProfitCalculator.roi_percent(-0.05, 1.0) == 95.0
    assert ProfitCalculator.roi_percent(1.0, 0.0) == 100.0
