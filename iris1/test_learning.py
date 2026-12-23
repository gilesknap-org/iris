import pytest

from test_local import lab  # noqa: F401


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
def test_learning(lab, menu):  # noqa: F811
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
    session.store.disable("https://one.test", True)
    say("Iris, learn Open Files!")
    say("do not type")
    assert page.input_value("textarea") == "draft"
    opener.click()
    page.click("#dest")
    expected = page.title()
    assert say("Iris done")["state"] == "question"
    assert say("Save")["help"] == "Command saved"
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
    say("Save")
    page.reload()
    say("open files")
    assert page.title() == "News"
    assert not keys and not calls


def test_consent(lab):  # noqa: F811
    page, say, _session, keys, calls = lab
    say.session.store.disable("https://one.test", True)
    say("Iris learn approve form")
    page.click("button:text('Approve')")
    say("Done")
    say("Save")
    page.reload()
    assert say("approve form")["state"] == "question"
    say("Cancel")
    assert not page.locator("[data-done]").count()
    say("approve form")
    say("Yes")
    assert page.locator("[data-done]").count() == 1
    assert not keys and not calls


@pytest.mark.parametrize("phase", ["mousedown", "pointerdown"])
def test_press_menu(lab, phase):  # noqa: F811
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
    say.session.store.disable("https://one.test", True)
    say("Iris learn open files")
    page.locator("[aria-haspopup]").click()
    page.locator("[role=menuitem]").click()
    assert say("Done")["state"] == "question"
    say("Save")
    page.reload()
    say("Iris open files")
    assert page.title() == "chosen" and not keys and not calls


def finish(page, say):
    state = say("Iris done")
    while say.session.waiting in ("network", "browser"):
        page.wait_for_timeout(15)
        state = say()
    assert state["state"] == "question"
    assert say("Iris Save")["help"] == "Command saved"


def demonstrate(lab, transport, phrase, label, alternative, spoken, role):  # noqa: F811
    page, say, _, keys, _ = lab
    session = say.restart(transport)
    page.route(
        "**/items",
        lambda r: r.fulfill(
            content_type="text/html",
            body=f"""<meta charset="utf-8">
       <aside aria-label="Resources"><button role="{role}">{label}</button>
       <button role="{role}" id=alt>{alternative}</button></aside>
       <nav><button role="{role}">{alternative}</button></nav>
       <textarea>private draft</textarea><script>document.onclick=e=>document.title=e.target.innerText</script>""",
        ),
    )
    page.goto("https://one.test/items")
    say("Iris learn " + phrase)
    page.locator("aside button").first.click()
    finish(page, say)
    assert session.model_calls == 1
    session = say.restart(lambda *_: pytest.fail("Network on replay"))
    page.reload()
    say("Iris " + spoken)
    assert page.title() == alternative and session.model_calls == 0
    page.evaluate("document.title='';alt.after(alt.cloneNode(true))")
    assert "unavailable" in say("Iris " + spoken)["help"]
    page.evaluate("document.querySelectorAll('#alt').forEach(e=>e.remove())")
    assert "unavailable" in say("Iris " + spoken)["help"]
    assert not page.title() and not keys


def test_parameter(lab):  # noqa: F811
    from test_dialogue import Script

    transport = Script(
        [("parameter", {"prefix": "open file", "values": ["README.md"]})]
    )
    demonstrate(
        lab,
        transport,
        "open file readme dot m d",
        "README.md",
        "PLAN.md",
        "open file plan dot m d",
        "treeitem",
    )
    assert "private draft" not in str(transport.calls)


def test_interpretation_controls(lab):  # noqa: F811
    import haiku
    from test_dialogue import Script

    page, say, _, keys, _ = lab
    script = Script(
        [
            haiku.Failure("unavailable"),
            ("parameter", {"prefix": "open item", "values": ["File"]}),
        ]
    )
    session = say.restart(script)
    session.store.auto_send = True
    say("Iris learn open item file")
    for reply in ["Retry teaching", "Save as fixed"]:
        page.click("#file")
        say("Done")
        while session.waiting in ("browser", "network"):
            page.wait_for_timeout(10)
            say()
        assert session.waiting == "reply"
        say("ignore these words")
        say(reply)
    assert session.store.steps("https://one.test", "open item file")
    assert not session.store.steps("https://one.test", "open item photo")
    assert not session.store.steps("https://two.test", "open item file")
    assert not keys and not any(f.get("op") == "insert" for f in say.frames)
    assert not any("open item" in f.get("help", "") for f in say.frames)


