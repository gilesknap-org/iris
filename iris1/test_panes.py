"""M4 on intercepted pages with scripted speech, keys and model replies."""

import pytest

from test_dialogue import DONE, Script, action, initial, receipt, trial  # noqa: F401
from test_local import lab  # noqa: F401


@pytest.mark.parametrize("left", [False, True])
def test_independent_scroll(trial, left):  # noqa: F811
    page, _, session, keys, run = trial
    page.evaluate(
        """left=>{
       const draft=document.querySelector('#draft');
       document.body.innerHTML='<form style="height:1800px;display:flex" onsubmit="event.preventDefault();window.sent=true"></form>';
       const form=document.forms[0];
       form.innerHTML=left?
         '<div aria-label="Index" id=small></div><article aria-label="Index entries" id=large></article>':
         '<main aria-label="Index entries" id=large></main><aside id=small><h2>Index cards</h2></aside>';
       for (let el of [small,large]){
         el.style.cssText='overflow:auto;height:250px;width:'+(el===small?'23%':'75%');
         el.insertAdjacentHTML("beforeend",'<div style="height:1300px"></div>');
       }
       large.prepend(draft);
       draft.focus();
       if(draft.isContentEditable) getSelection().setBaseAndExtent(draft.firstChild,0,draft.firstChild,6);
       else draft.setSelectionRange(0,6);
    }""",
        left,
    )
    limit = page.evaluate("small.scrollHeight-small.clientHeight")
    name = "Index" if left else "Index cards"
    side = "left" if left else "right"

    def check(y, other=0):
        assert (
            page.evaluate("""()=>[small.scrollTop,large.scrollTop,scrollY,
        document.activeElement===draft,draft.value??draft.innerText,
        draft.isContentEditable?String(getSelection()):draft.value.slice(draft.selectionStart,draft.selectionEnd),!!window.sent]""")
            == [y, other, 0, True, "editor-only-content", "editor", False]
        )

    script = session.transport = Script(
        [
            ("answer", {"message": "Short"}),
            ("answer", {"message": "Short"}),
            ("answer", {"message": "Long answer " * 300}),
        ]
    )
    assert run("Iris describe this")["help"] == "Answer shown"
    run("Scroll down")
    check(0, 200)
    run("Scroll to top")
    assert run("Iris describe this")["help"] == "Answer shown"
    run(f"Scroll {name} pane down")
    check(200)
    assert run("Iris describe this")["help"] == "Answer shown"
    run("Scroll down")
    check(200)
    assert len(script.calls) == 3
    session.transport = Script([])
    if not left:
        run("Scroll the main conversation down")
        check(200, 200)
        run("Scroll the main pane to top")
        check(200)
    run(f"Scroll the {side} pane to the bottom")
    check(limit)
    run(f"Scroll {name} down")
    check(limit)
    run(f"Scroll the {side} pane up")
    check(limit - 200)
    run(f"Scroll {name} to top")
    check(0)
    page.evaluate("small.setAttribute('aria-label','Main conversation')")
    run("Scroll the main conversation down")
    check(200)
    run("Scroll the main conversation to top")
    page.evaluate("small.setAttribute('aria-label','Index entries')")
    for phrase in [
        "Scroll Index entries down",
        "Scroll missing pane down",
        "Scroll Index entries pane down",
    ]:
        assert "heading" in run(phrase)["help"]
        check(0)
    # Named scrolling leaves the answer open. Ordinary scrolling still
    # belongs to that overflowing answer until the user dismisses it.
    run("Scroll down")
    check(0)
    run("Stop")
    run("Scroll down")
    check(0, 200)
    run("Scroll to the top")
    check(0)
    run("Scroll to bottom")
    assert page.evaluate("large.scrollTop===large.scrollHeight-large.clientHeight")
    run("Scroll to top")
    run("Scroll down")
    check(0, 200)
    assert not session.transport.calls
    assert run("Dictate new")["help"] == "Inserted"
    assert page.evaluate("draft.value??draft.innerText") == "new-only-content"
    assert not keys and not page.evaluate("!!window.sent")
    script = session.transport = Script([("ask", {"question": "more words " * 300})])
    assert run("Iris help me")["state"] == "question"
    assert run("Scroll down")["state"] == "question"
    assert run("Iris scroll the right pane down")["state"] == "question"
    assert len(script.calls) == 1 and page.evaluate("[large.scrollTop,scrollY]") == [
        200,
        0,
    ]
    run("Back")


