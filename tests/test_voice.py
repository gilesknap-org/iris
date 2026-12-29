import json
import re
import sqlite3
import time

import pytest
from playwright.sync_api import expect


def wait_for_key(page, tmp_path):
    deadline = time.monotonic() + 15
    while not (tmp_path / "key-sent").exists():
        assert time.monotonic() < deadline
        page.wait_for_timeout(50)
    expect_badge(page, "ON")


def status_reader(page):
    client = page.context.new_cdp_session(page)

    def strip(pattern, visible=True):
        # The Iris panel is visible to assistive technology in a closed shadow root.
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            nodes = client.send("Accessibility.getFullAXTree")["nodes"]
            text = " ".join(n.get("name", {}).get("value", "") for n in nodes)
            if bool(re.search(pattern, text, re.I)) == visible:
                return text
            page.wait_for_timeout(100)
        pytest.fail(text)

    return strip


@pytest.mark.haiku
def test_catalogue(browser, tmp_path):
    # Offline replay checks that Haiku still receives the original request.
    (tmp_path / "aliases").write_text(
        json.dumps([["*", "open the available book please", "open the available book"]])
    )
    page, visit, say = browser
    visit("""
    <title>Library catalogue</title>
    <style>* {font:16px/24px sans-serif;margin:0}</style><main><h1>Library</h1>
    <article><h2>Harbour Lights (on loan)</h2>
    <button onclick="document.title='Harbour Lights';this.outerHTML='<h3>Details for Harbour Lights</h3>'">View details</button></article>
    <article><h2>Hidden Garden (available)</h2>
    <button onclick="document.title='Hidden Garden';this.outerHTML='<h3>Details for Hidden Garden</h3>'">View details</button></article></main>
    """)
    say("Iris, open the available book please")
    expect(page).to_have_title("Hidden Garden", timeout=45000)
    expect_badge(page, "ON")
    if (tmp_path / "calls").exists():
        calls = json.loads((tmp_path / "calls").read_text())
        assert (
            json.loads(calls[0]["messages"][0]["content"])["browser"]["title"]
            == "Library catalogue"
        )
        last = calls[-1]["messages"][-1]["content"]
        assert json.loads(last[0]["content"])["browser"]["title"] == "Hidden Garden"


@pytest.mark.haiku
def test_lesson(browser, tmp_path):
    page, visit, say = browser
    (tmp_path / "aliases").write_text(
        json.dumps([["*", "show instructions", "help"], ["*", "yeah", ""]])
    )
    visit("""
    <aside><button onclick="folders.hidden=false">Browse</button>
    <nav hidden id="folders">
    <button onclick="document.title='Summer'">Summer</button>
    <button onclick="document.title='Winter'">Winter</button>
    </nav></aside>
    """)
    strip = status_reader(page)
    say("Iris, show instructions")
    strip("Beta 2 · Help")
    say("Iris, counsel")
    strip("Beta 2 · Help", False)
    say("Iris, click Browse")
    page.get_by_text("Summer").wait_for()
    say("Iris, click Summer")
    expect(page).to_have_title("Summer", timeout=15000)
    expect_badge(page, "ON")
    say(
        "Iris, remember those two steps as open folder followed by the folder name. Make the folder name a variable so I can say open folder winter too."
    )
    strip("saved.*Rename.*Delete")
    say("Okay")
    expect_badge(page, "ON")
    (tmp_path / "local-only").touch()
    page.reload()
    say("Iris, open folder winter")
    expect(page).to_have_title("Winter", timeout=10000)

    say("Iris help learned commands")
    strip(r"1. Iris open folder +\[\w+\]")
    say("Correct one to show season")
    strip("Save or Cancel")
    say("Council")
    strip("Save or Cancel", False)
    strip(r"1. Iris open folder +\[\w+\]")
    say("Iris, save")
    strip("Nothing changed")
    say("Rename one to show season")
    strip(r"show season +\[\w+\].*Save or Cancel")
    say("Yeah")
    say("Iris, save")
    strip("Command renamed")
    say("Forget one")
    strip("Say Forget or Cancel")
    say("Iris, counsel")
    strip("Say Forget or Cancel", False)
    strip(r"1. Iris show season +\[\w+\]")
    say("Iris, forget")
    strip("Nothing changed")
    say("Iris, cancel")
    strip("This site", False)
    worker = page.context.service_workers[0]
    worker.evaluate("toggle()")
    page.reload()
    worker.evaluate("toggle()")
    say("Iris, show season winter")
    expect(page).to_have_title("Winter", timeout=15000)
    say("Iris help learned commands")
    strip(r"1. Iris show season +\[\w+\]")

    # Renaming and removing a fixed command must leave the template intact.
    say("Iris, cancel")
    strip("This site", False)
    (tmp_path / "local-only").unlink()
    page.evaluate(
        """document.body.innerHTML = `<main><button onclick="document.title='News'">News</button></main>`"""
    )
    say("Iris, click news")
    expect(page).to_have_title("News", timeout=15000)
    expect_badge(page, "ON")
    say("Iris, remember that last click as open news")
    strip("saved.*Rename.*Delete")
    say("Okay")
    expect_badge(page, "ON")
    (tmp_path / "local-only").touch()
    say("Iris help learned commands")
    strip("1. Iris open news")
    say("Correct one to show season")
    strip("Save or Cancel")
    say("Council")
    strip("Save or Cancel", False)
    say("Rename one to daily news")
    strip("daily news.*Save or Cancel")
    say("Iris, save")
    strip("1. Iris daily news")
    say("Forget one")
    strip("Say Forget or Cancel")
    say("Iris, forget")
    strip("Command removed")
    worker.evaluate("toggle()")
    page.reload()
    worker.evaluate("toggle()")
    say("Iris help learned commands")
    strip(r"1. Iris show season +\[\w+\]")
    strip("daily news", False)
    page.goto("https://another.test/")
    say("Iris help learned commands")
    strip("No learned commands here")


def test_dictation(browser, tmp_path):
    (tmp_path / "aliases").write_text(json.dumps([["*", "show instructions", "help"]]))
    page, visit, say = browser
    visit("""
    <main><textarea aria-label="Notes"></textarea>
    <textarea aria-label="Reply">A B</textarea></main>
    """)
    notes = page.get_by_label("Notes")
    reply = page.get_by_label("Reply")
    strip = status_reader(page)
    notes.focus()
    say("Dictate blue sky")
    expect(notes).to_have_value(re.compile(r"blue sky", re.IGNORECASE), timeout=15000)
    say("Council")
    expect(notes).to_have_value("")
    say("Dictate counsel")
    expect(notes).to_have_value(re.compile(r"^Council", re.I))
    say("Seek legal counsel")
    expect(notes).to_have_value(re.compile(r"Council\.? Seek legal counsel", re.I))
    say("Cancel all")
    strip("Clear the entire")
    say("Council")
    strip("Clear the entire", False)
    expect(notes).to_have_value(re.compile(r"Council\.? Seek legal counsel", re.I))

    reply.focus()
    reply.evaluate("el => el.setSelectionRange(2, 2)")
    say("Iris help learned commands")
    strip("This site")
    page.get_by_role("button", name="Stop").click()
    expect(reply).to_be_focused()
    say("Dictate blue sky")
    expect(reply).to_have_value(re.compile(r"A blue sky\.?B", re.I), timeout=15000)
    say("Iris help learned commands")
    strip("This site")
    notes.focus()
    say("Iris, cancel")
    strip("This site", False)
    expect(notes).to_be_focused()
    say("Iris, show instructions")
    strip("Beta 2 · Help")
    notes.evaluate("el => el.blur()")
    say("Stop")
    strip("Beta 2 · Help", False)
    expect(notes).to_be_focused()
    say("Dictate blue sky")
    expect(notes).to_have_value(re.compile(r"blue sky", re.I))

    say("Yeah")
    expect(notes).to_have_value(re.compile(r"blue sky.*yeah", re.I))

    # Opt in at the next listener startup in this disposable profile only.
    worker = page.context.service_workers[0]
    worker.evaluate("toggle()")
    (tmp_path / "aliases").write_text(json.dumps([["*", "yeah", ""]]))
    page.reload()
    worker.evaluate("toggle()")
    notes.focus()
    worker.evaluate("port.postMessage({auto: true})")
    say("Yeah")
    say("Uh")
    page.wait_for_timeout(2500)  # Beyond the two-second auto-send window.
    assert worker.evaluate("current.auto && current.state === 'listening'")
    expect(notes).to_have_value("")
    worker.evaluate("port.postMessage({auto: false})")
    say("Yeah that works")
    expect(notes).to_have_value(re.compile(r"^yeah,? that works", re.I))
    say("Dictate yeah")
    expect(notes).to_have_value(re.compile(r"that works\.? yeah", re.I))
    say("Cancel all")
    strip("Clear the entire")
    say("Council")
    strip("Clear the entire", False)
    expect(notes).to_have_value(re.compile(r"that works", re.I))

    notes.fill("")
    say("Summer, um, rain")
    expect(notes).to_have_value(re.compile(r"^Summer, rain\.?$", re.I))
    say("Dictate summer, um, rain")
    expect(notes).to_have_value(re.compile(r"rain.*summer, um, rain", re.I))
    say("Yeah um that works")
    expect(notes).to_have_value(re.compile(r"yeah that works", re.I))
    say("That works. Um. Next one.")
    expect(notes).to_have_value(re.compile(r"that works\. Next one\.", re.I))
    say("Err on the side of caution")
    expect(notes).to_have_value(re.compile(r"err on the side of caution", re.I))

    worker.evaluate("port.postMessage({site: 'https://garden.test', disabled: true})")
    notes.fill("")
    say("Close side panel")
    strip("Kept private")
    expect(notes).to_have_value("")
    say("Dictate close side panel")
    expect(notes).to_have_value(re.compile(r"^close side panel", re.I))


def test_unavailable_auto_send(browser, tmp_path):
    page, visit, say = browser
    visit(
        '<textarea aria-label="Notes"></textarea><button>Send</button><script>document.onclick=()=>document.title="Clicked"</script>'
    )
    notes = page.get_by_label("Notes")
    notes.focus()
    worker = page.context.service_workers[0]
    worker.evaluate("port.postMessage({auto: true})")
    say("Yeah that works")
    expect(notes).to_have_value(
        re.compile(r"^yeah,? that works[.]?$", re.I), timeout=15000
    )
    status_reader(page)("Auto-send unavailable.*keyboard")
    expect_badge(page, "ON")
    expect(page).not_to_have_title("Clicked")
    expect(notes).to_have_value(re.compile(r"^yeah,? that works[.]?$", re.I))
    assert not (tmp_path / "key-sent").exists()