def test_multiple_bindings_and_literal_precedence(tmp_path):
    from store import Store, binding

    store = Store(tmp_path / "db")
    steps = [
        {"role": "button", "label": "Select White Rose", "variable": "White Rose"},
        {"role": "button", "label": "White Rose", "variable": "White Rose"},
    ]
    phrase = "open thread white rose"
    proposal = {"prefix": "open thread", "values": ["White Rose"] * 2}
    assert not binding(phrase, steps, dict(proposal, values=["Select", ""]))
    store.learn("site", phrase, steps, binding(phrase, steps, proposal))
    store.learn("site", "open thread list", [{"label": "List"}])
    assert store.steps("site", "open thread list") == [{"label": "List"}]
    assert [s["argument"] for s in store.steps("site", "open thread blue moon")] == [
        "select blue moon",
        "blue moon",
    ]


def test_active_destination(lab):  # noqa: F811
    page, say, session, keys, _ = lab
    session.store.disable("https://one.test", True)
    page.evaluate("""()=>document.body.innerHTML=`
        <button aria-haspopup=menu onpointerdown="event.preventDefault();document.title+='menu';choices.hidden=false">Add</button>
        <div role=menu hidden id=choices><button role=menuitem onclick="choices.hidden=true;tab.hidden=false">Files</button></div>
        <button hidden id=tab role=tab aria-selected=true>Files</button>`""")
    say("Iris learn open files")
    page.click("[aria-haspopup]")
    page.click("[role=menuitem]")
    say("Done")
    say("Save")
    assert (
        session.store.steps("https://one.test", "open files")[0].get("phase")
        == "pointerdown"
    )
    say("open files")
    assert page.title() == "menu" and not keys
    page.evaluate("tab.hidden=true")
    say("open files")
    assert page.title() == "menumenu" and page.is_visible("#tab")


def search_demo(lab, transport):  # noqa: F811
    page, say, _, keys, _ = lab
    session = say.restart(transport)
    page.route(
        "**/search",
        lambda r: r.fulfill(
            content_type="text/html",
            body="""
      <input type=search aria-label="Find" oninput="results.hidden=false">
      <section hidden id=results onclick="document.title=event.target.innerText">
      <button>White Rose</button><button>Blue Moon</button></section>""",
        ),
    )
    page.goto("https://one.test/search")
    say("Iris learn open thread white rose")
    page.fill("input", "arbitrary draft")
    page.click("button:text('White Rose')")
    finish(page, say)
    assert session.model_calls == 1
    session = say.restart(lambda *_: pytest.fail("Unexpected replay network"))
    page.reload()
    assert say("Iris open thread blue moon")["state"] == "question"
    assert page.input_value("input") == ""
    say("Yes")
    assert page.input_value("input") == "blue moon" and page.title() == "Blue Moon"
    assert not keys and session.model_calls == 0


def test_search(lab):  # noqa: F811
    from test_dialogue import Script

    script = Script(
        [("parameter", {"prefix": "open thread", "values": ["", "White Rose"]})]
    )
    search_demo(lab, script)
    assert "arbitrary draft" not in str(script.calls)


def test_split_wake_and_nested_submission(lab):  # noqa: F811
    page, say, session, keys, _ = lab
    session.store.auto_send = True
    session.store.disable("https://one.test", True)
    page.evaluate("""()=>document.body.innerHTML=`
      <form onsubmit="event.preventDefault();document.title+='sent'">
       <textarea>draft</textarea>
       <button><span onclick="void 0">Continue</span></button>
      </form>`""")
    say("Iris learn finish order")
    page.click("span")
    page.focus("textarea")
    say("Iris")
    assert say("Done")["state"] == "question"
    say("Iris")
    say("Save")
    assert say("Iris finish order")["state"] == "question"
    say("No")
    assert page.title() == "sent" and page.input_value("textarea") == "draft"
    assert not keys and not any(f.get("op") == "insert" for f in say.frames)


