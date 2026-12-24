import re
import time

import pytest
from playwright.sync_api import expect


@pytest.mark.haiku
def test_catalogue(browser):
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
    visit("""
    <aside><button onclick="folders.hidden=false">Browse</button>
    <nav hidden id="folders">
    <button onclick="document.title='Summer'">Summer</button>
    <button onclick="document.title='Winter'">Winter</button>
    </nav></aside>
    """)
    client = page.context.new_cdp_session(page)

    def strip(pattern, visible=True):
        # The lesson strip is visible to assistive technology in a closed shadow root.
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            nodes = client.send("Accessibility.getFullAXTree")["nodes"]
            text = " ".join(n.get("name", {}).get("value", "") for n in nodes)
            if bool(re.search(pattern, text, re.I)) == visible:
                return
            page.wait_for_timeout(100)
        pytest.fail(text)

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


def test_dictation(browser):
    page, visit, say = browser
    visit("<main><textarea aria-label='Notes'></textarea></main>")
    notes = page.get_by_role("textbox")
    notes.focus()
    say("Dictate blue sky")
    expect(notes).to_have_value(re.compile(r"blue sky", re.IGNORECASE), timeout=15000)
