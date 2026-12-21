"""One request per Chrome native messaging connection. No browsing history."""
import json
import os
import sqlite3
import struct
import sys
from contextlib import closing
from pathlib import Path

PACK = Path(__file__).with_name("knowledge.db")
PERSONAL = Path.home() / ".local/share/iris/navigation.db"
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
    temp = PACK.with_suffix(".tmp")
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
    temp.replace(PACK)


def request(msg):
    key = msg["origin"], msg["application"], msg["command"]
    if "save" in msg:
        PERSONAL.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(PERSONAL)) as db, db:
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                db.executescript(SCHEMA)
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported navigation database")
            write(db, *key, msg["intent"], msg["save"])
        return {"saved": True}
    for path in (PERSONAL, PACK):
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported navigation database")
            row = db.execute(
                "SELECT intent, steps, enabled FROM routes "
                "WHERE origin=? AND application=? AND command=?", key
            ).fetchone()
            if row:
                if not row[2]:
                    break
                return {"intent": row[0], "steps": json.loads(row[1])}
    return {}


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
