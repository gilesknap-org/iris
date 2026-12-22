"""Exact local command lookup. Call only after speech and context checks.

Supply the complete set of eligible, fixed built-in commands as command -> intent.
An intent identifies a specific action including its arguments. The canonical
command records the original wording. Only register trusted equivalent wording.
This store cannot judge semantic equivalence or grant execution permission.
"""

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field, replace
from pathlib import Path

PACK = Path(__file__).with_name("knowledge.db")
PERSONAL = Path.home() / ".local/share/iris/navigation.db"


@dataclass(frozen=True)
class Match:
    intent: str
    command: str
    # None selects the built-in handler. Route steps are for this lookup only.
    steps: list | None = None

    binding: str = field(default="", compare=False)

    personal: bool = field(default=False, compare=False)

    @property
    def demonstrated(self):
        return (self.personal and bool(self.steps) and isinstance(self.steps[-1], list)
                and self.steps[-1][2:3] == [self.intent])

    @property
    def meaning(self):
        return self.intent, self.steps is None


class Conflict(ValueError):
    """A phrase has conflicting meanings. Stop and clarify."""


def _words(text):
    words = " ".join(text.lower().split())
    if not words:
        raise ValueError("Empty command")
    return words


def _routes(where, params):
    for path in (PERSONAL, PACK):
        if path.exists():
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise ValueError("Unsupported navigation database")
                for row in db.execute(
                    "SELECT command, intent, steps, enabled FROM routes WHERE " + where, params
                ):
                    yield (*row, path == PERSONAL)


def _local_routes(origin, application):
    routes = {}
    for command, intent, steps, enabled, personal in _routes(
        "origin=? AND application=?", (origin, application)
    ):
        # A personal row shadows the pack even when disabled.
        routes.setdefault(command, (intent, steps, personal) if enabled else None)
    return routes


def fingerprint(phrase, alias):
    return hashlib.sha256(json.dumps([phrase, *alias]).encode()).hexdigest()


