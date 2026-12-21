// Bind speech to the caret at speech onset. Draft contents stay in the document.
function editorAction(id, text, autoSend, focusName) {
  const active = document.activeElement;
  if (document.hidden || !document.hasFocus() || !active) return "unfocused";
  const selection = getSelection();
  const background = active === document.body && !active.isContentEditable;
  const visible = (node) => {
    if (
      !node.checkVisibility({ visibilityProperty: true, opacityProperty: true })
    )
      return false;
    const r = node.getBoundingClientRect();
    const left = Math.max(0, r.left),
      right = Math.min(innerWidth, r.right);
    const top = Math.max(0, r.top),
      bottom = Math.min(innerHeight, r.bottom);
    return (
      right - left >= 8 &&
      bottom - top >= 8 &&
      node.contains(
        document
          .elementsFromPoint((left + right) / 2, (top + bottom) / 2)
          .find((hit) => !globalThis.irisPage?.notice?.contains(hit)),
      )
    );
  };
  const candidates = () =>
    [...document.querySelectorAll("textarea,input,[contenteditable]")].filter(
      (node) =>
        (node.matches("textarea,input")
          ? !node.matches(
              "input:is([type=button],[type=submit],[type=reset],[type=checkbox],[type=radio],[type=file],[type=image],[type=color],[type=range])",
            )
          : node.isContentEditable && !node.parentElement?.isContentEditable) &&
        !node.matches(":disabled,[readonly],[aria-readonly=true]") &&
        visible(node),
    );
  let el = active;
  if (focusName) {
    const names = (node) => [
      node.getAttribute("aria-label"),
      node.getAttribute("aria-placeholder"),
      node.placeholder,
      node.title,
      ...Array.from(node.labels || [], (label) => label.innerText),
      (node.getAttribute("aria-labelledby") || "")
        .split(/\s+/)
        .map((key) => document.getElementById(key)?.innerText)
        .join(" "),
      node
        .closest("section,aside,form,[role=group]")
        ?.getAttribute("aria-label"),
    ];
    const matches = candidates().filter((node) =>
      names(node).some(
        (name) =>
          name &&
          name
            .toLowerCase()
            .replace(/[^\p{L}\p{N}]+/gu, " ")
            .trim() === focusName,
      ),
    );
    if (matches.length !== 1)
      return matches.length
        ? "Several fields match. Say a unique field label"
        : "No visible field matches. Say the field label";
    el = matches[0];
  } else if (background) {
    if (!selection.isCollapsed) return "selection";
    const boxes = candidates();
    if (!boxes.length) return "none";
    if (boxes.length > 1) return "multiple";
    el = boxes[0];
  }
  const field = el.matches("textarea,input");
  if (!field && !el.isContentEditable) return "control";
  const safe = () =>
    !(
      (field
        ? !el.matches(
            "textarea,input[type=text],input[type=search],input:not([type])",
          )
        : !el.isContentEditable) ||
      el.matches(":disabled,[readonly]") ||
      el.closest(
        "[role=terminal],.xterm,[aria-hidden=true],[inert],[aria-disabled=true],[aria-readonly=true]",
      ) ||
      /passw|passphrase|secret|token|pin\b|credit.card|one.time|cc-|otp|api.key|terminal|verification.code|security.code|cvv|cvc/i.test(
        [
          el.name,
          el.id,
          el.getAttribute("autocomplete"),
          el.getAttribute("placeholder"),
          el.getAttribute("aria-label"),
          el.getAttribute("aria-placeholder"),
          ...Array.from(el.labels || [], (label) => label.innerText),
          ...(el.getAttribute("aria-labelledby") || "")
            .split(/\s+/)
            .map((id) => document.getElementById(id)?.innerText),
        ].join(" "),
      ) ||
      !visible(el)
    );
  if (!safe()) return "blocked";
  if (focusName) {
    el.focus({ preventScroll: true });
    return document.activeElement === el ? true : "Could not focus that field";
  }
  const inside = () =>
    selection.rangeCount &&
    el.contains(selection.anchorNode) &&
    el.contains(selection.focusNode);
  if (!background && !field && !inside()) return "blocked";
  if (background && field && el.selectionStart !== el.selectionEnd)
    return "selection";
  const read = () => (field ? el.value : el.innerText);
  const caret = [
    ...(field
      ? [el.selectionStart, el.selectionEnd, el.selectionDirection]
      : []),
    selection.anchorNode,
    selection.anchorOffset,
    selection.focusNode,
    selection.focusOffset,
  ];
  if (text === undefined) {
    if (!globalThis.irisDraft?.continuing) globalThis.irisPending?.cancel();
    globalThis.irisCaret?.abort.abort();
    const abort = new AbortController();
    globalThis.irisCaret = {
      id,
      el,
      active,
      url: location.href,
      initial: read(),
      caret,
      abort,
    };
    const clear = () => {
      abort.abort();
      if (globalThis.irisCaret?.id === id) delete globalThis.irisCaret;
    };
    for (const event of ["blur", "beforeinput", "input", "keydown"])
      el.addEventListener(event, clear, { signal: abort.signal });
    for (const event of [
      "focusin",
      "keydown",
      "pointerdown",
      "selectionchange",
      "visibilitychange",
    ])
      document.addEventListener(event, clear, {
        capture: true,
        signal: abort.signal,
      });
    window.addEventListener("blur", clear, { signal: abort.signal });
    setTimeout(clear, 15000);
    return background ? "sole" : "editable";
  }
  const old = globalThis.irisCaret;
  if (
    !old ||
    old.id !== id ||
    old.el !== el ||
    old.active !== active ||
    old.url !== location.href ||
    old.initial !== read() ||
    old.abort.signal.aborted ||
    caret.some((v, i) => v !== old.caret[i])
  )
    return;
  old.abort.abort();
  delete globalThis.irisCaret;
  if (background) {
    // Focus handlers can redirect focus, replace the editor or select existing text.
    el.focus({ preventScroll: true });
    const boxes = candidates();
    if (
      document.activeElement !== el ||
      !document.hasFocus() ||
      document.hidden ||
      location.href !== old.url ||
      boxes.length !== 1 ||
      boxes[0] !== el ||
      !safe() ||
      read() !== old.initial
    )
      return;
    if (field) {
      if (el.selectionStart !== el.selectionEnd) return;
      el.setSelectionRange(el.value.length, el.value.length);
    } else {
      if (!inside() || !selection.isCollapsed) return;
      selection.collapse(el, el.childNodes.length);
    }
  }
  let before;
  if (field) before = el.value.slice(0, el.selectionStart);
  else {
    const range = selection.getRangeAt(0).cloneRange();
    range.setStart(el, 0);
    before = range.toString();
  }
  const prefix =
    before && !/\s$/.test(before) && !/^[.,!?;:]/.test(text) ? " " : "";
  const initial =
    !field && !el.textContent && !el.querySelector(":not(br)") ? "" : read();
  const previous = globalThis.irisDraft;
  const continuing =
    previous?.el === el &&
    previous.url === location.href &&
    previous.text === initial &&
    previous.continuing &&
    previous.end === before.length;
  const owned = continuing ? previous.owned : !initial;
  const begin = continuing ? previous.begin : before.length;
  const collapsed = field
    ? el.selectionStart === el.selectionEnd
    : selection.isCollapsed;
  globalThis.irisPending?.cancel();
  const addition = prefix + text;
  if (!document.execCommand("insertText", false, addition)) return false;
  const end = before.length + addition.length;
  if (
    background ||
    !collapsed ||
    location.href !== old.url ||
    document.activeElement !== el ||
    read() !==
      initial.slice(0, before.length) +
        addition +
        initial.slice(before.length) ||
    (!field && !owned)
  )
    return true;
  const scope = el.closest("form,[role=form],[role=group]");
  const canSend = () =>
    owned &&
    !el.matches("input") &&
    scope?.contains(el) &&
    scope.querySelectorAll(
      "textarea,[contenteditable=true],[contenteditable=plaintext-only]",
    ).length === 1 &&
    !scope.querySelector("input[type=file]:not(:disabled)")?.files?.length;
  const label = (b) =>
    (b.getAttribute("aria-label") || b.innerText || b.title || "").trim();
  const buttons = () =>
    [...scope.querySelectorAll("button,[role=button]")].filter(
      (b) =>
        /^(send|send message|submit message)$/i.test(label(b)) &&
        b.checkVisibility({ visibilityProperty: true, opacityProperty: true }),
    );
  const [button, another] = canSend() ? buttons() : [];
  const armed = autoSend && button && !another;
  const draft = {
    el,
    url: location.href,
    text: read(),
    begin,
    end,
    owned,
    continuing: !armed,
  };
  globalThis.irisDraft = draft;
  const abort = new AbortController();
  const started = performance.now();
  const cancel = (event) => {
    abort.abort();
    if (event)
      chrome.runtime.sendMessage({ cancelledDraft: id }).catch(() => {});
    if (globalThis.irisPending?.id === id) delete globalThis.irisPending;
    if (globalThis.irisDraft === draft) delete globalThis.irisDraft;
  };
  for (const event of [
    "keydown",
    "pointerdown",
    "beforeinput",
    "input",
    "visibilitychange",
  ])
    document.addEventListener(event, cancel, {
      capture: true,
      signal: abort.signal,
    });
  window.addEventListener("blur", cancel, { signal: abort.signal });
  el.addEventListener("blur", cancel, { signal: abort.signal });
  globalThis.irisPending = {
    id,
    cancel,
    finish(action) {
      const elapsed = performance.now() - started;
      const valid =
        el.isConnected &&
        safe() &&
        document.hasFocus() &&
        !document.hidden &&
        location.href === draft.url &&
        document.activeElement === el &&
        read() === draft.text;
      if (valid && action === "pause") {
        draft.continuing = true;
        return true;
      }
      cancel();
      if (!valid) return false;
      if (action === "erase") {
        if (field) el.setSelectionRange(begin, end);
        else selection.selectAllChildren(el);
        return document.execCommand("delete");
      }
      if (
        (action !== "now" &&
          (action !== "send" || elapsed < 2000 || elapsed > 3000)) ||
        !button ||
        another ||
        !canSend() ||
        buttons().length !== 1 ||
        buttons()[0] !== button ||
        button.closest(
          ":disabled,[inert],[aria-disabled=true],[aria-busy=true]",
        ) ||
        document.querySelector(
          "dialog[open],[aria-modal=true],[role=listbox]:not([hidden])",
        )
      )
        return false;
      const rect = button.getBoundingClientRect();
      if (
        !button.contains(
          document.elementFromPoint(
            rect.left + rect.width / 2,
            rect.top + rect.height / 2,
          ),
        )
      )
        return false;
      button.click();
      return true;
    },
  };
  setTimeout(cancel, 60000);
  return armed ? "pending" : "draft";
}

