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


def reopen_view(fixture, transport, start, speech, *, follow_link=False):
    page, say, _, keys, _ = fixture
    closed = start.startswith("closed-")
    start = start.removeprefix("closed-")
    busy = start.startswith("busy-")
    start = start.removeprefix("busy-")
    remount = start.startswith("remount-")
    start = start.removeprefix("remount-")
    gallery = start == "gallery"
    view, chooser, item, other = (
        ("Albums", "Add view", "Seascape", "Reviews")
        if gallery
        else ("Files", "Add panel surface", "notes.md", "Linked Items")
    )
    state = "selected" if gallery else "pressed"
    role = "role=tab" if gallery else ""
    combined = start == "combined"
    if combined:
        start = "chat"
    active = {"chat": "Side chat", "active": item}.get(start, other)
    if remount and not gallery:
        other = "PR #82"
    tabs = "".join(
        f'<button data-view {role} aria-{state}="{str(title == active).lower()}">{title}</button>'
        f'<button aria-label="Close {title}">×</button>'
        for title in (
            [item, other, "Sunrise"]
            if gallery
            else [item, other, "Side chat", "index.py"]
        )
    )
    content = f"""<a href="#review" onclick="review.hidden=false">Review {view} selection</a>
        <p>Discussion #21</p><h2 hidden id=review>Selection review</h2>"""
    if start == "chat":
        content = "<textarea>Draft</textarea>"
    elif start == "active":
        content = '<div role=tree aria-label="File explorer"><button role=treeitem>notes.md</button></div>'
    if remount:
        content = f"<h2>{active}</h2><textarea>Draft</textarea>"
    add = f"""<button id=add aria-haspopup=menu aria-expanded=false
        onclick="choices.hidden=false;this.ariaExpanded=true">{chooser}</button>"""
    layout = (
        f"<header>{add}</header><nav role=tablist>{tabs}</nav><article id=prior>{content}</article>"
        if gallery
        else f'<div role=region aria-label="Workspace"><div>{tabs}{add}</div><section id=prior>{content}</section></div>'
    )
    if closed:
        toggle = "Show left sidebar" if gallery else "Toggle right panel"
        clutter = "".join(
            f"<article>Note {i}: open {view} in the panel. <button>Reply</button></article>"
            for i in range(8)
        )
        layout = f"""
        <header><button aria-pressed=false>Toggle terminal drawer</button>
        <button id=reveal aria-pressed=false onclick="panel.hidden=false;this.ariaPressed=true">{toggle}</button>
        <button aria-pressed=false>Toggle details pane</button></header>
        <main><button>Discuss {view} selection</button>{clutter}<textarea>Draft</textarea></main>
        <aside hidden id=panel>{layout}</aside>"""
        if busy:
            activity = (
                f"Discuss {view} and attachments" if remount else f"Iris, open {view}"
            )
            layout = f"""
            <nav><button aria-pressed=true>Toggle main sidebar</button>
            <button aria-pressed=true>Toggle thread details panel</button></nav>
            <article><button aria-expanded=true>Activity: {activity}</button></article>
            {layout}"""
        if remount:
            history = "".join(
                f"<button>Discussion {i} about reviewing earlier changes to "
                f"{view if i % 10 == 0 else 'the garden'} and project history</button>"
                for i in range(85)
            )
            layout = f"""
            <nav aria-label="Conversations">{history}</nav>{layout}
            <button aria-expanded=false aria-haspopup=menu>Choose model</button>
            <button>Attach files</button>
            <script>reveal.onclick=()=>{{
              panel.hidden=false;reveal.ariaPressed=true;reveal.replaceWith(reveal.cloneNode(true))
            }}</script>"""
    target = (
        '<button role=treeitem id=file aria-selected=false onclick="this.ariaSelected=true">orchid.py</button>'
        if combined
        else ""
    )
    body = f"""<meta charset=utf-8>{layout}
      <div id=choices role=menu hidden>
        <button role=menuitem id=pick onclick="choose()">{view}</button>
        <button role=menuitem>Search</button>
      </div>
      <section hidden id=result><button data-view {role} aria-{state}=true>{view}</button>
        <div role=tree><button role=treeitem>{item}</button>{target}</div></section>
    <button>Send</button>
    <script>
    window.clicks=[];
    document.addEventListener('click',e=>clicks.push(e.target.id || e.target.textContent),true);
    function choose(){{
      document.querySelector('[data-view][aria-{state}=true]').setAttribute('aria-{state}',false);
      prior.hidden=choices.hidden=true;add.ariaExpanded=false;result.hidden=false;
    }}</script>"""
    page.route(
        "https://one.test/views",
        lambda r: r.fulfill(content_type="text/html", body=body),
    )
    page.goto("https://one.test/views")
    session = say.restart(transport)
    session.store.auto_send = True
    say("Iris, " + speech)
    while session.waiting in ("network", "browser"):
        page.wait_for_timeout(25)
        say()
    print(start, session.trace, page.evaluate("clicks"), flush=True)
    assert session.error is None and session.waiting is None
    assert not keys and not any(f.get("op") in ("key", "insert") for f in say.frames)
    if follow_link:
        assert page.evaluate("clicks") == [f"Review {view} selection"]
        assert page.evaluate("location.hash") == "#review" and page.is_visible(
            "#review"
        )
        assert session.trace[-1].startswith("routine")
        return
    if start == "active":
        assert page.evaluate("clicks") == [] and not session.actions
        return
    if remount:
        assert session.actions == ["dispatched", "changed", "changed"]
    elif busy:
        assert session.actions == ["changed"] * 3
    expected = ["reveal"] if closed else []
    assert page.evaluate("clicks") == expected + ["add", "pick"] + (
        ["file"] if combined else []
    )
    if combined:
        assert page.get_attribute("#file", "aria-selected") == "true"
    assert session.trace[-1].startswith("routine")
    assert page.is_visible("#result [role=tree]")
    assert page.locator(f"[data-view][aria-{state}=true]").all_text_contents() == [view]


