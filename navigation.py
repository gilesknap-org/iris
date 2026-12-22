"""One request per Chrome native messaging connection. No browsing history."""
import json
import os
import sqlite3
import struct
import sys
from contextlib import closing

import vocabulary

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
    import synonyms

    phrases = [phrase for phrase in synonyms.suggest(command)
               if phrase.startswith(NAVIGATION_VERBS)]
    if not phrases:
        return
    store = vocabulary.Vocabulary(vocabulary.PERSONAL.with_name("vocabulary.db"), {})
    for phrase in phrases:
        try:
            store.learn(phrase, command, origin=origin, application=application)
        except vocabulary.Conflict:
            continue


def request(msg):
    key = msg["origin"], msg["application"], msg["command"]
    if "save" in msg:
        vocabulary.PERSONAL.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(vocabulary.PERSONAL)) as db, db:
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                db.executescript(SCHEMA)
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported navigation database")
            write(db, *key, msg["intent"], msg["save"])
        return {"saved": True}
    store = vocabulary.Vocabulary(vocabulary.PERSONAL.with_name("vocabulary.db"),
                                  {}, read_only=True)
    try:
        match = store.resolve(msg["command"], origin=msg["origin"],
                              application=msg["application"])
    except vocabulary.Conflict:
        return {"conflict": True}
    if not match or match.steps is None:
        return {}
    if msg.get("learn"):
        if match.command == msg["command"] and match.command.startswith(NAVIGATION_VERBS):
            learn_wording(*key)
        return {}
    result = {"intent": match.intent, "steps": match.steps}
    if match.command != msg["command"]:
        result["command"] = match.command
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
