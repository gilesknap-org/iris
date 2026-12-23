"""Synthetic selection regressions using only this checkout's extension."""

from pathlib import Path

import pytest

import test_local
from test_local import lab  # noqa: F401


@pytest.fixture(autouse=True)
def checkout(monkeypatch):
    monkeypatch.setattr(test_local, "LAB", Path(__file__).resolve().parent)


@pytest.mark.parametrize("title", ["", 'title="Browse documents (Ctrl+F)"'])
@pytest.mark.parametrize("name,state", [("Files", "pressed"), ("Albums", "selected")])
def test_exact_toggle_before_longer_title(lab, title, name, state):  # noqa: F811
    page, say, _, keys, calls = lab
    role = 'role="tab"' if state == "selected" else ""
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body=f"""<nav><button onclick="document.title='wrong'">Research {name} selection</button></nav>
            <aside><button aria-{state}=true>Notes</button>
            <button id=target {role} {title} aria-{state}=false
            onclick="this.setAttribute('aria-{state}',true)">{name}</button></aside>""",
        ),
    )
    page.goto("https://one.test/demo")
    say("Click " + name)
    assert not calls and not keys and page.title() == ""
    assert page.get_attribute("#target", "aria-" + state) == "true"


@pytest.mark.parametrize(
    "request_text,wrong",
    [
        ("Open magnolia dot py", "orchid.py"),
        ("Open record 154", "Record #1540"),
        ("Open Garden costs", "Garden plan"),
        ("Open Garden costs", "Garden"),
        ("Click Related documents", "Recent discussion"),
        ("Click Related documents", "Related discussion"),
    ],
)
def test_reject_wrong_proposal(lab, request_text, wrong):  # noqa: F811
    from test_dialogue import DONE, Script, action, receipt

    page, say, _, keys, _ = lab
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body="""<nav><button>Recent discussion</button><button>Related discussion</button></nav>
            <details><summary>More</summary><button>Related documents</button></details>
            <aside><button aria-pressed=true>Garden</button>
            <button>Garden plan</button><button>Garden costs</button>
            <button aria-label="Record #1540" title="154 comments">Record #1540</button><button>orchid.py</button></aside>
            <script>document.onclick=()=>document.title='wrong'</script>""",
        ),
    )
    page.goto("https://one.test/demo")
    script = Script([action(wrong), DONE])
    session = say.restart(script)
    say("Iris, " + request_text)
    while session.waiting in ("network", "browser"):
        page.wait_for_timeout(10)
        say()
    assert receipt(script.calls[1])["status"].startswith("Not clicked.")
    assert not keys and page.title() == ""


def test_counted_disclosure(lab):  # noqa: F811
    from test_dialogue import DONE, Script, action

    page, say, _, keys, _ = lab
    page.route(
        "https://one.test/demo",
        lambda r: r.fulfill(
            content_type="text/html",
            body="""<details><summary>Records (2)</summary>
            <button onclick="document.title='wrong'">#1540</button>
            <button aria-pressed=false onclick="this.ariaPressed=true">#154</button>
            </details>""",
        ),
    )
    page.goto("https://one.test/demo")
    session = say.restart(Script([action("Records (2)"), action("#154"), DONE]))
    say("Iris, open record 154")
    while session.waiting in ("network", "browser"):
        page.wait_for_timeout(10)
        say()
    assert page.locator("[aria-pressed=true]").all_text_contents() == ["#154"]
    assert not keys and page.title() == ""


def test_spoken_identifier_and_sibling_titles():
    from dialogue import selection_problem

    rows = {
        key: {"role": "a", "label": label, "parent": "p", "operations": ["click"]}
        for key, label in [
            ("right", "Record #150 North"),
            ("wrong", "Record #85 One hill"),
        ]
    }
    for spoken in ("150", "one hundred and fifty", "one hundred fifty"):
        phrase = f"Iris click record {spoken} under related records"
        assert not selection_problem(phrase, rows, "right", {})
        assert "Different number" in selection_problem(phrase, rows, "wrong", {})