@pytest.mark.parametrize(
    "start,toggle,chooser,view",
    [
        (
            "closed-busy-remount-chat",
            "Toggle right panel",
            "Add panel surface",
            "Files",
        ),
        ("closed-busy-remount-gallery", "Show left sidebar", "Add view", "Albums"),
        ("closed-busy-chat", "Toggle right panel", "Add panel surface", "Files"),
        ("closed-chat", "Toggle right panel", "Add panel surface", "Files"),
        ("closed-gallery", "Show left sidebar", "Add view", "Albums"),
    ],
)
def test_closed_view(lab, start, toggle, chooser, view):  # noqa: F811
    from test_dialogue import DONE, Script, action

    steps = [
        action(toggle, "set_state", state=True),
        action(chooser),
        action(view),
        DONE,
    ]
    if "remount" in start:
        from test_dialogue import final_click

        steps[0] = final_click(toggle)
        steps[:0] = [action(f"Discuss {view} selection"), ("observe", {})]
    if start == "closed-busy-chat":
        steps[:0] = [action("Activity: Iris, open Files"), ("observe", {})]
    script = Script(steps)
    script.disposition = "routine"
    reopen_view(lab, script, start, "open " + view)
    if "remount" in start:
        from test_dialogue import receipt

        assert receipt(script.calls[1])["status"].startswith("Not clicked.")
        result = receipt(script.calls[3])
        assert result["new_popup_controls"] == [
            r["id"] for r in result["rows"] if r["label"] == chooser
        ]


def test_spoken_letters():
    from dialogue import selection_problem

    def problem(speech, label):
        rows = {"a": {"role": "button", "label": label}}
        return selection_problem(speech, rows, "a", {})

    assert not problem("Open guide dot m d", "GUIDE.md")
    assert problem("Open guide dot m d", "guide.m")
    assert problem("Open guide dot m d", "guide.py")
    assert not problem("Open a b dot py", "b.py")
    assert not problem("Open guide dot map", "guide.map")


@pytest.mark.parametrize("gallery", [False, True])
def test_reopen_view(lab, gallery):  # noqa: F811
    from test_dialogue import DONE, Script, action, receipt

    steps = (
        [action("Add view"), action("Albums")]
        if gallery
        else [
            action("Linked Items"),
            ("observe", {}),
            action("Add panel surface"),
            action("Files"),
        ]
    )
    script = Script([*steps, DONE])
    script.disposition = "routine"
    reopen_view(
        lab,
        script,
        "gallery" if gallery else "linked",
        "open albums" if gallery else "open files",
    )
    if not gallery:
        assert "menu for adding views" in receipt(script.calls[1])["status"]
    assert receipt(script.calls[-1])["status"] == "changed"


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


@pytest.mark.parametrize("start,view", [("linked", "Files"), ("gallery", "Albums")])
def test_named_review_link(lab, start, view):  # noqa: F811
    from test_dialogue import DONE, Script, action

    title = f"Review {view} selection"
    script = Script([action(title), DONE])
    script.disposition = "routine"
    reopen_view(lab, script, start, "open " + title, follow_link=True)


@pytest.mark.parametrize(
    "start,view,chooser",
    [("linked", "Files", "Add panel surface"), ("gallery", "Albums", "Add view")],
)
def test_incidental_link(lab, start, view, chooser):  # noqa: F811
    from test_dialogue import DONE, Script, action, receipt

    script = Script(
        [
            action(f"Review {view} selection"),
            ("observe", {}),
            action(chooser),
            action(view),
            DONE,
        ]
    )
    script.disposition = "routine"
    reopen_view(lab, script, start, "open " + view)
    assert receipt(script.calls[1])["status"].startswith("Not clicked.")


