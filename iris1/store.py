"""Local settings and bounded diagnostic history. Learned commands store only phrases and control descriptors."""

import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from routing import normalize


def spoken(text):
    words = normalize(text).split()
    return re.sub(r"\b(\w) (?=\w\b)", r"\1", " ".join(w for w in words if w != "dot"))


def binding(phrase, steps, proposal):
    prefix = proposal.get("prefix", "")
    values = proposal.get("values", [])
    if not prefix or not phrase.startswith(prefix + " ") or len(values) != len(steps):
        return None
    value = spoken(phrase[len(prefix) + 1 :])
    if not value or not any(values):
        return None
    for step, part in zip(steps, values):
        if not isinstance(part, str) or (
            part
            and (
                step["role"] == "searchbox"
                or step["label"].count(part) != 1
                or spoken(part) != value
            )
        ):
            return None
    return prefix


# Only the fixed words of an addressed navigation command may vary.
NUMBER_WORD = re.compile(
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|"
    r"(?:hundred|thousand|million|billion|trillion)(?:th)?|[a-z]+(?:teenth|tieth)|"
    r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth"
)


def same_navigation(saved, heard):
    if not saved or len(saved) != len(heard):
        return False
    if not any(
        saved[0] in (verb, verb + "ed") and heard[0] in (verb, verb + "ed")
        for verb in ("open", "show")
    ):
        return False
    for a, b in zip(saved[1:], heard[1:]):
        if a == b:
            continue
        stem, other = sorted((a, b), key=len)
        if (
            len(stem) < 3
            or not stem.isalpha()
            or NUMBER_WORD.fullmatch(stem)
            or other != stem + "s"
        ):
            return False
    return True


def substitute(raw, value):
    steps = json.loads(raw)
    for step in steps:
        if step.get("query"):
            step["query"] = value
        if part := step.get("variable"):
            step["argument"] = spoken(step["label"].replace(part, value))
    return steps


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
            CREATE TABLE IF NOT EXISTS patterns(scope TEXT, prefix TEXT, phrase TEXT NOT NULL,
                                               PRIMARY KEY(scope,prefix));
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

    def learn(self, scope, phrase, steps, prefix=None):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO routes VALUES (?,?,?)",
                (scope, phrase, json.dumps(steps)),
            )

            self.db.execute(
                "DELETE FROM patterns WHERE scope=? AND phrase=?", (scope, phrase)
            )
            if prefix:
                self.db.execute(
                    "INSERT OR REPLACE INTO patterns VALUES (?,?,?)",
                    (scope, prefix, phrase),
                )

    def steps(self, scope, phrase):
        row = self.db.execute(
            "SELECT steps FROM routes WHERE scope=? AND phrase=?", (scope, phrase)
        ).fetchone()
        if row:
            return json.loads(row[0])
        for prefix, raw in self.db.execute(
            """SELECT prefix, steps FROM patterns JOIN routes USING(scope,phrase)
               WHERE scope=? ORDER BY length(prefix) DESC""",
            (scope,),
        ):
            if phrase.startswith(prefix + " "):
                return substitute(raw, phrase[len(prefix) + 1 :])

    def navigation_variant(self, scope, phrase):
        """After an exact miss, require one route, counting templates only once."""
        words = phrase.split()
        match = None
        for stored, prefix, raw in self.db.execute(
            """SELECT phrase, prefix, steps FROM routes LEFT JOIN patterns USING(scope,phrase)
               WHERE scope=?""",
            (scope,),
        ):
            fixed = (prefix or stored).split()
            n = len(fixed)
            if (prefix and len(words) <= n) or (not prefix and len(words) != n):
                continue
            if not same_navigation(fixed, words[:n]):
                continue
            if match is not None:
                return None
            match = substitute(raw, " ".join(words[n:])) if prefix else json.loads(raw)
            # A superseded template survives only as an exact literal.
            if any(
                step.get("role") == "searchbox" or (not prefix and step.get("variable"))
                for step in match
            ):
                return None
        return match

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
