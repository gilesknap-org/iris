"""Scripted local controller with real Chromium adapter. No desktop input."""

import time
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

import controller
from routing import match, route

LAB = Path(__file__).resolve().parent


def test_order():
    for verb in ("Hit", "Press"):
        for phrase, expected in [
            ("Tab", "Tab"),
            ("B", "B"),
            ("Control C", "Ctrl+C"),
            ("CTRL+C", "Ctrl+C"),
            ("ctrl plus c", "Ctrl+C"),
            ("Shift Tab", "Shift+Tab"),
        ]:
            intent = route(f"{verb} {phrase}.", True)
            assert (intent.state, intent.command) == ("key", expected)
    for text in (
        "Tab",
        "Control C",
        "B",
        "Tab forward please",
        "I will go to main chat.",
    ):
        assert route(text, True).command == text
    for text in (
        "Help me",
        "Resize the right pane",
        "Iris on the next page",
        "Next week I’m away",
        "Stop this",
        "Click",
    ):
        assert route(text, True).state == "boundary"
    assert route("Escape", True).state == "escape"
    assert route("Dictate stop", True, pending=True).command == "stop"
    assert route("Iris, Dictate: Next tab!", True, pending=True).command == "Next tab!"
    assert route("next tab", True, pending=True).state == "reply"
    assert route("next tab", True, lambda _: "back").state == "next_tab"
    assert route("help", True, lambda _: "next_tab").state == "next_tab"
    assert route("Stop", True, pending=True).state == "stopped"


def test_matching():
    rows = [{"name": "Open Project Settings"}]
    for query in ["Open Project Settings", "Settings", "Project Setting"]:
        assert match(query, rows) == rows[0]
    assert not match("Preferences", rows)
    rows.append({"name": "User Settings"})
    assert not match("Settings", rows)
    assert match("Open Project Settings", rows) == rows[0]


def test_store(tmp_path):
    db = tmp_path / "db"
    store = controller.Store(db)
    with store.db:
        store.db.execute(
            "insert into aliases values ('https://one.test','tab forward','next_tab')"
        )
    store.auto_send = True
    store.screenshots = True
    store.db.close()
    again = controller.Store(db)
    assert again.screenshots
    assert (
        again.auto_send and again.alias("https://one.test", "tab forward") == "next_tab"
    )
    assert not again.alias("https://two.test", "tab forward")
    assert not again.alias("https://one.test", "tab forward please")


FIXTURE = """
<button type=button aria-expanded=true aria-controls=extra
 onclick="extra.hidden=!extra.hidden;this.setAttribute('aria-expanded',!extra.hidden)">Panel</button>
<aside id=extra aria-label="Side Chat"><textarea id=side>side draft</textarea></aside>
<form onsubmit="event.preventDefault()"><button onclick="this.dataset.done='yes'">Approve</button></form>
<button type=button aria-haspopup=menu onclick="this.dataset.done='yes'">Open Project Settings</button>
<input type=password id=secret><textarea readonly id=locked>locked</textarea>
"""
LAYOUTS = [
    "<nav><button id=file>File</button></nav><main><textarea id=editor>main draft</textarea></main>"
    + FIXTURE,
    FIXTURE
    + "<article><input id=editor value='main draft'></article><footer><button id=file>Photo</button></footer>",
]


