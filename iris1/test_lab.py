"""No microphone. Feed synthetic PCM to the installed recognizer."""

import ctypes as c
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import controller
from routing import route

LAB = Path(__file__).resolve().parent
HOST = "org.gilesknap.iris1_beta.json"


@pytest.mark.parametrize("awake", [False, True])
def test_local_wake(awake):
    assert route("IRIS, on!", awake).state == "listening"
    assert route("Help", True).state == "help"
    assert route("Iris help", awake).state == "help"
    longer = "Iris, on the next page!"
    result = route(longer, awake)
    assert (result.state, result.command, result.transcript) == (
        "boundary",
        "on the next page",
        longer,
    )
    assert route("Iris next tab", awake).state == "next_tab"
    assert route("Dictate stop", True).state == "insert"
    assert route("Stop", True).state == "stopped"
    assert route("Help", False) is None
    assert route("virus protection", False) is None
    for name in ("Iris", "IRS", "Virus", "Hirus", "Irish", "Iris’s", "Aris"):
        for prefix in ("", "Hey "):
            assert route(prefix + name, awake).state == "listening"
            assert route(prefix + name + " help", awake).state == "help"
            assert route(prefix + name + " next tab", False).state == "next_tab"
            for control in (" off", " stop"):
                assert route(prefix + name + control, awake).state == "standby"
    for word in ("irisoff", "Arisloff", "irislov"):
        assert route(word, awake).state == "standby"


def test_session(monkeypatch):
    events = []
    monkeypatch.setattr(controller, "emit", events.append)
    session = controller.Session(controller.Store(":memory:"), None)

    def report(text):
        session.report(0, text)
        if session.waiting == "browser":
            session.control({"step": session.step, "result": {}})

    for text in ["Iris off", "Help", "Iris on", "Help", "Cancel", "Help", "Stop"]:
        report(text)
    assert [
        e["state"] for e in events if "state" in e and e["state"] != "processing"
    ] == [
        "standby",
        "listening",
        "help",
        "listening",
        "help",
        "stopped",
    ]
    session.control("stop")
    session.report(0, "Help")  # Late decode
    assert events[-1]["state"] == "stopped"
    session.report(1, "Iris stop")
    assert events[-1]["state"] == "standby"
    session.control("wake")
    assert events[-1]["state"] == "listening"


def test_defaults():
    manifest = json.loads((LAB / "extension/manifest.json").read_text())
    assert manifest["permissions"] == ["nativeMessaging", "contextMenus", "activeTab"]
    assert not manifest.get("optional_permissions")
    fresh = controller.Store(":memory:")
    assert not fresh.auto_send
    assert not fresh.screenshots
    assert not fresh.db.execute("select * from aliases").fetchall()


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


