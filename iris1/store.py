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


SMALL = {
    word: n
    for n, word in enumerate(
        (
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        )
    )
}
TENS = {
    word: n * 10
    for n, word in enumerate(
        ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"),
        2,
    )
}


def number_argument(value):
    """Parse an entire identifier, never a substring of a filename or phrase."""
    words = value.split()
    if not words:
        return None
    if re.fullmatch(r"[0-9]+|[0-9](?: [0-9])+", value):
        return value.replace(" ", "")
    if all(SMALL.get(w, 10) < 10 for w in words):
        return "".join(str(SMALL[w]) for w in words)
    hundreds = 0
    if len(words) > 1 and 1 <= SMALL.get(words[0], 0) <= 9:
        hundreds = SMALL[words[0]] * 100
        if words[1] == "hundred":
            words = words[2:]
            if not words:
                return str(hundreds)
            if words[0] == "and":
                words = words[1:]
        else:
            # "one fifty" and "one fifty three"
            words = words[1:]
    if len(words) == 1 and words[0] in SMALL:
        return str(hundreds + SMALL[words[0]])
    if words and words[0] in TENS:
        if len(words) == 1:
            return str(hundreds + TENS[words[0]])
        if len(words) == 2 and 1 <= SMALL.get(words[1], 0) <= 9:
            return str(hundreds + TENS[words[0]] + SMALL[words[1]])
    return None


def substitute(raw, value):
    steps = json.loads(raw)
    if any("numberPrefix" in step for step in steps):
        value = number_argument(value)
        if value is None:
            return []
    for step in steps:
        if step.get("query"):
            step["query"] = value
        if "numberPrefix" in step:
            step["argument"] = value
        elif part := step.get("variable"):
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
            INSERT OR IGNORE INTO aliases VALUES
                ('*', 'counsel', 'cancel'), ('*', 'council', 'cancel'),
                ('*', 'clothes', 'close'),
                ('*', 'clays', 'close'),
                ('*', 'clause', 'close'),
                ('scroll', 'oh', 'up'),
                ('scroll', 'dale', 'down'),
                ('scroll', 'page now', 'page down'),
                ('*', 'mm', ''), ('*', 'err', ''), ('*', 'er', ''),
                ('scroll', 'uh', 'up'), ('scroll', 'town', 'down'),
                ('scroll', 'page town', 'page down'),
                ('scroll', 'left pain', 'left pane'),
                ('scroll', 'middle pain', 'middle pane'),
                ('scroll', 'right pain', 'right pane'),
                ('filler', 'uh', ''), ('filler', 'um', ''), ('filler', 'umm', ''),
                ('filler', 'mmm', ''), ('filler', 'hmm', '');
        """)
        self.corrections = {
            normalize(phrase): normalize(command)
            for phrase, command in self.db.execute(
                "SELECT phrase, command FROM aliases WHERE scope='*'"
            )
        }

        self.fillers = set()
        for (phrase,) in self.db.execute(
            "SELECT phrase FROM aliases WHERE scope='filler' AND command=''"
        ):
            word = normalize(phrase)
            if self.corrections.setdefault(word, "") == "":
                self.fillers.add(word)

    def clean_prose(self, text):
        endings = (".", "!", "?")
        kept = []
        tokens = text.split()
        for token in tokens:
            word = token.rstrip(",.!?;:")
            if word.casefold() not in self.fillers:
                kept.append(token)
            elif kept and token.endswith(endings) and not kept[-1].endswith(endings):
                kept[-1] = kept[-1].rstrip(",;:") + token[-1]
        return text if len(kept) == len(tokens) else " ".join(kept)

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
