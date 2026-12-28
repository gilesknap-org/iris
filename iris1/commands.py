"""Site-local learned commands. Callers own privacy, confirmation and execution."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from routing import normalize, route
from store import substitute

_SLOT = re.compile(r"\{([a-z_][a-z_0-9]*)\}")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _name(value):
    if not _text(value):
        raise ValueError("Missing command name")
    return " ".join(value.lower().split())


def _slots(text):
    if re.search(r"[{}]", _SLOT.sub("", text)):
        raise ValueError("Invalid placeholder")
    return _SLOT.findall(text)


def _validate_name(name, parameters):
    slots = _slots(name)
    if (
        not isinstance(parameters, list)
        or not all(_text(p) for p in parameters)
        or sorted(slots) != sorted(parameters)
        or len(set(slots)) != len(slots)
        or "}{" in name
        or not _SLOT.sub("", name).strip()
    ):
        raise ValueError("Use each parameter once, with fixed command wording")
    # Check the same router used at replay. A key slot must not claim shortcuts.
    sample = normalize(_SLOT.sub("a", name))
    if sample == "remember that" or route("iris " + sample, True).state != "boundary":
        raise ValueError("Choose a name outside built-in voice commands")


def _validate_steps(steps, parameters, *, legacy=False):
    if not isinstance(steps, list) or not steps:
        raise ValueError("Missing steps")
    used = set()
    for step in steps:
        if (
            not isinstance(step, dict)
            or not _text(step.get("role"))
            or not _text(step.get("label"))
        ):
            raise ValueError("Expected a stable role and label")
        context = step.get("context", [])
        if not isinstance(context, list) or not all(
            isinstance(s, str) for s in context
        ):
            raise ValueError("Invalid control context")
        if "phase" in step and step["phase"] not in ("pointerdown", "mousedown"):
            raise ValueError("Invalid event phase")
        if not legacy and step["role"] == "searchbox" and "query" not in step:
            raise ValueError("Missing search query")
        if "query" in step and (
            not _text(step["query"]) or step["role"] != "searchbox"
        ):
            raise ValueError("Invalid search query")
        allowed = {"role", "label", "context", "phase", "query"}
        if legacy:
            allowed.update(("variable", "numberPrefix"))
        if step.keys() - allowed:
            raise ValueError("Unsupported control descriptor")
        if legacy:
            if "variable" in step and not _text(step["variable"]):
                raise ValueError("Invalid legacy variable")
            if "numberPrefix" in step and not isinstance(step["numberPrefix"], str):
                raise ValueError("Invalid numeric binding")
            continue
        if _slots(step["role"]):
            raise ValueError("Unsupported control descriptor")
        for value in (step["label"], step.get("query", ""), *context):
            used.update(_slots(value))
    if not legacy and used != set(parameters):
        raise ValueError("Steps must use the declared parameters")


def _matches(name, phrase):
    """Compare leftmost and rightmost splits. Different splits mean ambiguity."""
    parts = _SLOT.split(name)
    literals = parts[::2]
    slots = parts[1::2]

    def split(text, words):
        if not text.lower().startswith(words[0]) or not text.lower().endswith(
            words[-1]
        ):
            return
        start = len(words[0])
        end = len(text) - len(words[-1])
        values = []
        for word in words[1:-1]:
            # Each argument must contain at least one non-space character.
            first = re.search(r"\S", text[start:end])
            if not first:
                return
            separator = re.compile(re.escape(word), re.I).search(
                text, start + first.end(), end
            )
            if not separator:
                return
            values.append(text[start : separator.start()])
            start = separator.end()
        if text[start:end].strip():
            return [*values, text[start:end]]

    left = split(phrase, literals)
    if left:
        yield dict(zip(slots, left))
        right = split(phrase[::-1], [w[::-1] for w in reversed(literals)])
        if right and left != [v[::-1] for v in reversed(right)]:
            yield None


def _bind(definition, arguments, sample):
    parameters = definition["parameters"]
    if (
        not isinstance(arguments, dict)
        or arguments.keys() != set(parameters)
        or not all(_text(v) for v in arguments.values())
    ):
        return None
    steps = definition["steps"]
    if sample is not None:
        # .183 uses the original (case-sensitive) label for the training phrase,
        # except numeric routes, which always identify by number.
        value = arguments[parameters[0]]
        if value != sample or any("numberPrefix" in step for step in steps):
            steps = substitute(json.dumps(steps), value)
            if not steps:
                return None
    elif parameters:

        def fill(text):
            return _SLOT.sub(lambda match: arguments[match[1]], text)

        for step in steps:
            # .183 replay must not skip a bound selection or relax its context.
            for value in (step["label"], *step.get("context", [])):
                if _SLOT.search(value):
                    step["variable"] = value
                    break
            step["label"] = fill(step["label"])
            if "query" in step:
                step["query"] = fill(step["query"])
            if "context" in step:
                step["context"] = [fill(s) for s in step["context"]]
    return dict(definition, arguments=arguments, steps=steps)


class Commands:
    """Persist ordered .183 control descriptors, scoped by site.

    Names contain fixed wording and unique {parameter} slots. Step labels,
    queries and context strings may reuse any slot. Imported routes retain
    their original descriptors and use Store's legacy binding conventions.
    """

    def __init__(self, db):
        self.db = db
        db.execute("""
            CREATE TABLE IF NOT EXISTS commands(
                scope TEXT NOT NULL, name TEXT NOT NULL, parameters TEXT NOT NULL,
                steps TEXT NOT NULL, sample TEXT, PRIMARY KEY(scope,name))
        """)

    def list_commands(self, scope):
        return [
            dict(name=name, parameters=json.loads(parameters))
            for name, parameters in self.db.execute(
                "SELECT name, parameters FROM commands WHERE scope=? ORDER BY name",
                (scope,),
            )
        ]

    def _definitions(self, scope, name=None):
        sql = "SELECT name,parameters,steps,sample FROM commands WHERE scope=?"
        args = (scope,)
        if name is not None:
            sql += " AND name=?"
            args += (name,)
        for key, parameters, steps, sample in self.db.execute(sql, args):
            yield (
                dict(
                    name=key, parameters=json.loads(parameters), steps=json.loads(steps)
                ),
                sample,
            )

    def get_command(self, scope, name):
        return next(self._definitions(scope, _name(name)), (None, None))[0]

    def remember(self, scope, name, parameters, steps):
        """Create or replace a definition after the caller has obtained consent."""
        if not _text(scope):
            raise ValueError("Missing site")
        name = _name(name)
        _validate_name(name, parameters)
        _validate_steps(steps, parameters)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO commands VALUES (?,?,?,?,NULL)",
                (scope, name, json.dumps(parameters), json.dumps(steps)),
            )
        return dict(name=name, parameters=parameters, steps=steps)

    def rename_command(self, scope, name, new_name):
        definition = self.get_command(scope, name)
        if definition is None:
            return None
        new_name = _name(new_name)
        _validate_name(new_name, definition["parameters"])
        try:
            with self.db:
                self.db.execute(
                    "UPDATE commands SET name=? WHERE scope=? AND name=?",
                    (new_name, scope, definition["name"]),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("Command already exists") from error
        return dict(definition, name=new_name)

    def forget_command(self, scope, name):
        with self.db:
            return bool(
                self.db.execute(
                    "DELETE FROM commands WHERE scope=? AND name=?",
                    (scope, _name(name)),
                ).rowcount
            )

    def bind(self, scope, name, arguments):
        """Bind explicit tool arguments without interpreting them as speech."""
        for definition, sample in self._definitions(scope, _name(name)):
            return _bind(definition, arguments, sample)

    def resolve(self, scope, phrase):
        """Match prefix-stripped speech. Fixed names win over all templates."""
        if not _text(phrase):
            return None
        phrase = " ".join(phrase.split())
        matches = []
        originals = []
        for definition, sample in self._definitions(scope):
            name = definition["name"]
            if not definition["parameters"]:
                if name == phrase.lower():
                    return _bind(definition, {}, None)
                continue
            for arguments in _matches(name, phrase):
                if arguments is None:
                    matches.append(None)  # Another valid split of the same phrase.
                    continue
                bound = _bind(definition, arguments, sample)
                if bound:
                    if sample is not None and sample in arguments.values():
                        originals.append(bound)
                    else:
                        matches.append(bound)
        winners = originals or matches
        return winners[0] if len(winners) == 1 else None

    def import_183(self, path):
        """Explicit, additive import. Keep replaced templates as exact routes."""
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        added = 0
        with closing(sqlite3.connect(uri, uri=True)) as source, self.db:
            for scope, phrase, raw, prefix in source.execute("""
                SELECT scope, phrase, steps, prefix FROM routes
                LEFT JOIN patterns USING(scope,phrase)
            """):
                steps = json.loads(raw)
                _validate_steps(steps, [], legacy=True)
                parameters = []
                sample = None
                name = phrase
                if prefix:
                    if not phrase.startswith(prefix + " "):
                        raise ValueError("Invalid legacy prefix")
                    slot = (
                        "number" if any("numberPrefix" in s for s in steps) else "value"
                    )
                    parameters = [slot]
                    sample = phrase[len(prefix) + 1 :]
                    name = prefix + " {" + slot + "}"
                added += self.db.execute(
                    "INSERT OR IGNORE INTO commands VALUES (?,?,?,?,?)",
                    (scope, _name(name), json.dumps(parameters), raw, sample),
                ).rowcount
        return added
