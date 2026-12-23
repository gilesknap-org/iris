"""Local settings and bounded diagnostic history. Learned commands store only phrases and control descriptors."""

import json
import os
import sqlite3
import tempfile
from pathlib import Path


class Store:
    def __init__(self, path):
        self.history = (
            None if path == ":memory:" else Path(path).with_name("turns.jsonl")
        )
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
            INSERT OR IGNORE INTO settings VALUES ('auto_send',0), ('screenshots',0);
            CREATE TABLE IF NOT EXISTS routes(scope TEXT, phrase TEXT, steps TEXT NOT NULL,
                                               PRIMARY KEY(scope,phrase));
            CREATE TABLE IF NOT EXISTS aliases(scope TEXT, phrase TEXT, command TEXT NOT NULL,
                                               PRIMARY KEY(scope,phrase));
        """)

    @property
    def auto_send(self):
        return bool(
            self.db.execute(
                "SELECT value FROM settings WHERE key='auto_send'"
            ).fetchone()[0]
        )

    @auto_send.setter
    def auto_send(self, enabled):
        with self.db:
            self.db.execute(
                "UPDATE settings SET value=? WHERE key='auto_send'", (int(enabled),)
            )

    def learn(self, scope, phrase, steps):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO routes VALUES (?,?,?)",
                (scope, phrase, json.dumps(steps)),
            )

    def steps(self, scope, phrase):
        row = self.db.execute(
            "SELECT steps FROM routes WHERE scope=? AND phrase=?", (scope, phrase)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def alias(self, scope, phrase):
        row = self.db.execute(
            "SELECT command FROM aliases WHERE scope=? AND phrase=?", (scope, phrase)
        ).fetchone()
        return row[0] if row else None

    def disabled(self, scope):
        return self.db.execute(
            "SELECT value FROM settings WHERE key=?", ("local:" + scope,)
        ).fetchone() == (1,)

    def disable(self, scope, enabled):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO settings VALUES (?,?)",
                ("local:" + scope, int(enabled)),
            )

    @property
    def screenshots(self):
        return self.db.execute(
            "SELECT value FROM settings WHERE key='screenshots'"
        ).fetchone() == (1,)

    @screenshots.setter
    def screenshots(self, enabled):
        with self.db:
            self.db.execute(
                "UPDATE settings SET value=? WHERE key='screenshots'", (int(enabled),)
            )

    def record(self, turn):
        if not self.history:
            return
        try:
            previous = (
                self.history.read_bytes().splitlines()[-49:]
                if self.history.exists()
                else []
            )
            with tempfile.NamedTemporaryFile(
                dir=self.history.parent, delete=False
            ) as out:
                out.write(b"\n".join([*previous, json.dumps(turn).encode()]) + b"\n")
            os.replace(out.name, self.history)
        except OSError:
            pass  # Logging must never interrupt speech.
