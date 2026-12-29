"""Jev voice scenarios on disposable pages. No desktop keys."""

import json
import re
import time

import pytest
from playwright.sync_api import expect

from test_history import wait_for_toolbar
from test_voice import expect_badge, status_reader, wait_for_key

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
    say("Scroll right pane down a bit", "en-us+f2")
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
    # A fake device cannot change the page. Check actual output as well.
    assert not (tmp_path / "key-events").exists()
    say("Undo")
    wait_for_key(page, tmp_path)
    assert (tmp_path / "key-sent").read_text().splitlines() == ["Ctrl+Z"]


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
    say("Open River and then open Engine", "en-us+f3")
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


@pytest.mark.parametrize("addressed", [False, True])
@pytest.mark.parametrize("topic", ["voice", "map"])
def test_question_destination(browser, addressed, topic):
    page, visit, say = browser
    if topic == "voice":
        visit("""<article><h1>Voice settings</h1>
        <p>Iris recognises speech locally on your computer.</p>
        <textarea aria-label="Message"></textarea></article>""")
        question = "Where does Iris process my voice?"
        answer = "local|computer|device"
    else:
        visit("""<aside><h2>Offline access</h2>
        <p>Keep a copy of the map on this device without a connection.</p></aside>
        <main><textarea aria-label="Notes"></textarea></main>""")
        question = "What does offline access do?"
        answer = "without|connection|map|device"
    box = page.get_by_role("textbox")
    box.focus()
    say(("Iris, " if addressed else "") + question)
    if addressed:
        status_reader(page)(rf"Answer · Finished.*({answer})")
        expect(box).to_have_value("")
    else:
        expect(box).to_have_value(
            re.compile("process my voice|offline access", re.I), timeout=12000
        )
    expect_badge(page, "ON")


def test_feedback_and_commands(browser):
    page, visit, say = browser
    visit("""<main><textarea aria-label="Message"></textarea></main>
    <aside aria-label="Right panel"><button onclick="this.parentElement.remove()">Close right panel</button></aside>""")
    box = page.get_by_role("textbox")
    box.focus()
    say(
        "The new version of Iris is much faster, but why does it keep asking me questions?",
        "en-us+f2",
    )
    expect(box).to_have_value(
        re.compile("new version.*faster.*asking.*questions", re.I), timeout=12000
    )
    original = box.input_value()
    say("Close the right panel")
    expect(page.locator("aside")).to_have_count(0, timeout=12000)
    expect_badge(page, "ON")
    expect(box).to_have_value(original)


def test_resize_with_editor(browser):
    page, visit, say = browser
    visit("""<style>body{display:flex;margin:0;height:560px}main{flex:1}
    aside{width:400px}#bar{width:10px;cursor:col-resize}</style>
    <main><textarea aria-label="Message">Draft</textarea></main>
    <div id="bar" role="separator" aria-label="Right pane divider"></div>
    <aside aria-label="Right pane">Notes</aside>
    <script>
    const pane = document.querySelector('aside');
    bar.onpointerdown = e => {
      document.onpointermove = m => {
        if (m.buttons) pane.style.flexBasis = (400 - (m.clientX - e.clientX)) + 'px';
      };
      document.onpointerup = () => {
        document.onpointermove = document.onpointerup = null;
        document.title = 'Released';
      };
    };
    </script>""")
    box = page.get_by_role("textbox")
    box.focus()
    say("Decrease the right pane size by ten percent")
    expect(page).to_have_title("Released", timeout=15000)
    assert abs(page.locator("aside").bounding_box()["width"] - 360) <= 5
    expect_badge(page, "ON")
    expect(box).to_have_value("Draft")


