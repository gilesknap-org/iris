"""One request per Chrome native messaging connection. No browsing history."""
import json
import os
import sqlite3
import struct
import sys
from contextlib import closing

import routing
import vocabulary

BUILTINS = {
    "next tab": "tab.next", "previous tab": "tab.previous",
    "scroll to top": "scroll.top", "scroll to bottom": "scroll.bottom",
    "scroll up": "scroll.up", "scroll down": "scroll.down",
}

SCHEMA = """
CREATE TABLE routes (
    origin TEXT NOT NULL, application TEXT NOT NULL, command TEXT NOT NULL,
    intent TEXT NOT NULL, steps TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (origin, application, command)
) WITHOUT ROWID;
PRAGMA user_version = 1;
"""


def write(db, origin, application, command, intent, steps):
    db.execute("INSERT OR REPLACE INTO routes VALUES (?,?,?,?,?,1)",
               (origin, application, command, intent, json.dumps(steps)))


def build():
    # Recreate from scratch for deterministic page allocation.
    temp = vocabulary.PACK.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    with closing(sqlite3.connect(temp)) as db, db:
        db.executescript(SCHEMA)
        for intent in ("files", "side chat", "linked items"):
            for command in ("open " + intent, "show " + intent):
                for app in ("T3 Code", ""):
                    write(db, "http://127.0.0.1:3773", app, command, intent, [
                        ["pane", "button", "toggle right panel"],
                        ["chooser", "button", "add panel surface"],
                        ["menu", "menuitem", intent],
                    ])
        write(db, "https://weather.test", "Observatory", "open forecast", "forecast", [
            ["pane", "button", "show tools drawer"],
            ["tab", "tab", "forecast"],
        ])
    temp.chmod(0o444)
    temp.replace(vocabulary.PACK)


# A correction is a site-specific demonstration for the original wording.
# Keep it out of semantic alias resolution.
def correction(db, key):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='corrections'").fetchone():
        return {}
    row = db.execute("SELECT intent, steps FROM corrections WHERE origin=? AND application=? AND command=?",
                     key).fetchone()
    if not row:
        return {}
    return dict(intent=row[0], steps=json.loads(row[1]), correction=vocabulary.fingerprint(key, row))


def wording_route(command, intent):
    # A demonstrated label may differ from the command. Keep that mapping
    # exact-only, including when another local command opens the same view.
    plan = routing.navigation_plan(command, local_on_learned_miss=False)
    return plan.get("lookupIntent") == intent


def request(msg):
    key = msg["origin"], msg["application"], msg["command"]
    if "save" in msg:
        vocabulary.PERSONAL.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(vocabulary.PERSONAL)) as db, db:
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                db.executescript(SCHEMA)
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported navigation database")
            if "correction" in msg:
                db.execute("BEGIN IMMEDIATE")
                if correction(db, key).get("correction", "") != msg["correction"]:
                    return {"saved": False}
                db.execute("""CREATE TABLE IF NOT EXISTS corrections (
                    origin TEXT, application TEXT, command TEXT, intent TEXT, steps TEXT,
                    PRIMARY KEY (origin, application, command)) WITHOUT ROWID""")
                db.execute("INSERT OR REPLACE INTO corrections VALUES (?,?,?,?,?)",
                           (*key, msg["intent"], json.dumps(msg["save"])))
            else:
                write(db, *key, msg["intent"], msg["save"])
        return {"saved": True}
    phrase = msg["command"]
    extra = msg.get("lookupPhrase", False)
    store = vocabulary.Vocabulary(vocabulary.PERSONAL.with_name("vocabulary.db"),
                                  BUILTINS, read_only=True, wording_route=wording_route)
    if "removeBinding" in msg:
        return {"removed": store.path.exists() and vocabulary.Vocabulary(
            store.path, BUILTINS).remove_binding(phrase, msg["removeBinding"])}
    if msg.get("correctable") and vocabulary.PERSONAL.exists():
        with closing(sqlite3.connect(vocabulary.PERSONAL.as_uri() + "?mode=ro", uri=True)) as db:
            saved = correction(db, key)
            if saved:
                return saved
    # Unknown wording can have a site-specific demonstration even without
    # a destination command. Keep normal conflict checks on alias lookup.
    correction_only = msg.get("correctionOnly")
    selected = msg.get("selected")
    try:
        if extra and selected:
            match = store.prospective(phrase, selected, origin=key[0], application=key[1])
        else:
            match = store.resolve(phrase, origin=key[0], application=key[1], alias_only=extra)
            if (extra and not match and not routing.navigation_plan(
                    phrase, local_on_learned_miss=False).get("lookupIntent")):
                direct = store.resolve(phrase, origin=key[0], application=key[1])
                if direct and direct.demonstrated and direct.command == phrase:
                    match = direct
    except vocabulary.Conflict:
        return {"conflict": True}
    if correction_only and not (match and match.command == phrase and match.demonstrated):
        return {}
    if not match:
        if extra and not selected and msg.get("checkPhrase"):
            commands = store.available(phrase, origin=key[0], application=key[1])
            # Existing wording without a local route keeps ordinary dispatch.
            if commands:
                return {"commands": commands}
        return {}
    if extra and not selected and match.command == phrase and match.demonstrated:
        return {"intent": match.intent, "steps": match.steps}
    if extra:
        plan = routing.navigation_plan(match.command, local_on_learned_miss=False)
        if match.steps is None:
            result = {"command": match.command, "builtin": plan}
        elif plan.get("lookupIntent") == match.intent and match.steps:
            result = {"command": match.command, "intent": match.intent, "steps": match.steps}
        else:
            return {"conflict": True}
        if selected:
            token = vocabulary.fingerprint(key, [result])
            if "verified" in msg:
                if msg["verified"] != token:
                    return {}
                vocabulary.Vocabulary(store.path, BUILTINS, wording_route=wording_route).learn(
                    phrase, match.command, origin=key[0], application=key[1])
                return {"binding": vocabulary.fingerprint(
                    phrase, (match.command, match.intent, int(match.steps is None)))}
            result["proposal"] = token
        elif msg.get("correctable"):
            result["binding"] = match.binding
        return result
    if match.steps is None:
        return {}
    result = {"intent": match.intent, "steps": match.steps}
    if match.command != msg["command"]:
        result["command"] = match.command
        if msg.get("correctable"):
            result["binding"] = match.binding
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["--build"]:
        build()
    else:
        os.umask(0o077)
        stream = sys.stdin.buffer
        size, = struct.unpack("=I", stream.read(4))
        if size > 4096:
            raise ValueError("Oversized request")
        data = json.dumps(request(json.loads(stream.read(size)))).encode()
        sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
