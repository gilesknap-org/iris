from pathlib import Path

import pytest

import test_local
from test_local import lab  # noqa: F401


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parent)


@pytest.mark.parametrize(
    "menu",
    [
        """<nav><button aria-expanded=false onclick="this.ariaExpanded='true';
       setTimeout(()=>dest.hidden=false,120)">Browse</button>
       <button hidden id=dest role=tab aria-selected=false onclick="this.ariaSelected='true'">Files</button></nav>""",
        """<article><details><summary>Books</summary>
       <button id=dest aria-pressed=false onclick="this.ariaPressed='true'">Reserved</button></details></article>""",
    ],
)
def test_learning(lab, menu):
    page, say, session, keys, calls = lab
    page.route(
        "**/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body=menu
            + "<textarea>draft</textarea><button id=other>News</button><script>document.onclick=e=>document.title+=e.target.innerText</script>",
        ),
    )
    page.goto("https://one.test/demo")
    opener = page.locator("summary,[aria-expanded]")
    page.focus("textarea")
    say("Iris, learn Open Files!")
    say("do not type")
    assert page.input_value("textarea") == "draft"
    opener.click()
    page.click("#dest")
    expected = page.title()
    assert say("Iris done")["help"] == "Learned open files"
    say("Iris learn open files")
    page.click("#other")
    say("Cancel")
    say.restart(lambda *_: pytest.fail("Unexpected model call"))
    page.reload()
    say("Iris, open files.")
    assert page.title() == expected
    say("open files")
    assert page.title() == expected
    page.reload()
    opener.click()
    page.wait_for_selector("#dest")
    say("open files")
    assert page.title() == expected
    page.evaluate("dest.remove()")
    assert "unavailable" in say("open files")["help"]
    assert page.title() == expected
    say("Iris learn open files")
    page.click("#other")
    say("Done")
    page.reload()
    say("open files")
    assert page.title() == "News"
    assert not keys and not calls


def test_consent(lab):
    page, say, session, keys, calls = lab
    say("Iris learn approve form")
    page.click("button:text('Approve')")
    say("Done")
    page.reload()
    assert say("approve form")["state"] == "question"
    say("Cancel")
    assert not page.locator("[data-done]").count()
    say("approve form")
    say("Yes")
    assert page.locator("[data-done]").count() == 1
    assert not keys and not calls


@pytest.mark.parametrize("phase", ["mousedown", "pointerdown"])
def test_press_menu(lab, phase):
    page, say, _, keys, calls = lab
    page.route(
        "**/menu",
        lambda r: r.fulfill(
            content_type="text/html",
            body=f"""
       <button aria-haspopup=menu on{phase}="this.remove();choices.hidden=false">Add view</button>
       <div role=menu id=choices hidden><button role=menuitem onclick="document.title='chosen'">Files</button></div>""",
        ),
    )
    page.goto("https://one.test/menu")
    say("Iris learn open files")
    page.locator("[aria-haspopup]").click()
    page.locator("[role=menuitem]").click()
    assert say("Done")["help"] == "Learned open files"
    page.reload()
    say("Iris open files")
    assert page.title() == "chosen" and not keys and not calls