def test_choose_box(browser, tmp_path):
    page, visit, say = browser
    visit("""<aside><textarea aria-label="Notes"></textarea></aside>
    <main><textarea aria-label="Chat"></textarea>
    <input type="password" aria-label="Secret key"></main>""")
    page.context.service_workers[0].evaluate("port.postMessage({auto:true})")
    say("My sister planted purple flowers in the garden yesterday afternoon")
    strip = status_reader(page)
    strip("Chat.*Notes|Notes.*Chat")
    expect_badge(page, "?")
    assert "Secret key" not in (tmp_path / "calls").read_text()
    say("Chat please")
    chat = page.get_by_label("Chat")
    expect(chat).to_have_value(
        re.compile(
            "my sister planted purple flowers in the garden yesterday afternoon", re.I
        ),
        timeout=18000,
    )
    expect(chat).to_be_focused()
    expect(page.get_by_label("Notes")).to_have_value("")
    expect_badge(page, "ON")
    assert not (tmp_path / "key-sent").exists()


def test_ordinary_link(browser):
    page, visit, say = browser
    visit("""<main><a href="#notes">Send feedback</a></main>""")
    say("Iris, click Send feedback")
    expect(page).to_have_url(re.compile("#notes$"), timeout=15000)
    expect_badge(page, "ON")


@pytest.mark.parametrize(
    "layout,phrase,title,delay",
    [
        (
            '<nav><a href="/reports">Reports</a></nav><main><h1>Overview</h1></main>',
            "Iris, open reports",
            "Quarterly reports",
            220,
        ),
        (
            '<article><h1>Travel guide</h1><footer><a href="/map">City map</a></footer></article>',
            "Iris, open city map",
            "City map of Bristol",
            220,
        ),
        (
            "<main><h1>Home</h1><button>Show details</button></main>",
            "Iris, show details",
            "Item details",
            0,
        ),
    ],
    ids=["reports", "map", "instant"],
)
def test_navigation(browser, tmp_path, layout, phrase, title, delay):
    page, visit, say = browser
    if delay:
        (tmp_path / "delayed-navigation").touch()
    visit(layout)
    page.evaluate(
        """([title, delay]) => {
            window.clicks = 0;
            document.querySelector('a,button').onclick = e => {
                e.preventDefault();
                window.clicks++;
                const update = () => document.querySelector('h1').textContent = title;
                if (delay) setTimeout(update, delay);
                else update();
            };
        }""",
        [title, delay],
    )
    say(phrase)
    expect(page.get_by_role("heading")).to_have_text(title, timeout=15000)
    expect_badge(page, "ON")
    assert page.evaluate("clicks") == 1


@pytest.mark.parametrize("reply", ["Okay", "Okay cancel"])
def test_button_approval(browser, reply):
    page, visit, say = browser
    visit(
        """<article>Meeting note<button onclick="document.title='Activated';this.parentElement.replaceWith('Note deleted')">Delete note</button></article>"""
    )
    say("Iris, please delete the note")
    expect_badge(page, "?")
    expect(page).not_to_have_title("Activated")
    say(reply)
    if reply == "Okay":
        expect(page).to_have_title("Activated", timeout=12000)
        expect_badge(page, "ON")
    else:
        page.wait_for_timeout(4500)
        expect(page).not_to_have_title("Activated")


@pytest.mark.parametrize(
    "phrase, key",
    [
        ("Zoom in", "Ctrl+Equal"),
        ("Zoom out", "Ctrl+Minus"),
    ],
)
def test_zoom(browser, tmp_path, phrase, key):
    page, visit, say = browser
    visit("<main>Reading list</main>")
    say(phrase)
    wait_for_key(page, tmp_path)
    assert (tmp_path / "key-sent").read_text().splitlines() == [key]


@pytest.mark.parametrize(
    "phrase",
    ["The zoom feature needs work", "Why does the page zoom change so often?"],
)
def test_zoom_dictation(browser, tmp_path, phrase):
    page, visit, say = browser
    visit('<textarea aria-label="Message"></textarea>')
    box = page.get_by_role("textbox")
    box.focus()
    say(phrase)
    expect(box).to_have_value(re.compile(phrase.rstrip("?"), re.I), timeout=15000)
    expect_badge(page, "ON")
    assert not (tmp_path / "key-sent").exists()


