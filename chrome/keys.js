// Canonical labels are validated again by the Linux native host.
const namedKeys = new Set([
  "tab",
  "enter",
  "escape",
  "backspace",
  "space",
  "delete",
  "home",
  "end",
  "pageup",
  "pagedown",
  "arrowleft",
  "arrowup",
  "arrowright",
  "arrowdown",
]);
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
  if (!single && !fn && !namedKeys.has(base)) return;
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
  return { blocked, action, label };
}

let pendingKey;
function settleKey({ id, status }) {
  if (pendingKey?.id !== id) return;
  clearTimeout(pendingKey.timer);
  pendingKey.resolve(status);
  pendingKey = null;
}

function sendKey(key, confirmed = false) {
  if (!listener || standby || pendingKey) return Promise.resolve("unavailable");
  const id = crypto.randomUUID();
  return new Promise((resolve) => {
    const timer = setTimeout(() => settleKey({ id, status: "unknown" }), 1500);
    pendingKey = { id, resolve, timer };
    try {
      listener.postMessage({ id, key, confirmed, expires: Date.now() + 250 });
    } catch {
      settleKey({ id, status: "unavailable" });
    }
  });
}

function keyFailure(status) {
  if (status === "expired") return "Key expired before dispatch";
  if (status === "unknown")
    return "Key delivery unknown. Check before repeating";
  return "Virtual keyboard unavailable. Check evdev and /dev/uinput access";
}

async function pressKey(target, words, verify, confirmed = false) {
  const chord = parseKey(words);
  if (!target.target || !chord || chord.blocked || (chord.action && !confirmed))
    throw Error("Shortcut blocked");
  if (!(await verify())) return false;
  const status = await sendKey(chord.label, confirmed);
  if (status !== "pressed") throw Error(keyFailure(status));
  return true;
}

const enterDispatched = "Enter dispatched. Check whether the app submitted";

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
  return chord.label === "Enter" ? enterDispatched : "Pressed " + chord.label;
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

async function requestConfirmation(target, words, connected, onClear) {
  const clearing = !!onClear;
  const chord = clearing ? null : parseKey(words);
  if (!target.target || (!clearing && (chord.blocked || !chord.action)))
    throw Error("Shortcut blocked");
  const question = clearing
    ? "Clear all text in the current field?"
    : chord.action + " (" + chord.label + ")?";
  const prompt = {
    target,
    words,
    connected,
    onClear,
    question,
    expires: Date.now() + 10000,
  };
  confirmation = prompt;
  const { chime } = await chrome.storage.local.get("chime");
  const [frame] = await chrome.scripting.executeScript({
    target: target.target,
    func: (id, label, sound, clearing) => {
      const keys = globalThis.irisKeys;
      if (!(clearing ? keys?.sameTarget(id) : keys?.valid(id))) return false;
      globalThis.irisPage?.notice?.remove();
      const host = document.createElement("div");
      host.popover = "manual";
      host.style.cssText =
        "all:initial;position:fixed;inset:15px 0 auto;margin:0 auto;box-sizing:border-box;width:min(440px,92vw);max-height:calc(100dvh - 30px);display:flex;flex-direction:column;padding:12px 16px;overflow-wrap:anywhere;background:#241d40;color:white;font:16px/1.5 system-ui;border-radius:12px";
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
        (globalThis.irisPage ||= {}).closedAt = Date.now();
        delete globalThis.irisPrompt;
        chrome.runtime.sendMessage({ dismiss: id }).catch(() => {});
      };
      host.setAttribute("role", "alert");
      host.setAttribute("aria-label", label);
      const message = document.createElement("div");
      message.textContent = "Confirm · " + label;
      message.style.cssText = "font-weight:700;color:#ffcf70;overflow:auto;margin-bottom:8px";
      shadow.append(message);
      const hint = document.createElement("div");
      hint.textContent = "Say Yes or No within 10 seconds.";
      hint.style.cssText = "flex:none;margin-top:24px;border-top:1px solid #aaa1c9;padding-top:8px;font-weight:700";
      const actions = document.createElement("div");
      actions.style.cssText = "display:flex;flex:none";
      shadow.append(actions, hint);
      for (const name of ["Yes", "No"]) {
        const button = document.createElement("button");
        button.textContent = name;
        button.style.cssText =
          "padding:7px 22px;margin-right:8px;border:none;border-radius:7px;cursor:pointer;font:inherit;background:" +
          (name === "Yes" ? "#83ede1" : "#eeeaff");
        button.onmousedown = (e) => e.preventDefault();
        button.onclick = (e) => {
          if (name === "Yes" && e.isTrusted && valid())
            chrome.runtime.sendMessage({ approve: id });
          else close(id);
        };
        actions.append(button);
      }
      document.body.append(host);
      host.showPopover();
      if (
        host.getBoundingClientRect().bottom >=
          focus.getBoundingClientRect().top &&
        focus !== document.body
      )
        host.style.inset = "auto 0 15px";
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
            if (
              clearing &&
              e.target === focus &&
              e.type === "keydown" &&
              e.key !== "Escape"
            )
              return;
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
    args: [target.id, question, !!chime, clearing],
  });
  if (!frame?.result || !connected() || confirmation !== prompt) {
    if (confirmation === prompt) clearPrompt();
    throw Error("Confirmation unavailable");
  }
  setTimeout(() => {
    if (confirmation === prompt) clearPrompt();
  }, 10000);
  return question;
}

async function answerConfirmation(approve) {
  const request = confirmation;
  confirmation = null;
  if (!request) return;
  const { target, words, connected, expires } = request;
  const active = () => connected() && Date.now() < expires;
  try {
    if (!approve || !active())
      return status("OK", request.onClear ? "Text kept" : "Shortcut cancelled");
    if (request.onClear) {
      const reason = await request.onClear();
      return status(reason ? "?" : "OK", reason || "Field cleared");
    }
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
  if (approve === confirmation.target.id) answerConfirmation(true);
  else if (dismiss === confirmation.target.id) {
    status("OK", confirmation.onClear ? "Text kept" : "Shortcut cancelled");
    clearPrompt();
  }
});
