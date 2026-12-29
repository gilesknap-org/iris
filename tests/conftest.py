import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright


from voice_trace import trace

HERE = Path(__file__).resolve().parent
EXT = HERE.parent / "iris1/extension"
CASSETTE = HERE / "haiku.json"
JEV = HERE / "jev.json"


def pytest_addoption(parser):
    parser.addoption(
        "--voice-trace",
        action="store_true",
        help="Log synthetic voice exchanges locally in pytest temporary files",
    )
    parser.addoption("--jev", action="store_true", help="Trial Jev on disposable pages")
    parser.addoption("--live", action="store_true")
    parser.addoption("--record", action="store_true")


def pytest_configure(config):
    flags = [flag for flag in ("--live", "--record") if config.getoption(flag)]
    if flags and (
        "CI" in os.environ
        or "GITHUB_ACTIONS" in os.environ
        or len(flags) != 1
        or flags[0] not in config.invocation_params.args
    ):
        raise pytest.UsageError("Use one explicit paid flag locally, outside CI")
    config.mode = flags[0][2:] if flags else "replay"
    config.cassette = CASSETTE
    if config.getoption("--jev"):
        if config.mode != "replay" and (
            "--jev" not in config.invocation_params.args
            or not os.environ.get("IRIS_TRIAL_KEY_FILE")
        ):
            raise pytest.UsageError(
                "Paid Jev trials require --jev and IRIS_TRIAL_KEY_FILE"
            )
        config.cassette = JEV
    config.recordings = {}
    config.voice_logs = {}
    if config.getoption("--voice-trace") and (
        "CI" in os.environ or "GITHUB_ACTIONS" in os.environ
    ):
        raise pytest.UsageError("Voice traces are for local debugging only")


def pytest_ignore_collect(collection_path, config):
    # Paid Haiku runs must never silently invoke a second provider.
    if collection_path.name == "jev_commands.py" and config.mode != "replay":
        return not config.getoption("--jev")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    trace(item.config.voice_logs.get(item.nodeid), report.when, report.outcome)


def pytest_terminal_summary(terminalreporter):
    for name, path in terminalreporter.config.voice_logs.items():
        terminalreporter.write_line(f"{name} voice trace: {path}")


def pytest_sessionfinish(session, exitstatus):
    config = session.config
    if config.mode == "record" and exitstatus == 0 and config.recordings:
        existing = (
            json.loads(config.cassette.read_text()) if config.cassette.exists() else {}
        )
        existing.update(config.recordings)
        with tempfile.NamedTemporaryFile(dir=HERE, mode="w", delete=False) as temp:
            json.dump(existing, temp, indent=2, ensure_ascii=False)
            temp.write("\n")
        os.replace(temp.name, config.cassette)


