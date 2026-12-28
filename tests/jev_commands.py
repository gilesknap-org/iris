"""Opt-in Jev voice trials on disposable pages. No desktop keys."""

import json
import re
import time

import pytest
from playwright.sync_api import expect

from test_voice import expect_badge, status_reader

pytestmark = pytest.mark.haiku


@pytest.fixture(autouse=True)
def keyboard(tmp_path):
    # Advertise the same shortcuts as a desktop, but block physical keys.
    (tmp_path / "simulate-keyboard").touch()


@pytest.mark.parametrize(
    "phrase", ["Cancel that last dictation please", "Iris, cancel that"]
)
def test_cancel_phrase(browser, phrase):
    page, visit, say = browser
    visit('<textarea aria-label="Notes">Original</textarea>')
    box = page.get_by_role("textbox")
    box.focus()
    box.press("End")
    say("Dictate blue sky")
    expect(box).to_have_value(re.compile("blue sky", re.I), timeout=10000)
    say(phrase)
    expect(box).to_have_value("Original", timeout=10000)


def test_stop_phrase(browser):
    page, visit, say = browser
    visit("<main><button>Continue</button></main>")
    say("Iris, please stop now")
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 10
    while worker.evaluate("current.state") != "stopped":
        assert time.monotonic() < deadline, worker.evaluate("current.state")
        page.wait_for_timeout(100)


def test_scroll_phrase(browser):
    page, visit, say = browser
    visit(
        '<main style="height:300px;overflow:auto"><article style="height:2000px">News</article></main>'
    )
    say("Iris, could you scroll down please")
    page.wait_for_function(
        "document.querySelector('main').scrollTop > 0", timeout=10000
    )


def test_key_phrase(browser, tmp_path):
    page, visit, say = browser
    visit('<textarea aria-label="Notes"></textarea>')
    page.get_by_role("textbox").focus()
    say("Iris, could you press control plus alt plus arrow down")
    expect_badge(page, "?")
    status_reader(page)(r"Confirm Press Alt\+Ctrl\+ArrowDown")
    say("Cancel")
    expect_badge(page, "ON")
    assert not (tmp_path / "key-sent").exists()


def test_cancel_prose(browser):
    page, visit, say = browser
    visit("<main><label>Message<textarea></textarea></label></main>")
    box = page.get_by_role("textbox")
    box.focus()
    say("Dictate tomorrow")
    expect(box).to_have_value(re.compile("tomorrow", re.I), timeout=10000)
    say("Please cancel the meeting and stop the reminders")
    expect(box).to_have_value(
        re.compile("tomorrow.*cancel the meeting.*stop", re.I), timeout=10000
    )


def test_scroll_continuation(browser):
    page, visit, say = browser
    visit("""<style>main,aside {height:300px;overflow:auto}
    aside {width:25%;float:right} article {height:3000px}</style>
    <aside><article>Notes</article></aside><main><article>News</article></main>""")
    say("Scroll right pane down a bit")
    page.wait_for_function(
        "document.querySelector('aside').scrollTop === 60", timeout=10000
    )
    say("A little further down please")
    page.wait_for_function(
        "document.querySelector('aside').scrollTop === 120", timeout=10000
    )
    expect_badge(page, "↕")
    say("More")
    page.wait_for_function(
        "document.querySelector('aside').scrollTop === 180", timeout=10000
    )
    assert page.locator("main").evaluate("el => el.scrollTop") == 0


def test_clear_review(browser):
    page, visit, say = browser
    visit('<textarea aria-label="Notes">Original</textarea>')
    box = page.get_by_role("textbox")
    box.focus()
    say("Iris, please clear the entire text box")
    expect_badge(page, "?")
    expect(box).to_have_value("Original")
    say("Cancel")
    expect_badge(page, "ON")
    expect(box).to_have_value("Original")


def test_cancel_during_task(browser, tmp_path):
    page, visit, say = browser
    (tmp_path / "slow-response").touch()
    visit(
        '<main style="height:300px;overflow:auto"><textarea></textarea><article style="height:2000px">News</article></main>'
    )
    box = page.get_by_role("textbox")
    box.focus()
    say("Dictate blue sky")
    expect(box).to_have_value(re.compile("blue sky", re.I), timeout=10000)
    original = box.input_value()
    say("Iris, could you scroll down please")
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 10
    while worker.evaluate("current.state") != "processing":
        assert time.monotonic() < deadline
        page.wait_for_timeout(50)
    previous = worker.evaluate("current.request")
    say("Cancel that last dictation please")
    deadline = time.monotonic() + 20
    while not worker.evaluate(
        "p => current.request > p + 1 && current.state === 'listening'", previous
    ):
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    expect(box).to_have_value(original)


