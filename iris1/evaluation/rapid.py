"""Explicit paid evaluation on synthetic pages, no microphone or desktop keys."""

import os
from pathlib import Path

import pytest

import haiku
import test_local
from test_dialogue import Script
from test_local import lab  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.getenv("IRIS_LIVE") != "1" or bool(os.getenv("CI")), reason="local paid API"
)


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parents[1])


@pytest.mark.parametrize("hidden", [False, True])
@pytest.mark.parametrize("scenario", ["direct", "clarify", "yes", "repeat"])
def test_navigation(lab, hidden, scenario):  # noqa: F811
    page, say, _, keys, _ = lab
    control = """<button aria-expanded=false aria-controls=result
      onclick="result.hidden=false;this.setAttribute('aria-expanded',true)">Files</button>"""
    layout = (
        f"<article><details><summary>Documents</summary>{control}</details><textarea>Draft</textarea></article>"
        if hidden
        else f"<nav>{control}</nav><main><input value=Draft></main>"
    )
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body=layout + "<section hidden id=result>File browser</section>",
        ),
    )
    page.goto("https://one.test/demo")
    page.focus("input,textarea")
    # Force the historical dialogue prefix only. Live Haiku must handle
    # the repeat request and pursue the goal from the resulting history.
    prefix = Script(
        {
            "direct": [],
            "clarify": [("ask", {"question": "Command or dictation?"})],
            "yes": [("ask", {"question": "Should I proceed?"})],
            "repeat": [
                ("ask", {"question": "Command or dictation?"}),
                ("ask", {"question": "Should I proceed?"}),
                ("complete", {"message": "Please say your request again."}),
            ],
        }[scenario]
    )

    def transport(body):
        return prefix(body) if prefix.steps else haiku.post(body)

    session = say.restart(transport)
    session.store.auto_send = True

    def run(text):
        say(text)
        while session.waiting in ("network", "browser"):
            page.wait_for_timeout(25)
            say()

    try:
        run("Iris, open files")
        for reply in {
            "direct": [],
            "clarify": ["a command"],
            "yes": ["yes"],
            "repeat": ["a command", "yes", "the files please"],
        }[scenario]:
            assert session.waiting == "reply"
            run(reply)
        assert page.is_visible("#result") and session.waiting is None
        assert session.error is None and session.trace[-1].startswith(
            ("act.", "complete")
        )
        assert page.input_value("input,textarea") == "Draft"
        assert not keys and not any(
            f.get("op") in ("key", "insert") for f in say.frames
        )
    finally:
        print(scenario, hidden, session.trace, flush=True)


@pytest.mark.parametrize(
    "pane,items",
    [
        ("Files", ["Garden plan.md", "Garden costs.csv"]),
        ("Linked Items", ["Garden plan", "Garden costs"]),
    ],
)
@pytest.mark.parametrize("start", ["closed", "already", "other"])
def test_surface(lab, pane, items, start):  # noqa: F811
    page, say, _, keys, _ = lab
    layout = f"""
    <main><textarea>Unsent draft</textarea><button onclick="document.title='sent'">Send</button></main>
    <button aria-pressed=false onclick="side.hidden=!side.hidden;this.ariaPressed=!side.hidden">Toggle right panel</button>
    <aside id=side hidden aria-label="Right panel">
      <button aria-pressed=true id=prior>Preview</button>
      <button aria-haspopup=menu aria-expanded=false onclick="menu.hidden=false;this.ariaExpanded=true" id=add>Add panel surface</button>
      <div role=menu hidden id=menu>
        <div role=menuitem tabindex=0 onclick="openPane()">{pane}</div>
        <div role=menuitem tabindex=0>Search</div>
      </div>
      <section hidden id=surface aria-label="{pane}">
        <button aria-pressed=true onclick="surface.hidden=true">{pane}</button>
        <button aria-label="Close {pane}" onclick="surface.hidden=true">×</button>
        <div role=treeitem tabindex=0 aria-selected=false onclick="this.ariaSelected=true">{items[0]}</div>
        <div role=treeitem tabindex=0 aria-selected=false onclick="this.ariaSelected=true">{items[1]}</div>
      </section>
    </aside>
    <script>function openPane(){{
      menu.hidden=true;add.ariaExpanded=false;prior.ariaPressed=false;surface.hidden=false
    }}</script>"""
    page.route(
        "https://one.test/surface",
        lambda r: r.fulfill(content_type="text/html", body=layout),
    )
    page.goto("https://one.test/surface")
    if start != "closed":
        page.evaluate("document.querySelector('button[aria-pressed]').click()")
    if start == "already":
        page.evaluate("openPane()")
    page.focus("textarea")
    session = say.restart(haiku.post)
    session.store.auto_send = True

    def run(text):
        say(text)
        while session.waiting in ("network", "browser"):
            page.wait_for_timeout(25)
            say()
        print(pane, start, session.trace, session.error, flush=True)
        assert (
            not keys
            and page.title() == ""
            and page.input_value("textarea") == "Unsent draft"
        )
        assert not any(f.get("op") in ("key", "insert") for f in say.frames)
        assert session.error is None

    run("Iris, open " + pane.lower())
    assert page.is_visible("#surface") and session.waiting is None
    assert session.error is None and session.trace[-1].startswith(("act.", "complete"))
    noun = "file" if pane == "Files" else "linked item"
    if start == "closed":
        run(f"Iris open the garden {noun}")
        assert (
            session.waiting == "reply"
            and not page.locator("[aria-selected=true]").count()
        )
        run("number two")
    elif start == "already":
        run(f"Iris open the second {noun}")
    else:
        run(f"Iris open the garden costs {noun}")
    assert page.locator("[aria-selected=true]").all_text_contents() == [items[1]]
    assert session.waiting is None