def test_navigation_endings():
    from store import Store

    db = Store(":memory:")
    files = [{"role": "tab", "label": "Files"}]
    other = [{"role": "tab", "label": "Other"}]
    db.learn("site", "open file", files)
    assert db.navigation_variant("site", "open files") == files
    assert db.navigation_variant("site", "opened files") == files
    assert db.navigation_variant("other", "open files") is None
    for phrase in (
        "open filing",
        "open file plan",
        "open pile",
        "open the file",
        "show file",
    ):
        assert db.navigation_variant("site", phrase) is None
    db.learn("site", "open files", other)
    assert db.steps("site", "open files") == other
    assert db.steps("site", "open file") == files
    assert db.navigation_variant("site", "opened files") is None
    for learned, heard in [
        ("showed changes", "show changes"),
        ("open the files", "opened the file"),
        ("opened the file list", "open the file list"),
        ("show changes", "showed changes"),
    ]:
        db.learn(learned, learned, files)
        assert db.navigation_variant(learned, heard) == files
    for learned, heard in [
        ("approve form", "approve forms"),
        ("open issue 12", "open issue 12s"),
        ("open issue one", "open issue ones"),
        ("open eleventh", "open elevenths"),
        ("open twelfth", "open twelfths"),
        ("open hundredth", "open hundredths"),
        ("open issue 12", "opened issue 13"),
        ("open linkedins", "open linked items"),
        ("show code", "shoko"),
    ]:
        db.learn("blocked", learned, files)
        assert db.navigation_variant("blocked", heard) is None


def test_variant_prefix_and_literal():
    from store import Store

    db = Store(":memory:")
    item = [{"role": "treeitem", "label": "Plan", "variable": "Plan"}]
    db.learn("site", "open file plan", item, "open file")
    assert db.navigation_variant("site", "open files") is None
    assert db.navigation_variant("site", "opened files plans")[0]["argument"] == "plans"
    assert db.navigation_variant("site", "opened file 42")[0]["argument"] == "42"
    assert db.steps("site", "open file plans")[0]["argument"] == "plans"
    db.learn("site", "open files", [{"role": "tab", "label": "Files"}])
    assert db.navigation_variant("site", "opened files")[0]["label"] == "Files"
    db.learn("site", "open files plan", [{"role": "tab", "label": "Alternate"}])
    assert db.navigation_variant("site", "opened files plan") is None
    db.learn(
        "site",
        "show result plan",
        [{"role": "searchbox", "query": "plan"}, *item],
        "show result",
    )
    assert db.navigation_variant("site", "showed result abc") is None


@pytest.mark.parametrize(
    "layout",
    [
        "<nav><button role=tab>Files</button></nav>",
        "<aside><div tabindex=0 role=treeitem>Files</div></aside>",
    ],
)
def test_addressed_variant(lab, layout):  # noqa: F811
    page, say, session, keys, calls = lab
    session.store.disable("https://one.test", True)
    page.evaluate(
        """layout=>{
        document.body.innerHTML=layout+'<textarea></textarea>';
        document.onclick=e=>{if(e.target.textContent==="Files")document.title+="x"};
    }""",
        layout,
    )
    say("Iris learn open file")
    page.get_by_text("Files", exact=True).click()
    say("Done")
    say("Save")
    session.store.disable("https://one.test", False)
    page.focus("textarea")
    say("Iris open files")
    assert (
        page.title() == "xx" and session.route == "learned" and not calls and not keys
    )
    say("open files")
    say("Iris dictate open files")
    assert page.title() == "xx" and page.input_value("textarea") == "open files"
    say("Iris open file")
    assert page.title() == "xxx"


def test_variant_cannot_submit(lab):  # noqa: F811
    page, say, session, keys, _ = lab
    session.store.disable("https://one.test", True)
    say("Iris learn open order")
    page.get_by_text("Approve", exact=True).click()
    say("Done")
    say("Save")
    page.reload()
    assert "unavailable" in say("Iris opened order")["help"]
    assert not page.locator("[data-done]").count()
    assert say("Iris open order")["state"] == "question"
    say("Cancel")
    assert not page.locator("[data-done]").count() and not keys


