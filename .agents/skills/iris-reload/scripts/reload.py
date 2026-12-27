"""Reload Iris in Giles's Chrome through AT-SPI. No arguments: check only.

--go: reload. --icon: press the Iris icon once and print its label.
"""

import json
import pathlib
import subprocess as sp
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

Atspi.set_timeout(2000, 2000)


def frames():
    d = Atspi.get_desktop(0)
    for i in range(d.get_child_count()):
        a = d.get_child_at_index(i)
        if a and "chrom" in (a.get_name() or "").lower():
            for j in range(a.get_child_count()):
                w = a.get_child_at_index(j)
                if w:
                    yield w


def nodes(w, web=False):
    st = [w]
    n = 0
    while st and n < 6000:
        x = st.pop()
        n += 1
        try:
            yield x
            if web or x.get_role_name() != "document web":
                st += [
                    c
                    for k in reversed(range(min(x.get_child_count(), 200)))
                    if (c := x.get_child_at_index(k))
                ]
        except Exception:
            pass


S = Atspi.StateType
E = pathlib.Path.home() / ".local/share/iris1-combined-lab/extension"
NAME = json.loads((E / "manifest.json").read_text())["name"]


def frame():
    f = [w for w in frames() if w.get_state_set().contains(S.ACTIVE)]
    assert len(f) == 1, "Chrome not in front"
    return f[0]


def find(role, test, web=False):
    return [
        x
        for x in nodes(frame(), web)
        if x.get_role_name() in role and test((x.get_name() or ""))
    ]


def icon():
    i = find(("button",), lambda n: n.startswith("Iris "))
    assert len(i) == 1, len(i)
    return i[0]


def doc():
    d = [
        x
        for x in nodes(frame())
        if x.get_role_name() == "document web" and x.get_state_set().contains(S.SHOWING)
    ]
    return d[0]


def uri():
    return doc().get_document_iface().get_document_attributes().get("URI", "")


def tabs():
    return find(("page tab",), lambda n: True)


def host():
    return (
        sp.run(
            ["pgrep", "-f", "iris1-beta/controller.py"], capture_output=True
        ).returncode
        == 0
    )


def wait(f, n=20):
    for _ in range(n):
        try:
            if r := f():
                return r
        except Exception:
            pass
        time.sleep(0.5)
    raise SystemExit("timed out")


def drafts():
    out = []
    for x in nodes(doc(), True):
        s = x.get_state_set()
        if x.get_role_name() in ("entry", "section", "paragraph") and s.contains(
            S.EDITABLE
        ):
            try:
                t = Atspi.Text.get_text(x, 0, -1) if x.get_text_iface() else ""
            except Exception:
                t = "?"
            out.append(
                len(
                    t.replace("\ufffc", "")
                    .replace("\u200b", "")
                    .replace("\ufeff", "")
                    .strip()
                )
            )
    return out


def label():
    return icon().get_name().split("\n")[0]


if "--icon" in sys.argv:
    icon().do_action(0)
    time.sleep(4)
    print("icon", label())
    raise SystemExit
u0 = uri()
assert u0.startswith("http://127.0.0.1:3773"), "not the T3 tab"
k0 = [i for i, t in enumerate(tabs()) if t.get_state_set().contains(S.SELECTED)][0]
d = drafts()
print("draft lengths", d)
if "--go" not in sys.argv:
    raise SystemExit
assert d and not any(d), "chat box missing or not empty"
log = pathlib.Path.home() / ".local/share/iris1-beta/turns.jsonl"
wait(lambda: time.time() - log.stat().st_mtime > 6, 40)
if host():
    if "Standby" in label():  # pressing the icon in standby only wakes Iris
        icon().do_action(0)
        wait(lambda: "Listening" in label())
    icon().do_action(0)
    wait(lambda: not host())
print("iris off")
try:
    find(("button",), lambda n: n == "Extensions")[0].do_action(0)
    time.sleep(1)
    m = wait(
        lambda: [
            x
            for w in frames()
            for x in nodes(w, True)
            if (x.get_name() or "") == "Manage extensions"
        ]
    )
    m[0].do_action(0)
    wait(lambda: uri().startswith("chrome://extensions"))

    def card():
        seen = False
        for x in nodes(doc(), True):
            if x.get_role_name() == "heading":
                seen = (x.get_name() or "").strip().startswith(NAME)
            if seen and x.get_attributes().get("id") == "dev-reload-button":
                return x

    wait(card).do_action(0)
    time.sleep(2.5)
    assert card()
    print("extension reloaded")
finally:
    if uri().startswith("chrome://extensions"):
        t = [x for x in tabs() if x.get_state_set().contains(S.SELECTED)][0]
        c = [
            y
            for y in nodes(t)
            if y.get_role_name() == "button" and y.get_name() == "Close"
        ]
        if c:
            c[0].do_action(0)
        time.sleep(0.7)
    if uri() != u0:
        tabs()[k0].do_action(0)
        time.sleep(0.7)
if uri() != u0:
    raise SystemExit("not back on the T3 tab; Iris is off")
d = drafts()
if d and not any(d):
    find(("button",), lambda n: n == "Reload")[0].do_action(0)
    time.sleep(5)
    print("refreshed", uri() == u0)
else:
    print("NOT refreshed: chat box missing or not empty")
icon().do_action(0)
wait(lambda: "Listening" in label())
print("icon", label())
w = (E / "worker.js").read_bytes()
c = pathlib.Path.home() / ".config/google-chrome/Default/Service Worker/ScriptCache"
if not any(w in f.read_bytes() for f in c.glob("*_*")):
    raise SystemExit("Chrome does NOT hold the installed worker.js")
print("Chrome holds the installed worker.js")
