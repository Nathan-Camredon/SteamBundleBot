import sqlite3
import os
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from src.game import Game
from src.bundle import Bundle

class DatabaseManager:
    """
    Gère la persistance des données via SQLite.
    """
    def __init__(self, db_path: str = "data/steambundlebot.db") -> None:
        # S'assure que le dossier data/ existe
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.db_path = db_path
        self.setup_tables()

    def _get_connection(self) -> sqlite3.Connection:
        """
        Ouvre et renvoie une connexion à la base de données.
        """
        return sqlite3.connect(self.db_path)

    def setup_tables(self) -> None:
        """
        Initialise les tables si elles n'existent pas.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            # Table pour les jeux avec cartes
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS games_with_cards (
                    app_id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    total_card INTEGER NOT NULL
                )
            ''')
            
            # Table pour les bundles contenant des jeux avec cartes
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS bundles_with_cards (
                    bundle_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    total_price REAL NOT NULL
                )
            ''')
            
            # Table pour stocker les offres rentables
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS profitable_offers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    offer_type TEXT NOT NULL, -- 'game' ou 'bundle'
                    item_id TEXT NOT NULL,
                    profit REAL NOT NULL,
                    date_found TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            # Cache des analyses (évite de re-interroger Steam pour les mêmes jeux)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS app_cache (
                    app_id INTEGER PRIMARY KEY,
                    has_cards INTEGER,
                    cards_checked_at TEXT,
                    total_cards INTEGER,
                    card_price REAL,
                    price_checked_at TEXT
                )
            ''')
            conn.commit()

    def save_game(self, game: Game) -> None:
        """
        Sauvegarde un jeu possédant des cartes.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO games_with_cards (app_id, title, total_card)
                VALUES (?, ?, ?)
            ''', (game.app_id, game.title, game.total_card))
            conn.commit()

    def save_bundle(self, bundle: Bundle) -> None:
        """
        Sauvegarde un bundle contenant des jeux valides.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO bundles_with_cards (bundle_id, name, total_price)
                VALUES (?, ?, ?)
            ''', (bundle.id, bundle.name, bundle.total_price))
            conn.commit()

    def save_profitable_offer(self, offer_type: str, item_id: str, profit: float) -> None:
        """
        Sauvegarde une offre rentable trouvée.
        offer_type doit être 'game' ou 'bundle'.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO profitable_offers (offer_type, item_id, profit)
                VALUES (?, ?, ?)
            ''', (offer_type, str(item_id), profit))
            conn.commit()

    def is_game_scanned(self, app_id: int) -> bool:
        """
        Vérifie si un jeu est déjà dans la base.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT 1 FROM games_with_cards WHERE app_id = ?', (app_id,))
            return cursor.fetchone() is not None

    def is_offer_notified(self, item_id: str) -> bool:
        """
        Vérifie si une offre (jeu ou bundle) a déjà été notifiée sur Discord.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT 1 FROM profitable_offers WHERE item_id = ?', (str(item_id),))
            return cursor.fetchone() is not None


    def should_notify(self, item_id: str, profit: float, renotify_days: int) -> bool:
        """
        Décide s'il faut (re)notifier une offre : jamais notifiée, ou notifiée il y a plus
        de `renotify_days` jours, ou profit nettement meilleur (+50 % et au moins +0,10 €).
        """
        with self._get_connection() as conn:
            row = conn.execute(
                'SELECT profit, date_found FROM profitable_offers WHERE item_id = ? ORDER BY id DESC LIMIT 1',
                (str(item_id),)
            ).fetchone()
        if row is None:
            return True
        last_profit, date_found = row
        try:
            found_at = datetime.strptime(date_found, "%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError):
            return True
        if datetime.utcnow() - found_at > timedelta(days=renotify_days):
            return True
        return profit >= last_profit * 1.5 and profit - last_profit >= 0.10

    # --- Cache applications ---
    @staticmethod
    def _is_fresh(timestamp: Optional[str], max_age: timedelta) -> bool:
        if not timestamp:
            return False
        try:
            return datetime.utcnow() - datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S") <= max_age
        except ValueError:
            return False

    @staticmethod
    def _now() -> str:
        return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    def get_app_cache(self, app_id: int, cards_ttl: timedelta, price_ttl: timedelta) -> Dict[str, Any]:
        """
        Renvoie les informations encore valides du cache : clés has_cards, total_cards, card_price
        (None si absente ou périmée).
        """
        result: Dict[str, Any] = {"has_cards": None, "total_cards": None, "card_price": None}
        with self._get_connection() as conn:
            row = conn.execute(
                'SELECT has_cards, cards_checked_at, total_cards, card_price, price_checked_at '
                'FROM app_cache WHERE app_id = ?', (app_id,)
            ).fetchone()
        if row is None:
            return result
        has_cards, cards_at, total_cards, card_price, price_at = row
        if has_cards is not None and self._is_fresh(cards_at, cards_ttl):
            result["has_cards"] = bool(has_cards)
        if card_price is not None and self._is_fresh(price_at, price_ttl):
            result["total_cards"] = total_cards
            result["card_price"] = card_price
        return result

    def save_has_cards(self, app_id: int, has_cards: bool) -> None:
        with self._get_connection() as conn:
            conn.execute('INSERT OR IGNORE INTO app_cache (app_id) VALUES (?)', (app_id,))
            conn.execute('UPDATE app_cache SET has_cards = ?, cards_checked_at = ? WHERE app_id = ?',
                         (int(has_cards), self._now(), app_id))
            conn.commit()

    def save_card_price(self, app_id: int, card_price: float, total_cards: int) -> None:
        with self._get_connection() as conn:
            conn.execute('INSERT OR IGNORE INTO app_cache (app_id) VALUES (?)', (app_id,))
            conn.execute('UPDATE app_cache SET card_price = ?, total_cards = ?, price_checked_at = ? WHERE app_id = ?',
                         (card_price, total_cards, self._now(), app_id))
            conn.commit()
