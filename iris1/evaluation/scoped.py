"""Explicit paid evaluation on synthetic pages, no microphone or desktop keys."""

import os
from pathlib import Path

import pytest

import haiku
import test_local
from test_local import lab  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.getenv("IRIS_LIVE") != "1" or bool(os.getenv("CI")), reason="local paid API"
)


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parents[1])


@pytest.mark.parametrize(
    "phrase,pane,label,expected",
    [
        (
            "Click the winter map link in trail guides",
            "Trail guides",
            "Winter map",
            "first",
        ),
        (
            "Please open issue one hundred and fifty under Linked Issues",
            "Linked issues",
            "Issue #150",
            "first",
        ),
        ("Click issue 150", "Linked issues", "Issue #150", "first"),
        (
            "Click issue one hundred and fifty under Linked Issues",
            "Linked issues",
            "Issue #150",
            "first",
        ),
        (
            "Open the issue 150 research thread in the sidebar",
            "Linked issues",
            "Issue #150",
            "outside",
        ),
        (
            "Open the winter map link in trail guides",
            "Trail guides",
            "Winter map",
            "first",
        ),
        (
            "Open the winter map link in trail guides",
            "Trail guides",
            "Winter map",
            "ask",
        ),
    ],
)
def test_scoped_links(lab, phrase, pane, label, expected):  # noqa: F811
    page, say, _, keys, _ = lab
    other = f'<a href="#second">{label} South</a>' if expected == "ask" else ""
    sidebar = f"""<nav aria-label="Sidebar">
        <button id=outside>{label} North research thread</button>
        <button id=wrong>{label} North backlog</button></nav>"""
    if phrase.startswith(("Click issue one", "Click the winter", "Please open")):
        for offset, size in [(489, 1177), (120, 325)]:
            update = ("Notes from our meeting. " * 22)[:offset] + f" Iris, {phrase}. "
            text = (update + "We discussed the results. " * 50)[:size]
            sidebar += f'<button id="mention{size}">{text}</button>'
    peers = (
        '<a href="#wrong">Issue #85 One garden</a><a href="#wrong">Issue #131 One hill</a>'
        if pane == "Linked issues"
        else ""
    )
    content = f"""<section aria-label="{pane}">
        {peers}<a href="#first">{label} North</a>{other}</section>"""
    layout = (
        sidebar
        + "<aside><button aria-pressed=true>Linked Items</button>"
        + content
        + "</aside>"
        if pane == "Linked issues"
        else "<article><h1>Walking tours</h1>" + content + "</article>" + sidebar
    )
    page.route(
        "https://one.test/links",
        lambda r: r.fulfill(
            content_type="text/html",
            body=layout
            + """<textarea>Draft</textarea><button id=send>Send</button>
            <p id=result></p><script>window.clicks=[];document.onclick=e=>{
              const el=e.target.closest("a,button");
              if(el){clicks.push(el.id||el.hash.slice(1));result.textContent="Opened "+el.textContent}
            }</script>""",
        ),
    )
    page.goto("https://one.test/links")
    page.focus("textarea")
    session = say.restart(haiku.post)
    session.store.auto_send = True

    def run(text):
        say(text)
        while session.waiting in ("network", "browser"):
            page.wait_for_timeout(25)
            say()
        print(
            session.route,
            session.trace,
            session.error,
            page.evaluate("clicks"),
            flush=True,
        )
        assert not keys and page.input_value("textarea") == "Draft"
        assert not any(f.get("op") in ("key", "insert") for f in say.frames)
        assert session.error is None

    run("Iris, " + phrase)
    if expected == "ask":
        assert session.waiting == "reply" and not page.evaluate("clicks")
        notice = next(f for f in say.frames if f.get("op") == "notice")
        assert len(notice["ids"]) == 2
        run("number two")
        expected = "second"
    assert page.evaluate("clicks") == [expected] and session.waiting is None
    if expected != "outside":
        assert page.evaluate("location.hash") == "#" + expected
