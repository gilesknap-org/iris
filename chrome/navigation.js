// Runs entirely in the originating document's isolated world. Only semantic
// steps cross the extension boundary, and only after an affirmative reply.
async function navigation(id, scope, route) {
  const state = (globalThis.irisPage ||= {});
  state.notice?.remove();
  delete state.snapshot;
  const url = location.href;
  const intent = route.intent;
  const valid = () =>
    location.href === url &&
    document.hasFocus() &&
    !document.hidden &&
    location.origin === scope.origin &&
    (document.querySelector('meta[name="application-name"]')?.content.trim() ||
      "") === scope.application &&
    !Array.from(
      document.querySelectorAll(
        "dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true]",
      ),
    ).some(
      (el) =>
        el.checkVisibility({
          opacityProperty: true,
          visibilityProperty: true,
        }) &&
        !el.closest("[inert],[hidden],[aria-hidden=true]") &&
        el.getClientRects().length,
    );
  const scan = (verifyingDestination = false) => {
    if (!valid()) return null;
    const items = pageCommand("open " + intent, "route", null, null, false, route.steps);
    // A redraw can temporarily disable the destination and veto a scan.
    // Only the final, read-only wait can treat that as no evidence yet.
    return verifyingDestination ? items ?? [] : items;
  };
  const destination = ({ step: [kind, , name] }) =>
    !["pane", "chooser"].includes(kind) && name === intent;
  const arrived = (items) =>
    items.filter(destination).length === 1 &&
    items.some((item) => destination(item) && item.open);
  const changed = {
    error: "Navigation changed. Open the view manually and check its labels.",
  };
  const wait = () => new Promise((resolve) => setTimeout(resolve, 60));
  const matches = (a, b) => a[0] === b[0] && a[1] === b[1] && a[2] === b[2];

  if (route.steps) {
    const steps = route.steps;
    const end = steps.at(-1);
    const key = JSON.stringify([scope, steps]);
    function success(text) {
      if (state.failedNavigation?.key === key) delete state.failedNavigation;
      return { text };
    }
    if (
      !end ||
      !destination({ step: end }) ||
      !/^(pane )?(chooser menu|tab|view|group)$/.test(
        steps.map(([kind]) => kind).join(" "),
      )
    )
      return changed;
    // Work backwards from the destination. A pane's empty-state buttons,
    // open views and related menu are interchangeable entries to that view.
    function index(item) {
      const [kind, role] = item.step;
      if (kind === "tab" && destination(item)) return steps.length - 1;
      if (kind === "menu" && item.trigger !== steps.at(-2)?.[2]) return -1;
      if (
        destination(item) &&
        ["menu", "group", "view"].includes(end[0]) &&
        ["group", "view"].includes(kind) &&
        role === "button"
      )
        return steps.length - 1;
      return steps.findIndex((step) => matches(step, item.step));
    }
    const abort = new AbortController();
    let ownPress;
    for (const event of ["pointerdown", "keydown", "input", "blur", "pagehide"])
      window.addEventListener(
        event,
        (e) => {
          if (e !== ownPress) abort.abort();
        },
        { capture: event === "pointerdown", signal: abort.signal },
      );
    try {
      let last = -1;
      for (let count = 0; count < steps.length; count++) {
        const items = scan();
        if (!items || abort.signal.aborted) return changed;
        if (items.filter(destination).length > 1)
          return {
            error: "Several views match. Open the intended one manually.",
          };
        if (arrived(items)) return success(intent + " is already open");
        const next = Math.max(-1, ...items.map(index));
        // Never try another action after a failed step. Only a missing path
        // in an unchanged document can offer a fresh demonstration.
        if (next <= last) return last === -1 ? { stale: true } : changed;
        const choices = items.filter((item) => index(item) === next);
        if (choices.length !== 1)
          return {
            error: "Several controls match. Open the intended one manually.",
          };
        const item = choices[0];
        // After an ineffective intermediate activation, a repeat request
        // from the same document can teach the missing step instead.
        const failed = state.failedNavigation;
        if (failed?.key === key && failed.index >= next && !item.open) {
          const pane = items.find(
            (entry) =>
              entry.step[0] === "pane" &&
              entry.open &&
              matches(entry.step, steps[0]),
          );
          return { stale: true, prefix: pane ? [steps[0]] : [] };
        }
        if (item.open) {
          // Keep a verified pane prefix in the preview when reteaching
          // the rest of a route. Never toggle the open pane closed.
          if (item.step[0] === "pane")
            return { stale: true, prefix: [steps[next]] };
          return changed;
        }
        // Only the demonstrated control gets its observed activation phase.
        // A shorter alternative (e.g. a tab instead of a menu) uses click.
        const phase = matches(item.step, steps[next]) && steps[next][3];
        function press(phase) {
          const EventClass = phase === "mousedown" ? MouseEvent : PointerEvent;
          ownPress = new EventClass(phase, {
            bubbles: true,
            cancelable: true,
            composed: true,
            buttons: 1,
            pointerType: "mouse",
            isPrimary: true,
            view: window,
          });
          const proceed = item.el.dispatchEvent(ownPress);
          ownPress = null;
          return proceed;
        }
        if (phase === "mousedown" || phase === "pointerdown") press(phase);
        else if (phase === "focus" && item.step[0] === "tab")
          item.el.focus({ preventScroll: true });
        else if (phase === "press" && item.step[0] === "chooser") {
          // Keyboard-opened menus may have no click handler. Send the mouse
          // compatibility event only while this same chooser remains closed.
          if (press("pointerdown")) {
            await wait();
            const current = scan()?.filter((entry) =>
              matches(entry.step, item.step),
            );
            if (
              !abort.signal.aborted &&
              current?.length === 1 &&
              current[0].el === item.el &&
              !current[0].open
            )
              press("mousedown");
          }
        } else item.el.click();
        last = next;
        const unverified = {
          error:
            last === steps.length - 1
              ? "I couldn’t verify that " + intent + " opened. Check the view."
              : "I couldn’t verify the next step. Check the pane before trying again.",
        };
        for (let attempt = 0; attempt < 16; attempt++) {
          await wait();
          const after = scan(last === steps.length - 1);
          if (!after || abort.signal.aborted) return unverified;
          if (arrived(after)) return success("Opened " + intent);
          if (after.some((candidate) => index(candidate) > last)) break;
          if (attempt === 15) {
            if (last < steps.length - 1) {
              state.failedNavigation = { key, index: last };
              unverified.error += " Repeat the request to show me how.";
            }
            return unverified;
          }
        }
      }
      return changed;
    } finally {
      abort.abort();
    }
  }

  if (!scan() || state.learning) return changed;
  const steps = route.prefix || [];
  const abort = new AbortController();
  const host = document.createElement("div");
  host.popover = "manual";
  host.style.cssText =
    `all:initial;position:fixed;inset:auto auto 12px 12px;margin:0;padding:12px 16px;
     display:flex;flex-direction:column;box-sizing:border-box;width:min(480px,calc(100vw - 24px));
     max-height:calc(100dvh - 24px);overflow-wrap:anywhere;
     background:#241d40;color:white;font:16px/1.5 system-ui;border-radius:12px`;
  const shadow = host.attachShadow({ mode: "closed" });
  host.setAttribute("role", "alert");
  const name = intent[0].toUpperCase() + intent.slice(1);
  const invitation =
    (route.outage ? route.outage + " " : "") +
    "I don’t know how to open " +
    name +
    " yet. Show me how.";
  let reviewAt, timer, deadline;
  function timeout(ms) {
    clearTimeout(timer);
    deadline = Date.now() + ms;
    timer = setTimeout(() => close(null, reviewAt ? "Review timed out" : "Demonstration timed out"), ms);
  }
  const live = () =>
    valid() &&
    Date.now() < deadline &&
    host.matches(":popover-open") &&
    host.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  function close(answer, reason = "Control or view did not match") {
    if (abort.signal.aborted) return;
    const save = answer === "yes" && reviewAt && live();
    if (save) delete state.failedNavigation;
    abort.abort();
    clearTimeout(timer);
    host.remove();
    delete state.learning;
    state.closedAt = Date.now();
    chrome.runtime
      .sendMessage({
        learning: id,
        closed: state.closedAt,
        reason: save || answer === "no" || answer === "cancel" ? undefined : reason,
        decline: answer === "no",
        save: save ? steps : undefined,
      })
      .catch(() => {});
  }
  function render(message, buttons) {
    host.setAttribute("aria-label", message);
    const body = document.createElement("div");
    body.style.cssText = "overflow:auto;overscroll-behavior:contain";
    const heading = document.createElement("div");
    heading.style.cssText = "color:#ffcf70;font-weight:700";
    heading.textContent = reviewAt ? "Confirm" : "Waiting for a demonstration";
    body.append(heading, message);
    const actions = document.createElement("div");
    actions.style.cssText = "display:flex;flex:none;justify-content:end;margin-top:8px";
    const hint = document.createElement("div");
    hint.style.cssText = "flex:none;margin-top:24px;border-top:1px solid #aaa1c9;padding-top:8px;font-weight:700";
    hint.textContent = reviewAt
      ? "Say Yes or No within 12 seconds."
      : steps.length && destination({ step: steps.at(-1) })
        ? "Say Done to review or Cancel to stop."
        : "Open the view within 20 seconds or say Cancel.";
    shadow.replaceChildren(body, actions, hint);
    for (const word of buttons) {
      const button = document.createElement("button");
      button.textContent = word;
      button.style.cssText = "font:inherit;margin-left:12px;padding:5px 14px";
      button.onclick = (event) => {
        event.stopPropagation();
        if (event.isTrusted) close(word.toLowerCase());
      };
      actions.append(button);
    }
  }
  function review() {
    if (!live() || !destination({ step: steps.at(-1) || [] })) return close();
    reviewAt = Date.now();
    timeout(12000);
    chrome.runtime.sendMessage({ reviewLearning: id }).catch(() => {});
    render(
      "Remember how to open " +
        name +
        " on this site? · " +
        steps.map((step) => step[2]).join(" → "),
      ["Yes", "No"],
    );
  }
  function answer(word, onset) {
    if (onset < started) return close(null, "Speech began before learning");
    if (!live()) return close(null, "Learning prompt no longer active");
    if (reviewAt && onset >= reviewAt && ["yes", "no"].includes(word))
      return close(word);
    if (!reviewAt && word === "done") return review();
    if (word === "cancel") return close("cancel");
    close(null, "Unexpected speech");
  }
  const started = Date.now();
  state.learning = { id, host, close, answer };
  render(invitation, ["Cancel"]);
  document.body.append(host);
  host.showPopover();
  timeout(20000);
  const listen = (event, fn) =>
    window.addEventListener(event, fn, { capture: true, signal: abort.signal });
  for (const event of [
    "beforeinput",
    "input",
    "submit",
    "paste",
  ])
    listen(event, () => close(null, "Editing or form activity"));
  listen("pagehide", () => close(null, "Page left"));
  listen("visibilitychange", () => close(null, "Tab visibility changed"));
  window.addEventListener("blur", () => close(null, "Page lost focus"), { signal: abort.signal });
  // A view can autofocus its search box or restore focus to its trigger
  // after the menu closes. Actual editing and deliberate field clicks cancel.
  listen("focusin", (e) => {
    if (
      e.target.closest(
        "input[type=password],[autocomplete]:not([autocomplete=off i]),iframe",
      )
    )
      close(null, "Sensitive field or frame focused");
  });
  let pressed, keyboard;
  function candidate(el) {
    const items = scan();
    const item = items?.find((item) => item.el.contains(el));
    if (
      !item ||
      items.filter((other) => matches(other.step, item.step)).length !== 1
    )
      return;
    return item;
  }
  listen("pointerdown", (e) => {
    if (e.target === host || !e.isTrusted) return;
    // Press may reveal a menu before click. Resolve against the old root,
    // but only commit the step for a click on the same control.
    pressed = candidate(e.target);
    if (reviewAt || !pressed) close(null, reviewAt ? "Clicked outside review" : "Click did not match a navigation control");
  });
  // Capture the first phase that actually exposed a selected or expanded
  // state, before the next event's handlers run. Keep no pointer data.
  const exposed = () =>
    pressed?.el.matches(
      "[aria-expanded=true],[aria-pressed=true],[aria-selected=true]",
    );
  listen("mousedown", (e) => {
    if (e.isTrusted && exposed()) pressed.phase = "pointerdown";
  });
  listen("pointercancel", () => close(null, "Pointer action cancelled"));
  async function activate(item) {
    if (
      !live() ||
      !item ||
      item.open ||
      reviewAt ||
      steps.length >= 3 ||
      (item.step[0] === "menu") !== (steps.at(-1)?.[0] === "chooser") ||
      (item.trigger && item.trigger !== steps.at(-1)?.[2]) ||
      (!destination(item) && !["pane", "chooser"].includes(item.step[0])) ||
      steps.some((step) => step[0] === item.step[0] || destination({ step }))
    )
      return close();
    steps.push(item.step);
    if (!destination(item)) return;
    for (let i = 0; i < 20; i++) {
      await wait();
      if (abort.signal.aborted || reviewAt) return;
      const items = scan();
      if (!items || !live()) return close();
      if (arrived(items)) return review();
    }
    render("Waiting for the view to open.", ["Cancel"]);
  }
  listen("keydown", (e) => {
    if (e.key === "Shift") return;
    if (reviewAt && e.isTrusted && e.key === "Tab") {
      e.preventDefault();
      e.stopImmediatePropagation();
      const [yes, no] = shadow.querySelectorAll("button");
      const current = shadow.activeElement;
      (current ? (current === yes ? no : yes) : e.shiftKey ? no : yes).focus();
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopImmediatePropagation();
      return close("cancel");
    }
    if (e.target === host) {
      if (reviewAt) e.stopImmediatePropagation();
      return;
    }
    if (reviewAt && ["Enter", " "].includes(e.key)) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
    if (
      reviewAt ||
      e.ctrlKey ||
      e.metaKey ||
      e.altKey ||
      (e.key !== "Tab" && e.target.closest("input,textarea,[contenteditable]"))
    )
      return close(null, "Keyboard activity interrupted learning");
    if (["Enter", " "].includes(e.key) && e.isTrusted) {
      keyboard = candidate(
        document.getElementById(
          e.target.getAttribute("aria-activedescendant"),
        ) || e.target,
      );
      // A chooser that opens directly on keydown needs a press. Native
      // keyboard clicks below replace this hint before recording continues.
      if (keyboard?.step[0] === "chooser") keyboard.step.push("press");
      activate(keyboard);
    } else if (
      e.isTrusted &&
      /^Arrow/.test(e.key) &&
      e.target.closest("[role=tablist]")
    ) {
      const list = e.target.closest("[role=tablist]");
      const tab = scan()?.find(
        (item) =>
          item.step[0] === "tab" &&
          destination(item) &&
          !item.open &&
          list.contains(item.el),
      );
      if (tab)
        setTimeout(() => {
          if (
            abort.signal.aborted ||
            reviewAt ||
            document.activeElement !== tab.el
          )
            return;
          const selected = candidate(tab.el);
          if (selected?.open && matches(tab.step, selected.step)) {
            tab.step.push("focus");
            activate(tab);
          }
        }, 0);
    } else if (!/^(Tab|Arrow(Up|Down|Left|Right)|Home|End)$/.test(e.key))
      close(null, "Unexpected key");
  });
  listen("click", (e) => {
    if (e.target === host || !e.isTrusted) return;
    if (e.detail === 0 && keyboard?.el.contains(e.target)) {
      if (
        keyboard.step[3] === "press" &&
        !keyboard.el.matches("[aria-expanded=true]")
      )
        keyboard.step.pop();
      keyboard = null;
      return;
    }
    if (exposed()) pressed.step.push(pressed.phase || "mousedown");
    const item = pressed;
    pressed = null;
    if (!item?.el.contains(e.target)) return close();
    activate(item);
  });
  return { invitation };
}