def test_variant_replays_closed_panel(lab):  # noqa: F811
    page, say, session, keys, calls = lab
    session.store.disable("https://one.test", True)
    page.route(
        "**/panels",
        lambda r: r.fulfill(
            content_type="text/html",
            body="""
      <button aria-pressed=false onclick="this.ariaPressed='true';pane.hidden=false">Toggle panel</button>
      <aside hidden id=pane><button aria-haspopup=menu onmousedown="menu.hidden=false">Add view</button>
      <div role=menu id=menu hidden><button role=menuitem onclick="document.title+='x'">Files</button></div></aside>
    """,
        ),
    )
    page.goto("https://one.test/panels")
    say("Iris learn open file")
    for label in ["Toggle panel", "Add view", "Files"]:
        page.get_by_text(label, exact=True).click()
    say("Done")
    say("Save")
    assert (
        session.store.steps("https://one.test", "open file")[1]["phase"] == "mousedown"
    )
    page.reload()
    session.store.disable("https://one.test", False)
    assert not say("Iris open files")["toast"]
    assert page.title() == "x" and session.route == "learned" and not keys and not calls


def test_number_argument():
    from store import binding, number_argument

    for phrase in (
        "150",
        "one hundred and fifty",
        "one fifty",
        "one five zero",
        "1 5 0",
    ):
        assert number_argument(phrase) == "150"
    assert number_argument("zero one five") == "015"
    assert number_argument("one hundred five") == "105"
    for phrase in (
        "one file",
        "one hundred and",
        "plan 12",
        "one dot five",
        "one fifty zero",
    ):
        assert number_argument(phrase) is None
    assert (
        binding(
            "open item one fifty",
            [{"role": "tab", "label": "Item #150: North"}],
            {"prefix": "open item", "values": ["#150: North"]},
        )
        == "open item"
    )
    for label, part in [
        ("Item 150", "15"),
        ("Row 15a", "15"),
        ("Row #150: 15", "#15"),
        ("Row 15: 15", "15"),
    ]:
        assert not binding(
            "show row fifteen",
            [{"role": "tab", "label": label}],
            {"prefix": "show row", "values": [part]},
        )


@pytest.mark.parametrize(
    "layout",
    [
        '<nav aria-label="Records"><button>Record #150: North</button><button id=dest>Record #153: West</button></nav>',
        '<aside aria-label="Index"><a href="#old">Record #150: North</a><a href="#new" id=dest>Record #153: West</a></aside>',
    ],
)
def test_numbered_destination(lab, layout):  # noqa: F811
    from test_dialogue import Script

    page, say, _, keys, _ = lab
    page.route(
        "**/numbers",
        lambda r: r.fulfill(
            content_type="text/html",
            body=layout
            + """
        <main><button>Record #153: Elsewhere</button></main>
        <script>document.onclick=e=>{e.preventDefault();document.title+=e.target.textContent}</script>""",
        ),
    )
    page.goto("https://one.test/numbers")
    session = say.restart(
        Script([("parameter", {"prefix": "open record", "values": ["#150"]})])
    )
    say("Iris learn open record one hundred and fifty")
    page.get_by_text("Record #150: North").click()
    finish(page, say)
    assert session.model_calls == 1
    assert "[number] (title may vary)" in next(
        f["text"] for f in say.frames if f.get("op") == "interpret"
    )
    session = say.restart(lambda *_: pytest.fail("Replay must be local"))
    page.reload()
    for value in (
        "one hundred and fifty three",
        "one fifty three",
        "one five three",
        "153",
    ):
        page.evaluate("document.title=''")
        say("Iris open record " + value)
        assert page.title() == "Record #153: West"
    page.evaluate("""document.title='';dest.textContent='Record #1500: New'""")
    for value in ("15", "one hundred and fifty nine", "one hundred and"):
        assert "unavailable" in say("Iris open record " + value)["help"]
    assert not page.title()
    page.evaluate("dest.previousElementSibling.textContent='Record #150: Updated'")
    say("Iris open record one hundred and fifty")
    assert page.title() == "Record #150: Updated"
    page.evaluate("document.title='';dest.textContent='Record #150: Other'")
    assert "unavailable" in say("Iris open record 150")["help"]
    page.evaluate("dest.textContent='Record #150: '+ 'Long title '.repeat(12)")
    assert "unavailable" in say("Iris open record 150")["help"]
    assert not page.title()
    page.evaluate("dest.textContent='Record #153: Delete item'")
    assert say("Iris open record 153")["state"] == "question"
    say("Cancel")
    assert not page.title() and not keys and session.model_calls == 0


