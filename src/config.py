import os


def env_float(name: str, default: float) -> float:
    """
    Lit une variable d'environnement numérique, avec valeur par défaut si absente ou invalide.
    """
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def env_int(name: str, default: int) -> int:
    """
    Lit une variable d'environnement entière, avec valeur par défaut si absente ou invalide.
    """
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# --- Seuils de rentabilité ---
def min_profit() -> float:
    """Profit net minimal (€) pour notifier une offre rentable."""
    return env_float("MIN_PROFIT", 0.05)


def near_free_roi() -> float:
    """ROI (%) à partir duquel une offre est jugée « presque gratuite »."""
    return env_float("NEAR_FREE_ROI", 95.0)


def slippage() -> float:
    """Décote (0-1) appliquée à la revente : vendre plusieurs cartes fait baisser le prix."""
    return env_float("MARKET_SLIPPAGE", 0.08)


# --- Scan ---
def max_single_price() -> float:
    """Prix maximum (€) d'un jeu unique analysé : au-delà, les cartes ne remboursent jamais."""
    return env_float("MAX_SINGLE_PRICE", 3.0)


def max_pages() -> int:
    """Nombre maximum de pages de résultats Steam parcourues par scan."""
    return env_int("MAX_SEARCH_PAGES", 6)


def max_new_apps_per_run() -> int:
    """Nombre maximum d'applications non encore en cache analysées par scan."""
    return env_int("MAX_NEW_APPS_PER_RUN", 150)


# --- Cache et notifications ---
def cards_cache_days() -> int:
    """Durée de validité (jours) du cache « ce jeu a-t-il des cartes ? »."""
    return env_int("CARDS_CACHE_DAYS", 14)


def price_cache_hours() -> int:
    """Durée de validité (heures) du cache du prix des cartes."""
    return env_int("PRICE_CACHE_HOURS", 48)


def renotify_days() -> int:
    """Délai (jours) avant de re-notifier une offre déjà signalée."""
    return env_int("RENOTIFY_DAYS", 7)


def usd_to_eur() -> float:
    """Taux de conversion USD -> EUR utilisé pour les bundles Humble."""
    return env_float("USD_EUR_RATE", 0.86)
