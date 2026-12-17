import pytest

from src.utils.pricing import parse_price, seller_net_cents


@pytest.mark.parametrize("text,expected", [
    ("0,49€", 0.49),
    ("1 234,50€", 1234.50),
    ("1.234,50€", 1234.50),
    ("$1.99", 1.99),
    ("12,99\xa0€", 12.99),
    ("Free", None),
    ("", None),
    ("Gratuit", None),
])
def test_parse_price(text, expected):
    assert parse_price(text) == expected


@pytest.mark.parametrize("buyer,seller", [(3, 1), (5, 3), (10, 8), (100, 88), (115, 100)])
def test_seller_net_cents_matches_steam_fees(buyer, seller):
    assert seller_net_cents(buyer) == seller


def test_seller_net_never_exceeds_buyer():
    for cents in range(0, 500):
        assert 0 <= seller_net_cents(cents) <= cents