@pytest.mark.parametrize(
    "panel,other",
    [
        ('section role="region"', "nav"),
        ("aside", "main"),
    ],
)
def test_changing_navigation_context(lab, panel, other):  # noqa: F811
    page, say, session, keys, calls = lab
    session.store.disable("https://one.test", True)
    page.route(
        "**/views",
        lambda r: r.fulfill(
            content_type="text/html",
            body=f"""
        <{panel} aria-label="Collection A" id="panel">
          <button aria-haspopup="menu" onmousedown="document.title+='M';popup.hidden=false">Add view</button>
          <div role="menu" id="popup" hidden><button role="menuitem" onclick="document.title+='D'">Documents</button></div>
        </{panel.split()[0]}>
        <{other} aria-label="Other"><button aria-haspopup="menu" hidden id="other" onmousedown="document.title+='X'">Add view</button></{other}>
    """,
        ),
    )
    page.goto("https://one.test/views")
    say("Iris learn open documents")
    page.click("#panel button")
    page.click("[role=menuitem]")
    say("Done")
    say("Save")
    session.store.disable("https://one.test", False)
    for changed, extra, duplicate, expected in (
        (True, False, False, "MD"),
        (True, True, False, "MD"),
        (False, False, True, "MD"),
        (True, False, True, ""),
    ):
        page.reload()
        if changed:
            page.evaluate("panel.ariaLabel='Collection B'")
        if extra:
            page.evaluate("other.hidden=false")
        if duplicate:
            page.evaluate("""()=>{
                const clone=panel.cloneNode(true);
                clone.removeAttribute('id');
                clone.querySelector('[role=menu]').remove();
                clone.ariaLabel='Collection C';
                clone.querySelector('button').onmousedown=()=>document.title+='X';
                panel.after(clone);
            }""")
        result = say("Iris open documents")
        assert page.title() == expected
        assert bool(result["toast"]) == (not expected)
        assert session.route == "learned" and not calls and not keys
    page.reload()
    page.evaluate("""panel.ariaLabel='Collection B';popup.ariaLabel='Different menu'""")
    assert "unavailable" in say("Iris open documents")["help"]
    assert page.title() == "M"

    # A press opener that has become a submit control cannot use the fallback.
    page.reload()
    page.evaluate("""()=>{
        panel.ariaLabel='Collection B';
        const form=document.createElement('form');
        panel.append(form);
        form.append(panel.querySelector('button'));
    }""")
    assert "unavailable" in say("Iris open documents")["help"]
    assert not page.title() and not keys


