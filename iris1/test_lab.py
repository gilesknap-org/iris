"""No microphone. Feed synthetic PCM to the installed recognizer."""

import ctypes as c
import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

import controller
from routing import HELP, route

LAB = Path.home() / ".local/share/iris1-lab"
HOST = "org.gilesknap.iris1_lab.json"


@pytest.mark.parametrize("awake", [False, True])
def test_local_wake(awake):
    assert "Iris on" in HELP
    assert route("IRIS, on!", awake).state == "listening"
    assert route("Help", True).state == "help"
    assert route("Iris help", awake).state == "help"
    longer = "Iris, on the next page!"
    result = route(longer, awake)
    assert (result.state, result.command, result.transcript) == (
        "unsupported",
        "on the next page",
        longer,
    )
    assert route("Iris next tab", awake).command == "next tab"
    assert route("Dictate stop", True).state == "unsupported"
    assert route("Stop", True).state == "stopped"
    assert route("Help", False) is None
    assert route("virus protection", False) is None
    for name in ("Iris", "IRS", "Virus", "Hirus", "Irish", "Iris’s", "Aris"):
        for prefix in ("", "Hey "):
            assert route(prefix + name, awake).state == "listening"
            assert route(prefix + name + " help", awake).state == "help"
            assert route(prefix + name + " next tab", False).command == "next tab"
            for control in (" off", " stop"):
                assert route(prefix + name + control, awake).state == "standby"
    for word in ("irisoff", "Arisloff", "irislov"):
        assert route(word, awake).state == "standby"


def test_session(monkeypatch):
    events = []
    monkeypatch.setattr(controller, "emit", events.append)
    session = controller.Session()
    for text in ["Iris off", "Help", "Iris on", "Help", "Iris on", "Help", "Stop"]:
        session.report(0, text)
    assert events == ["standby", "listening", "help", "listening", "help", "stopped"]
    session.control("stop")
    session.report(0, "Help")  # Late decode
    assert events[-1] == "stopped"
    session.report(1, "Iris stop")
    assert events[-1] == "standby"
    session.control("wake")
    assert events[-1] == "listening"


def test_defaults():
    source = Path(__file__).parent
    for path in [*source.glob("*.py"), *source.glob("extension/*")]:
        if path.name != "test_lab.py":
            assert path.read_bytes() == (LAB / path.relative_to(source)).read_bytes()

    manifest = json.loads((LAB / "extension/manifest.json").read_text())
    assert manifest["permissions"] == ["nativeMessaging"]
    assert not manifest.get("optional_permissions")
    assert json.loads((LAB / "settings.json").read_text()) == {
        "auto_send": False,
        "screenshots": False,
    }
    with sqlite3.connect(f"file:{LAB}/iris.sqlite3?mode=ro", uri=True) as db:
        assert not db.execute("select name from sqlite_master").fetchall()


def synthesize(phrase):
    lib = c.CDLL("libespeak-ng.so.1")
    rate = lib.espeak_Initialize(2, 0, None, 0)  # synchronous, no speaker
    samples = bytearray()

    @c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.c_void_p)
    def collect(data, count, events):
        if data:
            samples.extend(c.string_at(data, count * 2))
        return 0

    lib.espeak_SetSynthCallback(collect)
    lib.espeak_SetVoiceByName(b"en-us")
    data = phrase.encode()
    lib.espeak_Synth(data, len(data) + 1, 0, 1, 0, 0, None, None)
    lib.espeak_Terminate()
    pcm = subprocess.check_output(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "s16le",
            "-ar",
            str(rate),
            "-i",
            "-",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "-",
        ],
        input=samples,
    )
    audio = bytes(8000) + pcm + bytes(40000)
    return audio + bytes(-len(audio) % 1024)


def test_browser(tmp_path):
    from playwright.sync_api import sync_playwright

    # Copy only the lab registration. Replace the recorder before launching.
    profile = tmp_path / "profile"
    manifest = Path("NativeMessagingHosts") / HOST
    registration = json.loads((LAB / "profile" / manifest).read_text())
    pipe = tmp_path / "audio"
    os.mkfifo(pipe)
    host = tmp_path / "host"
    host.write_text(f"""#!{LAB}/venv/bin/python
import sys
sys.path.insert(0, {str(LAB)!r})
import controller
controller.main(["/usr/bin/cat", {str(pipe)!r}])
""")
    host.chmod(0o700)
    registration["path"] = str(host)
    (profile / manifest).parent.mkdir(parents=True)
    (profile / manifest).write_text(json.dumps(registration))

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            profile,
            channel="chromium",
            headless=True,
            args=[
                f"--load-extension={LAB}/extension",
                f"--disable-extensions-except={LAB}/extension",
            ],
        )
        worker = (
            context.service_workers[0]
            if context.service_workers
            else context.wait_for_event("serviceworker")
        )
        assert registration["allowed_origins"] == [worker.url.removesuffix("worker.js")]
        page = context.pages[0]
        context.route(
            "**/*",
            lambda r: r.fulfill(
                content_type="text/html",
                body=(
                    "<main><textarea>draft</textarea></main>"
                    if "one.test" in r.request.url
                    else "<aside><button>Menu</button></aside><article>Other layout</article>"
                ),
            ),
        )

        def expect(state):
            for _ in range(200):
                if worker.evaluate("current.state") == state:
                    return
                page.wait_for_timeout(50)
            assert worker.evaluate("current.state") == state

        def start(initial=bytes(1024)):
            worker.evaluate("toggle()")
            for _ in range(100):
                try:
                    fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
                except OSError:
                    page.wait_for_timeout(50)
                    continue
                os.set_blocking(fd, True)
                stream = os.fdopen(fd, "wb", buffering=0)
                stream.write(initial)
                expect("listening")
                return stream
            pytest.fail("No synthetic input connection")

        page.goto("https://one.test/")
        first = synthesize("Iris off")
        audio = start(first[:1024])
        audio.write(first[1024:])
        expect("standby")
        for phrase, state in [
            ("Iris on", "listening"),
            ("Iris, please help", "help"),
            ("Iris on", "listening"),
            ("Iris, please help", "help"),
        ]:
            audio.write(synthesize(phrase))
            expect(state)
        for site in ("one", "two"):
            page.goto(f"https://{site}.test/")
            audio.write(synthesize("Iris, please help"))
            expect("help")
            page.get_by_role("status").filter(has_text="Iris on").wait_for(timeout=3000)
            page.get_by_role("button", name="Stop").click()
            expect("stopped")
        audio.close()
        expect("lost")
        with start():
            assert worker.evaluate("current.help") == ""
            worker.evaluate("toggle()")
            expect("off")
        context.close()
