import re

import pytest
from playwright.sync_api import expect

from test_voice import expect_badge, status_reader


@pytest.mark.haiku
@pytest.mark.parametrize(
    "html, command",
    [
        (
            """<aside><textarea aria-label="Notes"></textarea></aside>
            <main><textarea aria-label="Chat"></textarea>
            <button onclick="document.title+='!'">Toggle right panel</button></main>""",
            "Toggle right panel",
        ),
        (
            """<header><button aria-label="Show calendar"
            onclick="document.title+='!'">Date</button></header>
            <article><label>Notes<input></label></article>""",
            "Open the calendar",
        ),
    ],
    ids=["panel", "calendar"],
)
def test_command_after_question(browser, tmp_path, html, command):
    page, visit, say = browser
    visit(html)
    say("My sister planted purple flowers in the garden yesterday afternoon")
    status_reader(page)("Notes")
    expect_badge(page, "?")
    say(command, "en-gb")
    expect(page).to_have_title("!", timeout=20000)
    expect_badge(page, "ON")
    for box in page.get_by_role("textbox").all():
        expect(box).to_have_value("")
    (tmp_path / "local-only").touch()
    page.get_by_label("Notes").focus()
    say("Iris, recover draft")
    expect(page.get_by_label("Notes")).to_have_value(
        re.compile("purple flowers", re.I), timeout=15000
    )
    expect(page).to_have_title("!")
    assert not (tmp_path / "key-sent").exists()
