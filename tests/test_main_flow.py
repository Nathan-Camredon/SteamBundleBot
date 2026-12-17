import asyncio

import pytest

import main
from src.appInfo import CardInfo


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    monkeypatch.setenv("MARKET_SLIPPAGE", "0")
    return main.SteamScannerBot()


def _stub_info(bot, info_by_app):
    async def fake(session, app_id):
        return info_by_app.get(app_id)
    bot.app_info.get_card_info = fake


def test_profitable_game_is_returned(bot):
    _stub_info(bot, {1: CardInfo(1, True, 8, 0.20)})  # 4 drops x 0,17 = 0,68
    offer = asyncio.run(bot.process_game({"app_id": 1, "name": "G", "price": 0.49}, set(), None))
    assert offer and offer["item_id"] == "game_1" and offer["profit"] > 0.05


def test_unprofitable_owned_and_missing_info_are_skipped(bot):
    _stub_info(bot, {1: CardInfo(1, True, 8, 0.02), 2: CardInfo(2, False)})
    run = lambda gid, owned=frozenset(): asyncio.run(
        bot.process_game({"app_id": gid, "name": "G", "price": 0.99}, set(owned), None))
    assert run(1) is None          # pas rentable
    assert run(2) is None          # pas de cartes
    assert run(3) is None          # infos indisponibles
    assert run(1, {1}) is None     # déjà possédé


def test_notified_game_not_repeated(bot):
    _stub_info(bot, {1: CardInfo(1, True, 8, 0.20)})
    bot.db.save_profitable_offer("game", "game_1", 0.2)
    assert asyncio.run(bot.process_game({"app_id": 1, "name": "G", "price": 0.49}, set(), None)) is None


def test_profitable_bundle(bot):
    _stub_info(bot, {1: CardInfo(1, True, 8, 0.20), 2: CardInfo(2, True, 6, 0.15)})
    offer = asyncio.run(bot.process_bundle(
        {"bundle_id": "sub_9", "name": "B", "price": 0.49, "app_ids": [1, 2, 2]}, set(), None))
    assert offer and offer["item_id"] == "sub_9" and "bundle" in offer
