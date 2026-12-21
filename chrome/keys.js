// Keep dispatch scoped to one Chrome tab. Never type through the OS keyboard.
const namedKeys = {
  tab: 9,
  enter: 13,
  escape: 27,
  backspace: 8,
  space: 32,
  delete: 46,
  home: 36,
  end: 35,
  pageup: 33,
  pagedown: 34,
  arrowleft: 37,
  arrowup: 38,
  arrowright: 39,
  arrowdown: 40,
};
const sensitiveKeys = new Map([
  ["Ctrl+W", "Close tab"],
  ["Ctrl+Q", "Quit application"],
  ["Ctrl+Shift+W", "Close window"],
  ["Ctrl+Shift+Q", "Quit session or application"],
  ["Alt+F4", "Close window"],
  ["Ctrl+F4", "Close tab"],
]);
const blockedKeys = new Set();
function parseKey(words) {
  const explicit = /^(hit|press) /.test(words);
  const parts = words.replace(/^(hit|press) /, "").split(" ");
  let modifiers = 0,
    duplicate = false;
  while (/^(ctrl|control|shift|alt)$/.test(parts[0])) {
    const bit = { ctrl: 2, control: 2, shift: 8, alt: 1 }[parts.shift()];
    if (modifiers & bit) duplicate = true;
    modifiers |= bit;
    if (parts[0] === "plus") parts.shift();
  }
  let base = parts
    .join(" ")
    .replace(/^space ?bar$/, "space")
    .replace(/^back space$/, "backspace")
    .replace(/^esc$/, "escape")
    .replace(/^page (up|down)$/, "page$1")
    .replace(/^f (\d+)$/, "f$1");
  const direction =
    base.match(/^(?:arrow )?(left|right|up|down)(?: arrow)?$/) &&
    parts.length <= 2
      ? base.match(/(left|right|up|down)/)
      : null;
  if (direction && (explicit || modifiers || base.includes("arrow")))
    base = "arrow" + direction[1];
  const single = /^[a-z0-9]$/.test(base),
    fn = /^f([1-9]|1[012])$/.exec(base);
  if (!single && !fn && !Object.hasOwn(namedKeys, base)) return;
  if (
    !explicit &&
    !modifiers &&
    (single || fn || /^(delete|home|end)$/.test(base))
  )
    return;
  const code = single
    ? (/\d/.test(base) ? "Digit" : "Key") + base.toUpperCase()
    : fn
      ? base.toUpperCase()
      : base
          .replace(/^(arrow|page)(.)/, (_, a, b) => a + b.toUpperCase())
          .replace(/^./, (c) => c.toUpperCase());
  const key =
    base === "space"
      ? " "
      : single
        ? modifiers & 8
          ? base.toUpperCase()
          : base
        : code;
  const label = [
    modifiers & 1 ? "Alt" : "",
    modifiers & 2 ? "Ctrl" : "",
    modifiers & 8 ? "Shift" : "",
    single ? base.toUpperCase() : code,
  ]
    .filter(Boolean)
    .join("+");
  const blocked =
    duplicate ||
    blockedKeys.has(label) ||
    ((modifiers & 3) === 3 && (base === "delete" || fn));
  const action = sensitiveKeys.get(label);
  const windowsVirtualKeyCode = single
    ? base.toUpperCase().charCodeAt(0)
    : fn
      ? 111 + Number(fn[1])
      : namedKeys[base];
  return {
    blocked,
    action,
    label,
    event: { modifiers, code, key, windowsVirtualKeyCode },
  };
}

async function pressKey(target, words, verify, confirmed = false) {
  const chord = parseKey(words);
  if (!chord || chord.blocked || (chord.action && !confirmed)) return false;
  const debuggee = { tabId: target.target.tabId };
  await chrome.debugger.attach(debuggee, "1.3");
  try {
    const event = chord.event;
    const text =
      event.modifiers & 3
        ? ""
        : event.key === "Enter"
          ? "\r"
          : event.key.length === 1
            ? event.key
            : "";
    const dispatch = (params) =>
      chrome.debugger.sendCommand(debuggee, "Input.dispatchKeyEvent", {
        ...event,
        ...params,
      });
    if (!(await verify())) return false;
    // Modifiers belong only to this event, never held across calls.
    try {
      await dispatch({ type: text ? "keyDown" : "rawKeyDown", text });
    } finally {
      await dispatch({ type: "keyUp" });
    }
    return true;
  } finally {
    await chrome.debugger.detach(debuggee).catch(() => {});
  }
}

async function shortcut(target, words, active, confirmed = false) {
  const chord = parseKey(words);
  if (chord.blocked || !target.target) throw Error("Shortcut blocked");
  if (chord.action && !confirmed) throw Error("Shortcut requires confirmation");
  const done = await pressKey(
    target,
    words,
    async () => {
      const [frame] = await chrome.scripting.executeScript({
        target: target.target,
        func: (id) => globalThis.irisKeys?.valid(id),
        args: [target.id],
      });
      return frame?.result && active();
    },
    confirmed,
  );
  if (!done) throw Error("Shortcut cancelled. Focus changed");
  return "Pressed " + chord.label;
}

