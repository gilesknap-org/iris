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


HERE = Path(__file__).resolve().parent
EXT = HERE.parent / "iris1/extension"
CASSETTE = HERE / "haiku.json"


def pytest_addoption(parser):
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
    config.recordings = {}


def pytest_sessionfinish(session, exitstatus):
    config = session.config
    if config.mode == "record" and exitstatus == 0 and config.recordings:
        existing = json.loads(CASSETTE.read_text()) if CASSETTE.exists() else {}
        existing.update(config.recordings)
        with tempfile.NamedTemporaryFile(dir=HERE, mode="w", delete=False) as temp:
            json.dump(existing, temp, indent=2, ensure_ascii=False)
            temp.write("\n")
        os.replace(temp.name, CASSETTE)


@pytest.fixture
def browser(tmp_path, request):
    config = request.config
    name = request.node.name
    if config.mode == "replay":
        expected = json.loads(CASSETTE.read_text())[name]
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

            def say(phrase):
                # eSpeak maintains synthesis state across phrases.
                audio = subprocess.check_output(
                    [sys.executable, HERE / "voice.py", phrase]
                )
                # VAD backdates onset. Leave room after navigation and focus changes.
                page.wait_for_timeout(800)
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
    assert not (tmp_path / "transport-error").exists(), (
        "Failed or unexpected Haiku call"
    )
    assert (tmp_path / "used-model").exists() == ("haiku" in request.keywords)
    path = tmp_path / "calls"
    calls = json.loads(path.read_text()) if path.exists() else []
    if config.mode == "replay":
        assert calls == expected
    if config.mode == "record":
        config.recordings[name] = calls