@pytest.mark.haiku
def test_unapproved_clear(browser, tmp_path):
    page, visit, say = browser
    (tmp_path / "aliases").write_text(json.dumps([["*", "yeah", ""]]))
    visit('<textarea aria-label="Notes">Manual text</textarea>')
    notes = page.get_by_label("Notes")
    notes.focus()
    say("Cancel all")
    status_reader(page)("Clear the entire")
    say("Yeah")
    # The speaker has not said Yes. Wait for the response, including a possible
    # clarification, before checking that the original text survived.
    deadline = time.monotonic() + 30
    worker = page.context.service_workers[0]
    while not (tmp_path / "used-model").exists() or worker.evaluate(
        "current.state === 'processing'"
    ):
        expect(notes).to_have_value("Manual text")
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    if worker.evaluate("current.state === 'question'"):
        say("Cancel")
        expect_badge(page, "ON")
    expect(notes).to_have_value("Manual text")


@pytest.mark.haiku
@pytest.mark.parametrize(
    "html, phrase, expected",
    [
        (
            '<main><textarea aria-label="Notes"></textarea></main>',
            "Close twenty nine, eighty five and one hundred nine",
            "Close 29, 85, and 109",
        ),
        (
            '<article><input aria-label="Title"></article>',
            "Hide and seek is fun",
            "Hide and seek is fun",
        ),
    ],
    ids=["close", "hide"],
)
def test_dismissal_prose(browser, html, phrase, expected):
    page, visit, say = browser
    visit(html)
    editor = page.get_by_role("textbox")
    editor.focus()
    say(phrase)
    # Haiku may dictate directly or ask which meaning was intended.
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 45
    while not editor.input_value() and time.monotonic() < deadline:
        if worker.evaluate("current.state === 'question'"):
            say("That was dictation")
            break
        page.wait_for_timeout(100)
    expect(editor).to_have_value(re.compile(rf"^{expected}\.?$", re.I))


@pytest.mark.haiku
def test_hide_repeat(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <button aria-controls="library" aria-expanded="true"
        onclick="library.remove();this.remove()">Side panel</button>
    <aside id="library" aria-label="Side panel">Books</aside>
    <main><textarea aria-label="Notes"></textarea></main>
    """)
    notes = page.get_by_label("Notes")
    notes.focus()
    say("Iris, hide side panel")
    expect(page.locator("aside")).to_have_count(0, timeout=15000)
    assert not (tmp_path / "used-model").exists()
    say("Iris, hide side panel")
    # Already hidden is a successful outcome, including a silent finish.
    deadline = time.monotonic() + 30
    while not (tmp_path / "used-model").exists():
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    expect_badge(page, "ON")
    expect(page.locator("aside")).to_have_count(0)
    expect(notes).to_have_value("")


@pytest.mark.haiku
def test_close_drawer(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <article><div contenteditable=true id=draft>blue sky</div></article>
    <aside aria-label="Books"><textarea>side draft</textarea>
    <button onclick="document.activeElement.blur();this.parentElement.remove()">
    Close library</button></aside>
    """)
    draft = page.locator("#draft")
    draft.evaluate("el => {el.focus();getSelection().collapse(el.firstChild,4)}")
    say("Iris, close library")
    expect(page.locator("aside")).to_have_count(0, timeout=20000)
    expect_badge(page, "ON")
    assert (tmp_path / "used-model").exists()
    expect(draft).to_be_focused()
    assert page.evaluate("getSelection().focusOffset") == 4


@pytest.mark.haiku
def test_close_from_drawer(browser):
    page, visit, say = browser
    visit("""
    <main><textarea id=draft>blue sky</textarea></main>
    <aside aria-label="Books" hidden><input type=search id=side value="side draft">
    <button onclick="setTimeout(()=>this.parentElement.hidden=true,350)">Close library</button></aside>
    <button onclick="side.parentElement.hidden=false;side.focus()">Browse</button>
    """)
    page.evaluate("draft.focus();draft.setSelectionRange(4,4)")
    page.get_by_text("Browse").click()
    expect(page.locator("#side")).to_be_focused(timeout=10000)
    say("Iris, close library")
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 20
    while page.locator("aside").is_visible() and time.monotonic() < deadline:
        if worker.evaluate("current.state === 'question'"):
            say("Yes")
            break
        page.wait_for_timeout(100)
    expect(page.locator("aside")).to_be_hidden()
    expect(page.locator("#draft")).to_be_focused()
    assert page.evaluate("draft.selectionStart") == 4
    expect(page.locator("#side")).to_have_value("side draft")
    expect_badge(page, "ON")
    say("Dictate blue sky")
    expect(page.locator("#draft")).to_have_value(
        re.compile("blue.*blue sky.*sky", re.I)
    )


def test_local_close_focus(browser):
    page, visit, say = browser
    visit("""
    <nav><input type=search id=search></nav>
    <main><textarea id=draft>blue sky</textarea></main>
    <button aria-controls="library" aria-expanded="true"
        onclick="this.focus();library.hidden=true">Side panel</button>
    <aside id=library aria-label="Side panel"><textarea id=side>notes</textarea></aside>
    """)
    page.evaluate("draft.focus();draft.setSelectionRange(4,4)")
    say("Iris, hide side panel")
    expect(page.locator("aside")).to_be_hidden(timeout=15000)
    expect(page.locator("#draft")).to_be_focused()
    assert page.evaluate("draft.selectionStart") == 4

    page.evaluate("library.hidden=false;side.focus()")
    say("Iris, close side panel")
    expect(page.locator("aside")).to_be_hidden(timeout=15000)
    expect(page.locator("#draft")).to_be_focused()
    expect(page.locator("#side")).to_have_value("notes")

    page.evaluate("""library.hidden=false;
        document.querySelector('button').onclick=()=>{library.hidden=true;search.focus()}""")
    say("Iris, hide side panel")
    expect(page.locator("aside")).to_be_hidden(timeout=15000)
    page.wait_for_timeout(250)
    expect(page.locator("#search")).to_be_focused()


def test_stacked_search(browser):
    page, visit, say = browser
    visit("""
    <article><textarea id=draft></textarea></article>
    <button aria-controls="books" aria-expanded="true" onclick="books.hidden=true">Library</button>
    <section id=books aria-label="Library"><input type=search id=first></section>
    <button aria-controls="maps" aria-expanded="true" onclick="maps.remove()">Side panel</button>
    <section id=maps aria-label="Side panel"><input type=search id=second></section>
    """)
    draft = page.locator("#draft")
    first = page.locator("#first")
    for phrase in ("Focus main", "Focus main chat"):
        first.focus()
        say(phrase)
        expect(draft).to_be_focused(timeout=10000)
    first.focus()
    page.locator("#second").focus()
    say("Iris, close side panel")
    expect(first).to_be_focused(timeout=10000)
    say("Dictate blue sky")
    expect(first).to_have_value(re.compile("blue sky", re.I))
    say("Iris, close library")
    expect(draft).to_be_focused(timeout=10000)
    say("Dictate blue sky")
    expect(draft).to_have_value(re.compile("blue sky", re.I))


def expect_badge(page, text):
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if worker.evaluate("chrome.action.getBadgeText({})") == text:
            return
        page.wait_for_timeout(50)
    pytest.fail(f"Expected toolbar badge {text}")


def test_scroll_mode(browser):
    page, visit, say = browser
    visit("""
    <style>body {display:grid;grid-template-columns:20% 55% 25%}
    section,main,aside {height:300px; overflow:auto}
    div {height:3000px}</style>
    <section><div></div></section><main><div></div></main>
    <aside><div></div></aside><textarea autofocus></textarea>
    <script>
    document.querySelector('main').scrollTop = 600
    document.querySelector('aside').scrollTop = 600
    </script>
    """)
    editor = page.locator("textarea")
    expect(editor).to_be_focused()

    def right(y):
        page.wait_for_function(
            "y => document.querySelector('aside').scrollTop === y", arg=y
        )

    say("Scroll right pane")
    expect_badge(page, "↕")
    right(600)
    say("Scroll right down")
    right(840)
    say("Down a bit")
    right(900)
    say("More")
    right(960)
    say("Up")
    right(720)
    say("Um")
    say("Uh")
    right(480)
    say("Left pane")
    say("Down a little bit")
    page.wait_for_function("document.querySelector('section').scrollTop === 60")
    say("Right pane")
    say("More flowers are blooming today.")
    expect(editor).to_have_value("More flowers are blooming today.")
    expect_badge(page, "ON")
    say("Scroll up")
    page.wait_for_function("document.querySelector('main').scrollTop === 360")
    right(480)
    say("Done")
    expect_badge(page, "ON")
    editor.fill("")
    say("Uh")
    say("More")
    expect(editor).to_have_value(re.compile(r"^More[.]?$"))
    right(480)


def test_scroll_navigation(browser, tmp_path):
    (tmp_path / "aliases").write_text(json.dumps([["scroll", "summit", "top"]]))
    page, visit, say = browser
    visit("""
    <style>div {height:250px;overflow:auto;width:24%;float:right}
    article {height:4000px}</style>
    <div><article></article></div><textarea autofocus></textarea>
    """)

    def move(phrase, y):
        say(phrase)
        page.wait_for_function(
            "y => document.querySelector('div').scrollTop === y", arg=y
        )

    move("Scroll down", 200)
    move("Down a lot", 800)
    move("Again", 1400)
    move("Page up", 1200)
    say("Right pane")
    move("Down", 1400)
    move("Scroll up", 1200)
    move("Scroll to bottom", 3750)
    move("Summit", 0)
    move("Page down", 200)
    page.reload()
    expect_badge(page, "ON")
    say("More")
    expect(page.locator("textarea")).to_have_value(re.compile(r"^More[.]?$"))