let confirmation;
function clearPrompt() {
  const old = confirmation;
  confirmation = null;
  if (old)
    chrome.scripting
      .executeScript({
        target: old.target.target,
        func: (id) => globalThis.irisPrompt?.close(id),
        args: [old.target.id],
      })
      .catch(() => {});
}

async function requestShortcut(target, words, connected) {
  const chord = parseKey(words);
  if (chord.blocked || !chord.action || !target.target)
    throw Error("Shortcut blocked");
  const prompt = { target, words, connected, expires: Date.now() + 10000 };
  confirmation = prompt;
  const { chime } = await chrome.storage.local.get("chime");
  const [frame] = await chrome.scripting.executeScript({
    target: target.target,
    func: (id, label, sound) => {
      if (!globalThis.irisKeys?.valid(id)) return false;
      const host = document.createElement("div");
      host.popover = "manual";
      host.style.cssText =
        "all:initial;position:fixed;inset:15px 0 auto;margin:auto;max-width:90vw;width:fit-content;padding:18px;background:#241d40;color:white;font:16px system-ui;border-radius:12px";
      const shadow = host.attachShadow({ mode: "closed" });
      const abort = new AbortController();
      const url = location.href,
        focus = document.activeElement;
      const valid = () =>
        host.matches(":popover-open") &&
        host.checkVisibility({
          opacityProperty: true,
          visibilityProperty: true,
        }) &&
        document.hasFocus() &&
        document.activeElement === focus &&
        !document.hidden &&
        location.href === url;
      const close = (token) => {
        if (token !== id || abort.signal.aborted) return;
        abort.abort();
        host.remove();
        delete globalThis.irisPrompt;
        chrome.runtime.sendMessage({ dismiss: id }).catch(() => {});
      };
      shadow.append(label + " · Say Confirm or Cancel within 10 seconds. ");
      for (const name of ["Confirm", "Cancel"]) {
        const button = document.createElement("button");
        button.textContent = name;
        button.onmousedown = (e) => e.preventDefault();
        button.onclick = (e) => {
          if (name === "Confirm" && e.isTrusted && valid())
            chrome.runtime.sendMessage({ approve: id });
          else close(id);
        };
        shadow.append(button);
      }
      document.body.append(host);
      host.showPopover();
      globalThis.irisPrompt = { close, valid, host, id };
      for (const event of [
        "blur",
        "focusin",
        "keydown",
        "pointerdown",
        "visibilitychange",
        "pagehide",
        "popstate",
        "hashchange",
      ])
        window.addEventListener(
          event,
          (e) => {
            if (e.target !== host) close(id);
          },
          { capture: true, signal: abort.signal },
        );
      setTimeout(() => close(id), 10000);
      if (sound) {
        const ctx = new AudioContext(),
          tone = ctx.createOscillator(),
          gain = ctx.createGain();
        gain.gain.value = 0.035;
        tone.connect(gain).connect(ctx.destination);
        tone.onended = () => ctx.close();
        tone.start();
        tone.stop(ctx.currentTime + 0.12);
      }
      return valid();
    },
    args: [target.id, chord.label + " · " + chord.action, !!chime],
  });
  if (!frame?.result || !connected() || confirmation !== prompt) {
    if (confirmation === prompt) clearPrompt();
    throw Error("Shortcut cancelled. Prompt unavailable");
  }
  setTimeout(() => {
    if (confirmation === prompt) clearPrompt();
  }, 10000);
  return "Confirm " + chord.label;
}

async function answerShortcut(approve) {
  const request = confirmation;
  confirmation = null;
  if (!request) return;
  const { target, words, connected, expires } = request;
  const active = () => connected() && Date.now() < expires;
  try {
    if (!approve || !active()) return status("OK", "Shortcut cancelled");
    const done = await pressKey(
      target,
      words,
      async () => {
        const [frame] = await chrome.scripting.executeScript({
          target: target.target,
          func: (id) => {
            const prompt = globalThis.irisPrompt;
            if (prompt?.id !== id || !prompt.valid()) return false;
            prompt.close(id);
            return true;
          },
          args: [target.id],
        });
        return frame?.result && active();
      },
      true,
    );
    if (done) return status("OK", "Pressed " + parseKey(words).label);
  } catch {
    return status("?", "Shortcut unavailable");
  } finally {
    chrome.scripting
      .executeScript({
        target: target.target,
        func: (id) => globalThis.irisPrompt?.close(id),
        args: [target.id],
      })
      .catch(() => {});
  }
  status("OK", "Shortcut cancelled");
}
chrome.runtime.onMessage.addListener(({ approve, dismiss }, sender) => {
  if (
    !confirmation ||
    sender.documentId !== confirmation.target.target.documentIds[0]
  )
    return;
  if (approve === confirmation.target.id) answerShortcut(true);
  else if (dismiss === confirmation.target.id) clearPrompt();
});
