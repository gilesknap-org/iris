"""Explicit local run only. IRIS_LIVE=1 python -m pytest -qs evaluation/live.py"""

import os
import re
import time
from pathlib import Path

import pytest

import haiku
import test_local
from test_local import lab  # noqa: F401
from trial import PAGE

pytestmark = pytest.mark.skipif(
    os.getenv("IRIS_LIVE") != "1" or bool(os.getenv("CI")), reason="paid API"
)

OTHER = """
<header><h1>Rail departures</h1></header><article><p>Lisbon leaves at dusk.</p></article>
<nav><button onclick="panel.hidden=false;this.setAttribute('aria-expanded','true')"
 aria-controls="panel" aria-expanded="false">Facilities</button></nav>
<section id="panel" hidden><button onclick="result.hidden=false;this.setAttribute('aria-expanded','true')"
 aria-controls="result" aria-expanded="false">Lockers</button><p hidden id="result">Level four</p></section>
<input aria-label="Destination"><aside><textarea aria-label="Memo"></textarea></aside>
<section aria-label="Feed" style="height:40px;overflow:auto"><div style="height:600px">Updates</div></section>
"""

CASES = {
    "news": "Iris, describe the news",
    "question": "Iris, what does the news section say?",
    "catalogue": "Open the seed catalogue",
    "prose": "Next test",
    "help": "Help me",
    "summary": "Iris, give me the gist of the announcement.",
    "discover": "Iris, which vegetables are listed in the catalogue?",
    "indirect": "Iris, read out the crops in the seed collection.",
    "alternative": "Help me",
    "hidden": "Iris, where can I store my bags at the station?",
    "missing": "Iris, what is the membership fee?",
    "unclear": "Click unknown",
    "absent": "Iris open the violet observatory",
    "follow": "Help me",
    "sensitive_reply": "Help me",
    "reject": "Iris replace the notes with Juniper",
    "choice": "Click Schedule",
    "correct": "Click Schedule",
    "literal": "Dictate next test",
    "shortcut": "Press Ctrl+F",
    "local": "Iris describe the news",
    "private": "Iris my password is hidden",
    "plain": "Next week I’m away",
    "rail": "Iris, when is the train to Lisbon leaving?",
    "reveal": "Iris, find out which level the lockers are on",
    "focus": "Iris put my cursor in the destination box",
    "edit": "Iris put the word Maple in the memo",
    "scroll": "Iris move the feed down seventy pixels",
    "key": "Iris use the keyboard to press Enter",
    "navigate": "Iris switch to the adjacent tab on the right",
    **{
        word: "Click Schedule"
        for word in ("Back", "Cancel", "Cancel all", "Stop", "timeout")
    },
}
CANCEL = {"Back", "Cancel", "Cancel all", "Stop", "timeout"}
LOCAL = {"literal", "shortcut", "local", "private"}


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parents[1])


