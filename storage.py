from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class UserRecord:
    telegram_id: int
    username: str | None
    full_name: str
    city: str | None
    region: str | None
    station_id: int | None
    lat: float | None
    lon: float | None
    location_source: str | None
    notify_time: str | None
    notifications_enabled: bool
    last_notification_date: str | None
    is_admin: bool


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT NOT NULL,
                city TEXT,
                region TEXT,
                station_id INTEGER,
                lat REAL,
                lon REAL,
                location_source TEXT,
                notify_time TEXT DEFAULT '08:00',
                notifications_enabled INTEGER NOT NULL DEFAULT 1,
                last_notification_date TEXT,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self.connection.commit()

    def upsert_user(
        self,
        telegram_id: int,
        username: str | None,
        full_name: str,
        is_admin: bool,
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO users (telegram_id, username, full_name, is_admin)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name,
                is_admin = excluded.is_admin,
                updated_at = CURRENT_TIMESTAMP
            """,
            (telegram_id, username, full_name, int(is_admin)),
        )
        self.connection.commit()

    def update_location(
        self,
        telegram_id: int,
        city: str,
        region: str,
        station_id: int,
        lat: float | None,
        lon: float | None,
        location_source: str,
    ) -> None:
        self.connection.execute(
            """
            UPDATE users
            SET city = ?,
                region = ?,
                station_id = ?,
                lat = ?,
                lon = ?,
                location_source = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE telegram_id = ?
            """,
            (city, region, station_id, lat, lon, location_source, telegram_id),
        )
        self.connection.commit()

    def set_notify_time(self, telegram_id: int, notify_time: str) -> None:
        self.connection.execute(
            """
            UPDATE users
            SET notify_time = ?, updated_at = CURRENT_TIMESTAMP
            WHERE telegram_id = ?
            """,
            (notify_time, telegram_id),
        )
        self.connection.commit()

    def set_notifications_enabled(self, telegram_id: int, enabled: bool) -> None:
        self.connection.execute(
            """
            UPDATE users
            SET notifications_enabled = ?, updated_at = CURRENT_TIMESTAMP
            WHERE telegram_id = ?
            """,
            (int(enabled), telegram_id),
        )
        self.connection.commit()

    def mark_notification_sent(self, telegram_id: int, date_iso: str) -> None:
        self.connection.execute(
            """
            UPDATE users
            SET last_notification_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE telegram_id = ?
            """,
            (date_iso, telegram_id),
        )
        self.connection.commit()

    def get_user(self, telegram_id: int) -> UserRecord | None:
        row = self.connection.execute(
            "SELECT * FROM users WHERE telegram_id = ?",
            (telegram_id,),
        ).fetchone()
        return self._row_to_user(row) if row else None

    def list_users(self) -> list[UserRecord]:
        rows = self.connection.execute(
            "SELECT * FROM users ORDER BY created_at DESC"
        ).fetchall()
        return [self._row_to_user(row) for row in rows]

    def get_due_users(self, notify_time: str, current_date: str) -> list[UserRecord]:
        rows = self.connection.execute(
            """
            SELECT * FROM users
            WHERE notifications_enabled = 1
              AND city IS NOT NULL
              AND region IS NOT NULL
              AND notify_time = ?
              AND (last_notification_date IS NULL OR last_notification_date <> ?)
            """,
            (notify_time, current_date),
        ).fetchall()
        return [self._row_to_user(row) for row in rows]

    def active_user_ids(self) -> list[int]:
        rows = self.connection.execute(
            "SELECT telegram_id FROM users WHERE notifications_enabled = 1"
        ).fetchall()
        return [int(row["telegram_id"]) for row in rows]

    def all_user_ids(self) -> list[int]:
        rows = self.connection.execute("SELECT telegram_id FROM users").fetchall()
        return [int(row["telegram_id"]) for row in rows]

    def _row_to_user(self, row: sqlite3.Row) -> UserRecord:
        return UserRecord(
            telegram_id=int(row["telegram_id"]),
            username=row["username"],
            full_name=row["full_name"],
            city=row["city"],
            region=row["region"],
            station_id=row["station_id"],
            lat=row["lat"],
            lon=row["lon"],
            location_source=row["location_source"],
            notify_time=row["notify_time"],
            notifications_enabled=bool(row["notifications_enabled"]),
            last_notification_date=row["last_notification_date"],
            is_admin=bool(row["is_admin"]),
        )

    def close(self) -> None:
        self.connection.close()