async function finishDraft(target, action) {
  try {
    const [frame] = await chrome.scripting.executeScript({
      target: target.target,
      func: (id, action) => {
        const pending = globalThis.irisPending;
        return pending?.id === id && pending.finish(action);
      },
      args: [target.id, action],
    });
    return frame?.result === true;
  } catch {
    return false;
  }
}

async function captureEditor() {
  const [tab] = await chrome.tabs.query({
    lastFocusedWindow: true,
    active: true,
  });
  if (!tab || !/^https?:/.test(tab.url || "")) return { mode: "unsupported" };
  const id = crypto.randomUUID();
  const [frame] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: editorAction,
    args: [id],
  });
  if (!frame?.result) return { mode: "unsupported" };
  return {
    id,
    mode: frame.result,
    target: { tabId: tab.id, documentIds: [frame.documentId] },
  };
}

function isBrowserCommand(command) {
  if (!command) return false;
  if (
    /^(?:set focus (?:to|on)|switch \w+ to) |^add .+ (?:panel|pane) to .+ (?:panel|pane)$/.test(
      command,
    )
  )
    return true;
  // Other relative navigation is a command when a short noun follows.
  if (/^(next|previous) [a-z]+$/.test(command)) return true;
  return (
    /^scroll (?:up|down)$|^(?:the )?(?:first|second|third|fourth|fifth)(?: one)?$/.test(
      command,
    ) ||
    (/^(?:open|click|select|focus|turn on|turn off|switch to|go to|jump to|take me to|expand|toggle) /.test(
      command,
    ) &&
      command.split(" ").length <= 10 &&
      !/\b(and|then|because|explain|implement|fix|write|change)\b/.test(
        command,
      ))
  );
}