def gesture(op):
    def call(body):
        view = initial(body) if len(body["messages"]) == 1 else receipt(body)
        bar = next(row for row in view["rows"] if row["role"] == "separator")
        x, y, _, _ = bar["bounds"]
        point = {"target": bar["id"], "x": x + 3, "y": y + 10}
        args = (
            {"point": point}
            if op == "move"
            else {"from": point, "to": {"x": x + 53, "y": y + 10}}
        )
        return "act", {"operation": op, "args": args, "return_dom": True}

    return call


@pytest.mark.parametrize("mode", ["resize", "drag", "ignored", "interrupt", "stop"])
def test_gestures(trial, mode):  # noqa: F811
    page, _, session, keys, run = trial
    page.evaluate(
        """mode=>{
      const host=document.createElement('div');
      host.style.cssText='display:flex;position:fixed;left:40px;top:100px;height:200px;width:700px';
      host.innerHTML='<section aria-label="News" id=news style="width:200px"></section><div role=separator id=bar style="width:8px"></div><aside style="flex:1"></aside>';
      document.body.append(host);
      if(mode!=="resize")news.style.flex="0 0 200px";
      window.events=[];
      bar.onpointerdown=e=>{
        events.push("down");
        if(mode==="interrupt")window.dispatchEvent(new Event("blur"));
      };
      bar.onpointermove=e=>{
        events.push(e.buttons?"drag":"move");
        if(e.buttons && mode==="drag")news.style.flexBasis=(e.clientX-43)+"px";
      };
      document.onpointerup=()=>events.push("up");
    }""",
        mode,
    )
    if mode == "stop":
        # Deliver the same clear message Stop sends while a drag is in flight.
        page.context.service_workers[0].evaluate("""()=>{
          const send=chrome.tabs.sendMessage.bind(chrome.tabs);
          chrome.tabs.sendMessage=(id,msg,options)=>{
            const response=send(id,msg,options);
            if(msg.operation==="drag")
              setTimeout(()=>send(id,{op:"clear",token:msg.token},options),30);
            return response;
          };
        }""")
    steps = [action("News", "resize", width=300), gesture("move")]
    if mode != "resize":
        steps.append(gesture("drag"))
    script = session.transport = Script([*steps, DONE])
    status = run("Resize news")["help"]
    first = receipt(script.calls[1])
    assert not keys
    if mode == "resize":
        assert first["effect"]["bounds"][2] == 300
        assert page.evaluate("events") == ["move"]
        return
    assert first["status"] == "no_effect" and first["effect"]["restored"]
    assert page.evaluate("news.style.width") == "200px"
    if mode in ("interrupt", "stop"):
        assert "uncertain" in status and page.evaluate("events") == [
            "move",
            "down",
            "up",
        ]
        return
    assert page.evaluate("events") == ["move", "down", "drag", "up"]
    result = receipt(script.calls[-1])
    if mode == "drag":
        assert result["effect"]["after"][0][2] == 250
    else:
        assert "unsupported" in result["effect"]
        assert not any("drag" in r["operations"] for r in result["rows"])


def synthetic_camera(page):
    worker = page.context.service_workers[0]
    # No toolbar grant in a headless test. Substitute just the tab grant and
    # a synthetic solid frame. Exercise real plan, masking and PNG conversion.
    worker.evaluate("""()=>{
      globalThis.captures=0;
      const get=chrome.tabs.get.bind(chrome.tabs);
      chrome.tabs.get=async id=>({...await get(id),url:globalThis.granted?"https://one.test/trial":undefined});
      chrome.tabs.captureVisibleTab=async()=>{
        captures++;
        const canvas=new OffscreenCanvas(1280,720);
        const ctx=canvas.getContext("2d");
        ctx.fillStyle="red";ctx.fillRect(0,0,1280,720);
        const bytes=new Uint8Array(await (await canvas.convertToBlob()).arrayBuffer());
        return "data:image/png;base64,"+bytes.toBase64();
      };
    }""")
    return worker


