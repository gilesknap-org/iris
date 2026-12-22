"""One request per Chrome native messaging connection. No browsing history."""
import hashlib
import json
import os
import re
import sqlite3
import struct
import sys
from contextlib import closing

import routing
import synonyms
import vocabulary

BUILTINS = {
    "next tab": "tab.next", "previous tab": "tab.previous",
    "scroll up": "scroll.up", "scroll down": "scroll.down",
}
NAVIGATION_VERBS = ("open ", "show ", "switch to ")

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


def learn_wording(origin, application, command):
    phrases = synonyms.suggest(command)
    if not phrases:
        return
    store = vocabulary.Vocabulary(vocabulary.PERSONAL.with_name("vocabulary.db"), BUILTINS)
    for phrase in phrases:
        try:
            store.learn(phrase, command, origin=origin, application=application)
        except vocabulary.Conflict:
            continue


# A correction is a site-specific demonstration for the original wording.
# Keep it out of semantic alias resolution and automatic synonym generation.
def correction(db, key):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='corrections'").fetchone():
        return {}
    row = db.execute("SELECT intent, steps FROM corrections WHERE origin=? AND application=? AND command=?",
                     key).fetchone()
    if not row:
        return {}
    return dict(intent=row[0], steps=json.loads(row[1]), correction=vocabulary.fingerprint(key, row))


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
                                  BUILTINS, read_only=True)
    if "removeBinding" in msg:
        return {"removed": store.path.exists() and vocabulary.Vocabulary(
            store.path, BUILTINS).remove_binding(phrase, msg["removeBinding"])}
    if msg.get("correctable") and vocabulary.PERSONAL.exists():
        with closing(sqlite3.connect(vocabulary.PERSONAL.as_uri() + "?mode=ro", uri=True)) as db:
            saved = correction(db, key)
            if saved:
                return saved
    if msg.get("correctionOnly"):
        return {}
    proposed = False
    try:
        match = store.resolve(phrase, origin=msg["origin"], application=msg["application"],
                              validate_alias=synonyms.equivalent if extra else None)
        if not match and extra and msg.get("checkPhrase") and synonyms.candidate(phrase):
            match = store.prospective(phrase, origin=key[0], application=key[1],
                                      equivalent=synonyms.equivalent)
            proposed = True
    except vocabulary.Conflict:
        return {"conflict": True}
    if not match:
        return {}
    if extra:
        # A personal repair or another site can supply different wording.
        if not synonyms.equivalent(match.command, phrase):
            return {"conflict": True}
        plan = routing.navigation_plan(match.command, local_on_learned_miss=False)
        if match.steps is None:
            result = {"command": match.command, "builtin": plan}
        elif plan.get("lookupIntent") == match.intent and match.steps:
            result = {"command": match.command, "intent": match.intent, "steps": match.steps}
        else:
            return {"conflict": True}
        if proposed:
            # Re-resolve after execution. A changed route cannot inherit success.
            binding = hashlib.sha256(json.dumps([key, result]).encode()).hexdigest()
            if "verified" in msg:
                if msg["verified"] == binding:
                    vocabulary.Vocabulary(store.path, BUILTINS).learn(
                        phrase, match.command, origin=key[0], application=key[1])
                    return {"binding": vocabulary.fingerprint(
                        phrase, (match.command, match.intent, int(match.steps is None)))}
                return {}
            if "identify" not in msg:
                # Use the page resolver's existing destination grammar only
                # for this local attempt. Keep the spoken phrase for learning.
                visible = re.sub(r"^take me to ", "go to ", phrase) if match.steps else None
                return {"eligible": binding, "visibleCommand": visible}
            if msg["identify"] != binding or not synonyms.identify(match.command, phrase):
                return {"declined": True}
            result["proposal"] = binding
            # Only the verified write can establish a new binding.
        elif msg.get("correctable"):
            result["binding"] = match.binding
        return result
    if match.steps is None:
        return {}
    if msg.get("learn"):
        if match.command == msg["command"] and match.command.startswith(NAVIGATION_VERBS):
            learn_wording(*key)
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
