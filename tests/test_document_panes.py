from playwright.sync_api import expect


def test_document_with_navigation(browser):
    page, visit, say = browser
    visit("""<!doctype html>
    <style>
      nav {position:fixed; width:20%; height:300px; overflow:auto}
      main {margin-left:25%; height:6000px}
    </style>
    <nav><div style="height:2000px">Contents</div></nav>
    <main>Long article</main>""")
    for step, phrase in enumerate(("Scroll down", "Again", "Scroll down"), 1):
        say(phrase)
        page.wait_for_function(
            "n => Math.abs(scrollY - n * innerHeight * .8) < 4", arg=step
        )
        assert page.locator("nav").evaluate("el => el.scrollTop") == 0

    position = page.evaluate("scrollY")
    for offset, phrase in [(240, "Scroll the left pane down"), (480, "Again")]:
        say(phrase)
        page.wait_for_function(
            "y => document.querySelector('nav').scrollTop === y", arg=offset
        )
        assert page.evaluate("scrollY") == position


def test_document_with_focused_panel(browser):
    page, visit, say = browser
    visit("""<!doctype html>
    <style>
      html {height:100%; overflow:auto}
      body {display:grid; grid-template-columns:75% 25%; margin:0}
      section {height:5000px}
      aside {height:400px; overflow:auto}
    </style>
    <section>Schedule</section>
    <aside><input type=search autofocus><div style="height:2000px">Filters</div></aside>
    """)
    expect(page.get_by_role("searchbox")).to_be_focused()
    say("Scroll down")
    page.wait_for_function("scrollY > 0")
    assert page.locator("aside").evaluate("el => el.scrollTop") == 0


def test_document_behind_dialog(browser):
    page, visit, say = browser
    visit("""<!doctype html>
    <main style="height:5000px">Background</main>
    <dialog style="height:300px; overflow:auto">
      <div style="height:2000px">Terms</div>
    </dialog>
    <script>document.querySelector('dialog').showModal()</script>""")
    say("Scroll down")
    page.wait_for_function("document.querySelector('dialog').scrollTop > 0")
    assert page.evaluate("scrollY") == 0


def test_document_scroll_locked(browser):
    page, visit, say = browser
    visit("""<!doctype html>
    <style>body {overflow:hidden; height:4000px}</style>
    <article style="height:300px; overflow:auto">
      <div style="height:2000px">Results</div>
    </article>""")
    say("Scroll down")
    page.wait_for_function("document.querySelector('article').scrollTop === 240")
    assert page.evaluate("scrollY") == 0