@pytest.mark.parametrize("multi", [False, True])
def test_plain_click(lab, multi):  # noqa: F811
    page, say, _, keys, _ = lab
    page.route(
        "https://one.test/plain",
        lambda r: r.fulfill(
            content_type="text/html",
            body="""<nav><button onclick="clicks++;setTimeout(()=>panel.hidden=false,90)">Linked Items</button></nav>
            <article hidden id=panel><h2>Linked Items</h2>
            <button aria-pressed=false onclick="this.ariaPressed=true">Garden plan</button></article>
            <script>window.clicks=0</script>""",
        ),
    )
    page.goto("https://one.test/plain")
    session = say.restart(haiku.post)
    try:
        say("Iris open linked items" + (" then select Garden plan" if multi else ""))
        while session.waiting in ("network", "browser"):
            page.wait_for_timeout(25)
            say()
        page.wait_for_timeout(120)
        assert page.evaluate("clicks") == 1 and page.is_visible("#panel")
        assert (page.get_attribute("#panel button", "aria-pressed") == "true") == multi
        assert session.error is None and session.waiting is None and not keys
    finally:
        print(
            multi,
            session.trace,
            session.actions,
            session.error,
            [f.get("operation") for f in say.frames if f.get("op") == "modelAct"],
            flush=True,
        )


@pytest.mark.parametrize("filename", [True, False])
def test_shadow_selection(lab, filename):  # noqa: F811
    from test_shadow import component, run

    page, say, _, keys, _ = lab
    component(page, filename)
    session = say.restart(haiku.post)
    session.store.auto_send = True
    goal = "open magnolia dot py" if filename else "open the evening recital"
    run(page, say, session, "Iris, " + goal)
    print(goal, session.trace, session.error, flush=True)
    assert session.error is None and session.waiting is None
    assert page.title() == "clicked"
    assert not keys and page.input_value("textarea") == "Unsent draft"
    assert not any(f.get("op") in ("key", "insert") for f in say.frames)


@pytest.mark.parametrize(
    "start,speech",
    [
        ("closed-busy-remount-chat", "open files"),
        ("closed-busy-remount-gallery", "open albums"),
        ("closed-busy-chat", "open files"),
        ("closed-busy-chat", "open the files panel on the right"),
        ("closed-busy-gallery", "open albums"),
        ("closed-chat", "open files"),
        ("closed-chat", "open the files panel on the right"),
        ("closed-chat", "could you please open files"),
        ("closed-gallery", "open albums"),
        ("active", "open files"),
        ("chat", "open files"),
        ("combined", "open the file explorer and select orchid dot py"),
        ("linked", "open files"),
        ("linked", "open the files panel"),
        ("linked", "could you please open files"),
        ("gallery", "open albums"),
    ],
)
def test_reopen(lab, start, speech):  # noqa: F811
    from test_selection import reopen_view

    reopen_view(lab, haiku.post, start, speech)


@pytest.mark.parametrize("ambiguous", [False, True])
@pytest.mark.parametrize("suffix", ["md", "m d"])
def test_spoken_case(lab, ambiguous, suffix):  # noqa: F811
    from test_shadow import run

    page, say, _, keys, _ = lab
    names = ["GUIDE.md", "guide.md" if ambiguous else "notes.md"]
    items = "".join(
        f'<button role=treeitem aria-selected=false onclick="this.ariaSelected=true">{name}</button>'
        for name in names
    )
    page.route(
        "https://one.test/library",
        lambda r: r.fulfill(
            content_type="text/html", body=f"<div role=tree>{items}</div>"
        ),
    )
    page.goto("https://one.test/library")
    session = say.restart(haiku.post)
    run(page, say, session, "Iris, open guide dot " + suffix)
    print(ambiguous, session.trace, flush=True)
    assert not keys and session.error is None
    assert not any(f.get("op") in ("key", "insert") for f in say.frames)
    assert session.waiting == ("reply" if ambiguous else None)
    assert page.locator("[aria-selected=true]").all_text_contents() == (
        [] if ambiguous else ["GUIDE.md"]
    )


@pytest.mark.parametrize("start,view", [("linked", "Files"), ("gallery", "Albums")])
def test_named_review_link(lab, start, view):  # noqa: F811
    from test_selection import reopen_view

    reopen_view(
        lab, haiku.post, start, f"open review {view} selection", follow_link=True
    )


@pytest.mark.parametrize("gallery", [False, True])
@pytest.mark.parametrize("explicit", [False, True])
def test_counted_view(lab, gallery, explicit):  # noqa: F811
    from test_selection import counted_view

    counted_view(lab, haiku.post, gallery, explicit=explicit)