@pytest.mark.parametrize("scripted", [False, True])
def test_browser(tmp_path, scripted):
    from playwright.sync_api import sync_playwright

    # Disposable native registration and database. Never open an installed profile.
    if not scripted:
        models = Path(
            os.getenv(
                "IRIS_TEST_MODELS", Path.home() / ".local/share/iris1-beta/models"
            )
        )
        if not models.is_dir():
            pytest.skip("Synthetic PCM needs the beta speech models")
        (tmp_path / "models").symlink_to(models)
    profile = tmp_path / "profile"
    manifest = Path("NativeMessagingHosts") / HOST
    digest = hashlib.sha256(bytes(LAB / "extension")).hexdigest()[:32]
    identity = "".join(chr(97 + int(c, 16)) for c in digest)
    registration = {
        "name": HOST.removesuffix(".json"),
        "type": "stdio",
        "description": "Test",
        "allowed_origins": [f"chrome-extension://{identity}/"],
    }
    pipe = tmp_path / "audio"
    os.mkfifo(pipe)
    host = tmp_path / "host"
    host.write_text(f"""#!{sys.executable}
import sys
sys.path.insert(0, {str(LAB)!r})
import controller
import time
class FakeKeyboard:
    def press(self, request):
        with open({str(tmp_path / "keys")!r},"a") as target:
            print(request["key"],file=target)
        return "pressed"
def scripted_input(source, models, generation, report, onset):
    report(generation(), None)
    for line in source:
        onset(generation(),time.time_ns()//1000000)
        report(generation(),line.decode().strip())
if {scripted!r}:
    controller.speech.listen=scripted_input
controller.ROOT=controller.Path({str(tmp_path)!r})
def scripted_model(body):
    first=len(body["messages"])==1
    return [dict(type="tool_use",id="trial",name="ask" if first else "dictate",
                 input=dict(question="Did you mean to write that?") if first else dict())]
controller.main(["/usr/bin/cat", {str(pipe)!r}],FakeKeyboard,scripted_model)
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
        if scripted:
            page.focus("textarea")

            def expect_timing(count):
                for _ in range(100):
                    title = worker.evaluate("chrome.action.getTitle({})")
                    if f"Haiku attempts {count} · " in title:
                        assert title.endswith(" ms") and int(title.split()[-2]) >= 0
                        assert worker.evaluate(
                            "!('calls' in view()) && !('elapsedMs' in view())"
                        )
                        return
                    page.wait_for_timeout(25)
                pytest.fail("Missing request timing")

            store = controller.Store(tmp_path / "iris.sqlite3")
            site = "https://one.test"
            store.learn(site, "open files", [{"label": "hidden label"}])
            store.learn(
                site, "open file personal", [{"variable": "personal"}], "open file"
            )
            store.learn(
                site, "open item sixteen", [{"numberPrefix": "Item"}], "open item"
            )
            store.learn(site, "open file new", [{"variable": "new"}], "open file")
            assert store.steps(site, "open file personal") == [{"variable": "personal"}]
            store.learn(site, "show password", [])
            store.learn("https://two.test", "other site", [])
            for n in range(40):
                store.learn(site, f"show view {n}", [])
            store.db.close()
            client = context.new_cdp_session(page)

            def visible_list(needle, client=client):
                for _ in range(100):
                    nodes = client.send("Accessibility.getFullAXTree")["nodes"]
                    text = " ".join(
                        node.get("name", {}).get("value", "") for node in nodes
                    )
                    if needle in text:
                        return " ".join(text.split())
                    page.wait_for_timeout(25)
                pytest.fail("Missing learned command")

            other = context.new_page()
            other.goto("https://two.test/")
            page.bring_to_front()
            with start(b"") as commands:
                commands.write(b"Iris help\n")
                page.get_by_text("Help learned commands", exact=True).wait_for()
                commands.write(b"Learned commands\n")
                text = visible_list("Iris open files")
                assert "Iris open file [value] · e.g. Iris open file blue sky" in text
                assert "Iris open item [number] · e.g. Iris open item forty two" in text
                assert all(
                    word not in text
                    for word in (
                        "personal",
                        "sixteen",
                        "hidden label",
                        "password",
                        "other site",
                    )
                )
                assert "open files" not in worker.evaluate("JSON.stringify(view())")
                assert not page.get_by_text("Iris open files").count()
                body = page.get_by_role("status").locator("main")
                for direction, moved in [(b"Next", True), (b"Previous", False)]:
                    commands.write(direction + b"\n")
                    for _ in range(100):
                        if bool(body.evaluate("el=>el.scrollTop")) == moved:
                            break
                        page.wait_for_timeout(25)
                    assert bool(body.evaluate("el=>el.scrollTop")) == moved
                other.bring_to_front()
                other.get_by_text("Learned commands · This site").wait_for()
                commands.write(b"Help learned commands\n")
                other_client = context.new_cdp_session(other)
                assert "Iris open files" not in visible_list(
                    "Iris other site", other_client
                )
                other.close()
                page.bring_to_front()
                commands.write(b"Back\n")
                page.get_by_text("Help drafts", exact=True).wait_for()
                commands.write(b"Stop\n")
                expect("stopped")
                page.goto("https://empty.test/")
                commands.write(b"Iris help learned commands\n")
                assert "Iris learn open files" in visible_list("No learned commands")
                expect_timing(0)
                commands.write(b"Cancel\n")
                expect("listening")
                page.goto("https://one.test/")
                page.focus("textarea")
                commands.write(b"Dictate local text\n")
                page.wait_for_function(
                    "document.querySelector('textarea').value.includes('local text')"
                )
                expect_timing(0)
                commands.write(b"Next test\n")
                expect("question")
                expect_timing(1)
                commands.write(b"Writing please\n")
                page.wait_for_function(
                    "document.querySelector('textarea').value.includes('Next test')"
                )
                expect_timing(2)
                assert "Writing please" not in page.input_value("textarea")
                worker.evaluate("port.postMessage({auto:true})")
                for _ in range(100):
                    if worker.evaluate("current.auto"):
                        break
                    page.wait_for_timeout(25)
                assert worker.evaluate("current.auto")
                commands.write(b"ordinary prose\n")
                expect("countdown")
                commands.write(b"Wait\n")
                expect("listening")
                page.wait_for_timeout(2100)
                assert not (tmp_path / "keys").exists()
                commands.write(b"Send it\n")
                for _ in range(100):
                    if (tmp_path / "keys").exists():
                        break
                    page.wait_for_timeout(25)
                assert (tmp_path / "keys").read_text() == "Enter\n"
            expect("lost")
            context.close()
            return
        first = synthesize("Iris off")
        audio = start(first[:1024])
        audio.write(first[1024:])
        expect("standby")
        for phrase, state in [
            ("Iris on", "listening"),
            ("Iris, please help", "help"),
            ("Cancel", "listening"),
            ("Iris, please help", "help"),
        ]:
            audio.write(synthesize(phrase))
            expect(state)
            if phrase == "Cancel":
                # Synthetic PCM arrives in a burst. Allow for VAD onset backdating.
                page.wait_for_timeout(500)
        # Make each Help assertion wait for its own recognition result.
        page.get_by_role("button", name="Stop").click()
        expect("stopped")
        for site in ("one", "two"):
            page.goto(f"https://{site}.test/")
            # Simulate half a second of continuous room silence after Stop.
            audio.write(bytes(16384))
            page.wait_for_timeout(500)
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
