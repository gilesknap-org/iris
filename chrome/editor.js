// Bind speech to the caret at speech onset. Draft contents stay in the document.
function editorAction(id, text, autoSend, focusName, preferred, origin) {
  if (origin && location.origin !== origin) return "unfocused";
  if (text != null) {
    const capture = globalThis.irisCaret;
    if (capture?.id !== id) return "superseded capture";
    if (capture.reason) return capture.reason;
    if (
      capture.active !== document.activeElement ||
      capture.url !== location.href
    )
      return "focus or destination changed";
  }
  const active = document.activeElement;
  if (document.hidden || !document.hasFocus() || !active) return "unfocused";
  if (text == null && !focusName) {
    globalThis.irisKeys?.abort();
    const keys = new AbortController();
    globalThis.irisKeys = keys;
    const url = location.href;
    keys.valid = (token) =>
      token === id &&
      !keys.signal.aborted &&
      document.activeElement === active &&
      document.hasFocus() &&
      !document.hidden &&
      location.href === url &&
      !active.matches("iframe,object,embed");
    for (const event of [
      "blur",
      "focusin",
      "visibilitychange",
      "pointerdown",
      "keydown",
      "input",
      "pagehide",
    ])
      window.addEventListener(event, () => keys.abort(), {
        capture: true,
        signal: keys.signal,
      });
    setTimeout(() => keys.abort(), 90000);
  }
  if (globalThis.irisPage?.guide?.host.isConnected) return "guide";
  if (globalThis.irisPage?.hints) return "hints";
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
  // Structural hints only. Names, paths and editor contents stay out of storage.
  const shape = (node) =>
    JSON.stringify([
      node.localName,
      node.type || "",
      node.getAttribute("aria-multiline") === "true",
      ...[
        "main,[role=main]",
        "aside,[role=complementary]",
        "form,[role=form]",
        "section,[role=region]",
        "[role=group]",
        "nav",
        "header",
        "footer",
      ].map((selector) => !!node.closest(selector)),
    ]);
  const modal = [
    ...document.querySelectorAll(
      "dialog[open],[role=dialog],[aria-modal=true],[role=alertdialog]",
    ),
  ].findLast((node) =>
    node.checkVisibility({ visibilityProperty: true, opacityProperty: true }),
  );
  const reuse =
    preferred &&
    !active.matches("input,textarea,select,iframe,[role=textbox]") &&
    !active.isContentEditable;
  const indirect = background || reuse;
  const matchesDefault = () =>
    candidates().filter((node) => shape(node) === preferred);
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
  } else if (reuse) {
    const matches = matchesDefault();
    if (modal || matches.length !== 1 || !selection.isCollapsed)
      return "missing";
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
      (modal && !modal.contains(el)) ||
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
  if (!indirect && !field && !inside()) return "blocked";
  if (indirect && field && el.selectionStart !== el.selectionEnd)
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
  if (text == null && !focusName) {
    if (!globalThis.irisDraft?.continuing) globalThis.irisPending?.cancel();
    globalThis.irisCaret?.abort?.abort();
    const abort = new AbortController();
    globalThis.irisCaret = {
      id,
      el,
      active,
      url: location.href,
      preference:
        !indirect &&
        !modal &&
        candidates().filter((node) => shape(node) === shape(el)).length === 1
          ? shape(el)
          : null,
      initial: read(),
      caret,
      abort,
    };
    const clear = (event) => {
      abort.abort();
      if (globalThis.irisCaret?.id === id)
        globalThis.irisCaret = {
          id,
          reason: !event
            ? "expired capture"
            : event.type === "selectionchange"
              ? "selection changed"
              : /input/.test(event.type)
                ? "content changed"
                : "focus or interaction changed",
        };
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
    setTimeout(clear, 90000);
    return reuse ? "preferred" : background ? "sole" : "editable";
  }
  const old = globalThis.irisCaret;
  if (old.el !== el || old.active !== active || old.url !== location.href)
    return "focus or destination changed";
  if (old.initial !== read()) return "content changed";
  if (caret.some((v, i) => v !== old.caret[i])) return "selection changed";
  old.abort.abort();
  delete globalThis.irisCaret;
  if (indirect) {
    // Focus handlers can redirect focus, replace the editor or select existing text.
    el.focus({ preventScroll: true });
    const boxes = reuse ? matchesDefault() : candidates();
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
      return "focus or destination changed";
    if (field) {
      if (el.selectionStart !== el.selectionEnd) return "selection changed";
      el.setSelectionRange(el.value.length, el.value.length);
    } else {
      if (!inside() || !selection.isCollapsed) return "selection changed";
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
    !field && !el.textContent && !el.querySelector(":not(br,p,div,span)")
      ? ""
      : read();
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
  if (!document.execCommand("insertText", false, addition))
    return "insertion rejected";
  const end = before.length + addition.length;
  if (
    !collapsed ||
    location.href !== old.url ||
    document.activeElement !== el ||
    read() !==
      initial.slice(0, before.length) +
        addition +
        initial.slice(before.length) ||
    (!field && !owned)
  )
    return "unverified";
  if (background && !reuse) return "background";
  const armed = autoSend && owned;
  const unchangedCaret = field
    ? () => el.selectionStart === end && el.selectionEnd === end
    : (
        (node, offset) => () =>
          selection.isCollapsed &&
          selection.anchorNode === node &&
          selection.anchorOffset === offset
      )(selection.anchorNode, selection.anchorOffset);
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
        unchangedCaret() &&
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
      return (
        owned &&
        (action === "now" ||
          (action === "send" && elapsed >= 2000 && elapsed <= 3000)) &&
        !document.querySelector(
          "dialog[open],[aria-modal=true],[role=listbox]:not([hidden])",
        )
      );
    },
  };
  setTimeout(cancel, 120000);
  return armed ? "pending" : "draft";
}

async function finishDraft(target, action, active = () => true) {
  const verify = async () => {
    const [frame] = await chrome.scripting.executeScript({
      target: target.target,
      func: (id, action) => {
        const pending = globalThis.irisPending;
        return pending?.id === id && pending.finish(action);
      },
      args: [target.id, action],
    });
    return frame?.result === true && active();
  };
  try {
    if (action === "send" || action === "now")
      return await pressKey(target, "enter", verify);
    return await verify();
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
  const origin = new URL(tab.url).origin;
  const site = "editor:" + origin;
  const preferred = (await chrome.storage.local.get(site))[site] || null;
  const [frame] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: editorAction,
    args: [id, null, false, null, preferred, origin],
  });
  if (!frame?.result) return { mode: "unsupported" };
  return {
    id,
    site,
    preferred,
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