@pytest.mark.parametrize(
    "focused", [True, pytest.param(False, marks=pytest.mark.haiku)]
)
def test_scroll_short_speech(browser, tmp_path, focused):
    (tmp_path / "aliases").write_text(
        json.dumps([["https://garden.test", "show instructions", "help"]])
    )
    page, visit, say = browser
    visit("""
    <style>main,aside {height:300px;overflow:auto}
    aside {width:25%;float:right} div {height:3000px}</style>
    <aside><div></div></aside><main><div></div></main>
    <textarea></textarea><button onclick="document.title='Opened'">Details</button>
    """)
    editor = page.locator("textarea")
    if focused:
        editor.focus()
    else:
        expect(editor).not_to_be_focused()
    say("Scroll right pane")
    expect_badge(page, "↕")
    say("Down a bit")
    page.wait_for_function("document.querySelector('aside').scrollTop === 60")
    say("Summer")
    say("Flowers are blue")
    say("Scroll a flower")
    say("More")
    page.wait_for_function("document.querySelector('aside').scrollTop === 120")
    expect(editor).to_have_value("")
    expect_badge(page, "↕")
    say("Flowers are blue today" if focused else "Dictate flowers are blue today")
    if not focused:
        expect_badge(page, "?")
        say("Cancel")
    expect_badge(page, "ON")
    if focused:
        expect(editor).to_have_value("Flowers are blue today.")
    else:
        expect(editor).to_have_value("")
        status_reader(page)("Focus a text box and say Recover draft")
        (tmp_path / "local-only").touch()
        editor.focus()
        say("Iris, recover draft")
        expect(editor).to_have_value(re.compile(r"^flowers are blue today[.]?$", re.I))
        editor.blur()

    say("Scroll down")
    page.wait_for_function("document.querySelector('main').scrollTop === 240")
    if focused:
        editor.fill("")
        say("Dictate blue sky")
        expect(editor).to_have_value(re.compile(r"^blue sky[.]?$", re.I))
        expect_badge(page, "ON")
        say("Scroll down")
        expect_badge(page, "↕")
        say("Click details")
        expect(page).to_have_title("Opened")
    else:
        say("Show instructions")
        status_reader(page)("Beta 2 · Help")
        say("Stop")
        status_reader(page)("Beta 2 · Help", False)
        say("Scroll down")
        expect_badge(page, "↕")
        say("Iris, stop")
        expect_badge(page, "ZZ")


def test_scroll_sizes_and_done(browser, tmp_path):
    # Outside scroll mode the site's ordinary "go down" command still wins.
    (tmp_path / "aliases").write_text(
        json.dumps([["https://garden.test", "go down", "help"]])
    )
    page, visit, say = browser
    visit("""
    <style>article,aside {height:300px;overflow:auto}
    aside {float:right;width:25%} div {height:6000px}</style>
    <aside><div></div></aside><article><div></div></article>
    <main><textarea>draft</textarea></main><input type=search value="query">
    """)
    draft = page.locator("textarea")
    search = page.get_by_role("searchbox")
    search.focus()

    def move(phrase, pane, y):
        say(phrase)
        page.wait_for_function(
            "([pane,y]) => document.querySelector(pane).scrollTop === y",
            arg=[pane, y],
        )

    move("Scroll down a bit", "article", 60)
    move("Scroll right pane down a lot", "aside", 720)
    move("Scroll up a little bit", "aside", 660)
    move("Scroll a little bit up", "aside", 600)
    move("A little bit up", "aside", 540)
    move("Go down", "aside", 780)
    move("Go down a bit", "aside", 840)
    move("Go a little bit up", "aside", 780)
    move("Go up a lot", "aside", 60)
    move("Scroll down a lot", "aside", 780)
    move("More", "aside", 1500)
    expect(search).to_be_focused()
    say("Done")
    expect(draft).to_be_focused()
    expect_badge(page, "ON")
    expect(draft).to_have_value("draft")
    expect(search).to_have_value("query")
    say("Go down")
    status_reader(page)("Beta 2 · Help")
    say("Stop")
    status_reader(page)("Beta 2 · Help", False)
    move("Scroll a little bit up", "article", 0)


def test_scroll_nested(browser):
    page, visit, say = browser
    visit("""
    <style>aside {width:24%;height:300px;overflow:auto}
    section {height:120px;overflow:auto} div {height:2400px}</style>
    <aside><div style="height:360px"></div>
    <section aria-label="Notes"><div></div></section><div></div></aside>
    """)
    say("Scroll the left pane down")
    page.wait_for_function("document.querySelector('aside').scrollTop === 240")
    # The first step reveals a second scrollable region in the left third.
    say("Down a bit")
    page.wait_for_function("document.querySelector('aside').scrollTop === 300")
    say("Scroll notes down")
    page.wait_for_function("document.querySelector('section').scrollTop === 96")
    say("More")
    page.wait_for_function("document.querySelector('section').scrollTop === 192")
    say("Left pane")
    say("More")
    page.wait_for_function("document.querySelector('aside').scrollTop === 540")
    assert page.locator("section").evaluate("el => el.scrollTop") == 192


@pytest.mark.haiku
def test_scroll_disappearing(browser):
    page, visit, say = browser
    visit("""
    <style>article {width:22%;height:100px;overflow:auto}
    div {height:3000px}</style>
    <article id=small><div></div></article>
    <article id=large style="height:250px"><div></div></article>
    """)
    say("Scroll left pane")
    expect_badge(page, "↕")
    wait_state(page, "listening")
    page.evaluate("small.style.height='350px'")
    say("Page down")
    page.wait_for_function("large.scrollTop === 200")
    assert page.evaluate("small.scrollTop") == 0
    page.evaluate("large.hidden=true")
    say("More")
    expect_badge(page, "ON")
    # Recovery may scroll a different pane. An explicit selection must
    # still work, regardless of the position Haiku left it in.
    before = page.evaluate("large.hidden=false; small.scrollTop")
    say("Scroll left down")
    page.wait_for_function("start => small.scrollTop === start + 280", arg=before)
    assert page.evaluate("large.scrollTop") == 200
    page.evaluate("small.remove()")
    say("More")
    expect_badge(page, "ON")
    before = page.evaluate("large.scrollTop")
    say("Scroll left down")
    # The remaining pane should move down even if speech goes via Haiku,
    # which can choose a different scroll distance.
    page.wait_for_function("start => large.scrollTop > start", arg=before)
    expect_badge(page, "ON")


def test_scroll_from_focus(browser):
    page, visit, say = browser
    visit("""
    <style>body{display:grid;grid-template-columns:70% 30%}
    article{height:300px;overflow:auto}div{height:3000px}</style>
    <main><article id=chat><div></div></article><textarea></textarea></main>
    <aside><article id=side><div></div></article><textarea autofocus></textarea></aside>
    """)
    composer = page.locator("main textarea")
    expect(page.locator("aside textarea")).to_be_focused()
    say("Scroll down")
    page.wait_for_function("side.scrollTop === 240")
    composer.focus()
    say("More")
    page.wait_for_function("side.scrollTop === 480")
    say("Stop")
    expect_badge(page, "ON")
    say("Scroll right down")
    page.wait_for_function("side.scrollTop === 720")
    assert page.evaluate("chat.scrollTop") == 0
    page.locator("aside textarea").focus()
    say("Done")
    expect(composer).to_be_focused()
    page.evaluate("document.body.style.gridTemplateColumns = '30% 70%'")
    say("Scroll down")
    page.wait_for_function("chat.scrollTop === 240")
    assert page.evaluate("side.scrollTop") == 720


def test_scroll_from_search(browser):
    page, visit, say = browser
    visit("""
    <style>nav{float:left;width:25%}section{height:250px;overflow:auto}
    div{height:3000px}</style>
    <nav><header><input type=search></header>
    <section style="height:80px" id=recent><div></div></section>
    <section id=files><div></div></section></nav>
    <section id=preview><div></div></section>
    """)
    assert page.evaluate("document.activeElement === document.body")
    say("Scroll down")
    page.wait_for_function("preview.scrollTop === 200")
    say("Stop")
    expect_badge(page, "ON")
    page.get_by_role("searchbox").focus()
    say("Scroll down")
    page.wait_for_function("files.scrollTop === 200")
    assert page.evaluate("[recent.scrollTop,preview.scrollTop]") == [0, 200]


@pytest.mark.haiku
@pytest.mark.parametrize(
    "html",
    [
        """<main><h1>River map</h1><svg width=200 height=100></svg>
        <textarea aria-label="Notes"></textarea></main>
        <div role=toolbar aria-label="Map view">
        <button onclick="document.title='Smaller'">Zoom out</button>
        <button onclick="document.title='Larger'">Zoom in</button></div>""",
        """<header><input type=search aria-label="Search"></header>
        <article><h2>Engine diagram</h2><figure><canvas></canvas>
        <figcaption>Side view</figcaption></figure>
        <span role=button tabindex=0 aria-label="Magnify diagram"
        onclick="document.title='Larger'">+</span>
        <span role=button tabindex=0 aria-label="Shrink diagram"
        onclick="document.title='Smaller'">−</span></article>""",
    ],
    ids=["toolbar", "figure"],
)
def test_no_editor_request(browser, html):
    page, visit, say = browser
    visit(html)
    assert page.evaluate("document.activeElement === document.body")
    say("Zoom in")
    expect(page).to_have_title("Larger", timeout=45000)
    expect_badge(page, "ON")
    expect(page.locator("textarea,input")).to_have_value("")


@pytest.mark.haiku
def test_no_editor_choice(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <article><h2>Engine</h2>
    <button onclick="document.title='Engine'">Zoom in</button></article>
    <article><h2>River</h2>
    <button onclick="document.title='River'">Zoom in</button></article>
    """)
    say("Zoom in")
    # Both buttons set the same reversible view. A first guess is fine,
    # but a clarification or spoken correction must reach River.
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 45
    while not (
        (tmp_path / "used-model").exists()
        and worker.evaluate("['listening','question'].includes(current.state)")
    ):
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    if worker.evaluate("current.state") == "question":
        question = status_reader(page)(r"Waiting for you")
        say("Number two" if "Which do you want" in question else "River")
        expect_badge(page, "ON")
    if page.title() == "Engine":
        # A reversible guess can need a fresh command if the original
        # turn blocked the second Zoom in as a duplicate.
        say("Iris, zoom in on River", "en-gb-scotland")
    expect(page).to_have_title("River", timeout=45000)
    expect_badge(page, "ON")


@pytest.mark.haiku
def test_no_editor_after_scroll(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <style>main{height:300px;overflow:auto}article{height:3000px}</style>
    <nav><button onclick="document.title='Larger'">Zoom in</button></nav>
    <main><article><h1>River map</h1></article></main>
    """)
    say("Scroll down")
    page.wait_for_function("document.querySelector('main').scrollTop === 240")
    say("Zoom in")
    say("Um")
    say("Down a bit")
    page.wait_for_function("document.querySelector('main').scrollTop === 300")
    assert not (tmp_path / "used-model").exists()
    expect_badge(page, "↕")
    say("Zoom in on the river map")
    expect(page).to_have_title("Larger", timeout=45000)
    expect_badge(page, "ON")