def counted_view(fixture, transport, gallery, *, explicit=False):
    from test_shadow import run

    page, say, _, keys, _ = fixture
    topic, view, toggle, chooser = (
        ("visitor comments", "Comments", "Show left sidebar", "Add view")
        if gallery
        else (
            "linked issues",
            "Linked Items",
            "Toggle right panel",
            "Add panel surface",
        )
    )
    group = "article" if gallery else "div"
    rows = "".join(
        f"""<{group}><button onclick="pick(this)">{title}</button>
        <button id=b{count} onclick="pick(this)">{count} {topic}</button></{group}>"""
        for title, count in [("Seaside", 23), ("Highland", 7)]
    )
    history = "".join(f"<button>Review session {i}</button>" for i in range(40))
    listing = f"<section>{rows}</section>" if gallery else f"<nav>{history}{rows}</nav>"
    body = f"""
    {listing}
    <button aria-pressed=true>Toggle main sidebar</button>
    <button aria-pressed=true>Toggle details pane</button>
    <main><h1 id=current>Garden</h1><textarea>Unsent draft</textarea><button>Send</button></main>
    <button id=reveal aria-pressed=false onclick="panel.hidden=false;this.ariaPressed=true">{toggle}</button>
    <aside hidden id=panel>
      <button id=old aria-pressed=true>Preview</button>
      <button id=add aria-haspopup=menu aria-expanded=false onclick="choices.hidden=false;this.ariaExpanded=true">{chooser}</button>
      <div hidden role=menu id=choices>
        <button id=choose role=menuitem onclick="choices.hidden=true;add.ariaExpanded=false;old.ariaPressed=false;result.hidden=false">{view}</button>
        <button role=menuitem>Search</button>
      </div>
      <section hidden id=result><button aria-pressed=true>{view}</button><p>Garden {topic}</p></section>
    </aside>
    <script>
    window.clicks=[];
    document.addEventListener('click',e=>clicks.push(e.target.id || e.target.textContent),true);
    function pick(el){{current.textContent=el.parentElement.firstElementChild.textContent}}
    </script>"""
    page.route(
        "https://one.test/counts",
        lambda r: r.fulfill(content_type="text/html", body=body),
    )
    page.goto("https://one.test/counts")
    session = say.restart(transport)
    session.store.auto_send = True
    speech = ("open 7 " if explicit else "show me the ") + topic
    run(page, say, session, "Iris, " + speech)
    clicks = page.evaluate("clicks")
    print(gallery, explicit, session.trace, clicks, flush=True)
    assert (
        not keys
        and session.error is None
        and page.input_value("textarea") == "Unsent draft"
    )
    assert not any(f.get("op") in ("key", "insert") for f in say.frames)
    if explicit:
        assert session.waiting is None
        assert clicks == ["b7"] and page.inner_text("#current") == "Highland"
        return
    assert page.inner_text("#current") == "Garden"
    if session.waiting == "reply":
        assert not clicks
        return
    assert clicks == ["reveal", "add", "choose"]
    assert (
        page.is_visible("#result")
        and page.inner_text("#result [aria-pressed=true]") == view
    )


@pytest.mark.parametrize("gallery", [False, True])
def test_unscoped_counted_button(lab, gallery):  # noqa: F811
    from test_dialogue import DONE, Script, action
    from test_shadow import run

    topic = "visitor comments" if gallery else "linked issues"
    script = Script([action("23 " + topic), DONE])
    counted_view(lab, script, gallery)

    page, say, _, keys, _ = lab
    assert say.session.waiting == "reply"
    run(page, say, say.session, "number two")
    assert page.evaluate("clicks") == ["b7"] and not keys
    assert page.inner_text("#current") == "Highland"


def test_numbered_button_scope():
    from dialogue import tied_items

    rows = {
        key: {"role": "button", "label": label, "operations": ["click"]}
        for key, label in [
            ("a", "23 visitor comments"),
            ("b", "7 visitor comments"),
            ("c", "7 photos"),
            ("d", "Report 23"),
            ("e", "Report 7"),
            ("f", "2024 summary"),
            ("g", "2025 summary"),
        ]
    }
    assert tied_items("Iris, open visitor comments", rows, "a") == ["a", "b"]
    for request, key in [
        ("show me visitor comments for Highland", "b"),
        ("open 7 visitor comments", "b"),
        ("open the second visitor comments", "b"),
        ("show me the photos", "c"),
        ("open report 7", "e"),
        ("open 2025 summary", "g"),
    ]:
        assert len(tied_items(request, rows, key)) < 2
