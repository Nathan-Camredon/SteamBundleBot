import re
from typing import Optional

STEAM_FEE_RATE: float = 0.05
PUBLISHER_FEE_RATE: float = 0.10


def parse_price(text: str) -> Optional[float]:
    """
    Convertit un prix affiché par Steam en float. Gère "0,49€", "1 234,50€",
    "1.234,50€", "$1.99". Renvoie None pour "Free", vide ou illisible.
    """
    if not text:
        return None
    cleaned = re.sub(r"[^\d.,]", "", text.replace("\xa0", " "))
    if not cleaned or not re.search(r"\d", cleaned):
        return None

    if "," in cleaned and "." in cleaned:
        decimal_sep = "," if cleaned.rfind(",") > cleaned.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        cleaned = cleaned.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    elif cleaned.count(".") > 1:
        # "1.234.567" -> séparateurs de milliers
        cleaned = cleaned.replace(".", "")

    try:
        return float(cleaned)
    except ValueError:
        return None


def _fee_cents(seller_cents: int) -> int:
    """
    Frais Steam (5 %) + éditeur (10 %), chacun avec un minimum de 1 centime.
    """
    return max(1, int(seller_cents * STEAM_FEE_RATE)) + max(1, int(seller_cents * PUBLISHER_FEE_RATE))


def seller_net_cents(buyer_cents: int) -> int:
    """
    Montant réellement reçu par le vendeur quand l'acheteur paie `buyer_cents`.
    Reproduit le calcul de Steam (frais minimaux d'1 centime inclus), ce que
    la simple division par 1.15 ne fait pas sur les petits montants.
    """
    if buyer_cents <= 0:
        return 0
    seller = int(buyer_cents / (1 + STEAM_FEE_RATE + PUBLISHER_FEE_RATE)) + 2
    while seller > 0 and seller + _fee_cents(seller) > buyer_cents:
        seller -= 1
    return max(seller, 0)
