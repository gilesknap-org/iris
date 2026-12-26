import json
import re
import time

import pytest
from playwright.sync_api import expect


def status_reader(page):
    client = page.context.new_cdp_session(page)

    def strip(pattern, visible=True):
        # The Iris panel is visible to assistive technology in a closed shadow root.
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            nodes = client.send("Accessibility.getFullAXTree")["nodes"]
            text = " ".join(n.get("name", {}).get("value", "") for n in nodes)
            if bool(re.search(pattern, text, re.I)) == visible:
                return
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
    <style>* {font:16px/24px sans-serif;margin:0}</style><main><h1>Library</h1>
    <article><h2>Harbour Lights (on loan)</h2>
    <button onclick="document.title='Harbour Lights'">View details</button></article>
    <article><h2>Hidden Garden (available)</h2>
    <button onclick="document.title='Hidden Garden'">View details</button></article></main>
    """)
    say("Iris, open the available book please")
    expect(page).to_have_title("Hidden Garden", timeout=45000)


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
    strip("Beta · Help")
    say("Iris, counsel")
    strip("Beta · Help", False)
    say("Iris, learn open folder summer")
    strip("learning")
    say("Council")
    strip("learning", False)

    say("Iris, learn open folder summer")
    strip("learning")
    page.get_by_text("Browse").click()
    page.get_by_text("Summer").click()
    strip("2. Summer")
    say("Iris, done")
    strip(r"\[value\]")
    say("Iris, save")
    strip(r"\[value\]", False)
    (tmp_path / "local-only").touch()
    page.reload()
    say("Iris, open folder winter")
    expect(page).to_have_title("Winter", timeout=10000)

    say("Iris help learned commands")
    strip(r"1. Iris open folder +\[value\]")
    say("Correct one to show season")
    strip("Save or Cancel")
    say("Council")
    strip("Save or Cancel", False)
    strip(r"1. Iris open folder +\[value\]")
    say("Iris, save")
    strip("Nothing changed")
    say("Rename one to show season")
    strip(r"show season +\[value\].*Save or Cancel")
    say("Yeah")
    say("Iris, save")
    strip("Renamed")
    say("Forget one")
    strip("Say Forget or Cancel")
    say("Iris, counsel")
    strip("Say Forget or Cancel", False)
    strip(r"1. Iris show season +\[value\]")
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
    strip(r"1. Iris show season +\[value\]")

    # A second layout on the same origin, with local-only fixed teaching.
    say("Iris, cancel")
    strip("This site", False)
    worker.evaluate("port.postMessage({site: 'https://garden.test', disabled: true})")
    page.evaluate(
        """document.body.innerHTML = `<main><button onclick="document.title='News'">News</button></main>`"""
    )
    say("Iris, learn open news")
    strip("learning")
    page.get_by_text("News").click()
    strip("1. News")
    say("Iris, done")
    strip("Fixed command")
    say("Iris, save")
    strip("Fixed command", False)
    say("Iris help learned commands")
    strip("1. Iris open news")
    say("Correct one to show season")
    strip("Save or Cancel")
    say("Iris, save")
    strip("Already in use")
    say("Rename one to daily news")
    strip("daily news.*Save or Cancel")
    say("Iris, save")
    strip("1. Iris daily news")
    say("Forget one")
    strip("Say Forget or Cancel")
    say("Iris, forget")
    strip("Forgotten")
    worker.evaluate("toggle()")
    page.reload()
    worker.evaluate("toggle()")
    say("Iris help learned commands")
    strip(r"1. Iris show season +\[value\]")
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
    expect(notes).to_have_value(re.compile(r"Council.*Seek legal counsel", re.I))
    say("Cancel all")
    strip("Clear the entire")
    say("Council")
    strip("Clear the entire", False)
    expect(notes).to_have_value(re.compile(r"Council.*Seek legal counsel", re.I))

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
    strip("Beta · Help")
    notes.evaluate("el => el.blur()")
    say("Stop")
    strip("Beta · Help", False)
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
    say("Yeah that works")
    expect(notes).to_have_value(re.compile(r"^yeah,? that works", re.I))
    worker.evaluate("port.postMessage({auto: false})")
    say("Dictate yeah")
    expect(notes).to_have_value(re.compile(r"that works\.? *yeah", re.I))
    say("Cancel all")
    strip("Clear the entire")
    say("Yeah")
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
    status_reader(page)("dismiss|I couldn’t|I can’t|blocked")
    expect(notes).to_have_value("")


TRACK_CLICKS = (
    "<script>window._clicks=[];document.addEventListener('click',function(e){"
    "if(e.target.matches('button')&&e.target.closest('main')){"
    "var s=e.target.closest('article');"
    "var p=s?s.querySelector('h2').textContent+': ':'';"
    "_clicks.push(p+e.target.textContent);"
    "document.title=p+e.target.textContent}})</script>"
)


def _wait_listening(page, timeout=10):
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + timeout
    while (
        worker.evaluate("current.state") != "listening" and time.monotonic() < deadline
    ):
        page.wait_for_timeout(100)
    assert worker.evaluate("current.state") == "listening", "Dialogue did not complete"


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
    _wait_listening(page)
    assert page.evaluate("_clicks") == ["Open report"]
    assert not (tmp_path / "used-model").exists()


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
    _wait_listening(page)
    assert page.evaluate("_clicks") == ["Quick start"]
    assert page.locator("#docs").evaluate("el => el.open")
    assert page.locator("#guides").evaluate("el => el.open")
    assert not page.locator("#downloads").evaluate("el => el.open")

    # Layout 2: a collapsed list with articles inside. Each
    # article heading carries availability status and an equally labelled
    # booking button. The unsuitable floor appears first. The model must
    # expand the list, read the article headings and pick the available room.
    # The structure (details > article > button) differs from
    # layout 1 (details > details > button): expansion reveals status text
    # alongside competing destinations.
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
    say("Iris, reserve the available room")
    expect(page).to_have_title(re.compile("Reserve room"), timeout=45000)
    _wait_listening(page)
    assert page.evaluate("_clicks") == ["Floor 2 (available now): Reserve room"]
    assert page.locator("#list").evaluate("el => el.open")
