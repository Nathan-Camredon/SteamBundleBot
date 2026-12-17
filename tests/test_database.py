from datetime import timedelta

import pytest

from src.databaseManager import DatabaseManager


@pytest.fixture
def db(tmp_path):
    return DatabaseManager(str(tmp_path / "t.db"))


def test_should_notify_first_time(db):
    assert db.should_notify("game_1", 0.5, 7)


def test_should_not_renotify_same_profit(db):
    db.save_profitable_offer("game", "game_1", 0.5)
    assert not db.should_notify("game_1", 0.5, 7)


def test_renotify_when_profit_much_better(db):
    db.save_profitable_offer("game", "game_1", 0.20)
    assert db.should_notify("game_1", 0.50, 7)
    assert not db.should_notify("game_1", 0.25, 7)


def test_renotify_after_delay(db):
    db.save_profitable_offer("game", "game_1", 0.5)
    with db._get_connection() as conn:
        conn.execute("UPDATE profitable_offers SET date_found = datetime('now', '-8 days')")
    assert db.should_notify("game_1", 0.5, 7)


def test_app_cache_roundtrip_and_expiry(db):
    ttl = timedelta(days=1)
    assert db.get_app_cache(10, ttl, ttl) == {"has_cards": None, "total_cards": None, "card_price": None}
    db.save_has_cards(10, True)
    db.save_card_price(10, 0.07, 8)
    assert db.get_app_cache(10, ttl, ttl) == {"has_cards": True, "total_cards": 8, "card_price": 0.07}
    with db._get_connection() as conn:
        conn.execute("UPDATE app_cache SET cards_checked_at = datetime('now', '-3 days'), "
                     "price_checked_at = datetime('now', '-3 days')")
    assert db.get_app_cache(10, ttl, ttl)["has_cards"] is None
    assert db.get_app_cache(10, ttl, ttl)["card_price"] is None


def test_negative_cache(db):
    db.save_has_cards(11, False)
    cached = db.get_app_cache(11, timedelta(days=1), timedelta(days=1))
    assert cached["has_cards"] is False