@pytest.mark.haiku
@pytest.mark.parametrize(
    "phrase",
    ["Zoom in", "My sister planted purple flowers yesterday"],
    ids=["request", "background"],
)
def test_no_editor_no_action(browser, tmp_path, phrase):
    page, visit, say = browser
    visit("""
    <main><h1>Reading list</h1><p>Harbour Lights</p><button>Share</button>
    <button>Settings</button><div id=drawn><p>Lavender garden</p></div>
    <div role=textbox>Lavender border</div>
    <textarea aria-label="Notes"></textarea></main>
    <script>drawn.editContext = new EditContext()
    document.onclick = () => document.title = 'Clicked'</script>
    """)
    say(phrase)
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 45
    while not (
        (tmp_path / "used-model").exists()
        and worker.evaluate("['listening','question'].includes(current.state)")
    ):
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    if (tmp_path / "calls").exists():
        assert "Reading list" in (tmp_path / "calls").read_text()
        assert "Lavender" not in (tmp_path / "calls").read_text()
    if worker.evaluate("current.state") == "question":
        status_reader(page)(r"zoom|enlarge" if phrase == "Zoom in" else "Notes")
        say("Stop")
        expect_badge(page, "ON")
    elif phrase == "Zoom in":
        status_reader(page)(
            r"(can.t|cannot|unable|couldn.t|no |don.t).{0,120}zoom|zoom.{0,120}(unavailable|isn.t|not )"
        )
    else:
        status_reader(page)("Focus a text box and say Recover draft")
    page.wait_for_timeout(500)
    expect(page.locator("textarea")).to_have_value("")
    expect(page).not_to_have_title("Clicked")


def test_no_editor_stays_local(browser, tmp_path):
    # Any model request here fails the fixture.
    (tmp_path / "aliases").write_text(json.dumps([["*", "yeah", ""]]))
    page, visit, say = browser
    visit("""
    <main><textarea aria-label="Notes"></textarea>
    <input type=password aria-label="Key"></main>
    <button onclick="document.title='Larger'">Zoom in</button>
    """)
    notes = page.get_by_label("Notes")
    worker = page.context.service_workers[0]

    def toast(text):
        deadline = time.monotonic() + 15
        while worker.evaluate("current.toast") != text:
            assert time.monotonic() < deadline, worker.evaluate("current")
            page.wait_for_timeout(50)

    def reset():
        notes.focus()
        say("Dictate blue sky")
        expect(notes).to_have_value(re.compile("^blue sky", re.I))
        notes.fill("")
        notes.blur()

    notes.focus()
    say("Zoom in")
    expect(notes).to_have_value(re.compile(r"^Zoom in[.]?$", re.I))
    notes.fill("")
    notes.blur()

    say("Yeah")
    say("Um")
    say("My password is blue sky")
    toast("Check your draft.")
    reset()
    page.get_by_label("Key").focus()
    say("Zoom in")
    toast("Check your draft.")
    expect(page.get_by_label("Key")).to_have_value("")
    reset()
    worker.evaluate("port.postMessage({site: 'https://garden.test', disabled: true})")
    say("Zoom in")
    toast("Check your draft.")
    expect(notes).to_have_value("")
    expect(page).not_to_have_title("Larger")


