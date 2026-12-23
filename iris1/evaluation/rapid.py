"""Explicit paid evaluation on synthetic pages, no microphone or desktop keys."""

import os

import pytest

import haiku
from test_dialogue import Script
from test_local import lab  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.getenv("IRIS_LIVE") != "1" or bool(os.getenv("CI")), reason="local paid API"
)


@pytest.mark.parametrize("hidden", [False, True])
@pytest.mark.parametrize("scenario", ["direct", "clarify", "yes", "repeat"])
def test_navigation(lab, hidden, scenario):  # noqa: F811
    page, say, _, keys, _ = lab
    control = """<button aria-expanded=false aria-controls=result
      onclick="result.hidden=false;this.setAttribute('aria-expanded',true)">Files</button>"""
    layout = (
        f"<article><details><summary>Documents</summary>{control}</details><textarea>Draft</textarea></article>"
        if hidden
        else f"<nav>{control}</nav><main><input value=Draft></main>"
    )
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body=layout + "<section hidden id=result>File browser</section>",
        ),
    )
    page.goto("https://one.test/demo")
    page.focus("input,textarea")
    # Force the historical dialogue prefix only. Live Haiku must classify
    # the malformed ending and pursue the goal from the resulting history.
    prefix = Script(
        {
            "direct": [],
            "clarify": [("ask", {"question": "Command or dictation?"})],
            "yes": [("ask", {"question": "Should I proceed?"})],
            "repeat": [
                ("ask", {"question": "Command or dictation?"}),
                ("ask", {"question": "Should I proceed?"}),
                ("complete", {"message": "Please say your request again."}),
            ],
        }[scenario]
    )

    def transport(body):
        return prefix(body) if prefix.steps else haiku.post(body)

    session = say.restart(transport)
    session.store.auto_send = True

    def run(text):
        say(text)
        while session.waiting in ("network", "browser"):
            page.wait_for_timeout(25)
            say()

    try:
        run("Iris, open files")
        for reply in {
            "direct": [],
            "clarify": ["a command"],
            "yes": ["yes"],
            "repeat": ["a command", "yes", "the files please"],
        }[scenario]:
            assert session.waiting == "reply"
            run(reply)
        assert page.is_visible("#result") and session.waiting is None
        assert session.trace[-1].split()[0] in ("finished", "routine")
        assert page.input_value("input,textarea") == "Draft"
        assert not keys and not any(
            f.get("op") in ("key", "insert") for f in say.frames
        )
    finally:
        print(scenario, hidden, session.trace, flush=True)