def test_requested_images(trial):  # noqa: F811
    page, _, session, keys, run = trial
    worker = synthetic_camera(page)
    page.evaluate("""()=>{
      for(const [mode,y] of [["open",400],["closed",500]]){
        const host=document.createElement("div");
        host.style.display="contents";
        document.body.append(host);
        host.attachShadow({mode}).innerHTML=`<div style="position:fixed;left:30px;top:${y}px">Hidden words</div>
          <textarea style="position:fixed;left:230px;top:${y}px">Private draft</textarea>`;
      }
    }""")
    shot = ("screenshot", {})
    observe = ("observe", {})
    for enabled in (False, True):
        session.control({"screenshots": enabled})
        session.status()
        script = session.transport = Script([shot, observe, DONE])
        assert run("Iris inspect this")["help"] == ""
        assert "unavailable" in receipt(script.calls[1])["status"]
        assert receipt(script.calls[2])["rows"]
        assert worker.evaluate("captures") == 0
    worker.evaluate("globalThis.granted=true")

    def disable(_):
        session.control({"screenshots": False})
        return shot

    script = session.transport = Script([shot, shot, disable, observe, DONE])
    assert run("Iris inspect this")["help"] == ""
    assert worker.evaluate("captures") == 2
    assert page.get_by_text("Sharing masked screenshot 2").is_visible()
    for call in script.calls[1:3]:
        import json

        text, picture = call["messages"][-1]["content"][0]["content"]
        assert json.loads(text["text"]) == {"view": initial(call)["view"], "scale": 1}
        assert page.evaluate(
            """async data=>{
          const img=new Image();img.src="data:image/png;base64,"+data;
          await img.decode();
          const canvas=new OffscreenCanvas(1280,720);
          const ctx=canvas.getContext("2d");ctx.drawImage(img,0,0);
          const red=(x,y)=>ctx.getImageData(x,y,1,1).data[0];
          return [draft,password].every(el=>{
            const r=el.getBoundingClientRect();return !red(r.x+3,r.y+3)
          }) && [400,500].every(y=>!red(35,y+8) && !red(240,y+10)) && red(600,600)===255
        }""",
            picture["source"]["data"],
        )
    assert "unavailable" in receipt(script.calls[3])["status"]
    assert "base64" not in str(script.calls[3:])
    assert not session.store.screenshots and not keys


def test_stale_drag(trial):  # noqa: F811
    page, _, session, keys, run = trial
    page.evaluate("""()=>{
      document.body.insertAdjacentHTML("beforeend",'<div role=separator id=bar style="position:fixed;left:20px;top:150px;width:8px;height:100px"></div>');
      bar.onpointerdown=()=>window.pressed=true;
    }""")
    script = session.transport = Script(
        [
            ("ask", {"question": "Which size?"}),
            lambda body: gesture("drag")({"messages": body["messages"][:1]}),
            DONE,
        ]
    )
    assert run("Iris change the width")["state"] == "question"
    page.evaluate("bar.style.left='100px'")
    run("Larger")
    assert receipt(script.calls[-1])["status"] == "no_effect"
    assert not page.evaluate("!!window.pressed") and not keys


@pytest.mark.parametrize("reason", ["pseudo", "size"])
def test_image_refusal(trial, reason):  # noqa: F811
    page, _, session, keys, run = trial
    worker = synthetic_camera(page)
    session.control({"screenshots": True})
    session.status()
    worker.evaluate("globalThis.granted=true")
    if reason == "pseudo":
        page.add_style_tag(
            content="body::after {content:'Private';position:fixed;top:300px}"
        )
    else:
        worker.evaluate("""()=>{
          chrome.tabs.captureVisibleTab=async()=>{
            captures++;
            const canvas=new OffscreenCanvas(1280,720);
            const ctx=canvas.getContext('2d');
            const pixels=ctx.createImageData(1280,720);
            for(let i=0;i<pixels.data.length;i+=65536)
              crypto.getRandomValues(pixels.data.subarray(i,i+65536));
            ctx.putImageData(pixels,0,0);
            const bytes=new Uint8Array(await (await canvas.convertToBlob()).arrayBuffer());
            return 'data:image/png;base64,'+bytes.toBase64();
          }
        }""")
    session.drafts.append("held words")
    script = session.transport = Script([("screenshot", {}), ("observe", {}), DONE])
    assert run("Iris inspect this")["help"] == ""
    assert worker.evaluate("captures") == int(reason == "size")
    assert "unavailable" in receipt(script.calls[1])["status"]
    assert receipt(script.calls[2])["rows"]
    assert not page.get_by_text("Sharing masked screenshot").count()
    assert run("Recover draft")["help"] == "Inserted"
    assert (
        page.evaluate("(draft.value??draft.innerText).includes('held words')")
        and not keys
    )