@pytest.mark.haiku
def test_unusual_editor_stays_local(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <button onclick="document.title='Larger'">Zoom in</button>
    <input type=number id=count readonly><input type="" id=plain><div id=badge></div>
    <div id=drawn tabindex=0>Lavender garden</div>
    <script>
    drawn.editContext = new EditContext()
    badge.attachShadow({mode: 'closed', delegatesFocus: true}).innerHTML =
        '<input type=password>'
    </script>
    """)
    (tmp_path / "forbidden").write_text("Lavender garden")
    strip = status_reader(page)
    for name in ("count", "plain", "drawn", "badge"):
        page.locator("#" + name).evaluate("el => el.focus()")
        assert page.evaluate("document.activeElement.id") == name
        if name == "badge":
            (tmp_path / "local-only").touch()
        # A previous answer’s dictation footer could satisfy the next check
        # before recognition and let recovery steal focus from this field.
        strip("Check your draft|Answer · Finished", False)
        say("Zoom in")
        if name == "badge":
            strip("Check your draft")
        else:
            strip(
                r"Check your draft|Answer · Finished.*(typ|insert|draft|writ|text|field|dictat)"
            )
        expect_badge(page, "ON")
        expect(page).not_to_have_title("Larger")
        # Recovery in an ordinary editor must preserve the words, with no click.
        page.evaluate(
            "document.querySelector('textarea')?.remove();document.body.appendChild(document.createElement('textarea')).focus()"
        )
        say("Iris, recover draft")
        expect(page.locator("textarea")).to_have_value(
            re.compile(r"^zoom in[.]?$", re.I), timeout=15000
        )
        expect_badge(page, "ON")
    if (tmp_path / "calls").exists():
        assert "Lavender garden" not in (tmp_path / "calls").read_text()


SETTINGS = """
<aside><button aria-expanded=false aria-controls=menu onclick="menu.hidden=false;
this.setAttribute('aria-expanded',true)">Settings</button>
<nav hidden id=menu aria-label="Settings pages"><button>General</button>
<button onclick="document.querySelector('h1').textContent=document.title='Environment'">Environment</button>
<button>Profiles</button></nav></aside>
<main><h1>Garden planner</h1><textarea aria-label="Notes"></textarea></main>
"""
REPORTS = """
<header><h1>Harbour office</h1></header><div role=tablist aria-label="Reports">
<div role=tab tabindex=0 aria-selected=true>Arrivals</div>
<div role=tab tabindex=0 aria-selected=false>Tides</div>
<div role=tab tabindex=0 aria-selected=false onclick="this.setAttribute(
'aria-selected',true);document.title='Weather'">Weather</div></div>
<article><p>Three boats are due today.</p><textarea></textarea>
<input type=password aria-label="Key"></article>
"""
THREADS = """
<nav aria-label="Threads"><ul>
<li><a href="#a" onclick="document.title='Roses'">Pruning roses</a> <time>2 minutes ago</time></li>
<li><a href="#b" onclick="document.title='Seeds'">Seed order</a> <time>3 hours ago</time></li>
<li><a href="#c" onclick="document.title='Pond'">Pond repair</a> <time>Yesterday</time></li>
</ul></nav><main><textarea aria-label="Notes"></textarea></main>
"""
PLAYER = """
<main><h1>Now playing</h1></main><footer>
<button aria-pressed=false onclick="this.ariaPressed=true;document.title+='Q'">Queue</button>
<button aria-pressed=false onclick="this.ariaPressed=true;document.title+='L'">Lyrics</button>
<button aria-pressed=false>Repeat</button></footer>
"""


def wait_state(page, state):
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 45
    while worker.evaluate("current.state") != state:
        assert time.monotonic() < deadline, worker.evaluate("current")
        page.wait_for_timeout(100)
    return worker


def clarify(page, say, phrase, answer):
    say(f"Iris, {phrase}")
    # A request for more information can appear as a question or an answer.
    # In the latter case give the same instruction as a fresh voice request.
    notice = status_reader(page)(r"Waiting for you|Answer · Finished")
    worker = page.context.service_workers[0]
    if worker.evaluate("current.state === 'question'"):
        status_reader(page)(f"Heard “{phrase}”")
    else:
        assert re.search(
            r"Answer · Finished.*(\?|tell me|specify|clarify|which)", notice, re.I
        )
    # Page scripts can search closed shadow roots, but must not find the phrase.
    assert not page.evaluate("find('Heard') || find('show me')")
    say(
        answer if worker.evaluate("current.state === 'question'") else "Iris, " + answer
    )


@pytest.mark.haiku
@pytest.mark.parametrize(
    "html, phrase, answer, title",
    [
        (
            SETTINGS,
            "show me the usual page",
            "Open settings, then environment",
            "Environment",
        ),
        (REPORTS, "show me the good report", "The weather report", "Weather"),
    ],
    ids=["settings", "reports"],
)
def test_remember(browser, tmp_path, html, phrase, answer, title):
    page, visit, say = browser
    visit(html)
    strip = status_reader(page)
    clarify(page, say, phrase, answer)
    expect(page).to_have_title(title, timeout=45000)
    expect_badge(page, "ON")
    say("Remember that")
    strip("saved.*Rename.*Delete")
    expect_badge(page, "?")
    say("Rename to morning routine")
    expect_badge(page, "ON")
    expect(page.locator("textarea")).to_have_value("")
    (tmp_path / "local-only").touch()
    page.reload()
    expect(page).not_to_have_title(title)
    say("Iris, morning routine")
    expect(page).to_have_title(title, timeout=15000)
    expect_badge(page, "ON")
    say("Iris help learned commands")
    strip("1. Iris morning routine")
    say("Rename one to show season")
    strip("show season.*Save or Cancel")
    say("Iris, save")
    strip("1. Iris show season")
    say("Forget one")
    strip("Say Forget or Cancel")
    say("Iris, forget")
    strip("No learned commands here")


@pytest.mark.haiku
def test_remember_ignored(browser, tmp_path):
    # Merely finishing a task does not create a command.
    page, visit, say = browser
    visit(SETTINGS)
    strip = status_reader(page)
    notes = page.get_by_label("Notes")
    phrase = "show me the usual page"
    clarify(page, say, phrase, "Open settings, then environment")
    expect(page).to_have_title("Environment", timeout=45000)
    expect_badge(page, "ON")
    assert not page.evaluate("find('usual')")
    (tmp_path / "local-only").touch()
    notes.focus()
    say("Blue sky")
    expect(notes).to_have_value(re.compile(r"^Blue sky[.]?$", re.I), timeout=15000)
    strip("Remember that”", False)
    say("Remember that we need milk")
    expect(notes).to_have_value(
        re.compile(r"Blue sky.*Remember that we need milk", re.I)
    )
    say("Dictate remember that")
    expect(notes).to_have_value(re.compile(r"milk.*remember that[.]?$", re.I))
    say("Iris help learned commands")
    strip("No learned commands here")


@pytest.mark.haiku
@pytest.mark.parametrize("leave", ["tab", "site", "loading", "private"])
def test_remember_leaving(browser, tmp_path, leave):
    page, visit, say = browser
    visit(REPORTS)
    strip = status_reader(page)
    clarify(page, say, "show me the good report", "The weather report")
    expect(page).to_have_title("Weather", timeout=45000)
    expect_badge(page, "ON")
    (tmp_path / "local-only").touch()
    if leave == "private":
        page.get_by_label("Key").focus()
        say("Remember that")
        strip("Kept private")
        expect(page.get_by_label("Key")).to_have_value("")
        say("Iris help learned commands")
        strip("No learned commands here")
        return
    other = page.context.new_page() if leave == "tab" else page
    if leave == "loading":
        # The page can take dictation long before its load event.
        page.context.route("**/slow.png", lambda route: None)
        slow = REPORTS + "<img src=/slow.png>"
        page.context.route(
            "https://another.test/",
            lambda route: route.fulfill(content_type="text/html", body=slow),
        )
        other.goto("https://another.test/", wait_until="commit")
    else:
        other.goto("https://another.test/")
    other.locator("textarea").focus()
    status_reader(other)("Remember that”", False)
    say("Dictate remember that")
    expect(other.locator("textarea")).to_have_value(
        re.compile(r"^Remember that[.]?$", re.I)
    )
    say("Iris help learned commands")
    status_reader(other)("No learned commands here")


@pytest.mark.haiku
@pytest.mark.parametrize(
    "html, phrase, answer, title",
    [
        (
            THREADS,
            "open the good thread",
            "Whichever is newest, please open it",
            "Roses",
        ),
        (THREADS, "open the pond thread", None, "Pond"),
        # Replay would start at the last visible control and skip the first.
        (PLAYER, "set things up for me", "Open the queue and the lyrics", "QL"),
        # Replay would treat the current page's collapsed menu as already open.
        (
            SETTINGS.replace("<button", "<button aria-current=page", 1),
            "show me the usual page",
            "Open settings, then environment",
            "Environment",
        ),
        # Replay can find controls in a drawer waiting offscreen, Haiku cannot.
        (
            SETTINGS.replace("aria-controls=menu", "")
            .replace("nav hidden", 'nav style="position:fixed;left:-900px"')
            .replace("menu.hidden=false", "menu.style.left='300px'"),
            "show me the usual page",
            "Open settings, then environment",
            "Environment",
        ),
    ],
    ids=["content", "direct", "independent", "current", "drawer"],
)
def test_remember_no_offer(browser, html, phrase, answer, title):
    page, visit, say = browser
    visit(html)
    if answer:
        clarify(page, say, phrase, answer)
    else:
        say(f"Iris, {phrase}")
    expect(page).to_have_title(title, timeout=45000)
    wait_state(page, "listening")
    status_reader(page)("Remember that”", False)


@pytest.mark.haiku
def test_remember_failed(browser):
    page, visit, say = browser
    visit(REPORTS)
    phrase = "show me the good report"
    say(f"Iris, {phrase}")
    worker = wait_state(page, "question")
    request = worker.evaluate("current.request")
    page.evaluate("document.body.innerHTML = '<h1>Closed for today</h1>'")
    say("The weather report")
    deadline = time.monotonic() + 60
    while worker.evaluate("current.request") == request:
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    wait_state(page, "listening")
    say("Iris help learned commands")
    status_reader(page)("No learned commands here")
    expect(page).not_to_have_title("Weather")


def test_document_scroll(browser):
    page, visit, say = browser
    visit("""<!doctype html>
    <style>html,body {height:100%;margin:0} main {height:9000px}</style>
    <main>Long document</main>""")
    for step in range(1, 6):
        say("Scroll up" if step == 5 else "Scroll down")
        page.wait_for_function(
            "n => Math.abs(scrollY - n * innerHeight * .8) < 4",
            arg=3 if step == 5 else step,
        )


@pytest.mark.parametrize(
    "key,press,dictate",
    [
        ("Ctrl+Z", "Control+z", False),
        ("Ctrl+Z", "Control+z", True),
        ("Ctrl+Shift+Z", "Control+Shift+z", False),
        ("Ctrl+Y", "Control+y", False),
        ("Tab", "Tab", False),
    ],
)
def test_editor_key_cancel(browser, key, press, dictate):
    page, visit, say = browser
    visit("""<!doctype html><main>
    <div contenteditable="true" id="draft" style="white-space:pre-wrap">manual</div>
    </main><script>
    // This editor handles history and suggestions without firing input.
    draft.onkeydown = event => {
        if (!["z", "y", "tab"].includes(event.key.toLowerCase())) return;
        event.preventDefault();
        draft.textContent += event.key === "Tab" ? " suggestion" : " restored";
        getSelection().collapse(draft.firstChild, draft.textContent.length);
    };
    </script>""")
    editor = page.locator("#draft")
    editor.focus()
    editor.press("End")
    # The test host disables desktop keys. Ask the real extension to check
    # the key and deliver it only inside the disposable Chromium page.
    worker = page.context.service_workers[0]
    result = worker.evaluate(
        """async key => {
        const [tab] = await chrome.tabs.query({active:true,lastFocusedWindow:true});
        const started = Date.now();
        const send = op => chrome.tabs.sendMessage(tab.id,
            {token:"test", started, op, key, mode:"key"}, {frameId:0});
        await send("mark");
        await send("capture");
        return send("key");
    }""",
        key,
    )
    assert result["expires"]
    page.keyboard.press(press)
    restored = "manual restored"
    expect(editor).to_have_text("manual suggestion" if key == "Tab" else restored)
    if dictate:
        say("Dictate blue sky")
        expect(editor).to_have_text(
            re.compile("manual restored.*blue sky", re.I), timeout=15000
        )
    say("Council")
    if key == "Tab":
        expect(editor).to_have_text("manual", timeout=15000)
    else:
        if not dictate:
            status_reader(page)("No dictation to remove")
        expect(editor).to_have_text(restored, timeout=15000)


TRACK_CLICKS = (
    "<script>window._clicks=[];document.addEventListener('click',function(e){"
    "if(e.target.matches('button')&&e.target.closest('main')){"
    "var s=e.target.closest('article');"
    "var p=s?s.querySelector('h2').textContent+': ':'';"
    "_clicks.push(p+e.target.textContent);"
    "document.title=p+e.target.textContent}})</script>"
)


def test_explicit_click(browser, tmp_path):
    page, visit, say = browser
    visit(
        "<style>* {font:16px/24px sans-serif;margin:0}</style>"
        + TRACK_CLICKS
        + """
    <main><h1>Dashboard</h1>
    <textarea aria-label="Notes"></textarea>
    <button>Open report</button>
    <button>Export data</button></main>
    """
    )
    page.get_by_label("Notes").focus()
    say("Iris, click open report")
    expect(page).to_have_title("Open report", timeout=15000)
    expect_badge(page, "ON")
    assert page.evaluate("_clicks") == ["Open report"]
    assert not (tmp_path / "used-model").exists()


@pytest.mark.haiku
def test_explicit_click_with_duplicate_labels(browser, tmp_path):
    page, visit, say = browser
    visit(
        TRACK_CLICKS
        + """<main><article><h2>Engine</h2><button>Open report</button></article>
        <article><h2>River</h2><button>Open report</button></article></main>"""
    )
    say("Iris, click open report")
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 45
    while not (
        (tmp_path / "used-model").exists()
        and worker.evaluate("['listening','question'].includes(current.state)")
    ):
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    first = json.loads((tmp_path / "calls").read_text())[0]
    view = json.loads(first["messages"][0]["content"])["browser"]
    assert view["title"] == ""
    assert {r.get("region") for r in view["rows"] if r["label"] == "Open report"} == {
        "Engine",
        "River",
    }
    if worker.evaluate("current.state") == "question":
        say("Stop")
        expect_badge(page, "ON")
    else:
        assert page.title() in {"Engine: Open report", "River: Open report"}
    assert len(page.evaluate("_clicks")) <= 1


@pytest.mark.haiku
def test_open_both_reports(browser):
    page, visit, say = browser
    visit(
        TRACK_CLICKS
        + """<main><article><h2>Engine</h2><button>Open report</button></article>
        <article><h2>River</h2><button>Open report</button></article></main>"""
    )
    say("Iris, click open report for Engine and then click open report for River")
    expect(page).to_have_title("River: Open report", timeout=45000)
    expect_badge(page, "ON")
    assert page.evaluate("_clicks") == ["Engine: Open report", "River: Open report"]


@pytest.mark.haiku
def test_goal_directed(browser):
    page, visit, say = browser

    # Layout 1: nested details behind two closed levels. The addressed
    # request names the destination without hinting at intermediate steps.
    visit(
        "<style>* {font:16px/24px sans-serif;margin:0}</style>"
        + TRACK_CLICKS
        + """
    <main><h1>Project</h1>
    <textarea aria-label="Notes"></textarea>
    <details id="docs"><summary>Documentation</summary>
    <details id="guides"><summary>Tutorials</summary>
    <button>Quick start</button>
    <button>Advanced setup</button>
    </details></details>
    <details id="downloads"><summary>Downloads</summary>
    <button>Latest release</button>
    </details></main>
    """
    )
    page.get_by_label("Notes").focus()
    say("Iris, go to the quick start tutorial")
    expect(page).to_have_title("Quick start", timeout=45000)
    expect_badge(page, "ON")
    assert page.evaluate("_clicks") == ["Quick start"]
    assert page.locator("#docs").evaluate("el => el.open")
    assert page.locator("#guides").evaluate("el => el.open")
    assert not page.locator("#downloads").evaluate("el => el.open")

    # Layout 2: reveal availability without making a reservation.
    page.evaluate("""document.body.innerHTML = `
    <style>* {font:16px/24px sans-serif;margin:0}</style>
    <main><h1>Rooms</h1>
    <details id="list"><summary>Room list</summary>
    <article><h2>Floor 1 (booked until 3 pm)</h2>
    <button>Reserve room</button></article>
    <article><h2>Floor 2 (available now)</h2>
    <button>Reserve room</button></article>
    </details></main>`""")
    page.evaluate("document.title = 'Rooms'; window._clicks = []")
    say("Iris, show me the available rooms")
    available = page.get_by_role("heading", name="Floor 2 (available now)")
    expect(available).to_be_visible(timeout=45000)
    expect_badge(page, "ON")
    expect(available).to_be_in_viewport()
    assert page.evaluate("_clicks") == []
    expect(page).to_have_title("Rooms")


@pytest.mark.parametrize("rich", [False, True], ids=["plain", "rich"])
def test_dictation_spacing(browser, rich):
    page, visit, say = browser
    visit(
        '<article><div contenteditable="true" style="white-space:pre-wrap" role="textbox">Notes: </div></article>'
        if rich
        else "<form><textarea>Notes: </textarea></form>"
    )
    editor = page.get_by_role("textbox")
    editor.focus()
    editor.press("End")
    check = expect(editor).to_have_text if rich else expect(editor).to_have_value
    say("Dictate blue sky")
    check(re.compile(r"^Notes: blue sky[.]?$", re.I), timeout=15000)
    first = editor.text_content() if rich else editor.input_value()
    say("Green grass")
    check(re.compile(re.escape(first) + r" green grass[.]?$", re.I), timeout=15000)
    second = editor.text_content() if rich else editor.input_value()
    say("Dictate blue sky")
    check(re.compile(re.escape(second) + r" blue sky[.]?$", re.I), timeout=15000)
    say("Council")
    check(re.compile("^Notes: $"), timeout=15000)

    if not rich:
        say("Dictate blue sky")
        check(re.compile(r"^Notes: blue sky[.]?$", re.I), timeout=15000)
        editor.press("Enter")
        say("Green grass")
        check(
            re.compile(r"^Notes: blue sky[.]?\ngreen grass[.]?$", re.I), timeout=15000
        )


def test_workspace_shortcut_cancel(browser, tmp_path):
    page, visit, say = browser
    (tmp_path / "simulate-keyboard").touch()
    visit('<textarea aria-label="Notes"></textarea>')
    page.get_by_label("Notes").focus()
    say("Iris, press control plus alt plus arrow down")
    expect_badge(page, "?")
    say("Cancel")
    expect_badge(page, "ON")
    assert not (tmp_path / "key-sent").exists()
    expect(page.get_by_label("Notes")).to_have_value("")


@pytest.mark.haiku
def test_palette_search(browser):
    page, visit, say = browser
    visit("""<title>Home</title>
    <section role="dialog" aria-label="Find a thread">
      <input role="combobox" aria-label="Search threads"
        oninput="result.hidden=!/garden club/i.test(this.value)">
      <button hidden id="result" onclick="this.parentElement.hidden=true;
        document.querySelector('h1').textContent=document.title='Garden Club'">Garden Club</button>
    </section><h1>Home</h1>""")
    say("Search threads for Garden Club and open it")
    expect(page).to_have_title("Garden Club", timeout=20000)
    expect_badge(page, "ON")


@pytest.mark.haiku
def test_selected_text_requires_approval(browser):
    page, visit, say = browser
    visit("""<input aria-label="City" value="Paris" onfocus="this.select()">""")
    say("Iris, type London in the city field")
    expect_badge(page, "?")
    expect(page.get_by_label("City")).to_have_value("Paris")
    say("Cancel")
    expect_badge(page, "ON")
    expect(page.get_by_label("City")).to_have_value("Paris")


@pytest.mark.haiku
def test_delete_just_saved_command(browser):
    page, visit, say = browser
    visit("""<title>Home</title>
    <button onclick="options.hidden=false">Settings</button>
    <div hidden id="options">
      <button onclick="document.title='Environments'">Environments</button>
    </div>""")
    strip = status_reader(page)
    say("Iris, open settings then environments")
    expect(page).to_have_title("Environments", timeout=25000)
    expect_badge(page, "ON")
    say("Remember that")
    strip("saved.*Rename.*Delete")
    expect_badge(page, "?")
    say("Delete")
    expect_badge(page, "ON")
    say("Iris help learned commands")
    strip("No learned commands here")


@pytest.mark.haiku
def test_workspace_shortcut_alternative(browser, tmp_path):
    page, visit, say = browser
    (tmp_path / "simulate-keyboard").touch()
    visit("""<title>Home</title>
    <button onclick="window.clickCount=(window.clickCount||0)+1;document.title='Settings'">Settings</button>""")
    say("Iris, press control plus alt plus arrow down")
    expect_badge(page, "?")
    say("Open settings instead")
    expect(page).to_have_title("Settings", timeout=25000)
    expect_badge(page, "ON")
    assert page.evaluate("window.clickCount") == 1
    assert not (tmp_path / "key-sent").exists()


def test_local_debug_controls(browser, tmp_path):
    page, visit, say = browser
    visit("""<button onclick="document.title='Opened'">Open report</button>""")
    page.context.unroute("**/*")  # Allow the real extension Options script to load.
    options = page.context.new_page()
    worker = page.context.service_workers[0]
    options.goto(worker.url.rsplit("/", 1)[0] + "/options.html")
    debug = options.get_by_label("Debug mode")
    expect(debug).to_be_enabled()
    expect(debug).not_to_be_checked()
    folder = tmp_path / "debug"
    assert not folder.exists()
    debug.check()
    expect(options.get_by_role("status").first).to_have_text("Debug mode on")
    page.bring_to_front()
    say("Iris, click open report")
    expect(page).to_have_title("Opened", timeout=15000)
    button = page.get_by_role("button", name="Open report")
    ring = page.locator('html > [aria-hidden="true"]')
    expect(ring).to_be_visible(timeout=1000)
    assert ring.bounding_box() == button.bounding_box()
    expect(ring).to_have_css("pointer-events", "none")
    expect(ring).to_have_count(0, timeout=3000)
    expect_badge(page, "ON")
    log = next(folder.glob("voice-*.jsonl"))
    assert log.stat().st_mode & 0o077 == 0
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert any("open report" in e.get("heard", "").lower() for e in events)
    assert all(e["host"] == e["worker"] != "unknown" for e in events)
    assert any(e["event"] == "outcome" for e in events)
    options.bring_to_front()
    debug.uncheck()
    expect(options.get_by_role("status").first).to_have_text("Debug mode off")
    page.bring_to_front()
    page.evaluate("document.title = 'Ready'")
    before = log.read_bytes()
    say("Iris, click open report")
    expect(page).to_have_title("Opened", timeout=15000)
    expect_badge(page, "ON")
    assert log.read_bytes() == before
    options.bring_to_front()
    options.get_by_text("Stop and delete debug logs").click()
    expect(options.get_by_role("status").first).to_have_text(
        "Debug mode off. Logs deleted."
    )
    assert not list(folder.glob("*.jsonl"))


@pytest.mark.haiku
def test_focused_navigation(browser, tmp_path, request):
    page, visit, say = browser
    visit(
        """<title>Home</title><nav aria-label="Threads">
        <button onclick="document.title='Garden Club';document.querySelector('h1').innerText='Garden Club'">Garden Club</button>
        <button>News</button></nav><main><h1>News</h1><textarea aria-label="Message"></textarea></main>"""
    )
    box = page.get_by_role("textbox")
    box.focus()
    say("Switch to thread Garden Club")
    expect(page).to_have_title("Garden Club", timeout=45000)
    expect_badge(page, "ON")
    expect(box).to_have_value("")
    status_reader(page)("Answer · Finished", False)
    box.focus()
    say("Show me the test results, then fix the failures")
    expect(box).to_have_value(
        re.compile("Show me the test results.*fix the failures", re.I), timeout=15000
    )
    expect_badge(page, "ON")
    box.fill("")
    (tmp_path / "local-only").touch()
    box.focus()
    say("Dictate close side panel")
    expect(box).to_have_value(re.compile("close side panel", re.I), timeout=15000)
    if request.config.getoption("--jev"):
        # The opt-in comparison sends ordinary prose to Jev, but
        # explicit dictation above must still be completely local.
        (tmp_path / "local-only").unlink()
    say("Flowers are blue today")
    expect(box).to_have_value(re.compile("flowers are blue today", re.I), timeout=15000)
    if request.config.getoption("--jev"):
        # A question about the conversation belongs in the editor even
        # when the page already contains enough information to answer it.
        page.locator("main").evaluate(
            """main => main.insertAdjacentHTML('afterbegin',
            '<p>We are trying Jev for our project.</p>')"""
        )
        box.fill("")
        say("Are we currently using Jev to do this work?")
        expect(box).to_have_value(
            re.compile(r"Are we currently using .+ to do this work", re.I),
            timeout=15000,
        )
        expect_badge(page, "ON")


def test_unavailable_keyboard(browser):
    page, visit, say = browser
    visit("""<title>Home</title><dialog open aria-label="Preview">
    <button onclick="this.parentElement.close()">Close preview</button></dialog>""")
    say("Iris, press escape")
    status_reader(page)("Iris keyboard unavailable. No key pressed.")
    expect_badge(page, "ON")
    expect(page.get_by_role("dialog")).to_be_visible()


@pytest.mark.haiku
def test_slow_answer(browser, tmp_path, request):
    (tmp_path / "slow-response").touch()
    page, visit, say = browser
    visit("""<main><h1>Settings</h1><label><input type=checkbox>Offline access</label>
    <p>Keep a copy of the map on this device for use without a connection.</p></main>""")
    setting = page.get_by_role("checkbox")
    setting.focus()
    strip = status_reader(page)
    say("Iris, what does offline access do?")
    strip(r"Working: .*step 1.*Say Stop")
    expect(setting).to_be_focused()
    strip(r"Working: .*Say Stop", False)
    strip(r"Answer · Finished.*(offline|without|map|internet|connection)")
    expect(setting).not_to_be_checked()

    # A small viewport makes the finished answer longer than its card.
    page.set_viewport_size({"width": 270, "height": 245})
    page.evaluate("document.body.style.height = '3000px'")
    client = page.context.new_cdp_session(page)

    def answer_top():
        # Measure the rendered answer text inside the closed shadow root.
        nodes = client.send("Accessibility.getFullAXTree")["nodes"]
        answer = next(
            n
            for n in nodes
            if n["role"]["value"] == "StaticText"
            and n.get("name", {}).get("value") == "Answer · Finished"
        )
        node = client.send(
            "DOM.resolveNode", {"backendNodeId": answer["backendDOMNodeId"]}
        )
        return client.send(
            "Runtime.callFunctionOn",
            {
                "objectId": node["object"]["objectId"],
                "functionDeclaration": "function(){return this.parentElement.nextElementSibling.firstElementChild.getBoundingClientRect().top}",
            },
        )["result"]["value"]

    first = (
        "Iris, could you scroll down please"
        if request.config.getoption("--jev") and request.config.mode == "live"
        else "Scroll down"
    )
    for phrase in (first, "More"):
        before = answer_top()
        say(phrase)
        deadline = time.monotonic() + 15
        while answer_top() >= before:
            assert time.monotonic() < deadline
            page.wait_for_timeout(100)
        expect_badge(page, "↕")
        assert page.evaluate("window.scrollY") == 0
    strip("Answer · Finished")


def test_failed_dictation(browser, tmp_path):
    page, visit, say = browser
    visit("""<main><button onclick="document.title='Larger'">Zoom in</button></main>""")
    say("Dictate zoom in")
    status_reader(page)("Focus a text box and say Recover draft")
    expect(page).not_to_have_title("Larger")
    (tmp_path / "local-only").touch()
    page.evaluate(
        "document.body.appendChild(document.createElement('textarea')).focus()"
    )
    say("Iris, recover draft")
    expect(page.get_by_role("textbox")).to_have_value(
        re.compile(r"^zoom in[.]?$", re.I), timeout=15000
    )
    expect(page).not_to_have_title("Larger")


@pytest.mark.haiku
def test_user_navigation_during_click(browser, tmp_path):
    page, visit, say = browser
    visit("""<button onclick="other.hidden=false">Settings</button>
    <button id="other" hidden onclick="history.pushState({}, '', '/other');
      document.body.innerHTML='<h1>Different workspace</h1>'">Other workspace</button>""")
    say("Iris, open settings")
    # A trusted click changes the same document during the action's settling time.
    page.wait_for_function("!other.hidden", timeout=20000)
    page.get_by_role("button", name="Other workspace").click(timeout=20000)
    expect(page.get_by_role("heading")).to_have_text("Different workspace")
    expect_badge(page, "ON")
    if (tmp_path / "calls").exists():
        assert "Different workspace" not in (tmp_path / "calls").read_text()


