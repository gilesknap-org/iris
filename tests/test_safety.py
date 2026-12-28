"""Spoken safety regressions on disposable pages and simulated hardware."""

import json
import re
import sqlite3
import time

import pytest
from playwright.sync_api import expect

from test_history import wait_for_toolbar
from test_voice import expect_badge, status_reader, wait_for_key, wait_state


def test_shadow_submit(browser, tmp_path):
    page, visit, say = browser
    visit("""<form><checkout-form></checkout-form></form><output>0</output>
    <script>
    customElements.define('checkout-form', class extends HTMLElement {
      static formAssociated = true;
      constructor() {
        super();
        const internals = this.attachInternals();
        const root = this.attachShadow({mode:'open'});
        root.innerHTML = '<button type=submit>Continue</button>';
        root.firstChild.onclick = () => internals.form.requestSubmit();
      }
    });
    document.querySelector('form').onsubmit = event => {
      event.preventDefault();
      document.querySelector('output').value++;
    };
    </script>""")
    count = page.locator("output")
    say("Iris, click continue")
    expect_badge(page, "?")
    expect(count).to_have_text("0")
    say("Cancel")
    expect_badge(page, "ON")
    expect(count).to_have_text("0")
    with sqlite3.connect(tmp_path / "iris.sqlite3") as db:
        db.execute(
            "INSERT INTO commands VALUES (?, ?, '[]', ?, NULL)",
            (
                page.evaluate("location.origin"),
                "show my notes",
                json.dumps([{"role": "button", "label": "Continue"}]),
            ),
        )
    say("Iris, show my notes")
    expect_badge(page, "?")
    expect(count).to_have_text("0")
    say("Yes")
    expect(count).to_have_text("1")
    expect_badge(page, "ON")
    expect(count).to_have_text("1")


def test_keyboard_safety(browser, tmp_path):
    (tmp_path / "simulate-keyboard").touch()
    page, visit, say = browser
    visit("<textarea autofocus></textarea>")
    box = page.get_by_role("textbox")
    events = tmp_path / "key-events"
    page.context.service_workers[0].evaluate("port.postMessage({auto:true})")
    say("Dictate blue sky")
    expect_badge(page, "↵")
    say("Stop")
    wait_state(page, "stopped")
    page.wait_for_timeout(2200)
    assert not events.exists()
    say("Dictate summer rain")
    expect_badge(page, "↵")
    box.fill("Edited")
    expect_badge(page, "ON")
    page.wait_for_timeout(2200)
    assert not events.exists()
    say("Press enter")
    expect_badge(page, "?")
    box.fill("Changed after review")
    say("Yes")
    expect_badge(page, "ON")
    assert not events.exists()
    say("Press control alt F one")
    status_reader(page)("check the keyboard")
    assert not events.exists()
    say("Dictate blue sky")
    expect_badge(page, "↵")
    wait_for_key(page, tmp_path)
    page.wait_for_timeout(2200)
    assert events.read_text().splitlines() == ["Enter 1", "Enter 0"]


@pytest.mark.parametrize("move", ["field", "tab"])
def test_focus_after_onset(browser, move):
    page, visit, say = browser
    visit("<textarea id=first></textarea><textarea id=second></textarea>")
    other = page
    if move == "tab":
        other = page.context.new_page()
        other.goto("https://other.test/")
        page.bring_to_front()
    target = page.locator("#first")
    wrong = other.locator("#second")
    target.focus()

    def change_focus():
        other.bring_to_front()
        wrong.focus()

    say("Dictate blue sky", after_onset=change_focus)
    wait_for_toolbar(other, "Interrupted" if move == "tab" else "Check your draft")
    expect(target).to_have_value("")
    expect(wrong).to_have_value("")
    page.bring_to_front()
    target.focus()
    say("Iris, recover draft")
    expect(target).to_have_value(re.compile("^blue sky[.]?$", re.I))
    expect(wrong).to_have_value("")


@pytest.mark.haiku
def test_stop_in_flight(browser, tmp_path):
    (tmp_path / "slow-response").touch()
    page, visit, say = browser
    visit("""<main><h1>Library</h1>
    <article>Winter (on loan)<button>View details</button></article>
    <article>Summer (available)<button>View details</button></article></main>
    <script>document.querySelector('main').onclick=()=>document.title='Clicked'</script>""")
    say("Iris, open the available book")
    deadline = time.monotonic() + 45
    while not (tmp_path / "in-flight").exists():
        assert time.monotonic() < deadline
        page.wait_for_timeout(50)
    say("Stop")
    wait_state(page, "stopped")
    while not (tmp_path / "used-model").exists():
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    page.wait_for_timeout(500)
    expect(page).not_to_have_title("Clicked")


@pytest.mark.haiku
def test_private_context(browser, tmp_path):
    forbidden = ["syntheticcanary", "violetdraft", "819243", "summer rain"]
    (tmp_path / "forbidden").write_text("\n".join(forbidden))
    page, visit, say = browser
    page.context.service_workers[0].evaluate(
        "chrome.storage.local.set({debugMode:true})"
    )
    visit("""<main><h1>Library</h1><p>API key: sk-syntheticcanary</p>
    <input type=password value=violetdraft>
    <input autocomplete=one-time-code value=819243>
    <p>Contact library@example.test</p>
    <article>Winter (on loan)<button>View details</button></article>
    <article>Summer (available)<button onclick="document.title='Summer';this.remove()">View details</button></article>
    </main>""")
    page.locator("input[type=password]").focus()
    say("Iris, open summer rain")
    status_reader(page)("Kept private")
    page.evaluate("document.activeElement.blur()")
    say("Iris, open the available book")
    expect(page).to_have_title("Summer", timeout=45000)
    expect_badge(page, "ON")
    requests = (tmp_path / "calls").read_text()
    assert "library@example.test" in requests
    debug = "".join(p.read_text() for p in (tmp_path / "debug").glob("*.jsonl"))
    assert "haiku_request" in debug
    turns = (tmp_path / "turns.jsonl").read_text()
    assert turns
    for data in (requests, turns, debug):
        assert not any(word in data.lower() for word in forbidden)
