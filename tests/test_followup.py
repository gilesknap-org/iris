import re

import pytest
from playwright.sync_api import expect

from test_voice import expect_badge, status_reader


@pytest.mark.haiku
@pytest.mark.parametrize(
    "html, command, heading",
    [
        (
            """<aside><textarea aria-label="Notes"></textarea></aside>
            <main><textarea aria-label="Chat"></textarea>
            <button aria-expanded="false" aria-controls="details">Toggle right panel</button></main>
            <aside id="details" aria-label="Right panel" hidden style="float:right">
              <h2>Right panel</h2><p>Document details</p>
            </aside>""",
            "Toggle right panel",
            "Right panel",
        ),
        (
            """<header><button aria-label="Show calendar" aria-expanded="false"
            aria-controls="details">Date</button></header>
            <section id="details" aria-label="Calendar" hidden>
              <h2>Calendar for December 2026</h2>
              <table><tr><th>Mon<th>Tue<th>Wed<th>Thu<th>Fri<th>Sat<th>Sun
              <tr><td>21<td>22<td>23<td>24<td>25<td>26<td>27</table>
            </section>
            <article><label>Notes<input></label></article>""",
            "Open the calendar",
            "Calendar for December 2026",
        ),
    ],
    ids=["panel", "calendar"],
)
def test_command_after_question(browser, tmp_path, html, command, heading):
    page, visit, say = browser
    visit(
        html
        + """<script>
    const details = document.getElementById("details");
    document.querySelector("button").onclick = function () {
        document.title += "!";
        details.hidden = !details.hidden;
        this.setAttribute("aria-expanded", String(!details.hidden));
    };
    </script>"""
    )
    opened = page.get_by_role("heading", name=heading)
    expect(opened).to_be_hidden()
    say("My sister planted purple flowers in the garden yesterday afternoon")
    status_reader(page)("Notes")
    expect_badge(page, "?")
    say(command, "en-gb")
    expect(page).to_have_title("!", timeout=20000)
    expect(opened).to_be_visible()
    expect_badge(page, "ON")
    for box in page.get_by_role("textbox").all():
        expect(box).to_have_value("")
    (tmp_path / "local-only").touch()
    page.get_by_label("Notes").focus()
    say("Iris, recover draft")
    expect(page.get_by_label("Notes")).to_have_value(
        re.compile(
            r"^my sister planted purple flowers in the garden yesterday afternoon[.]?$",
            re.I,
        ),
        timeout=15000,
    )
    expect(opened).to_be_visible()
    expect(page).to_have_title("!")
    assert not (tmp_path / "key-sent").exists()