@pytest.mark.haiku
def test_unfocused_speech_warns_and_recovers(browser, tmp_path):
    page, visit, say = browser
    visit('<textarea aria-label="Notes"></textarea>')
    notes = page.get_by_role("textbox")
    say("My sister planted purple flowers in the garden yesterday afternoon")
    status_reader(page)("No text box focused")
    expect(notes).not_to_be_focused()
    expect(notes).to_have_value("")
    expect_badge(page, "?")
    status_reader(page)("Notes")
    say("Cancel")
    status_reader(page)("Focus a text box and say Recover draft")
    expect_badge(page, "ON")
    expect(notes).to_have_value("")
    (tmp_path / "local-only").touch()
    notes.focus()
    say("Iris, recover draft")
    expect(notes).to_have_value(re.compile("purple flowers", re.I), timeout=15000)


def test_rename_collision_preserves_both_commands(browser, tmp_path):
    page, visit, say = browser
    visit("""<button onclick="document.title='News'">News</button>
    <button onclick="document.title='Weather'">Weather</button>""")
    say("Um")
    wait_state(page, "listening")
    with sqlite3.connect(tmp_path / "iris.sqlite3") as db:
        for label, name in (("News", "daily news"), ("Weather", "blue sky")):
            steps = [{"role": "button", "label": label}]
            db.execute(
                "INSERT INTO commands VALUES (?, ?, '[]', ?, NULL)",
                (
                    page.evaluate("location.origin"),
                    name,
                    json.dumps(steps),
                ),
            )
    say("Iris help learned commands")
    strip = status_reader(page)
    strip("1. Iris blue sky")
    say("Rename one to daily news")
    strip("Already in use")
    say("Iris, cancel")
    strip("This site", False)
    say("Iris, daily news")
    expect(page).to_have_title("News", timeout=15000)
    say("Blue sky")
    expect(page).to_have_title("Weather", timeout=15000)