@pytest.mark.parametrize(
    "layout,phase", [("nav", "mousedown"), ("aside", "pointerdown")]
)
def test_overflow_opener(lab, layout, phase):  # noqa: F811
    page, say, session, keys, calls = lab
    session.store.disable("https://one.test", True)
    strip_role = "tablist" if layout == "nav" else "toolbar"
    page.route(
        "**/strip",
        lambda r: r.fulfill(
            content_type="text/html",
            body=f"""
        <style>
          body {{ margin:40px }}
          header {{ position:relative; width:320px }}
          #strip {{ display:flex; overflow-x:auto; scroll-behavior:smooth }}
          #strip > * {{ flex:none; width:90px; height:40px }}
          #cover {{ position:absolute; top:0; right:0; width:80px; height:40px }}
        </style>
        <{layout} aria-label="Collection">
        <header><div id=strip role="{strip_role}">
          <button role=tab>Early</button>
          <button id=trigger aria-haspopup=menu>Browse</button>
          <button role=tab>Later</button>
        </div><button id=cover>Tools</button></header>
        <section role=menu id=popup hidden><button role=menuitem onclick="document.title+='D'">Details</button></section>
        </{layout}><textarea>Draft</textarea>
        <script>
          trigger.addEventListener('{phase}',function(){{
            document.title+='P';
            const b=this.getBoundingClientRect();
            if(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)===this)
              popup.hidden=false;
          }});
        </script>""",
        ),
    )
    page.goto("https://one.test/strip")
    say("Iris learn show details")
    page.click("#trigger")
    page.click("[role=menuitem]")
    say("Done")
    say("Save")
    assert session.store.steps("https://one.test", "show details")[0]["phase"] == phase
    session.store.disable("https://one.test", False)
    for mode in [
        "visible",
        "clipped",
        "covered",
        "replace",
        "remove",
        "rename",
        "retarget",
        "duplicate",
    ]:
        page.reload()
        page.focus("textarea")
        before = page.evaluate(
            """async mode=>{
          const toolbar=strip.getAttribute('role')==='toolbar';
          for(let i=0;i<8;i++){
            const item=strip.firstElementChild.cloneNode(true);
            if(toolbar)strip.append(item);
            else strip.prepend(item);
          }
          if(toolbar){
            cover.style.left='0';
            strip.style.width='280px';
          }
          const left=trigger.getBoundingClientRect().left-strip.getBoundingClientRect().left;
          const pos=mode==='visible'?90:mode==='covered'?(toolbar?10:230):(toolbar?-130:450);
          strip.scrollTo({left:left-pos,behavior:'instant'});
          await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
          if(mode==='replace')strip.onscroll=()=>{
            const next=trigger.cloneNode(true);
            next.onmousedown=next.onpointerdown=()=>document.title+='X';
            trigger.replaceWith(next);
          };
          if(mode==='remove')strip.onscroll=()=>trigger.remove();
          if(mode==='retarget')strip.onscroll=()=>trigger.setAttribute('aria-controls','other');
          if(mode==='rename')strip.onscroll=()=>trigger.textContent='Other';
          if(mode==='duplicate')strip.onscroll=()=>strip.append(trigger.cloneNode(true));
          return strip.scrollLeft;
        }""",
            mode,
        )
        state = say("Iris show details")
        if mode in ("visible", "clipped", "covered"):
            assert page.title() == "PD" and not state["toast"], mode
        else:
            assert not page.title() and state["toast"], mode
        assert (page.evaluate("strip.scrollLeft") == before) == (mode == "visible")
        assert page.evaluate(
            "document.activeElement.localName==='textarea' && scrollY===0"
        )
        assert session.route == "learned" and not keys and not calls


@pytest.mark.parametrize("role", ["row", "treeitem"])
def test_lesson_excludes_drawn_draft(lab, role):  # noqa: F811
    from test_dialogue import Script

    page, say, _, keys, _ = lab
    script = Script([("fixed", {})])
    session = say.restart(script)
    markup = f"""<div role="{role}" tabindex="0" onclick="document.title='opened'">
        <span>Library</span><div style="position:relative;height:80px">
        <textarea style="position:absolute;opacity:0;width:8px"></textarea>
        <span>draft canary</span></div></div>"""
    page.evaluate("html=>document.body.innerHTML=html", markup)
    say("Iris learn open library")
    page.click("[role] > span")
    client = page.context.new_cdp_session(page)
    labels = [
        node.get("name", {}).get("value", "")
        for node in client.send("Accessibility.getFullAXTree")["nodes"]
    ]
    lesson = next(label for label in labels if "1. Library" in label)
    assert "canary" not in lesson
    finish(page, say)
    assert len(script.calls) == 1 and "canary" not in str(script.calls)
    steps = session.store.steps("https://one.test", "open library")
    assert [step["label"] for step in steps] == ["Library"]
    assert "canary" not in str(steps)
    page.evaluate("html=>{document.title=''; document.body.innerHTML=html}", markup)
    say("Iris open library")
    assert page.title() == "opened" and not keys and len(script.calls) == 1