def test_conversation_followup(browser, tmp_path):
    page, visit, say = browser
    (tmp_path / "slow-response").touch()
    strip = status_reader(page)
    visit("""<title>Project discussion</title>
    <main><h1>Project discussion</h1><p>Can you create a project for the garden club?</p>
    <p>The new project is ready. Moving this thread would interrupt ongoing work.</p>
    <button>Thread options</button><textarea aria-label="Message"></textarea></main>""")
    page.context.unroute("**/*")
    options = page.context.new_page()
    worker = page.context.service_workers[0]
    options.goto(worker.url.rsplit("/", 1)[0] + "/options.html")
    options.get_by_label("Debug mode").check()
    expect(options.get_by_role("status").first).to_have_text("Debug mode on")
    page.bring_to_front()
    box = page.get_by_role("textbox")
    for phrase in (
        "Can you move this thread into that project?",
        "Move this thread into that project if that's okay to do.",
    ):
        box.fill("")
        say(phrase)
        if phrase.startswith("Can"):
            expect_badge(page, "…")
            started = time.monotonic()
            strip("Checking.*move this thread into that project")
            assert time.monotonic() - started >= 0.6
            assert page.evaluate("""() => [...document.querySelectorAll("div")].some(el => {
                const r = el.getBoundingClientRect();
                return r.width > 100 && Math.abs(innerWidth - r.right) < 20 &&
                    Math.abs(innerHeight - r.bottom) < 20;
            })""")
            expect(box).to_be_focused()
            expect(box).to_have_value("")
        expect(box).to_have_value(
            re.compile("move this thread into that project", re.I), timeout=12000
        )
        expect_badge(page, "ON")
        strip("Checking", False)
        assert box.input_value().lower().count("move this thread") == 1
    events = [
        json.loads(line)
        for log in (tmp_path / "debug").glob("voice-*.jsonl")
        for line in log.read_text().splitlines()
    ]
    decisions = [e for e in events if e["event"] == "jev_decision"]
    assert len(decisions) == 2
    for event in decisions:
        step = event["answers"]["step"]
        assert 0 <= step["confidence"] <= 1
        assert step["threshold"] == (0.65 if step["choice"] == "dictate" else 0.8)
        assert event["handoff"] or step["choice"] == "dictate"
        assert "garden club" not in json.dumps(event).lower()


@pytest.mark.parametrize("stuck", [False, True])
def test_close_document(browser, stuck, tmp_path):
    page, visit, say = browser
    visit("""<main><article><h1>Notes</h1>
    <button onclick="window.clicks=(window.clicks||0)+1; if (!window.stuck) this.parentElement.remove()">Close notes</button>
    </article><button>Open file</button></main>""")
    page.evaluate("value => window.stuck = value", stuck)
    say("Iris, close notes")
    if stuck:
        page.wait_for_function("window.clicks === 1", timeout=15000)
        status_reader(page)(r"Answer|Finished|Check the result|Say yes")
        expect(page.get_by_role("heading")).to_be_visible()
        assert page.evaluate("window.clicks") == 1
    else:
        expect(page.get_by_role("heading")).to_have_count(0, timeout=15000)
        expect_badge(page, "ON")
        calls = json.loads((tmp_path / "calls").read_text())
        assert all(isinstance(call["response"], dict) for call in calls)


def test_resize_then_open(browser):
    page, visit, say = browser
    visit(r"""<style>body{display:flex;margin:0;height:560px}main{flex:1}
    aside{width:400px}#bar{width:10px;cursor:col-resize}</style>
    <main>Document</main><div id="bar" role="separator" aria-label="Right pane divider"></div>
    <aside aria-label="Right pane">Notes</aside>
    <script>
    const pane = document.querySelector('aside');
    bar.onpointerdown = e => {
      document.onpointermove = m => {
        if (m.buttons) pane.style.flexBasis = (400 - (m.clientX - e.clientX)) + 'px';
      };
      document.onpointerup = () => {
        document.onpointermove = document.onpointerup = null;
        pane.innerHTML = '<button onclick="document.title=\'History\'">Open history</button>';
      };
    };
    </script>""")
    say("Iris, decrease the right pane size by ten percent and then open history")
    expect(page).to_have_title("History", timeout=25000)
    assert abs(page.locator("aside").bounding_box()["width"] - 360) <= 5
    expect_badge(page, "ON")


def test_clarified_steps(browser, tmp_path):
    page, visit, say = browser
    visit("""<main><h1>Reports</h1>
    <button onclick="this.textContent='River opened'">Open River</button>
    <button onclick="this.textContent='Engine opened'">Open Engine</button></main>""")
    say("Iris, ask me which report to open")
    expect_badge(page, "?")
    say("Open River and then open Engine")
    expect(page.get_by_text("River opened")).to_be_visible(timeout=20000)
    expect(page.get_by_text("Engine opened")).to_be_visible(timeout=20000)
    expect_badge(page, "ON")
    calls = json.loads((tmp_path / "calls").read_text())
    checks = [
        json.loads(call["messages"][0]["content"])
        for call in calls
        if isinstance(call["response"], dict)
    ]
    assert any(
        "engine" in receipt.get("spoken_reply_from_user", "").lower()
        for check in checks
        for receipt in check.get("receipts", [])
    )