def test_larger_numbers_are_not_partially_converted():
    from dialogue import spoken_hundreds

    for phrase in ("one thousand one hundred and fifty", "one hundred thousand"):
        assert spoken_hundreds(phrase) == phrase


def test_link_ties_stay_in_the_requested_group():
    from dialogue import tied_items

    rows = {
        key: {"role": "a", "label": label, "parent": group, "operations": ["click"]}
        for key, label, group in [
            ("a", "Winter map North", "guides"),
            ("b", "Winter map South", "guides"),
            ("c", "Winter map East", "archive"),
        ]
    }
    assert tied_items("Open the winter map", rows, "a") == ["a", "b"]
    assert tied_items("Open the winter map North", rows, "a") == ["a"]


@pytest.mark.parametrize(
    "spoken,label,local",
    [
        ("the coastal guide under Maps", "Coastal guide", False),
        ("Coastal guide", "Coastal guide", True),
        ("Coastal guide", "View coastal guide", False),
    ],
)
def test_quoted_click(lab, spoken, label, local):  # noqa: F811
    from test_dialogue import DONE, Script, action

    page, say, _, keys, _ = lab
    phrase = "Iris, click " + spoken
    page.route(
        "https://one.test/maps",
        lambda r: r.fulfill(
            content_type="text/html",
            body=f"""<meta charset=utf-8><button id=note>Yesterday someone said “{phrase}”. Did it work?</button>
            <article aria-label="Maps"><a href="#guide" id=guide>{label}</a></article>
            <script>window.clicks=[];document.onclick=e=>clicks.push(e.target.id)</script>""",
        ),
    )
    page.goto("https://one.test/maps")
    script = Script([action(label), DONE])
    session = say.restart(script)
    say(phrase)
    while session.waiting in ("network", "browser"):
        page.wait_for_timeout(10)
        say()
    assert bool(script.calls) != local
    assert page.evaluate("clicks") == ["guide"] and not keys
    assert page.evaluate("location.hash") == "#guide"


@pytest.mark.parametrize(
    "layout,label,command",
    [
        ("header", "Toggle right panel", "Toggle right panel"),
        ("footer", "Left sidebar", "Toggle left sidebar"),
    ],
)
def test_pressed_panel_round_trip(lab, layout, label, command):  # noqa: F811
    page, say, _, keys, calls = lab
    button = f"""<{layout}><button id=target aria-pressed=false aria-label="{label}"
        onclick="drawer.hidden=!drawer.hidden;this.ariaPressed=!drawer.hidden">☰</button></{layout}>"""
    content = """<main><form><textarea>draft</textarea><button>Send</button></form></main>
        <aside id=drawer hidden>Contents</aside>"""
    page.set_content(button + content if layout == "header" else content + button)
    page.evaluate("""() => {
        window.effects = [];
        document.onclick = e => effects.push(e.target.id);
        document.onsubmit = e => { e.preventDefault(); effects.push('submit') };
    }""")
    for count, opened in enumerate((True, False), 1):
        assert say(command)["state"] != "question"
        assert page.is_visible("#drawer") == opened
        assert page.get_attribute("#target", "aria-pressed") == str(opened).lower()
        assert page.evaluate("effects") == ["target"] * count
        assert page.input_value("textarea") == "draft"
        assert not calls and not keys


@pytest.mark.parametrize(
    "label,kind",
    [
        ("Delete right panel", "button"),
        ("Publish", "button"),
        ("Toggle right panel", "submit"),
        ("Toggle right panel", "reset"),
        ("Toggle right panel", "duplicate"),
    ],
)
def test_pressed_toggle_guards(lab, label, kind):  # noqa: F811
    page, say, _, keys, calls = lab
    button = f'<button type="{kind}" aria-pressed=true>{label}</button>'
    page.set_content(f"<form>{button * (2 if kind == 'duplicate' else 1)}</form>")
    page.evaluate("() => { document.onclick=()=>document.title='wrong' }")
    result = say("Toggle Publish" if label == "Publish" else "Toggle right panel")
    if kind == "duplicate":
        assert calls
    else:
        assert result["state"] == "question"
    assert not keys and page.title() == ""