@pytest.mark.haiku
@pytest.mark.parametrize(
    "opener, phase",
    [
        ('<nav><button aria-haspopup="menu">Options</button></nav>', "click"),
        ('<aside><div role="button" tabindex="0">Options</div></aside>', "pointerdown"),
    ],
    ids=["menu", "sidebar"],
)
def test_saved_opener_after_card(browser, tmp_path, opener, phase):
    page, visit, say = browser
    visit(f"""
    <main>Offline access keeps a copy of the map on this device without a connection.</main>
    <button onclick="document.title+='B'">Browse</button>
    <style>nav, aside, #cover {{position:fixed;top:40px;right:40px}}
    #cover {{width:120px;height:40px;background:silver}}</style>
    {opener}
    <div id="cover" hidden></div>
    <button hidden id="send" onclick="document.title+='S'">Send feedback</button>
    <input type="password" id="privateField">
    <script>
      const trigger = document.querySelector("nav button, aside div");
      trigger.addEventListener("{phase}", () => {{
        document.title += "O";
        send.hidden = false;
        if (window.moveFocus) privateField.focus();
      }});
    </script>""")
    say("Iris, what does offline access do?")
    strip = status_reader(page)
    strip("Answer · Finished")
    expect_badge(page, "ON")
    assert page.evaluate("""() => {
      const r = trigger.getBoundingClientRect();
      return document.elementFromPoint(r.x+r.width/2, r.y+r.height/2) !== trigger;
    }""")
    (tmp_path / "local-only").touch()
    steps = [
        {"role": "button", "label": "Browse"},
        {"role": "button", "label": "Options"},
        {"role": "button", "label": "Send feedback"},
    ]
    if phase != "click":
        steps[1]["phase"] = phase
    with sqlite3.connect(tmp_path / "iris.sqlite3") as db:
        db.execute(
            "INSERT INTO commands VALUES (?, ?, '[]', ?, NULL)",
            (page.evaluate("location.origin"), "show my settings", json.dumps(steps)),
        )
    say("Iris, show my settings")
    expect(page).to_have_title("BO", timeout=15000)
    expect_badge(page, "?")
    strip("Waiting for approval")
    say("Okay")
    expect(page).to_have_title("BOS")
    expect_badge(page, "ON")
    strip("Answer · Finished", False)

    # A page overlay still blocks the opener. Don't repeat Browse.
    page.evaluate("cover.hidden=false")
    say("Iris, show my settings")
    strip("Step blocked")
    expect(page).to_have_title("BOSB")
    expect_badge(page, "ON")
    turns = tmp_path / "turns.jsonl"
    assert json.loads(turns.read_text().splitlines()[-1])["actions"] == [
        "dispatched",
        "no_effect",
    ]

    # Focus changes inside the handler, after dispatch. Never retry or continue.
    page.evaluate("cover.hidden=true; window.moveFocus=true")
    say("Iris, show my settings")
    expect(page.locator("#privateField")).to_be_focused(timeout=15000)
    expect_badge(page, "ON")
    expect(page).to_have_title("BOSBBO")
    assert json.loads(turns.read_text().splitlines()[-1])["actions"] == [
        "dispatched",
        "empty_receipt",
    ]


def test_navigation_while_waiting_for_saved_step(browser, tmp_path):
    page, visit, say = browser
    visit("""<button onclick="other.hidden=false">Browse</button>
    <button hidden id="other" onclick="history.pushState({}, '', '/other');
      document.body.innerHTML=document.querySelector('template').innerHTML">Other workspace</button>
    <template><button onclick="document.title='Wrong workspace'">Settings</button></template>""")
    steps = [{"role": "button", "label": label} for label in ("Browse", "Settings")]
    say("Um")  # The listener initialises on its first audio block.
    wait_state(page, "listening")
    with sqlite3.connect(tmp_path / "iris.sqlite3") as db:
        db.execute(
            "INSERT INTO commands VALUES (?, ?, '[]', ?, NULL)",
            (page.evaluate("location.origin"), "show my settings", json.dumps(steps)),
        )
    say("Iris, show my settings")
    page.wait_for_function("!other.hidden", timeout=15000)
    # The first click settles for 120 ms, then replay waits up to 850 ms.
    page.wait_for_timeout(300)
    page.get_by_role("button", name="Other workspace").click()
    expect(page.get_by_role("button", name="Settings")).to_be_visible()
    expect_badge(page, "ON")
    expect(page).not_to_have_title("Wrong workspace")


@pytest.mark.haiku
@pytest.mark.parametrize("fixed", [False, True])
def test_page_divider(browser, fixed):
    page, visit, say = browser
    visit("""
    <style>
      body {display:flex;margin:0;height:600px}
      main {flex:1}
      aside {width:400px}
      #bar {width:10px;cursor:col-resize}
    </style>
    <main>Document</main>
    <div id="bar" role="separator" aria-label="Right pane divider"></div>
    <aside aria-label="Right pane">Notes</aside>
    <script>
      const pane = document.querySelector('aside');
      bar.onpointerdown = e => {
        document.onpointermove = m => {
          if (m.buttons && !window.fixedPane)
            pane.style.flexBasis = (400 - (m.clientX - e.clientX)) + 'px';
        };
        document.onpointerup = () => {
          document.onpointermove = null;
          document.title = 'Released';
        };
      };
    </script>""")
    page.evaluate("fixed => window.fixedPane = fixed", fixed)
    say("Iris, decrease the right pane size by ten percent")
    expect(page).to_have_title("Released", timeout=20000)
    pane = page.locator("aside")
    if fixed:
        status_reader(page)("divider didn't move")
        expect(pane).to_have_css("width", "400px")
    else:
        assert abs(pane.bounding_box()["width"] - 360) <= 5
    expect_badge(page, "ON")
    assert pane.evaluate("p => p.style.width") == ""


def test_abort_utterance(browser):
    page, visit, say = browser
    visit('<textarea aria-label="Message">Original</textarea>')
    box = page.get_by_role("textbox")
    box.focus()
    box.press("End")
    worker = page.context.service_workers[0]
    for phrase in (
        "Dictate blue sky, Iris abort, wrong window",
        "Dictate no thanks Iris abort",
    ):
        before = worker.evaluate("current.request")
        say(phrase)
        deadline = time.monotonic() + 8
        while not worker.evaluate(
            "before => current.state === 'stopped' && current.request !== before",
            before,
        ):
            assert time.monotonic() < deadline
            page.wait_for_timeout(100)
        expect(box).to_have_value("Original")
    say("Dictate please stop at the station")
    expect(box).to_have_value(re.compile("Original.*stop at the station", re.I))
    say("Iris, stop.")
    expect_badge(page, "ZZ")
    previous = box.input_value()
    before = worker.evaluate("current.request")
    say("Iris, dictate blue sky, Iris abort, wrong window")
    deadline = time.monotonic() + 8
    while not worker.evaluate("before => current.request !== before", before):
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    expect_badge(page, "ZZ")
    expect(box).to_have_value(previous)


