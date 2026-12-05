"""同步事务在服务线程执行；事务内不调用网络或 await。"""

import sqlite3
from pathlib import Path

from linjie_stage.interaction.models import Entrant, Raffle
from linjie_stage.interaction.voting_models import Poll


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
            CREATE TABLE IF NOT EXISTS polls (
                id TEXT PRIMARY KEY, document TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS poll_ballots (
                poll_id TEXT REFERENCES polls(id) ON DELETE CASCADE,
                participant_id TEXT NOT NULL, code TEXT NOT NULL,
                PRIMARY KEY(poll_id, participant_id, code)
            );
        """)

    def activate_group(self, bot: str, group: str, expires: int):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO active_group VALUES(1,?,?,?)", (bot, group, expires)
            )

    def polls(self) -> list[Poll]:
        return [Poll.model_validate_json(row[0], context={"legacy_poll": True}) for row in
                self.db.execute("SELECT document FROM polls ORDER BY rowid DESC")]

    def poll(self, poll_id: str) -> Poll | None:
        row = self.db.execute("SELECT document FROM polls WHERE id=?", (poll_id,)).fetchone()
        return Poll.model_validate_json(row[0], context={"legacy_poll": True}) if row else None

    def save_poll(self, poll: Poll, *, reset: bool = False, screen: bool | None = None):
        with self.db:
            self.db.execute(
                "INSERT INTO polls VALUES(?,?) ON CONFLICT(id) DO UPDATE "
                "SET document=excluded.document", (poll.id, poll.model_dump_json()))
            if reset:
                self.db.execute("DELETE FROM poll_ballots WHERE poll_id=?", (poll.id,))
            if screen is True:
                self.db.execute("INSERT OR REPLACE INTO metadata VALUES('poll_on_screen',?)",
                                (poll.id,))
            elif screen is False:
                self.db.execute("DELETE FROM metadata WHERE key='poll_on_screen' AND value=?",
                                (poll.id,))

    def poll_screen(self) -> str | None:
        row = self.db.execute("SELECT value FROM metadata WHERE key='poll_on_screen'").fetchone()
        return row[0] if row else None

    def delete_poll(self, poll_id: str):
        with self.db:
            self.db.execute("DELETE FROM polls WHERE id=?", (poll_id,))
            self.db.execute("DELETE FROM metadata WHERE key='poll_on_screen' AND value=?",
                            (poll_id,))

    def clear_polls(self):
        with self.db:
            self.db.execute("DELETE FROM polls")
            self.db.execute("DELETE FROM metadata WHERE key='poll_on_screen'")

    def migrate_poll_numbering(self, poll: Poll, mapping: dict[str, str] | None = None):
        """Preserve choices when upgrading a legacy numbering scheme."""
        with self.db:
            if mapping is None and poll.settings.numbering == "number":
                mapping = {str(i): str(i + 1) for i in range(len(poll.settings.options))}
            if mapping:
                ballots = self.db.execute(
                    "SELECT participant_id, code FROM poll_ballots WHERE poll_id=? ORDER BY rowid",
                    (poll.id,)).fetchall()
                self.db.execute("DELETE FROM poll_ballots WHERE poll_id=?", (poll.id,))
                self.db.executemany("INSERT INTO poll_ballots VALUES(?,?,?)", [
                    (poll.id, participant, mapping[code])
                    for participant, code in ballots])
            poll.numbering_version = 2
            self.db.execute("UPDATE polls SET document=? WHERE id=?",
                            (poll.model_dump_json(), poll.id))

    def ballot(self, poll_id: str, participant: str) -> set[str]:
        return set(self.ordered_ballot(poll_id, participant))

    def ordered_ballot(self, poll_id: str, participant: str) -> list[str]:
        return [row[0] for row in self.db.execute(
            "SELECT code FROM poll_ballots WHERE poll_id=? AND participant_id=? ORDER BY rowid",
            (poll_id, participant))]

    def set_ballot(self, poll_id: str, participant: str, codes: list[str] | set[str]):
        ordered = sorted(codes) if isinstance(codes, set) else list(dict.fromkeys(codes))
        with self.db:
            self.db.execute("DELETE FROM poll_ballots WHERE poll_id=? AND participant_id=?",
                            (poll_id, participant))
            self.db.executemany("INSERT INTO poll_ballots VALUES(?,?,?)",
                                [(poll_id, participant, code) for code in ordered])

    def poll_counts(self, poll_id: str) -> tuple[dict, int]:
        counts = dict(self.db.execute(
            "SELECT code, COUNT(*) FROM poll_ballots WHERE poll_id=? GROUP BY code", (poll_id,)))
        people = self.db.execute(
            "SELECT COUNT(DISTINCT participant_id) FROM poll_ballots WHERE poll_id=?",
            (poll_id,)).fetchone()[0]
        return counts, people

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
