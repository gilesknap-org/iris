// DOM identities stay in the originating document's isolated world.
// Saving observed semantic controls requires explicit confirmation.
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
  const scan = () => {
    // Distinguish a changed document from pageCommand's temporary veto (undefined).
    if (!valid()) return null;
    const items = pageCommand("open " + intent, "route", null, null, false, route.steps);
    // Only reuse the previous route's unique open pane for controls in
    // its own region. Scan before activation, including arrow navigation.
    if (route.opener && items) {
      const panes = items.filter(item => matches(item.step, route.opener));
      if (panes.length === 1 && panes[0].open) {
        const pane = panes[0];
        pane.restoring = true;
        for (const item of items)
          if (pane.region?.contains(item.el)) item.opener = route.opener;
      }
    }
    return items;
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
        // A redraw can interrupt replay or temporarily veto a scan. From
        // then on only observe arrival, even if more steps become available.
        let readOnly = false;
        for (let attempt = 0; attempt < 16; attempt++) {
          await wait();
          const after = scan();
          if (after === null) return unverified;
          if (after && arrived(after)) return success("Opened " + intent);
          if (!after || abort.signal.aborted) readOnly = true;
          if (!readOnly && after.some((candidate) => index(candidate) > last)) break;
          if (attempt === 15) {
            if (!readOnly && last < steps.length - 1) {
              state.failedNavigation = { key, index: last };
              if (!route.correction) unverified.error += " Repeat the request to describe or click the intended control.";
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

  const revealed = state.reveal;
  const initial = scan();
  if (!initial || state.learning) return changed;
  if (revealed?.id === id) {
    const opener = initial.find(({ el, step, open }) =>
      el === revealed.trigger && step[0] === "pane" && open);
    if (!opener || initial.filter((item) => matches(item.step, opener.step)).length !== 1)
      return changed;
    route.prefix = [opener.step];
  }
  let current, serial = 0;
  const panel = teachingPanel({ scope, route, correction: route.replacement }, {
    live: valid,
    scan,
    async ask(turn, visual) {
      const token = id + ":" + ++serial;
      current = (key) => token === key && visual.active();
      const mode = turn.skipVisual ? "never" : await chrome.runtime.sendMessage({ teachingMode: id }).catch(() => "never");
      const approved = mode === "on-demand" && turn.requestVisual && await visual.approve();
      const capture = shareTeachingImage(mode, turn.requestVisual, approved) && await visual.capturing();
      if (!visual.active()) return;
      try {
        return await chrome.runtime.sendMessage({ teachingTurn: id, token, turn, capture, approved });
      } finally {
        if (panel.before?.id === token) delete panel.before;
      }
    },
    close({ reason, save, intent }) {
      if (save) delete state.failedNavigation;
      delete state.learning;
      state.closedAt = Date.now();
      chrome.runtime.sendMessage({
        learning: id, closed: state.closedAt, save, intent,
        decline: reason === "declined",
        reason: reason === "declined" ? undefined : reason,
      }).catch(() => {});
    },
  });
  panel.id = id;
  panel.current = (key) => current?.(key);
  state.learning = panel;
  const { host, signal, invitation } = panel;
  const close = (reason = "Control or view did not match") => panel.stop(reason);
  const listen = (event, fn) =>
    window.addEventListener(event, fn, { capture: true, signal });
  for (const event of [
    "beforeinput",
    "input",
    "submit",
    "paste",
  ])
    listen(event, () => close("Editing or form activity"));
  // A view can autofocus its search box or restore focus to its trigger
  // after the menu closes. Actual editing and deliberate field clicks cancel.
  listen("focusin", (e) => {
    if (
      e.target.closest(
        "input[type=password],[autocomplete]:not([autocomplete=off i]),iframe",
      )
    )
      close("Sensitive field or frame focused");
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
    panel.interrupt();
    pressed = candidate(e.target);
    if (panel.reviewing || !pressed) close(panel.reviewing ? "Clicked outside review" : "Click did not match a navigation control");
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
  listen("pointercancel", () => close("Pointer action cancelled"));
  listen("keydown", (e) => {
    if (e.key === "Shift" || e.target === host) return;
    if (
      panel.reviewing ||
      e.ctrlKey ||
      e.metaKey ||
      e.altKey ||
      (e.key !== "Tab" && e.target.closest("input,textarea,[contenteditable]"))
    )
      return close("Keyboard activity interrupted learning");
    if (["Enter", " "].includes(e.key) && e.isTrusted) {
      if (e.repeat) return;
      panel.interrupt();
      keyboard = candidate(
        document.getElementById(
          e.target.getAttribute("aria-activedescendant"),
        ) || e.target,
      );
      // A chooser that opens directly on keydown needs a press. Native
      // keyboard clicks below replace this hint before recording continues.
      if (keyboard?.step[0] === "chooser") keyboard.step.push("press");
      // Native Space activation happens on release. Do not record a
      // pressed key as a click before the user releases it.
      if (e.key === " " && keyboard?.el.matches("button")) {
        keyboard.space = true;
        if (keyboard.step[0] === "menu") keyboard.menu = keyboard.el.closest('[role="menu"]');
        return;
      }
      panel.observe(keyboard);
    } else if (
      e.isTrusted &&
      /^Arrow/.test(e.key) &&
      e.target.closest("[role=tablist]")
    ) {
      const list = e.target.closest("[role=tablist]");
      const tabs = scan()?.filter((item) =>
        item.step[0] === "tab" && !item.open && list.contains(item.el),
      );
      setTimeout(() => {
        if (signal.aborted || panel.reviewing) return;
        const tab = tabs?.find((item) => document.activeElement === item.el);
        if (!tab) return;
        const selected = candidate(tab.el);
        if (selected?.open && matches(tab.step, selected.step)) {
          tab.step.push("focus");
          panel.observe(tab);
        }
      }, 0);
    } else if (!/^(Tab|Arrow(Up|Down|Left|Right)|Home|End)$/.test(e.key))
      close("Unexpected key");
  });
  listen("keyup", (e) => {
    // A menu can consume Space on keydown without producing a click.
    // Check synchronously before the next key can select a menu item.
    if (!e.isTrusted || e.key !== " " || !keyboard?.space) return;
    const { el, step, menu } = keyboard;
    if ((step[0] === "chooser" && el.matches("[aria-expanded=true]")) ||
        (menu && !menu.checkVisibility({ visibilityProperty: true }))) {
      keyboard.space = false;
      panel.observe(keyboard);
    }
  });
  listen("click", (e) => {
    if (e.target === host || !e.isTrusted) return;
    if (e.detail === 0 && keyboard?.el.contains(e.target)) {
      if (
        keyboard.step[3] === "press" &&
        !keyboard.el.matches("[aria-expanded=true]")
      )
        keyboard.step.pop();
      if (keyboard.space) panel.observe(keyboard);
      keyboard = null;
      return;
    }
    if (exposed()) pressed.step.push(pressed.phase || "mousedown");
    const item = pressed;
    pressed = null;
    if (!item?.el.contains(e.target)) return close();
    panel.observe(item);
  });
  return { invitation };
}
