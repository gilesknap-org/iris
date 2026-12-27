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


def number_prefix(label, part, digits):
    # The proposed fragment may include a leading # or the following title.
    if not digits or not part.removeprefix("#").startswith(digits):
        return None
    before = "#" if part.startswith("#") else r"(?<!\w)"
    matches = list(re.finditer(before + "(" + digits + r")(?=$|[\s:–—-])", label))
    if len(matches) == 1 and label.startswith(part, matches[0].start()):
        return label[: matches[0].start(1)]
    return None


def binding(phrase, steps, proposal):
    prefix = proposal.get("prefix", "")
    values = proposal.get("values", [])
    if not prefix or not phrase.startswith(prefix + " ") or len(values) != len(steps):
        return None
    argument = phrase[len(prefix) + 1 :]
    value = spoken(argument)
    digits = number_argument(argument)
    if not value or not any(values):
        return None
    for step, part in zip(steps, values):
        if not isinstance(part, str):
            return None
        if not part:
            continue
        label = step["label"]
        if step["role"] == "searchbox" or part not in label:
            return None
        if number_prefix(label, part, digits) is not None:
            continue
        if (
            re.fullmatch(r"#?[0-9]+", part)
            or label.count(part) != 1
            or spoken(part) != value
        ):
            return None
    return prefix


# Only the fixed words of an addressed navigation command may vary.
NUMBER_WORD = re.compile(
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
            or stem in SMALL
            or stem in TENS
            or NUMBER_WORD.fullmatch(stem)
            or other != stem + "s"
        ):
            return False
    return True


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
                ('*', 'console', 'cancel'),
                ('*', 'bach', 'back'),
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

    def commands(self, scope):
        """Keep the full route key local. Only name and slot are for display."""
        for phrase, prefix, raw in self.db.execute(
            """SELECT phrase, prefix, steps FROM routes LEFT JOIN patterns USING(scope,phrase)
               WHERE scope=? ORDER BY coalesce(prefix, phrase), phrase""",
            (scope,),
        ):
            steps = json.loads(raw)
            # A replaced template retains its original exact route for replay.
            if not prefix and any("variable" in step for step in steps):
                continue
            slot = ""
            if prefix:
                numbered = any("numberPrefix" in step for step in steps)
                slot = "number" if numbered else "value"
            yield prefix or phrase, slot, phrase

    def edit_command(self, scope, command, name):
        old, slot, phrase = command
        with self.db:
            if name is None:
                self.db.execute(
                    "DELETE FROM patterns WHERE scope=? AND phrase=?", (scope, phrase)
                )
                self.db.execute(
                    "DELETE FROM routes WHERE scope=? AND phrase=?", (scope, phrase)
                )
                return "Forgotten."
            key = name + phrase[len(old) :]
            if (
                any(other == name for other, _, _ in self.commands(scope))
                or self.db.execute(
                    "SELECT 1 FROM routes WHERE scope=? AND phrase=?", (scope, key)
                ).fetchone()
            ):
                return "Already in use. Try another phrase."
            self.db.execute(
                "UPDATE routes SET phrase=? WHERE scope=? AND phrase=?",
                (key, scope, phrase),
            )
            if slot:
                self.db.execute(
                    "UPDATE patterns SET prefix=?, phrase=? WHERE scope=? AND phrase=?",
                    (name, key, scope, phrase),
                )
            return "Renamed."

    def steps(self, scope, phrase):
        row = self.db.execute(
            """SELECT steps, prefix FROM routes LEFT JOIN patterns USING(scope,phrase)
               WHERE scope=? AND phrase=?""",
            (scope, phrase),
        ).fetchone()
        if row:
            raw, prefix = row
            steps = json.loads(raw)
            if prefix and any("numberPrefix" in step for step in steps):
                return substitute(raw, phrase[len(prefix) + 1 :])
            return steps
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