@pytest.fixture
def browser(tmp_path, request):
    config = request.config
    if (
        request.path.name == "jev_commands.py"
        and config.mode != "replay"
        and not config.getoption("--jev")
    ):
        pytest.fail("Paid Jev scenarios require explicit --jev")
    name = request.node.name
    log = None
    if config.getoption("--voice-trace"):
        log = tmp_path / "voice.jsonl"
        log.touch(mode=0o600, exist_ok=False)
        config.voice_logs[request.node.nodeid] = log
        trace(log, "start", {"test": request.node.nodeid, "mode": config.mode})
    if config.mode == "replay":
        cassette = JEV if request.path.name == "jev_commands.py" else config.cassette
        expected = json.loads(cassette.read_text())[name]
        (tmp_path / "expected").write_text(json.dumps(expected))
    (tmp_path / "models").symlink_to((HERE.parent / ".models").resolve(strict=True))
    if "haiku" not in request.keywords:
        (tmp_path / "local-only").touch()
    profile = tmp_path / "profile"
    hosts = profile / "NativeMessagingHosts"
    hosts.mkdir(parents=True)
    digest = hashlib.sha256(bytes(EXT)).hexdigest()[:32]
    identity = "".join(chr(97 + int(c, 16)) for c in digest)
    host = tmp_path / "host"
    command = [sys.executable, "-E", "-s", HERE / "host.py", tmp_path, config.mode]
    if config.mode != "replay":
        command = ["env", f"HOME={Path.home()}", *command]
    if config.getoption("--jev") or request.path.name == "jev_commands.py":
        command.append(
            "replay" if config.mode == "replay" else os.environ["IRIS_TRIAL_KEY_FILE"]
        )
    host.write_text("#!/bin/sh\nexec " + shlex.join(map(str, command)) + "\n")
    host.chmod(0o700)
    native = "org.gilesknap.iris1_beta"
    (hosts / (native + ".json")).write_text(
        json.dumps(
            {
                "name": native,
                "type": "stdio",
                "description": "Synthetic voice",
                "allowed_origins": [f"chrome-extension://{identity}/"],
                "path": str(host),
            }
        )
    )
    pipe = tmp_path / "audio"
    os.mkfifo(pipe)
    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            profile,
            channel="chromium",
            headless=True,
            ignore_default_args=["--disable-back-forward-cache"]
            if getattr(request, "param", None) == "bfcache"
            else [],
            env={"HOME": str(tmp_path), "PATH": os.defpath, "LANG": "C.UTF-8"},
            args=[
                f"--load-extension={EXT}",
                f"--disable-extensions-except={EXT}",
                "--disable-background-networking",
            ],
        )
        try:
            worker = (
                context.service_workers[0]
                if context.service_workers
                else context.wait_for_event("serviceworker")
            )
            page = context.pages[0]
            page.set_default_timeout(45000 if config.mode != "replay" else 10000)

            def visit(html):
                context.route(
                    "**/*",
                    lambda route: route.fulfill(content_type="text/html", body=html),
                )
                page.goto("https://garden.test/")
                worker.evaluate("toggle()")

            def say(phrase, voice="en-us", *, after_onset=None):
                trace(log, "say", phrase)
                # eSpeak maintains synthesis state across phrases.
                audio = subprocess.check_output(
                    [sys.executable, HERE / "voice.py", phrase, voice]
                )
                # VAD backdates onset. Leave room after navigation and focus changes.
                page.wait_for_timeout(800)
                if after_onset:
                    # Hold the trailing silence until the worker has bound the
                    # document and focus for this utterance.
                    previous = worker.evaluate("onsets.size")
                    write_audio(audio[:-32768])
                    deadline = time.monotonic() + 10
                    while worker.evaluate("onsets.size") == previous:
                        assert time.monotonic() < deadline
                        page.wait_for_timeout(20)
                    assert worker.evaluate("Array.from(onsets.values()).at(-1)")
                    after_onset()
                    audio = audio[-32768:]
                write_audio(audio)

            def write_audio(audio):
                deadline = time.monotonic() + 15
                while audio:
                    try:
                        audio = audio[os.write(fd, audio) :]
                    except BlockingIOError:
                        if time.monotonic() > deadline:
                            pytest.fail("Native listener did not consume audio")
                        page.wait_for_timeout(20)

            fd = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)
            try:
                yield page, visit, say
            finally:
                os.close(fd)
        finally:
            context.close()
    assert not (tmp_path / "jev-error").exists(), "Jev unavailable during comparison"
    failure = tmp_path / "transport-error"
    if failure.exists():
        pytest.fail(failure.read_text() or "Failed or unexpected model call")
    assert (tmp_path / "used-model").exists() == ("haiku" in request.keywords)
    path = tmp_path / "calls"
    calls = json.loads(path.read_text()) if path.exists() else []
    if config.mode == "replay" and calls != expected:
        pytest.fail(f"Replay differed: {len(calls)} calls, expected {len(expected)}")
    if config.mode == "record":
        config.recordings[name] = calls