class Vocabulary:
    def __init__(self, path: Path, builtins: dict[str, str], *, read_only=False, wording_route=None):
        self.wording_route = wording_route
        self.read_only = read_only
        self.path = path.resolve()
        if self.path in (PERSONAL.resolve(), PACK.resolve()):
            raise ValueError("Use a separate vocabulary database")
        self.builtins = {}
        for phrase, intent in builtins.items():
            command = _words(phrase)
            if self.builtins.setdefault(command, intent) != intent:
                raise Conflict("Ambiguous built-in")
        if read_only:
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise ValueError("Unsupported vocabulary database")
            if not version and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
                db.execute("""
                    CREATE TABLE aliases (
                        phrase TEXT PRIMARY KEY, command TEXT NOT NULL,
                        intent TEXT NOT NULL, builtin INTEGER NOT NULL
                    ) WITHOUT ROWID
                """)
            # The original unversioned store has the same four columns.
            self._check_columns(db)
            if not version:
                db.execute("PRAGMA user_version = 1")

    @staticmethod
    def _check_columns(db):
        columns = [row[1] for row in db.execute("PRAGMA table_info(aliases)")]
        if columns != ["phrase", "command", "intent", "builtin"]:
            raise ValueError("Invalid vocabulary database")

    def _direct(self, command, routes):
        route = routes.get(command)
        if command in self.builtins:
            if route:
                raise Conflict("Both a built-in and a route match")
            return Match(self.builtins[command], command)
        if route:
            intent, encoded, personal = route
            steps = json.loads(encoded)
            if not isinstance(steps, list):
                raise ValueError("Invalid route steps")
            return Match(intent, command, steps, personal=personal)
        return None

    def learn(self, phrase, command, *, origin, application):
        """Bind wording to an existing direct match, never another alias."""
        if self.read_only:
            raise ValueError("Read-only vocabulary")
        phrase, command = _words(phrase), _words(command)
        if phrase == command:
            raise Conflict("An alias cannot point to itself")
        routes = _local_routes(origin, application)
        target = self._direct(command, routes)
        if target is None:
            raise ValueError("No direct implementation here")
        meaning = target.meaning
        with closing(sqlite3.connect(self.path)) as db, db:
            existing = self._alias(db, phrase)
            if existing and existing[1:] != meaning:
                raise Conflict("Phrase already has another meaning")
            binding = (command, *meaning)
            current = self._resolve(phrase, existing or binding, routes)
            if not current or current.meaning != meaning:
                raise Conflict("Phrase unavailable or has another meaning")
            if existing or phrase in self.builtins:
                return
            self._check_route_conflicts(phrase, meaning)
            db.execute("INSERT OR IGNORE INTO aliases VALUES (?, ?, ?, ?)",
                       (phrase, *binding))
            if self._alias(db, phrase)[1:] != meaning:
                raise Conflict("Phrase already has another meaning")

    @staticmethod
    def _alias(db, phrase):
        return db.execute(
            "SELECT command, intent, builtin FROM aliases WHERE phrase=?", (phrase,)
        ).fetchone()

    @staticmethod
    def _check_route_conflicts(phrase, meaning):
        for _, intent, _, enabled, _ in _routes("command=?", (phrase,)):
            if not enabled or (intent, False) != meaning:
                raise Conflict("Phrase already names a route")

    def _read_alias(self, phrase):
        if not self.path.exists():
            return None
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                     timeout=0)) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise ValueError("Unsupported vocabulary database")
            self._check_columns(db)
            return self._alias(db, phrase)

    def resolve(self, phrase, *, origin, application, alias_only=False):
        """Return a local implementation. Optionally require a stored alias."""
        phrase = _words(phrase)
        try:
            alias = self._read_alias(phrase)
        except (sqlite3.Error, ValueError):
            # Native replay can still use exact routes without the optional store.
            if not self.read_only:
                raise
            alias = None
        routes = _local_routes(origin, application)
        if alias_only and not alias:
            return None
        match = self._resolve(phrase, alias, routes, alias_only=alias_only)
        if alias and match and match.command != phrase:
            return replace(match, binding=fingerprint(phrase, alias))
        return match

    def remove_binding(self, phrase, binding):
        """Delete only the alias actually used, even across a local route override."""
        if self.read_only:
            raise ValueError("Read-only vocabulary")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            alias = self._alias(db, phrase)
            if not alias or fingerprint(phrase, alias) != binding:
                return False
            db.execute("DELETE FROM aliases WHERE phrase=?", (phrase,))
            return True

    def available(self, phrase, *, origin, application):
        """A disabled route or unavailable known alias is not new wording."""
        routes = _local_routes(origin, application)
        if phrase in routes or phrase in self.builtins or self._read_alias(phrase):
            return []
        return [*self.builtins, *(name for name, route in routes.items() if route
                                 and (not self.wording_route or self.wording_route(name, route[0])))]

    def prospective(self, phrase, command, *, origin, application):
        """Apply replay conflict rules before executing a selected command."""
        routes = _local_routes(origin, application)
        if self._read_alias(phrase) or phrase in routes or phrase in self.builtins:
            raise Conflict("Phrase already reserved")
        target = self._direct(command, routes)
        if target and (target.steps is None or not self.wording_route
                       or self.wording_route(command, target.intent)):
            self._check_route_conflicts(phrase, target.meaning)
            return self._resolve(phrase, (command, *target.meaning), routes)

    def _resolve(self, phrase, alias, routes, *, alias_only=False):
        direct = self._direct(phrase, routes)
        if alias is None:
            return direct
        command, intent, builtin = alias
        target = self._direct(command, routes)
        disabled = not target and command in routes
        # The user explicitly taught this exact phrase here. It owns no
        # shared binding, even if the same words mean something elsewhere.
        if (direct and direct.demonstrated and not builtin and command not in self.builtins
                and self.wording_route and self.wording_route(command, intent)):
            return direct
        # A personal repair can now lead to a differently named view. Keep
        # that route exact-only. The alias still names its original intent.
        if (target and not builtin and target.demonstrated and target.intent != intent
                and self.wording_route and self.wording_route(command, intent)):
            if direct and direct.meaning != alias[1:]:
                raise Conflict("Learned phrase conflicts with a direct command")
            target = None
        if alias_only and target and target.meaning != alias[1:]:
            raise Conflict("Invalid alias binding")
        if alias_only and builtin and not target:
            raise Conflict("Missing built-in")
        if disabled or (not direct and phrase in routes):
            return None
        if builtin:
            if target and target.meaning != alias[1:]:
                raise Conflict("Command meaning changed")
            if not target:
                for name, action in self.builtins.items():
                    if action == intent:
                        target = self._direct(name, routes)
                        break
            if direct and (target or direct.steps is None) and direct.meaning != alias[1:]:
                raise Conflict("Learned phrase conflicts with a direct command")
            return direct or target

        if target and target.steps is None:
            raise Conflict("Command meaning changed")
        if direct and direct.meaning == alias[1:]:
            return direct

        # A repaired personal route supersedes other wording from the pack.
        candidates = {name: route for name, route in routes.items()
                      if route and route[0] == intent
                      and (not self.wording_route or self.wording_route(name, intent))}
        personal = [name for name, route in candidates.items() if route[2]]
        names = personal or list(candidates)
        if not names:
            if target or (direct and direct.steps is None):
                raise Conflict("Command meaning changed")
            return direct
        if direct:
            raise Conflict("Learned phrase conflicts with a direct command")
        selected = self._direct(command if command in names else names[0], routes)
        for name in names:
            if name != selected.command and self._direct(name, routes).steps != selected.steps:
                raise Conflict("Multiple implementations for this intent")
        return selected
