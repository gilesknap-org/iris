"""Exact local command lookup. Call only after speech and context checks.

Supply the complete set of eligible, fixed built-in commands as command -> intent.
An intent identifies a specific action including its arguments. The canonical
command selects its implementation. Only register trusted equivalent wording.
This store cannot judge semantic equivalence or grant execution permission.
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import navigation


@dataclass(frozen=True)
class Match:
    intent: str
    command: str
    # None selects the built-in handler. Route steps are for this lookup only.
    steps: list | None = None


class Conflict(ValueError):
    """A phrase has conflicting meanings. Stop and clarify."""


def _words(text):
    words = " ".join(text.lower().split())
    if not words:
        raise ValueError("Empty command")
    return words


def _reserved_route(command):
    # Shared wording must not shadow even a disabled or out-of-scope RC7 key.
    for path in (navigation.PERSONAL, navigation.PACK):
        if path.exists():
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise ValueError("Unsupported navigation database")
                if db.execute("SELECT 1 FROM routes WHERE command=? LIMIT 1",
                              (command,)).fetchone():
                    return True
    return False


class Vocabulary:
    def __init__(self, path: Path, builtins: dict[str, str]):
        self.path = path.resolve()
        if self.path in (navigation.PERSONAL.resolve(), navigation.PACK.resolve()):
            raise ValueError("Use a separate vocabulary database")
        self.builtins = {}
        for phrase, intent in builtins.items():
            command = _words(phrase)
            if self.builtins.setdefault(command, intent) != intent:
                raise Conflict("Ambiguous built-in")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS aliases (
                    phrase TEXT PRIMARY KEY, command TEXT NOT NULL,
                    intent TEXT NOT NULL, builtin INTEGER NOT NULL
                ) WITHOUT ROWID
            """)

    def _direct(self, command, origin, application):
        route = navigation.request(dict(command=command, origin=origin,
                                        application=application))
        if command in self.builtins:
            if route:
                raise Conflict("Both a built-in and a route match")
            return Match(self.builtins[command], command)
        if route:
            if not isinstance(route["steps"], list):
                raise ValueError("Invalid route steps")
            return Match(route["intent"], command, route["steps"])
        return None

    def learn(self, phrase, command, *, origin, application):
        """Bind wording to an existing direct match, never another alias."""
        phrase, command = _words(phrase), _words(command)
        if phrase in self.builtins or _reserved_route(phrase):
            raise Conflict("Phrase already names a command")
        target = self._direct(command, origin, application)
        if target is None:
            raise ValueError("No direct implementation here")
        with closing(sqlite3.connect(self.path)) as db, db:
            try:
                db.execute("INSERT INTO aliases VALUES (?, ?, ?, ?)",
                           (phrase, command, target.intent, target.steps is None))
            except sqlite3.IntegrityError as error:
                raise Conflict("Phrase already learned") from error

    def resolve(self, phrase, *, origin, application):
        """Return a current local implementation, or None if unavailable."""
        phrase = _words(phrase)
        with closing(sqlite3.connect(self.path)) as db:
            alias = db.execute(
                "SELECT command, intent, builtin FROM aliases WHERE phrase=?", (phrase,)
            ).fetchone()
        if alias is None:
            return self._direct(phrase, origin, application)
        if phrase in self.builtins or _reserved_route(phrase):
            raise Conflict("Learned phrase now names a direct command")
        command, intent, builtin = alias
        target = self._direct(command, origin, application)
        if target and (target.intent != intent or (target.steps is None) != builtin):
            raise Conflict("Command meaning changed")
        return target
