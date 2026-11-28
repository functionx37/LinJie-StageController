"""同步事务在服务线程执行；事务内不调用网络或 await。"""

import sqlite3
from pathlib import Path

from linjie_stage.interaction.models import Entrant, Raffle


class Repository:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS active_group (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), bot TEXT NOT NULL,
                group_id TEXT NOT NULL, expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS raffles (
                id TEXT PRIMARY KEY, document TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS entrants (
                raffle_id TEXT REFERENCES raffles(id) ON DELETE CASCADE,
                participant_id TEXT NOT NULL, document TEXT NOT NULL,
                banned INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (raffle_id, participant_id)
            );
            CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS received_messages (
                key TEXT PRIMARY KEY, received_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS received_at_idx ON received_messages(received_at);
        """)

    def activate_group(self, bot: str, group: str, expires: int):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO active_group VALUES(1,?,?,?)", (bot, group, expires)
            )

    def active_group(self, now: int) -> dict:
        row = self.db.execute(
            "SELECT bot, group_id, expires FROM active_group WHERE expires > ?", (now,)
        ).fetchone()
        return {"bot": row[0], "group": row[1], "expires": row[2]} if row else {}

    def permits(self, bot: str, group: str, now: int) -> bool:
        link = self.active_group(now)
        return link.get("bot") == bot and link.get("group") == group

    def close(self) -> None:
        self.db.close()

    def save(
        self,
        raffle: Raffle,
        *,
        reset_entrants: bool = False,
        hide_from_screen: bool = False,
        show_on_screen: bool = False,
    ) -> None:
        with self.db:
            if reset_entrants:
                self.db.execute("DELETE FROM entrants WHERE raffle_id=?", (raffle.id,))
            if hide_from_screen:
                self.db.execute(
                    "DELETE FROM metadata WHERE key='on_screen' AND value=?", (raffle.id,)
                )
            self.db.execute(
                "INSERT INTO raffles VALUES (?, ?) ON CONFLICT(id) "
                "DO UPDATE SET document=excluded.document",
                (raffle.id, raffle.model_dump_json()),
            )
            if show_on_screen:
                self._set_screen(raffle.id)

    def all(self) -> list[Raffle]:
        return [
            Raffle.model_validate_json(row[0])
            for row in self.db.execute("SELECT document FROM raffles ORDER BY rowid")
        ]

    def get(self, raffle_id: str) -> Raffle | None:
        row = self.db.execute("SELECT document FROM raffles WHERE id=?", (raffle_id,)).fetchone()
        return Raffle.model_validate_json(row[0]) if row else None

    def delete(self, raffle_id: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM raffles WHERE id=?", (raffle_id,))
            self.db.execute("DELETE FROM metadata WHERE key='on_screen' AND value=?", (raffle_id,))

    def clear_raffles(self) -> None:
        with self.db:
            self.db.execute("DELETE FROM raffles")
            self.db.execute("DELETE FROM metadata WHERE key='on_screen'")

    def add_entrant(self, raffle_id: str, entrant: Entrant) -> bool:
        with self.db:
            cursor = self.db.execute(
                "INSERT OR IGNORE INTO entrants(raffle_id,participant_id,document) VALUES(?,?,?)",
                (raffle_id, entrant.participant_id, entrant.model_dump_json()),
            )
        return cursor.rowcount > 0

    def entrants(self, raffle_id: str) -> list[Entrant]:
        return [
            Entrant.model_validate_json(row[0])
            for row in self.db.execute(
                "SELECT document FROM entrants WHERE raffle_id=? AND banned=0 ORDER BY rowid",
                (raffle_id,),
            )
        ]

    def ban(self, raffle_id: str, participant_id: str) -> bool:
        with self.db:
            cursor = self.db.execute(
                "UPDATE entrants SET banned=1 WHERE raffle_id=? AND participant_id=? AND banned=0",
                (raffle_id, participant_id),
            )
        return cursor.rowcount > 0

    def on_screen(self) -> str | None:
        row = self.db.execute("SELECT value FROM metadata WHERE key='on_screen'").fetchone()
        return row[0] if row and row[0] else None

    def set_screen(self, raffle_id: str | None) -> None:
        with self.db:
            self._set_screen(raffle_id)

    def _set_screen(self, raffle_id: str | None) -> None:
        self.db.execute(
            "INSERT INTO metadata VALUES('on_screen',?) ON CONFLICT(key) "
            "DO UPDATE SET value=excluded.value",
            (raffle_id or "",),
        )

    def claim_message(self, key: str, now: int) -> bool:
        with self.db:
            self.db.execute(
                "DELETE FROM received_messages WHERE received_at < ?", (now - 86400000,)
            )
            cursor = self.db.execute(
                "INSERT OR IGNORE INTO received_messages VALUES(?,?)",
                (key, now),
            )
        return cursor.rowcount > 0