@pytest.fixture
def lab(tmp_path, monkeypatch):
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            tmp_path / "browser",
            channel="chromium",
            headless=True,
            args=[
                f"--load-extension={LAB}/extension",
                f"--disable-extensions-except={LAB}/extension",
            ],
        )
        worker = (
            context.service_workers[0]
            if context.service_workers
            else context.wait_for_event("serviceworker")
        )
        page = context.pages[0]
        context.route(
            "**/*",
            lambda r: r.fulfill(
                content_type="text/html",
                body=LAYOUTS[int(r.request.url.endswith("two"))],
            ),
        )
        page.goto("https://one.test/")
        # Exercise the worker and document protocol without starting the recorder.
        worker.evaluate("()=>{port={postMessage:m=>globalThis.receipt=m}}")
        events = []
        frames = []
        monkeypatch.setattr(controller, "emit", events.append)
        keys = []
        calls = []

        class FakeKeyboard:
            def press(self, request):
                keys.append(request["key"])
                return "pressed"

        def boundary(text):
            calls.append(text)
            if text in ("Next week I’m away", "Hide and seek is fun"):
                return "dictate"

        def offline(_):
            raise AssertionError("Unexpected live request")

        session = controller.Session(
            controller.Store(tmp_path / "db"),
            FakeKeyboard(),
            boundary,
            transport=offline,
        )

        def pump():
            while events:
                msg = events.pop(0)
                frames.append(msg)
                if "onset" in msg:
                    worker.evaluate("started=>markOnset(started)", msg["onset"])
                elif "dialogScroll" in msg:
                    worker.evaluate("msg=>scrollDialog(msg)", msg)
                elif "reset" in msg:
                    worker.evaluate("id=>{clearView();request=id}", msg["reset"])
                elif "op" in msg:
                    # Deliver queued speech onset before the asynchronous
                    # capture has resolved, just like the native port.
                    following = (
                        events.pop(0)["onset"]
                        if events and "onset" in events[0]
                        else None
                    )
                    response = worker.evaluate(
                        """async ([msg,next])=>{
                          globalThis.receipt=null;
                          const receiptPending=dispatch(port,msg);
                          if(next!==null)markOnset(next);
                          await receiptPending;
                          return globalThis.receipt;
                        }""",
                        [msg, following],
                    )
                    assert response
                    session.control(response)
                else:
                    worker.evaluate("msg=>display(msg)", msg)
            return worker.evaluate("current")

        def say(text=None, started=None):
            if text:
                session.onset(session.epoch, started or time.time_ns() // 1000000)
                session.report(session.epoch, text)
            return pump()

        def restart(transport):
            nonlocal session
            session.control("stop")
            pump()
            session.store.db.close()
            session = controller.Session(
                controller.Store(tmp_path / "db"), FakeKeyboard(), transport=transport
            )
            say.session = session
            return session

        say.frames = frames
        say.restart = restart
        say.session = session
        yield page, say, session, keys, calls
        session.control("stop")
        context.close()


@pytest.mark.parametrize("layout", ["one", "two"])
def test_panes(lab, layout):
    page, say, _session, keys, calls = lab
    page.goto("https://one.test/" + layout)
    page.focus("#editor")
    page.evaluate("editor.setSelectionRange(2,2)")
    page.focus("#side")
    for prefix in ["", "Iris, "]:
        for verb in ["go to", "goto", "go-to"]:
            page.focus("#file")
            say(prefix + verb + " main chat")
            assert page.evaluate(
                "document.activeElement===editor && editor.selectionStart===2 && !extra.hidden"
            )
            say(prefix + verb + " side chat")
            assert page.evaluate("document.activeElement===side")
    assert say("Switch to main window")["state"] == "question"
    say("Yes")
    assert page.evaluate("document.activeElement===editor")
    page.focus("#side")
    for cmd in ["Hide side chat", "Close side chat", "Toggle side chat"]:
        say(cmd)
        assert page.evaluate(
            "extra.hidden && document.activeElement===editor && editor.selectionStart===2"
        )
        say("Hide side chat")
        assert page.evaluate("extra.hidden")
        say("Toggle side chat")
        assert page.evaluate(
            "!extra.hidden && editor.value==='main draft' && side.value==='side draft'"
        )
        page.focus("#side")
    for cmd in ["Main pane", "Focus main editor", "Return to main chat"]:
        say(cmd)
        assert page.evaluate("document.activeElement===editor && !extra.hidden")
        page.focus("#side")
    page.evaluate("document.querySelector('[aria-controls]').remove()")
    assert "safe" in say("Hide side chat")["help"]
    assert not keys and not calls
    page.evaluate(
        "document.body.insertAdjacentHTML('beforeend','<dialog><input autofocus></dialog>');document.querySelector('dialog').showModal()"
    )
    say("Focus main editor")
    assert page.evaluate("document.activeElement!==editor")


def test_local_actions(lab):
    page, say, _session, keys, calls = lab
    page.focus("#editor")
    for text in [
        "Hit Tab",
        "Press Tab",
        "Hit Control C",
        "Press Ctrl C",
        "Hit B",
        "Press B",
        "Escape",
    ]:
        say(text)
    assert keys == ["Tab", "Tab", "Ctrl+C", "Ctrl+C", "B", "B", "Escape"]
    for query in ["Open Project Settings", "Settings", "Project Setting"]:
        say("Click " + query)
        assert page.evaluate(
            "document.querySelector('[aria-haspopup]').dataset.done==='yes'"
        )
        page.evaluate("delete document.querySelector('[aria-haspopup]').dataset.done")
    assert not calls
    page.evaluate(
        "document.body.insertAdjacentHTML('beforeend','<button>User Settings</button>')"
    )
    for command in [
        "Click Settings",
        "Click Preferences",
        "Help me",
        "Resize the right pane",
    ]:
        say(command)
    assert calls == [
        "Click Settings",
        "Click Preferences",
        "Help me",
        "Resize the right pane",
    ]
    assert not page.evaluate("document.querySelector('[aria-haspopup]').dataset.done")
    for reply in ("no", "next tab"):
        assert say("Click Approve")["state"] == "question"
        say(reply)
        assert not page.evaluate(
            "document.querySelector('[onclick*=done]').dataset.done"
        )
    say("Click Approve")
    page.evaluate("document.querySelector('[onclick*=done]').textContent='Other'")
    say("Yes")
    assert not page.evaluate("document.querySelector('[onclick*=done]').dataset.done")
    say("Click Other")
    say("Wait")
    say("Yes")
    assert not page.evaluate("document.querySelector('[onclick*=done]').dataset.done")
    say("Resume")
    say("Yes")
    assert page.evaluate(
        "document.querySelector('[onclick*=done]').dataset.done==='yes'"
    )
    say("Press Enter")
    say("Cancel")
    assert "Enter" not in keys
    say("Press Enter")
    page.fill("#editor", "changed")
    say("Yes")
    assert "Enter" not in keys


def test_drafts(lab):
    page, say, session, keys, calls = lab
    page.focus("#editor")
    page.evaluate("editor.setSelectionRange(0,4)")
    say("Dictate Next tab!")
    assert page.input_value("#editor") == "Next tab! draft"
    page.evaluate("editor.setSelectionRange(1,1)")
    say("B")
    assert page.input_value("#editor") == "NBext tab! draft"
    for selector in ("#secret", "#locked"):
        page.focus(selector)
        say("Dictate stop")
        assert session.drafts == ["stop"]
        page.focus("#editor")
        say("Recover draft")
        assert not session.drafts
    page.fill("#editor", "typed")
    page.focus("#side")
    say("Dictate go to main chat")
    page.focus("#editor")
    say("Send it")
    page.fill("#side", "edited")
    say("Send it")
    assert keys == ["Enter", "Enter"] and not calls
    started = time.time_ns() // 1000000
    page.wait_for_timeout(10)
    page.focus("#editor")
    say("Send it", started)
    say("wrong target", started)
    assert session.drafts == ["wrong target"] and len(keys) == 2
    assert page.input_value("#editor") == "typed"
    page.fill("#editor", "")
    say("Send it")
    assert len(keys) == 2


def test_auto(lab):
    page, say, session, keys, calls = lab
    page.focus("#editor")
    for text in ("Ordinary", "Dictate stop", "Next week I’m away"):
        say(text)
        assert not keys and not session.waiting
    session.store.auto_send = True
    for text in ("Ordinary", "Dictate stop", "Next week I’m away"):
        count = len(keys)
        assert say(text)["state"] == "countdown"
        page.wait_for_timeout(2100)
        say()
        assert len(keys) == count + 1
    assert calls == ["Next week I’m away"] * 2
    for command in ["Wait", "Hold on", "Cancel send", "Stop", "Escape"]:
        say("Ordinary")
        say(command)
        assert not session.waiting
    for edit in [
        "editor.value='edited'",
        "side.focus()",
        "editor.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))",
    ]:
        page.focus("#editor")
        say("Ordinary")
        page.evaluate(edit)
        session.timeout(session.step)
        say()
    assert keys.count("Enter") == 3
    page.focus("#editor")
    say("Send it")
    assert keys.count("Enter") == 4


def test_tab(lab, tmp_path):
    page, say, session, _keys, calls = lab
    with session.store.db:
        session.store.db.execute(
            "insert into aliases values ('https://one.test','tab forward','next_tab')"
        )
    session.store.db.close()
    session.store = controller.Store(tmp_path / "db")
    second = page.context.new_page()
    second.goto("https://one.test/two")
    for command in ("next tab", "tab forward", "Iris tab forward"):
        page.bring_to_front()
        page.wait_for_timeout(100)
        if command.startswith("Iris"):
            say("Iris off")
        say(command)
        assert second.evaluate("document.hasFocus()")
    assert not calls


def test_expiry_and_lost_receipt(monkeypatch):
    events = []
    monkeypatch.setattr(controller, "emit", events.append)
    session = controller.Session(controller.Store(":memory:"), None)
    session.report(0, "Dictate original")
    session.control({"step": session.step, "result": {"scope": "https://one.test"}})
    assert events[-1]["op"] == "insert"
    stale = session.step
    session.timeout(stale)
    session.control({"step": stale, "result": {"inserted": True}})
    assert session.drafts == ["original"] and not session.waiting
    session.report(0, "Press Tab")
    session.control({"step": session.step, "result": {}})
    assert "unavailable" in events[-1]["help"]
    session.report(0, "click approve")
    session.control(
        {
            "step": session.step,
            "result": {"rows": [{"id": 0, "name": "Approve", "ops": ["click"]}]},
        }
    )
    session.control({"step": session.step, "result": {"confirm": True}})
    session.onset(0, time.time_ns() // 1000000)
    session.timeout(session.step)
    session.report(0, "Yes")
    assert not session.waiting
    assert len([e for e in events if e.get("op") == "click"]) == 1
    session.onset(0, 200)
    session.report(0, "Press Enter")
    stale = session.step
    session.report(0, "Stop")
    session.control({"step": stale, "result": {}})
    assert events[-1]["state"] == "stopped"


def test_form_and_contenteditable(lab):
    page, say, session, keys, calls = lab
    page.evaluate("""document.body.insertAdjacentHTML('afterbegin',
       '<form onsubmit="event.preventDefault();this.dataset.done=1"><input id=subject value=first><button>Continue</button></form><div contenteditable=true id=rich>abcdef</div>')""")
    page.focus("#subject")
    assert say("Click Continue")["state"] == "question"
    page.evaluate("subject.value='other'")
    say("Yes")
    assert not page.evaluate("subject.form.dataset.done")
    say("Click Continue")
    say("Dictate stop")
    assert "stop" in page.input_value("#subject")
    assert not page.evaluate("subject.form.dataset.done")
    page.evaluate(
        "rich.focus();getSelection().setBaseAndExtent(rich.firstChild,1,rich.firstChild,4)"
    )
    say("Dictate X")
    assert page.inner_text("#rich") == "aXef"
    page.evaluate(
        "document.body.insertAdjacentHTML('beforeend','<button>Duplicate</button><button>Duplicate</button>')"
    )
    say("Click Duplicate")
    assert calls == ["Click Duplicate"] and not keys and not session.drafts


def test_no_unique_composer(lab):
    page, say, _session, keys, calls = lab
    page.evaluate("""editor.insertAdjacentHTML("afterend","<textarea></textarea>");
        side.insertAdjacentHTML("afterend","<textarea></textarea>");file.focus()""")
    for command in ["Focus main editor", "Go to side chat", "Go to missing pane"]:
        say(command)
        assert page.evaluate("document.activeElement===file")
    assert calls == ["Focus main editor", "Go to side chat", "Go to missing pane"]
    assert not keys
    say("Hide missing pane")
    assert calls[-1] == "Hide missing pane"


def test_failed_insertion_and_moved_caret(lab):
    page, say, session, keys, calls = lab
    session.store.auto_send = True
    page.focus("#editor")
    page.evaluate("editor.maxLength=10")
    say("Dictate Longer")
    assert page.input_value("#editor") == "main draft"
    assert not session.waiting and session.drafts == ["Longer"]
    session.store.auto_send = False
    page.evaluate("editor.removeAttribute('maxlength')")
    started = time.time_ns() // 1000000
    page.evaluate("editor.setSelectionRange(1,1)")
    say("Recover draft", started)
    assert page.input_value("#editor") == "mLongerain draft"
    assert not keys and not calls and not session.drafts


def test_overlap_and_recovery(lab):
    page, say, session, keys, _calls = lab
    page.focus("#editor")
    session.store.auto_send = True
    started = time.time_ns() // 1000000
    session.onset(0, started)
    session.report(0, "Dictate First")
    session.onset(0, started + 1)
    say()
    assert page.input_value("#editor").count("First") == 1
    assert not session.waiting and not session.drafts
    session.report(0, "Second")
    stale = session.step
    session.onset(0, started + 2)
    session.report(0, "Dictate Third")
    session.control({"step": stale, "result": {}})
    assert session.drafts == ["Second", "Third"]
    say()
    assert session.drafts == ["Second"]
    assert page.input_value("#editor").count("Third") == 1
    say("Stop")
    say("Recover draft")
    assert page.input_value("#editor").count("Second") == 1
    assert not session.waiting and not session.drafts and not keys


def test_onset_before_receipt(monkeypatch):
    monkeypatch.setattr(controller, "emit", lambda msg: None)
    session = controller.Session(controller.Store(":memory:"), object())
    session.store.auto_send = True
    session.onset(0, 1)
    session.report(0, "Dictate first")
    session.control({"step": session.step, "result": {}})
    session.onset(0, 2)
    session.control({"step": session.step, "result": {"inserted": True}})
    assert not session.waiting
    session.report(0, "Stop")
    assert not session.drafts


def test_explicit_links_and_wrapper(lab):
    page, say, _session, keys, calls = lab
    page.goto("https://one.test/two")
    page.evaluate("""const wrapper=document.createElement("div");
      wrapper.tabIndex=-1;wrapper.append(...document.body.children);document.body.append(wrapper);
      wrapper.insertAdjacentHTML("beforeend",'<a href="#">Remove</a><a role="button" href="/change">Confirm</a><a href="/other">Browse</a>');
      for(const el of document.links)el.addEventListener("click",e=>{e.preventDefault();el.dataset.clicked=1})""")
    for label in ["Remove", "Confirm", "Browse"]:
        assert say("Click " + label)["state"] != "question"
    assert page.evaluate("document.querySelectorAll('a[data-clicked]').length") == 3
    for label in ["Settings", "Project Setting"]:
        say("Click " + label)
        assert page.evaluate("document.querySelector('[aria-haspopup]').dataset.done")
    page.evaluate("side.setAttribute('aria-label','Side Chat composer')")
    say("Focus side")
    assert page.evaluate("document.activeElement===side")
    assert not calls and not keys


@pytest.mark.parametrize("delay", [30, 350])
def test_deferred_pane(lab, delay):
    page, say, _session, keys, calls = lab
    page.evaluate(
        """delay=>{editor.focus();editor.setSelectionRange(3,3);side.focus();
      const toggle=document.querySelector('[aria-controls]');
      toggle.onclick=()=>setTimeout(()=>{extra.hidden=true;toggle.setAttribute('aria-expanded','false')},delay)}""",
        delay,
    )
    say("Hide side chat")
    assert page.evaluate(
        "extra.hidden && document.activeElement===editor && editor.selectionStart===3"
    )
    assert not calls and not keys
    page.evaluate("""()=>{extra.hidden=false;side.focus();
      document.querySelector('[aria-controls]').setAttribute('aria-expanded','true');
      document.querySelector('[aria-controls]').onclick=()=>setTimeout(()=>{file.focus();extra.hidden=true},20)}""")
    say("Close side chat")
    assert page.evaluate("extra.hidden && document.activeElement===file")


def test_tab_from_blank(lab):
    page, say, _session, keys, calls = lab
    blank = page.context.new_page()
    for cmd in ("Next tab", "Previous tab"):
        blank.bring_to_front()
        page.wait_for_timeout(80)
        say(cmd)
        assert page.evaluate("document.hasFocus()")
    assert not keys and not calls


def test_deferred_editor(lab):
    page, say, session, keys, _calls = lab
    session.store.auto_send = True
    page.evaluate("""document.body.insertAdjacentHTML("beforeend",'<div id=rich contenteditable=true>Hello</div>');
        rich.focus();getSelection().collapse(rich.firstChild,5);
        rich.addEventListener("beforeinput",e=>{
          e.preventDefault();rich.dataset.handled=1;setTimeout(()=>rich.textContent+=e.data,30)
        })""")
    assert say("Dictate world")["state"] == "countdown"
    assert page.evaluate("rich.dataset.handled && rich.textContent==='Helloworld'")
    say("Stop")
    assert not keys and not session.drafts


def test_fuzzy_identities():
    for phrase, label in [
        ("enable notifications", "Disable notifications"),
        ("import settings", "Export settings"),
        ("increase font size", "Decrease font size"),
        ("subscribe", "Unsubscribe"),
        ("archive", "Unarchive"),
        ("follow", "Unfollow"),
        ("Page 13", "Page 12"),
        ("issue 42", "Issue 43"),
        ("Option 3", "Option 2"),
    ]:
        assert match(phrase, [{"name": label}]) is None


def test_prose_and_ambiguous_history(lab):
    page, say, _session, keys, calls = lab
    page.focus("#editor")
    for text in ["Return to the office is optional", "Hide and seek is fun"]:
        say(text)
        assert text in page.input_value("#editor")
        say("Iris " + text)
        assert page.input_value("#editor").count(text) == 1
    assert "Hide and seek is fun" in calls
    page.evaluate("""document.querySelector("main").insertAdjacentHTML("beforeend","<section><textarea id=other></textarea></section>");
      other.focus();file.focus()""")
    say("Focus main editor")
    assert page.evaluate("document.activeElement===file")
    assert not keys and "Return to the office is optional" not in calls
    page.evaluate(
        "extra.insertAdjacentHTML('beforeend','<textarea id=second></textarea>');side.focus();second.focus();file.focus()"
    )
    say("Go to side chat")
    assert page.evaluate("document.activeElement===file")


def test_distinct_verbs_do_not_act(lab):
    page, say, _session, keys, calls = lab
    page.evaluate("""document.body.insertAdjacentHTML("beforeend",
      '<input type=radio aria-label="Disable notifications" id=choice><a href="/export">Export settings</a>');
      document.links[0].addEventListener("click",event=>{event.preventDefault();choice.checked=true})""")
    say("Select Enable notifications")
    say("Click Import settings")
    assert calls == ["Select Enable notifications", "Click Import settings"]
    assert not page.is_checked("#choice") and not keys


def test_unique_previous_editor(lab):
    page, say, _session, keys, calls = lab
    page.evaluate("""editor.focus();editor.setSelectionRange(4,4);
      file.onclick=()=>editor.insertAdjacentHTML("afterend","<input type=search>");
      file.focus();file.click()""")
    say("Focus main editor")
    assert page.evaluate("document.activeElement===editor && editor.selectionStart===4")
    page.focus("#side")
    say("Hide side chat")
    assert page.evaluate(
        "extra.hidden && document.activeElement===editor && editor.selectionStart===4"
    )
    assert not keys and not calls


@pytest.mark.parametrize("auto", [False, True])
@pytest.mark.parametrize("name", ["Side Chat", "Library"])
def test_absent_and_unmounted_dismissals(lab, auto, name):
    page, say, session, keys, calls = lab
    session.store.auto_send = auto
    page.evaluate("""()=>{editor.focus();extra.setAttribute('aria-label','Other');
      document.querySelector('[aria-controls]').onclick=()=>extra.remove()}""")
    say("Hide side chat")
    assert not session.waiting
    page.evaluate("name=>extra.setAttribute('aria-label',name)", name)
    say("Hide " + name)
    assert page.locator("#extra").count() == 0
    for command in ("Hide " + name, "Hide side chat"):
        say(command)
        assert not session.waiting and not session.drafts
        assert page.input_value("#editor") == "main draft"
    assert not keys and calls == ["Hide side chat", "Hide " + name, "Hide side chat"]
    say("Dictate Hide side chat")
    assert "Hide side chat" in page.input_value("#editor")
    assert session.auto_pending == auto
    say("Stop")


@pytest.mark.parametrize("layout", ["one", "two"])
def test_file_only_history_is_not_main(lab, layout):
    page, say, session, keys, _calls = lab
    page.goto("https://one.test/" + layout)
    session.store.auto_send = True
    page.evaluate("""editor.insertAdjacentHTML('afterend','<textarea id=work>file draft</textarea>');
        work.focus();work.setSelectionRange(2,2)""")
    assert "2 of 2" in say("Go to main chat")["help"]
    assert page.evaluate('getComputedStyle(work).outlineWidth==="4px"')
    say("Cancel")
    say("new words")
    assert session.drafts == ["new words"] and not session.waiting
    say("Send it")
    page.focus("#file")
    assert "2 of 2" in say("Focus main editor")["help"]
    say("Cancel")
    assert page.evaluate("document.activeElement===file")
    page.focus("#side")
    say("Hide side chat")
    assert page.evaluate("extra.hidden && document.activeElement!==work")
    say("more words")
    assert page.input_value("#work") == "file draft"
    assert not keys and not session.waiting
    page.focus("#editor")
    session.store.auto_send = False
    say("Recover draft")
    assert "more words" in page.input_value("#editor")


@pytest.mark.parametrize("layout", ["one", "two"])
def test_established_composer_before_new_file(lab, layout):
    page, say, _session, keys, calls = lab
    page.goto("https://one.test/" + layout)
    page.evaluate("""editor.focus();editor.setSelectionRange(4,4);file.focus();
        editor.insertAdjacentHTML('afterend','<textarea id=work>file draft</textarea>')""")
    reply = say("Focus main editor")
    assert reply["state"] == "question" and "1 of 2" in reply["help"]
    assert "draft" not in reply["help"]
    assert page.evaluate(
        'document.activeElement===file && getComputedStyle(editor).outlineWidth==="4px"'
    )
    say("Yes")
    assert page.evaluate("document.activeElement===editor && editor.selectionStart===4")
    page.focus("#side")
    say("Hide side chat")
    assert page.evaluate(
        "extra.hidden && document.activeElement===editor && editor.selectionStart===4"
    )
    assert not keys and not calls


def test_header_search_history_is_not_main(lab):
    page, say, _session, keys, calls = lab
    page.goto("https://one.test/two")
    page.evaluate("""document.body.insertAdjacentHTML('afterbegin','<header><input id=query></header><input type=search id=lookup>');
        query.focus();file.focus()""")
    say("Focus main editor")
    assert page.evaluate("document.activeElement===editor")
    page.focus("#lookup")
    page.focus("#side")
    say("Hide side chat")
    assert page.evaluate("document.activeElement===editor")
    assert not keys and not calls


@pytest.mark.parametrize("layout", ["one", "two"])
@pytest.mark.parametrize("kind", ["input", "textarea"])
def test_first_field_is_only_a_suggestion(lab, layout, kind):
    page, say, session, keys, calls = lab
    page.goto("https://one.test/" + layout)
    session.store.auto_send = True
    page.evaluate(
        """kind=>{
        editor.hidden=true;
        const first=document.createElement(kind);
        first.id="first";
        first.setAttribute("aria-label",kind==="input"?"Filter conversations":"File");
        first.value="private draft";
        editor.before(first);first.focus();
        editor.hidden=false;
    }""",
        kind,
    )
    for reply in ("Cancel", "Stop"):
        prompt = say("Go to main chat")
        assert prompt["state"] == "question" and "1 of 2" in prompt["help"]
        assert "private" not in prompt["help"]
        say(reply)
        assert page.evaluate("document.activeElement===first")
        say("new words")
        assert session.drafts[-1] == "new words" and not session.waiting
        say("Send it")
        assert page.input_value("#first") == "private draft" and not keys
    page.focus("#side")
    assert say("Hide side chat")["state"] != "question"
    assert page.evaluate(
        "extra.hidden && document.activeElement!==first && document.activeElement!==editor"
    )
    say("after dismissal")
    assert not session.waiting and session.drafts[-1] == "after dismissal"
    assert not keys and not calls


@pytest.mark.parametrize(
    "change",
    [
        "editor.setAttribute('aria-label','Different field')",
        "editor.replaceWith(editor.cloneNode(true))",
        "work.remove()",
        "editor.parentElement.prepend(work)",
    ],
)
def test_changed_main_confirmation(lab, change):
    page, say, session, keys, calls = lab
    page.evaluate("""editor.focus();file.focus();
        editor.insertAdjacentHTML('afterend','<textarea id=work>other draft</textarea>')""")
    assert say("Switch to main window")["state"] == "question"
    prompt = say("Yes")
    assert prompt["state"] == "question" and "1 of 2" in prompt["help"]
    assert page.evaluate("document.activeElement===file")
    page.evaluate(change)
    assert "Focused" not in say("Yes")["help"]
    assert page.evaluate("document.activeElement===file")
    assert not keys and not calls and not session.waiting


def test_confirmed_editor_context_changed_before_hide(lab):
    page, say, session, keys, calls = lab
    session.store.auto_send = True
    page.evaluate("""editor.focus();file.focus();
        editor.insertAdjacentHTML("afterend","<textarea>other draft</textarea>")""")
    assert say("Switch to main window")["state"] == "question"
    assert "1 of 2" in say("Yes")["help"]
    say("Yes")
    assert page.evaluate("document.activeElement===editor")
    page.evaluate(
        """side.focus();editor.parentElement.setAttribute("aria-label","Another conversation")"""
    )
    assert say("Hide side chat")["state"] != "question"
    assert page.evaluate("extra.hidden && document.activeElement!==editor")
    say("held draft")
    assert session.drafts == ["held draft"] and not session.waiting
    assert page.input_value("#editor") == "main draft"
    assert not keys and not calls


@pytest.mark.parametrize(
    "layout",
    [
        "<main>{filter}</main><footer>{composer}</footer>",
        "<nav>{filter}</nav><div>{composer}</div>",
        "<main>{filter}{composer}</main>",
    ],
)
def test_competing_editors_at_load(lab, layout):
    page, say, session, keys, calls = lab
    session.store.auto_send = True
    html = (
        layout.format(
            filter='<input id=query aria-label="Filter messages" value="unchanged">',
            composer='<textarea id=editor aria-label="Message">draft</textarea>',
        )
        + FIXTURE
    )
    page.route(
        "https://one.test/competing",
        lambda route: route.fulfill(content_type="text/html", body=html),
    )
    page.goto("https://one.test/competing")
    page.evaluate("editor.focus();editor.setSelectionRange(3,3);side.focus()")
    assert say("Hide side chat")["state"] != "question"
    page.wait_for_function(
        "extra.hidden && document.activeElement===document.body", timeout=1000
    )
    say("after hide")
    say("Send it")
    assert session.drafts == ["after hide"] and not session.waiting

    say("Toggle side chat")
    page.focus("#side")
    prompt = say("Go to main chat")
    assert prompt["state"] == "question" and "2 of 2" in prompt["help"]
    assert page.evaluate(
        'document.activeElement===side && getComputedStyle(editor).outlineWidth==="4px"'
    )
    say("Cancel")
    assert page.evaluate("document.activeElement===side")
    say("after decline")
    say("Send it")
    assert session.drafts[-1] == "after decline" and not session.waiting

    assert say("Focus main editor")["state"] == "question"
    say("Yes")
    assert page.evaluate("document.activeElement===editor && editor.selectionStart===3")
    page.focus("#side")
    say("Hide side chat")
    assert page.evaluate(
        "extra.hidden && document.activeElement===editor && editor.selectionStart===3"
    )
    assert page.evaluate(
        "editor.value==='draft' && query.value==='unchanged' && side.value==='side draft'"
    )
    assert not keys and not calls


@pytest.mark.parametrize("layout", ["one", "two"])
def test_repeat_focus_preserves_live_caret(lab, layout):
    page, say, session, keys, calls = lab
    page.goto("https://one.test/" + layout)
    page.evaluate("editor.focus();editor.select()")
    say("Go to side chat")
    say("Go to main chat")
    say("Dictate First sentence.")
    assert page.input_value("#editor") == "First sentence."
    say("Go to main chat")
    session.store.auto_send = True
    assert say("Dictate Second.")["state"] == "countdown"
    say("Stop")
    assert page.input_value("#editor") == "First sentence.Second."
    assert not keys and not calls


@pytest.mark.parametrize("layout", ["one", "two"])
@pytest.mark.parametrize("command", ["Go to main chat", "Hide side chat"])
def test_reused_field_keeps_new_draft_selection(lab, layout, command):
    page, say, session, keys, calls = lab
    page.goto("https://one.test/" + layout)
    page.evaluate("editor.focus();editor.select();side.focus()")
    draft = "Important unsent draft for another conversation"
    page.evaluate("draft => editor.value = draft", draft)
    say(command)
    assert page.evaluate("document.activeElement === editor")
    session.store.auto_send = True
    assert say("Dictate hello")["state"] == "countdown"
    say("Stop")
    assert page.input_value("#editor") == draft + "hello"
    assert not keys and not calls


@pytest.mark.parametrize("layout", ["one", "two"])
@pytest.mark.parametrize("command", ["Go to main chat", "Hide side chat"])
@pytest.mark.parametrize("away", ["#side", "#item"])
@pytest.mark.parametrize("redraw", [False, True])
def test_rich_caret_on_return(lab, layout, command, away, redraw):
    page, say, session, keys, calls = lab
    page.goto("https://one.test/" + layout)
    page.evaluate("""() => {
      editor.outerHTML = '<div id="rich" contenteditable="true"><p>First</p><p>Last</p></div>';
      extra.insertAdjacentHTML("beforeend", '<button id="item">File</button>');
      rich.focus();
      getSelection().setBaseAndExtent(rich.firstChild.firstChild, 4, rich.lastChild.firstChild, 1);
    }""")
    page.click(away)
    say("Go to main chat")
    assert page.evaluate("""() => {
      const s = getSelection();
      return s.isCollapsed && s.focusNode === rich.lastChild.firstChild && s.focusOffset === 1;
    }""")
    page.evaluate(
        "getSelection().setBaseAndExtent(rich.firstChild.firstChild, 4, rich.lastChild.firstChild, 1)"
    )
    page.click(away)
    page.evaluate(
        """reuse => {
      rich.firstChild.firstChild.nodeValue = 'Important unsent line';
      if (reuse) rich.lastChild.firstChild.nodeValue = 'Last line';
      else rich.lastChild.textContent = 'Last line';
    }""",
        layout == "one",
    )
    if redraw:
        page.evaluate("""() => {
          rich.firstChild.firstChild.nodeValue = 'First';
          rich.lastChild.firstChild.nodeValue = 'Last';
        }""")
    say(command)
    assert page.evaluate(
        "document.activeElement === rich && getSelection().isCollapsed"
    )
    session.store.auto_send = True
    assert say("Dictate hello")["state"] == "countdown"
    say("Stop")
    expected = "Important unsent lineLast linehello"
    if redraw:
        expected = "FirstLhelloast" if layout == "one" else "FirstLasthello"
    assert page.text_content("#rich") == expected
    assert not keys and not calls


def test_blocked_system_chords():
    # Exercise validation without creating a device, even for a confirmed key.
    keyboard = object.__new__(controller.Keyboard)
    for key in ("Alt+Ctrl+Delete", "Alt+Ctrl+F1"):
        assert keyboard.press({"key": key, "confirmed": True}) == "blocked"


def test_trial_display(lab):
    page, say, session, keys, _ = lab
    page.focus("#editor")
    worker = page.context.service_workers[0]
    badge = "chrome.action.getBadgeText({})"
    status = page.get_by_role("status")
    page.set_viewport_size({"width": 1280, "height": 800})
    for zoom in [1, 2]:
        worker.evaluate("z=>chrome.tabs.setZoom(z)", zoom)
        page.wait_for_function("z=>innerWidth===1280/z", arg=zoom, timeout=2000)
        height = 800 / zoom
        say("Iris help")
        status.get_by_text("Help drafts", exact=True).wait_for()
        assert status.locator("article").count() == 7
        box = status.bounding_box()
        assert box["width"] > 500 and box["y"] + box["height"] <= height
        say("Help drafts")
        status.get_by_text("Recover draft").wait_for()
        assert status.locator("article").count() == 1
        say("Stop")
        status.wait_for(state="detached")
        say("Click Approve")
        page.wait_for_timeout(50)
        assert status.count() == 0
        say("Cancel")
    session.store.auto_send = True
    say("Dictate practice")
    assert worker.evaluate(badge) == "↵"
    assert not status.count()
    say("Wait")
    assert worker.evaluate(badge) == "ON"
    assert not keys and "practice" in page.input_value("#editor")
    assert not status.count()


@pytest.mark.parametrize("rich", [False, True])
def test_cancel_dictation(lab, rich):
    page, say, session, keys, calls = lab
    session.store.auto_send = True
    if rich:
        page.evaluate("""editor.outerHTML =
            '<article contenteditable=true id=editor><p>main draft</p></article>'""")
    page.focus("#editor")
    page.evaluate("""editor.isContentEditable
        ? getSelection().collapse(editor.firstChild.firstChild, 4)
        : editor.setSelectionRange(4,4)""")

    def read():
        return page.evaluate("editor.value ?? editor.textContent")

    assert say("Dictate first")["state"] == "countdown"
    assert say("Wait")["state"] == "listening"
    assert read() == "mainfirst draft"
    assert say("Dictate second")["state"] == "countdown"
    assert say("Cancel")["help"] == "Dictation removed."
    assert read() == "main draft"
    assert "No unchanged" in say("Cancel")["help"]
    say("Dictate third")
    say("Hold on")
    assert say("Cancel")["help"] == "Dictation removed."
    assert read() == "main draft"
    say("Dictate more")
    page.keyboard.type("edit")
    edited = read()
    assert "No unchanged" in say("Cancel")["help"]
    assert read() == edited
    say("Dictate last")
    saved = read()
    page.focus("#side")
    say("Cancel")
    assert read() == saved and page.input_value("#side") == "side draft"
    assert not keys and not calls


def test_cancel_search(lab):
    page, say, session, keys, calls = lab
    session.store.auto_send = True
    page.evaluate("""document.body.insertAdjacentHTML('beforeend',
        '<form onsubmit="event.preventDefault();this.dataset.done=1"><input type=search id=query value=seed></form>');
        query.focus();query.setSelectionRange(4,4)""")
    say("Dictate words")
    assert say("Cancel all")["state"] == "question"
    say("Cancel")
    assert page.input_value("#query") == "seedwords"
    say("Cancel all")
    page.fill("#query", "changed")
    say("Yes")
    assert page.input_value("#query") == "changed"
    say("Cancel all")
    page.focus("#side")
    say("Yes")
    assert page.input_value("#side") == "side draft"
    page.focus("#query")
    assert say("Cancel all")["state"] == "question"
    assert say("Yes")["help"] == "Field cleared."
    assert page.input_value("#query") == ""
    assert "empty" in say("Cancel all")["help"]
    assert not page.locator("form[data-done]").count()
    assert not keys and not calls


@pytest.mark.parametrize("label", ["Side chat", "Review notes"])
def test_named_editor_round_trip(lab, label):
    page, say, session, keys, calls = lab
    if label == "Side chat":
        html = """<main><h2>Conversation</h2>
            <form><div contenteditable=true role=textbox aria-label="Message" id=primary></div></form>
            <button aria-pressed=true>Side chat</button>
            <div role=region aria-label="Panel for current thread">
            <h2>Side chat</h2><form><div contenteditable=true role=textbox
              aria-label="Message in side chat" id=secondary></div></form></div></main>"""
    else:
        html = """<section role=region aria-label="Review notes">
            <button aria-pressed=true>Review notes</button><textarea id=secondary></textarea></section>
            <article role=main><textarea id=primary></textarea></article>"""
    page.evaluate("html=>document.body.innerHTML=html", html)
    page.focus("#primary")
    for command, target, word in [
        ("Focus " + label, "secondary", "one"),
        ("Focus main editor", "primary", "two"),
        ("Go to " + label, "secondary", "three"),
        ("Go to main chat", "primary", "four"),
        ("Switch to " + label, "secondary", "five"),
        ("Switch to main chat", "primary", "six"),
        ("Iris switch from main chat to " + label, "secondary", "seven"),
        ("Iris switch from " + label + " to main chat", "primary", "eight"),
    ]:
        assert say(command)["help"] == "Focused"
        assert page.evaluate("document.activeElement.id") == target
        assert not keys
        assert say("Dictate " + word)["help"] == "Inserted"
        assert page.evaluate("document.activeElement.id") == target
        say("Send it")
        assert keys == ["Enter"]
        keys.clear()
    assert page.evaluate(
        "[primary.value??primary.innerText,secondary.value??secondary.innerText]"
    ) == ["twofoursixeight", "onethreefiveseven"]
    assert not keys and not calls and not session.drafts


def test_focus_keeps_exact_control_and_competing_main(lab):
    page, say, session, keys, calls = lab
    page.evaluate("""document.body.innerHTML=`<main>
        <button id=notes aria-pressed=false>Notes</button>
        <section role=region aria-label="Main chat">
        <textarea id=chat aria-label="Main editor"></textarea></section>
        <textarea id=file aria-label="Private notes"></textarea></main>`""")
    say("Focus notes")
    assert page.evaluate("document.activeElement===notes")
    page.focus("#chat")
    assert say("Go to main chat")["state"] == "question"
    say("Cancel")
    say("Dictate held")
    assert session.drafts == ["held"]
    assert page.evaluate("!chat.value && !file.value")
    assert not keys and not calls


def test_switch_navigation_stays_with_model(lab):
    page, say, _, keys, calls = lab
    page.evaluate("""document.body.innerHTML=`<textarea id=draft></textarea>
        <input aria-label="Find files"><textarea aria-label="Next tab"></textarea>
        <textarea aria-label="Planning thread"></textarea>
        <textarea hidden aria-label="Review notes"></textarea>`""")
    page.focus("#draft")
    commands = [
        "Switch to next tab",
        "Iris switch to Planning thread",
        "Switch from the current tab to files",
        "Switch to files",
        "Switch to review notes",
    ]
    for command in commands:
        say(command)
        assert page.evaluate("document.activeElement===draft")
    assert calls == commands and not keys


def test_switch_missing_main_does_not_dictate_into_panel(lab):
    page, say, session, keys, calls = lab
    page.evaluate("""document.body.innerHTML=`<main>
        <textarea hidden aria-label="Main chat"></textarea>
        <button aria-pressed=true>Side chat</button>
        <section role=region aria-label="Side chat"><textarea id=secondary></textarea></section>
        </main>`""")
    page.focus("#secondary")
    command = "Switch from side chat to main chat"
    assert "No unique main editor" in say(command)["help"]
    say("Dictate held")
    say("Send it")
    assert calls == [command] and session.drafts == ["held"]
    assert page.input_value("#secondary") == "" and not keys
