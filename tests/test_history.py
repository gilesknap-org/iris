"""Learn from spoken browser actions and reuse the result on a fresh page."""

import re
import time

import pytest
from playwright.sync_api import expect


def wait_for_toolbar(page, pattern, previous=None):
    # A silent finish and a spoken clarification both update the toolbar tooltip.
    worker = page.context.service_workers[0]
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        title = worker.evaluate("chrome.action.getTitle({})")
        assert "Request timed out" not in title, title
        if title != previous and re.search(pattern, title, re.S):
            return title
        page.wait_for_timeout(100)
    pytest.fail(f"Expected {pattern!r} in Iris toolbar, got {title!r}")


@pytest.mark.haiku
def test_remember_local_clicks(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <title>Dashboard</title>
    <nav id="menu">
      <button onclick="options.hidden=false">Settings</button>
      <div id="options" hidden onclick="menu.hidden=true">
        <button onclick="document.title='Display'">Display</button>
        <button onclick="document.title='Environment'">Environment</button>
      </div>
    </nav>
    <main>
      <textarea aria-label="Notes">Meeting notes</textarea>
    </main>
    """)
    say("Iris, click settings")
    expect(page.get_by_role("button", name="Environment")).to_be_visible(timeout=15000)
    say("Iris, click environment")
    expect(page).to_have_title("Environment")
    assert not (tmp_path / "used-model").exists()

    # Neither control is visible when Iris gets the learning request.
    expect(page.locator("#menu")).to_be_hidden()
    notes = page.get_by_label("Notes")
    notes.focus()
    say("Remember that")
    offer = wait_for_toolbar(page, "Waiting for your answer")
    expect(notes).to_have_value("Meeting notes")
    say("Call those two steps morning routine")
    # Haiku may save a new two-step command and offer its name again.
    state = wait_for_toolbar(
        page, r"Listening.*Haiku attempts [1-9]|Waiting for your answer", previous=offer
    )
    if "Waiting for your answer" in state:
        say("Okay")
        wait_for_toolbar(page, r"Listening.*Haiku attempts [1-9]")
    expect(notes).to_have_value("Meeting notes")

    (tmp_path / "local-only").touch()
    page.reload()
    # Move both targets so replay must survive new nodes and a different order.
    page.locator("#options").evaluate("el => el.prepend(el.lastElementChild)")
    page.locator("#menu").evaluate("el => document.body.append(el)")
    expect(page).to_have_title("Dashboard")
    expect(page.get_by_role("button", name="Environment")).to_be_hidden()
    notes.focus()
    say("Morning routine")
    expect(page).to_have_title("Environment", timeout=15000)
    expect(notes).to_have_value("Meeting notes")


@pytest.mark.haiku
def test_two_argument_forecast(browser, tmp_path):
    page, visit, say = browser
    visit("""
    <title>Forecasts</title>
    <main>
      <h1>Seasonal forecasts</h1>
      <aside onclick="city.textContent=event.target.textContent; seasons.hidden=false">
        <button>London</button>
        <button>Paris</button>
      </aside>
      <section id="seasons" hidden>
        <h2 id="city"></h2>
        <button onclick="document.title='Summer in '+city.textContent">Summer</button>
        <button onclick="document.title='Winter in '+city.textContent">Winter</button>
      </section>
    </main>
    """)
    say("Iris, click London", "en-us+m3")
    expect(page.get_by_role("heading", name="London")).to_be_visible(timeout=15000)
    say("Iris, click summer", "en-us+m2")
    expect(page).to_have_title("Summer in London")
    assert not (tmp_path / "used-model").exists()

    say(
        "Iris, remember those two clicks as show summer in London. "
        "Make both the season and the city variable."
    )
    wait_for_toolbar(page, "Waiting for your answer")
    say("Okay")
    wait_for_toolbar(page, r"Listening.*Haiku attempts [1-9]")
    (tmp_path / "local-only").touch()
    for season, city in [
        ("Winter", "Paris"),
        ("Summer", "Paris"),
        ("Winter", "London"),
    ]:
        page.reload()
        expect(page).to_have_title("Forecasts")
        say(f"Iris, show {season} in {city}")
        expect(page).to_have_title(f"{season} in {city}", timeout=15000)


@pytest.mark.parametrize("browser", ["default", "bfcache"], indirect=True)
def test_voice_history_links(browser):
    page, visit, say = browser
    page.route(
        "https://library.test/**",
        lambda route: route.fulfill(
            content_type="text/html",
            body='<main><a href="/display">Display</a></main>',
        ),
    )
    visit('<nav><a href="https://library.test/settings">Settings</a></nav>')
    # Even Playwright assertions that evaluate in the page can prime Chrome's
    # Back button. Observe navigation events only until traversal is complete.
    say("Iris, click settings")
    page.wait_for_url("https://library.test/settings")
    say("Iris, click display")
    page.wait_for_url("https://library.test/display")

    for command, voice, url in (
        ("Go back", "en-us", "https://library.test/settings"),
        ("Go back", "en-us", "https://garden.test/"),
        ("Go forward", "en-gb", "https://library.test/settings"),
        ("Go forward", "en-gb", "https://library.test/display"),
    ):
        say(command, voice)
        # A restored document does not fire another load event.
        page.wait_for_url(url, wait_until="commit")
        title = wait_for_toolbar(page, "Listening.*Haiku attempts 0")
        assert not re.search("Interrupted|unconfirmed", title), title


def test_voice_history_spa(browser):
    page, visit, say = browser
    visit("""
    <main>
      <h1>Home</h1>
      <button onclick="history.pushState('Settings', '', '/settings'); render()">Settings</button>
      <button onclick="history.pushState('Display', '', '/display'); render()">Display</button>
    </main>
    <script>
      function render() { document.querySelector('h1').textContent = history.state || 'Home' }
      window.onpopstate = render
    </script>
    """)
    say("Iris, click settings")
    page.wait_for_url("https://garden.test/settings")
    say("Iris, click display")
    page.wait_for_url("https://garden.test/display")
    say("Go back")
    page.wait_for_url("https://garden.test/settings")
    say("Go forward", "en-gb")
    page.wait_for_url("https://garden.test/display")
    expect(page.get_by_role("heading")).to_have_text("Display")
    say("Go back", after_onset=lambda: page.evaluate("location.hash = 'other'"))
    wait_for_toolbar(page, "Interrupted|Back unconfirmed")
    expect(page).to_have_url("https://garden.test/display#other")


def test_voice_history_limits(browser):
    page, visit, say = browser
    visit("<main>Only page</main>")
    page.context.new_cdp_session(page).send("Page.resetNavigationHistory")
    say("Go back")
    wait_for_toolbar(page, "Back unconfirmed")
    say("Go forward", "en-gb")
    wait_for_toolbar(page, "Forward unconfirmed")
    page.wait_for_url("https://garden.test/")


@pytest.mark.haiku
def test_model_history_back(browser):
    page, visit, say = browser
    visit('<article><a href="#settings">Settings</a></article>')
    say("Iris, click settings")
    page.wait_for_url("https://garden.test/#settings")
    say("Iris, take me back one page in the browser history")
    page.wait_for_url("https://garden.test/", timeout=30000)