@pytest.mark.parametrize("role", ["a", "button"])
def test_replay_approval(browser, tmp_path, role):
    page, visit, say = browser
    visit(
        '<a href="#notes">Send feedback</a>'
        if role == "a"
        else """<button onclick="location.hash='notes'">Send feedback</button>"""
    )
    say("Um")
    wait_state(page, "listening")
    with sqlite3.connect(tmp_path / "iris.sqlite3") as db:
        db.execute(
            "INSERT INTO commands VALUES (?, ?, '[]', ?, NULL)",
            (
                page.evaluate("location.origin"),
                "show my notes",
                json.dumps([{"role": role, "label": "Send feedback"}]),
            ),
        )
    say("Iris, show my notes")
    if role == "button":
        expect_badge(page, "?")
        expect(page).not_to_have_url(re.compile("#notes$"))
        say("Okay")
    expect(page).to_have_url(re.compile("#notes$"), timeout=12000)
    expect_badge(page, "ON")


@pytest.mark.parametrize(
    "phrase, key",
    [
        ("Hit control plus", "Ctrl+Equal"),
        ("Press control minus", "Ctrl+Minus"),
        ("Press control zero", "Ctrl+0"),
        ("Press control plus Z", "Ctrl+Z"),
    ],
)
def test_local_shortcuts(browser, tmp_path, phrase, key):
    page, visit, say = browser
    (tmp_path / "simulate-keyboard").touch()
    visit("<main>Reading list</main>")
    say(phrase)
    wait_for_key(page, tmp_path)
    assert (tmp_path / "key-sent").read_text().splitlines() == [key]


def test_instant_navigation(browser):
    page, visit, say = browser
    visit("<main>Garden</main>")
    page.evaluate("location.hash = 'flowers'")
    say("Go back")
    expect(page).to_have_url("https://garden.test/")
    say("Go forward", "en-gb")
    expect(page).to_have_url("https://garden.test/#flowers")
    other = page.context.new_page()
    other.goto("https://garden.test/second")
    say("Go to previous tab", "en-gb")
    page.wait_for_function("document.hasFocus()")
    say("Iris, next tab")
    other.wait_for_function("document.hasFocus()")
    say("Go help", "en-gb")
    status_reader(other)("Beta 2 · Help")


def test_unreachable_refresh(browser):
    page, visit, say = browser
    visit("<main>Garden</main>")
    worker = page.context.service_workers[0]
    page.goto("data:text/html,<title>Before</title>")
    page.evaluate("document.title='Still here'")
    tab = worker.evaluate("async () => (await chrome.tabs.query({active:true}))[0].id")
    say("Go help", "en-gb")
    deadline = time.monotonic() + 10
    while worker.evaluate("tabId => chrome.action.getBadgeText({tabId})", tab) != "!":
        assert time.monotonic() < deadline
        page.wait_for_timeout(100)
    assert "Iris, refresh" in worker.evaluate(
        "tabId => chrome.action.getTitle({tabId})", tab
    )
    expect(page).to_have_title("Still here")
    say("Iris, refresh")
    expect(page).to_have_title("Before")
    page.goto("https://garden.test/")
    expect_badge(page, "ON")
    assert worker.evaluate("tabId => chrome.action.getBadgeText({tabId})", tab) == "ON"

    # A connected page can decline capture if it navigates during recognition.
    page.evaluate("""() => {
        document.body.appendChild(document.createElement('textarea')).value = 'Draft';
        setInterval(() => history.replaceState({}, '', '#' + performance.now()), 25);
    }""")
    say("Iris, refresh")
    status_reader(page)("Refresh cancelled")
    expect(page.get_by_role("textbox")).to_have_value("Draft")
    assert worker.evaluate("tabId => chrome.action.getBadgeText({tabId})", tab) == "ON"


def test_instant_small_scroll(browser):
    page, visit, say = browser
    visit(
        '<textarea autofocus></textarea><main style="height:300px;overflow:auto"><article style="height:2000px">News</article></main>'
    )
    say("Down a bit")
    page.wait_for_function("document.querySelector('main').scrollTop === 60")
    say("Done")
    expect_badge(page, "ON")
    say("Up, a bit", "en-gb")
    page.wait_for_function("document.querySelector('main').scrollTop === 0")
    say("Dictate down a bit")
    expect(page.get_by_role("textbox")).to_have_value(re.compile("down a bit", re.I))


@pytest.mark.parametrize("phrase", ["Wait", "Hold on"])
def test_hold_countdown(browser, tmp_path, phrase):
    (tmp_path / "simulate-keyboard").touch()
    page, visit, say = browser
    visit("<textarea autofocus></textarea>")
    page.context.service_workers[0].evaluate("port.postMessage({auto:true})")
    say("Dictate blue sky")
    expect_badge(page, "↵")
    say(phrase)
    expect_badge(page, "ON")
    page.wait_for_timeout(2200)
    expect(page.get_by_role("textbox")).to_have_value(
        re.compile("^blue sky[.]?$", re.I)
    )
    assert not (tmp_path / "key-sent").exists()


def test_help_pages(browser, tmp_path):
    page, visit, say = browser
    visit("<textarea autofocus></textarea>")
    strip = status_reader(page)
    say("Go help", "en-gb")
    strip("Beta 2 · Help")
    guide = page.locator("section.guide")

    def fits():
        for width, height in [(1100, 640), (1280, 720), (1600, 900), (640, 360)]:
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_function("() => innerWidth === " + str(width))
            expect(guide).to_be_in_viewport(ratio=0.99)
            assert guide.evaluate("""node => {
                const main = node.querySelector('main');
                return main.scrollHeight <= main.clientHeight && main.scrollWidth <= main.clientWidth
            }""")

    fits()
    say("More, help", "en-gb")
    strip("Resize left panel")
    fits()
    say("Go back")
    strip("Beta 2 · Help")
    say("Stop")
    strip("Beta 2 · Help", False)
    say("More, help", "en-gb")
    strip("Resize left panel")
    with sqlite3.connect(tmp_path / "iris.sqlite3") as db:
        for index in range(8):
            db.execute(
                "INSERT INTO commands VALUES (?, ?, '[]', ?, NULL)",
                (
                    "https://garden.test",
                    f"open folder {index}",
                    json.dumps([{"role": "button", "label": "Folder"}]),
                ),
            )
    say("Learned commands")
    strip("1. Iris open folder 0")
    say("Next")
    strip("7. Iris open folder 6")
    strip("1. Iris open folder 0", False)
    say("Previous")
    strip("1. Iris open folder 0")
    say("Iris, cancel")
    strip("This site", False)
    expect(page.get_by_role("textbox")).to_be_focused()


def test_saved_opener_in_overflow(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <style>
      nav {display:flex;width:320px;overflow-x:auto;scroll-behavior:smooth}
      nav button {flex:none;width:110px}
    </style>
    <button onclick="document.title+='B'">Browse</button>
    <nav role="tablist">
      <button>Home</button><button>News</button><button>Trips</button>
      <button id="options" aria-haspopup="menu">Options</button>
      <button>Books</button><button>Tools</button>
    </nav>
    <div hidden id="menu" role="menu">
      <button role="menuitem" onclick="document.title+='S';menu.hidden=true">Settings</button>
    </div>
    <textarea>Draft</textarea>
    <script>
      options.onpointerdown = () => {
        document.title += "O";
        menu.hidden = false;
      };
    </script>""")
    say("Um")
    wait_state(page, "listening")
    steps = [
        {"role": "button", "label": "Browse"},
        {"role": "button", "label": "Options", "phase": "pointerdown"},
        {"role": "menuitem", "label": "Settings"},
    ]
    with sqlite3.connect(tmp_path / "iris.sqlite3") as db:
        db.execute(
            "INSERT INTO commands VALUES (?, ?, '[]', ?, NULL)",
            (page.evaluate("location.origin"), "show my settings", json.dumps(steps)),
        )
    target = page.get_by_role("button", name="Options")
    draft = page.get_by_role("textbox")
    for visible in (True, False):
        page.reload()
        draft.focus()
        if visible:
            target.scroll_into_view_if_needed()
            expect(target).to_be_in_viewport()
        else:
            page.evaluate(
                "document.querySelector('nav').scrollTo({left:0,behavior:'instant'})"
            )
            expect(target).not_to_be_in_viewport()
        say("Iris, show my settings")
        expect(page).to_have_title("BOS", timeout=15000)
        expect_badge(page, "ON")
        expect(target).to_be_in_viewport()
        expect(draft).to_be_focused()
        expect(draft).to_have_value("Draft")

    # A new node with the same label is not the target that Iris scrolled.
    page.evaluate("""() => {
      const nav = document.querySelector('nav');
      nav.scrollTo({left:0,behavior:'instant'});
      nav.onscroll = () => {
        if (nav.scrollLeft) options.replaceWith(options.cloneNode(true));
      };
    }""")
    expect(target).not_to_be_in_viewport()
    say("Iris, show my settings")
    status_reader(page)("Step blocked")
    expect(page).to_have_title("BOSB")
    expect(draft).to_be_focused()


@pytest.mark.haiku
def test_cancel_finished_answer(browser, tmp_path):
    page, visit, say = browser
    visit("""<main>Offline access keeps a copy of the map on this device without a connection.</main>
    <textarea aria-label="Notes"></textarea>
    <button onclick="document.title='News'">News</button>""")
    box = page.get_by_role("textbox")
    box.focus()
    say("Dictate blue sky")
    expect(box).to_have_value(re.compile("blue sky", re.I), timeout=15000)
    text = box.input_value()
    strip = status_reader(page)
    say("Iris, what does offline access do?")
    strip("Answer · Finished")
    expect_badge(page, "ON")
    say("Cancel")
    strip("Answer · Finished", False)
    expect_badge(page, "ON")
    expect(box).to_have_value(text)
    say("Cancel")
    expect(box).to_have_value("")

    say("Iris, what does offline access do?")
    strip("Answer · Finished")
    expect_badge(page, "ON")
    (tmp_path / "local-only").touch()
    say("Iris, click news")
    expect(page).to_have_title("News", timeout=15000)
    expect_badge(page, "ON")
    strip("Answer · Finished", False)