@pytest.mark.parametrize(
    "phrase",
    [
        "Down two lines",
        "Down to the bottom",
        "Scroll right pane down",
        "Scroll contributing dot M D down",
    ],
)
def test_natural_scroll(browser, phrase):
    page, visit, say = browser
    visit("""<nav style="float:left;width:24%">Files</nav>
    <main aria-label="Contributing.md" style="height:300px;overflow:auto">
      <button>Copy</button><article style="height:2000px">Instructions</article>
    </main>""")
    say(phrase, "en-us" if phrase == "Down two lines" else "en-gb")
    page.wait_for_function(
        "document.querySelector('main').scrollTop > 0", timeout=18000
    )
    expect_badge(page, "↕")
    position = page.locator("main").evaluate("el => el.scrollTop")
    if "bottom" in phrase:
        assert position >= 1700
    elif phrase.startswith("Down"):
        assert position < 150


def test_navigation_prose(browser):
    page, visit, say = browser
    visit("<textarea autofocus></textarea>")
    page.evaluate("location.hash = 'draft'")
    say("Go back to the first idea and expand it")
    expect(page.get_by_role("textbox")).to_have_value(
        re.compile("go back to the first idea and expand it", re.I), timeout=15000
    )
    expect(page).to_have_url("https://garden.test/#draft")


@pytest.mark.parametrize(
    "phrase",
    [
        "Collapse the extension folder",
        "Click the extension folder",
        "Open the extension folder",
    ],
)
def test_expanded_folder(browser, phrase):
    page, visit, say = browser
    visit("""<div role="tree"><div role="treeitem" tabindex="0" aria-expanded="true"
    onclick="this.ariaExpanded = String(this.ariaExpanded !== 'true'); document.title = String(++window.count)">Extension</div></div>
    <script>window.count=0</script>""")
    say(phrase)
    item = page.get_by_role("treeitem")
    if phrase.startswith("Open"):
        worker = page.context.service_workers[0]
        deadline = time.monotonic() + 15
        while not worker.evaluate(
            "current.request > 0 && current.state === 'listening'"
        ):
            assert time.monotonic() < deadline
            page.wait_for_timeout(50)
        expect(item).to_have_attribute("aria-expanded", "true")
    else:
        expect(item).to_have_attribute("aria-expanded", "false", timeout=14000)
    expect_badge(page, "ON")
    assert page.evaluate("window.count") == (0 if phrase.startswith("Open") else 1)


def test_collapse_details(browser):
    page, visit, say = browser
    visit(
        "<article><details open><summary>Summer</summary><p>July</p></details></article>"
    )
    say("Iris, collapse the summer heading", "en-gb-scotland")
    expect(page.get_by_text("July")).to_be_hidden(timeout=14000)
    expect_badge(page, "ON")


def test_absent_folder(browser):
    page, visit, say = browser
    visit("<main><h1>Empty library</h1></main>")
    say("Iris, collapse the winter folder")
    status_reader(page)("winter")
    assert not page.evaluate("word => window.find(word)", "winter")


def test_decline_clear(browser, tmp_path):
    page, visit, say = browser
    visit('<textarea aria-label="Notes">Original</textarea>')
    box = page.get_by_role("textbox")
    box.focus()
    say("Iris, please clear the entire text box")
    expect_badge(page, "?")
    status_reader(page)("Clear the entire")
    preview = wait_for_toolbar(page, "Waiting for your answer")
    say("No")
    # Iris may ask what to do instead. Dismiss that follow-up by voice.
    result = wait_for_toolbar(page, "Listening|Waiting for your answer", preview)
    if "Waiting for your answer" in result:
        say("Stop")
        expect_badge(page, "ON")
    expect(box).to_have_value("Original")
    assert not (tmp_path / "key-events").exists()
    say("Iris help learned commands")
    status_reader(page)("This site")
    expect(box).to_have_value("Original")