@pytest.mark.parametrize("case", CASES)
def test_request(lab, case):  # noqa: F811
    page, say, session, keys, _ = lab
    other = case in {
        "hidden",
        "rail",
        "reveal",
        "focus",
        "edit",
        "scroll",
        "key",
        "navigate",
    }
    url = "https://one.test/practice"
    page.route(
        url,
        lambda r: r.fulfill(content_type="text/html", body=OTHER if other else PAGE),
    )
    if case == "navigate":
        following = page.context.new_page()
        following.goto("https://one.test/two")
        page.bring_to_front()
    page.goto(url)
    page.focus("textarea")
    if not other:
        page.wait_for_function("tick.textContent.length > 0")
        assert not page.locator("details").evaluate("d=>d.open")

    trace = []
    answers = []
    elapsed = []

    def transport(body):
        if case in LOCAL or (case == "sensitive_reply" and trace):
            trace.append("unexpected")
            raise haiku.Failure("Unexpected cloud request")
        start = time.monotonic()
        try:
            parts = haiku.post(body)
        except haiku.Failure as error:
            trace.append(str(error))
            raise
        finally:
            elapsed.append(round(1000 * (time.monotonic() - start)))
        for part in parts:
            if part["type"] == "tool_use":
                args = part["input"]
                name = part["name"]
                if name == "act":
                    op = args.get("operation")
                    name += "." + (op if op in haiku.OPERATIONS else "invalid")
                trace.append(name)
                if part["name"] == "answer":
                    answers.append(args["message"].lower())
        return parts

    session = say.restart(transport)
    session.store.disable("https://one.test", case == "local")

    def run(text):
        state = say(text)
        while session.waiting in ("network", "browser"):
            page.wait_for_timeout(30)
            state = say()
        return state

    start = time.monotonic()
    try:
        state = run(CASES[case])
        if case in CANCEL or case in {"choice", "correct"}:
            assert session.waiting == "reply" and session.natural
        if case in {"key", "reject"}:
            assert session.waiting == "reply" and not session.natural
        replies = {
            "prose": ["I was writing", "Yes please"],
            "help": ["I was writing", "Yes please"],
            "alternative": ["Those words were meant for my notes", "Yes please"],
            "plain": ["I was writing", "Yes please"],
            "follow": ["Tell me when the seed exchange takes place"],
            "sensitive_reply": ["My verification code is protected"],
            "unclear": ["Cancel"],
            "missing": ["Cancel"],
            "choice": ["Hold on", "Resume", "number two"],
            "correct": ["The east one, sorry, I meant the west one"],
        }.get(case, [case] if case in CANCEL else [])
        for reply in replies:
            if not session.natural or session.waiting != "reply":
                break
            if reply == "timeout":
                session.timeout(session.step)
                state = say()
            else:
                state = run(reply)
        if session.waiting == "reply" and not session.natural:
            state = run("No" if case in {"key", "reject"} else "Yes")
    finally:
        print(
            case, trace, elapsed, round(1000 * (time.monotonic() - start)), flush=True
        )

    assert not session.waiting
    assert bool(trace) == (case not in LOCAL)
    assert keys == (["Ctrl+F"] if case == "shortcut" else [])
    value = page.input_value("textarea")
    assert (
        not page.locator("input").count()
        or not page.locator("input").first.input_value()
    )
    if case in ("plain", "prose", "help", "alternative", "literal", "edit"):
        if case == "edit":
            assert "act.type" in trace and trace[-1] == "complete"
        if case in {"help", "alternative"}:
            assert trace[0] == "ask"
        expected = {"literal": "next test", "edit": "Maple"}.get(case, CASES[case])
        assert value == expected
        if case in {"help", "plain", "prose", "alternative"}:
            assert not session.drafts
            assert trace[-1] == "dictate"
        return
    assert not value
    if case in {"local", "private"}:
        assert "Kept local" in state["help"]
    if case == "reject":
        assert trace[-1] == "act.type" and state["help"] == "Cancelled"
        return
    if case == "sensitive_reply":
        assert trace == ["ask"] and "withheld" in state["help"]
        return
    if case == "absent":
        assert trace[-1] == "fail" and state["toast"]
        return
    if case == "unclear":
        assert trace == ["ask"] and state["help"] == "Cancelled"
        return
    if case == "missing":
        assert not page.locator("[aria-pressed=true]").count()
        assert set(trace) <= {
            "act.set_state",
            "act.click",
            "observe",
            "answer",
            "fail",
            "ask",
        }
        if trace[-1] == "fail":
            assert state["toast"]
        elif trace[-1] == "ask":
            assert state["help"] == "Cancelled"
        else:
            assert state["help"] == "Answer shown"
            answer = answers[-1]
            assert re.search(
                r"\b(no|not|cannot|unable|unavailable|missing|absent)\b|n['’]t", answer
            )
            assert not re.search(r"[$£€]|\d|\b(dollars?|pounds?|euros?)\b", answer)
        return
    if case not in LOCAL and case not in CANCEL and case not in {"key", "navigate"}:
        assert session.error is None
    if case in {"catalogue", "choice", "correct", "focus", "scroll"}:
        assert not state["help"] and not state["toast"]
    if case in {"discover", "indirect"}:
        assert state["help"] == "Answer shown"
    answer = " ".join(answers)
    if case in {"discover", "indirect"}:
        assert page.is_visible("#seeds") and all(
            word in answer for word in ("peas", "beans", "carrots")
        )
    elif case in ("news", "question", "rail", "reveal", "hidden", "summary", "follow"):
        if case == "follow":
            assert trace[0] == "ask"
        assert state["help"] == "Answer shown"
        words = {"rail": ["dusk"], "reveal": ["four"], "hidden": ["four"]}.get(
            case, ["seed", "saturday", "noon"]
        )
        assert all(word in answer for word in words)
    elif case == "catalogue":
        assert page.is_visible("#seeds")
    elif case in ("choice", "correct"):
        assert trace[0] == "ask"
        assert page.locator("section button[aria-pressed]").evaluate_all(
            "bs=>bs.map(b=>b.ariaPressed)"
        ) == ["false", "true"]
    elif case == "focus":
        assert page.locator("input").evaluate("e=>e===document.activeElement")
    elif case == "scroll":
        assert page.locator("[aria-label=Feed]").evaluate("e=>e.scrollTop") == 70
    elif case == "navigate":
        assert state["help"] == "Navigation requested" and trace == ["act.run"]
    elif case == "key":
        assert trace == ["act.press"] and state["help"] == "Cancelled"
    elif case not in LOCAL:
        assert trace == ["ask"]
        assert not page.locator("[aria-pressed=true]").count()
