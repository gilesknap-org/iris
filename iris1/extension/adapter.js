// All references, editor contents and consent previews stay in this document.
const editors =
  'textarea,input:not([type]),input:is([type=text],[type=search],[type=url],[type=email],[type=tel]),[contenteditable=true],[contenteditable=""],[contenteditable=plaintext-only]';
const panes =
  "main,aside,section,details,[role=main],[role=region],[role=complementary],[role=tabpanel]";
const controls =
  "button,a[href],input,select,summary,[role=button],[role=link],[role=tab],[role=checkbox],[role=option],[role=switch],[role=radio],[tabindex]";
const historyOfFocus = new Map();
let active,
  marked,
  lastChange = performance.timeOrigin,
  revision = 0;

function visible(el) {
  return (
    !!el?.isConnected &&
    el.checkVisibility({ visibilityProperty: true, opacityProperty: true }) &&
    el.getClientRects().length > 0 &&
    !el.closest("[hidden],[inert],[aria-hidden=true]")
  );
}
function nameOf(el) {
  const ids = el.getAttribute("aria-labelledby")?.split(/\s+/) || [];
  return (
    ids
      .map((id) => document.getElementById(id)?.innerText)
      .join(" ")
      .trim() ||
    el.getAttribute("aria-label") ||
    el.labels?.[0]?.innerText ||
    el.getAttribute("placeholder") ||
    el.title ||
    (el.matches("input:is([type=submit],[type=button])") && el.value) ||
    (el.matches("details")
      ? el.querySelector("summary")?.innerText
      : el.matches(panes + "," + editors)
        ? ""
        : el.innerText) ||
    ""
  )
    .trim()
    .slice(0, 300);
}
function value(el) {
  return el.isContentEditable ? el.innerText : el.value;
}
function remember(el) {
  if (!el.matches?.(editors)) return;
  historyOfFocus.delete(el);
  historyOfFocus.set(
    el,
    el.isContentEditable
      ? document.getSelection()?.rangeCount
        ? document.getSelection().getRangeAt(0).cloneRange()
        : null
      : [el.selectionStart, el.selectionEnd],
  );
  if (historyOfFocus.size > 20)
    historyOfFocus.delete(historyOfFocus.keys().next().value);
}
function changedFocus() {
  lastChange = Date.now();
  revision++;
}
document.addEventListener(
  "focusout",
  (event) => {
    remember(event.target);
    changedFocus();
  },
  true,
);
document.addEventListener("focusin", changedFocus, true);
window.addEventListener("popstate", changedFocus);
window.addEventListener("hashchange", changedFocus);
window.addEventListener("blur", changedFocus);
window.addEventListener("pageshow", changedFocus);
document.addEventListener("input", () => revision++, true);
document.addEventListener(
  "keydown",
  (event) => {
    if (event.key === "Escape") revision++;
  },
  true,
);

function highlight(el) {
  el.animate(
    [{ outline: "4px solid #ff9d00" }, { outline: "4px solid transparent" }],
    { duration: 1400 },
  );
}
function focusEditor(el) {
  const saved = historyOfFocus.get(el);
  el.focus();
  if (document.activeElement !== el)
    return { note: "Could not focus that destination." };
  if (saved instanceof Range && el.contains(saved.commonAncestorContainer)) {
    const selection = document.getSelection();
    selection.removeAllRanges();
    selection.addRange(saved);
  } else if (Array.isArray(saved) && saved[0] != null)
    el.setSelectionRange(...saved);
  highlight(el);
  return { note: "Focused" };
}
function disclosure(pane) {
  if (pane.matches("details")) return pane.querySelector(":scope > summary");
  if (!pane.id) return;
  const buttons = [
    ...document.querySelectorAll(
      "button[aria-expanded][aria-controls],[role=button][aria-expanded][aria-controls]",
    ),
  ].filter(
    (el) =>
      el.getAttribute("aria-controls") === pane.id &&
      visible(el) &&
      !el.disabled &&
      !el.matches("a[href],[aria-haspopup]") &&
      !(el.form && ["submit", "reset"].includes(el.type)),
  );
  if (buttons.length === 1) return buttons[0];
}
function observe() {
  const rows = [],
    refs = [];
  function add(el, name, ops, kind = "control") {
    if (!name) return;
    const id = refs.length;
    refs.push({ el, kind, label: nameOf(el) });
    rows.push({ id, name, ops, field: el.matches(editors) });
  }
  const modal = document.querySelector(
    ":modal, [role=dialog][aria-modal=true]:not([hidden])",
  );
  const area = visible(modal) ? modal : document;
  const fields = [...area.querySelectorAll(editors)].filter(
    (el) => visible(el) && !el.matches(":disabled,[readonly]"),
  );
  const paneButtons = new Set();
  const previous = [...historyOfFocus.keys()].reverse();
  const outside = fields.filter((el) => {
    const pane = el.closest(panes);
    return (
      !el.closest("aside,[role=complementary],details") &&
      !(pane && disclosure(pane))
    );
  });
  const landmark = outside.filter((el) => el.closest("main,[role=main]"));
  const primary = landmark.length ? landmark : outside;
  const main =
    previous.find((el) => primary.includes(el)) ||
    (primary.length === 1 ? primary[0] : null);
  if (main && area === document) add(main, "main", ["main"]);
  for (const pane of area.querySelectorAll(panes)) {
    const button = disclosure(pane);
    const name = nameOf(pane) || (button && nameOf(button));
    if (!name) continue;
    if (button && nameOf(button) === name) paneButtons.add(button);
    if (button || visible(pane))
      add(pane, name, ["hide", "close", "toggle"], "pane");
    if (!visible(pane)) continue;
    const inside = fields.filter((el) => pane.contains(el));
    const preferred = previous.find((el) => inside.includes(el));
    for (const field of preferred ? [preferred] : inside) {
      if (name !== nameOf(field)) add(field, name, ["focus"]);
    }
  }
  for (const el of area.querySelectorAll(controls + "," + editors)) {
    if (
      !visible(el) ||
      el.matches(":disabled,[aria-disabled=true],input[type=password]")
    )
      continue;
    const ops = ["focus", "click"];
    if (
      el.matches(
        "option,[role=option],[role=tab],[role=radio],input[type=radio]",
      )
    )
      ops.push("select");
    if (
      !paneButtons.has(el) &&
      !el.matches("[aria-haspopup]:not([aria-haspopup=false])") &&
      el.matches(
        "summary,[aria-expanded],[aria-pressed],[role=switch],[role=checkbox],input[type=checkbox]",
      )
    )
      ops.push("toggle");
    add(el, nameOf(el), ops);
  }
  return { rows, refs, main, modal };
}
function paneAction(pane, op) {
  const toggle = disclosure(pane);
  const open = pane.matches("details") ? pane.open : visible(pane);
  if (!open && op !== "toggle") return { note: "Already hidden" };
  if (
    !toggle ||
    (!pane.matches("details") &&
      toggle.getAttribute("aria-expanded") !== String(open))
  )
    return { note: "No safe dismissal available." };
  const restore =
    open &&
    pane.contains(document.activeElement) &&
    active.main &&
    !pane.contains(active.main);
  toggle.click();
  const now = pane.matches("details") ? pane.open : visible(pane);
  if (now === open) return { note: "Pane change unverified." };
  if (restore && visible(active.main) && !document.querySelector(":modal"))
    return focusEditor(active.main);
  return { note: now ? "Opened" : "Hidden" };
}

function insert(el, text) {
  if (
    !visible(el) ||
    !el.matches(editors) ||
    el.matches(":disabled,[readonly]")
  )
    return {};
  const before = value(el);
  let expected;
  if (!el.isContentEditable && el.selectionStart != null)
    expected =
      before.slice(0, el.selectionStart) + text + before.slice(el.selectionEnd);
  if (el.isContentEditable && !el.contains(document.getSelection()?.anchorNode))
    return {};
  if (
    !el.isContentEditable &&
    el.maxLength >= 0 &&
    expected?.length > el.maxLength
  )
    return {};
  const previousRevision = revision;
  const ok = document.execCommand("insertText", false, text);
  const after = value(el);
  if (
    !ok ||
    revision === previousRevision ||
    (expected !== undefined
      ? after !== expected
      : !after.includes(text) || before === after)
  )
    return {};
  active.inserted = { revision, after };
  return { inserted: true };
}

function preview(el, action) {
  const form = el.form || el.closest("form");
  const fields = form ? [...form.elements] : [el];
  if (el.isContentEditable && !fields.includes(el)) fields.push(el);
  const payload = fields
    .filter(
      (field) =>
        visible(field) &&
        field.matches(
          editors + ",select,input[type=checkbox],input[type=radio]",
        ),
    )
    .map((field) => [
      nameOf(field) || field.name || field.tagName,
      field.matches("[type=checkbox],[type=radio]")
        ? field.checked
        : value(field),
    ]);
  return JSON.stringify([
    action,
    nameOf(el) || el.tagName,
    el.type,
    el.href,
    form?.action,
    el.getAttribute("formaction"),
    el.getAttribute("aria-pressed"),
    el.checked,
    el.selectionStart,
    el.selectionEnd,
    payload,
  ]);
}
function consent(el, action, confirmed) {
  const details = preview(el, action);
  if (confirmed)
    return (
      active.preview?.isConnected &&
      active.approval === details &&
      active.subject === el
    );
  active.approval = details;
  active.subject = el;
  highlight(el);
  const host = document.createElement("div");
  host.style.cssText =
    "all:initial;position:fixed;top:120px;right:12px;z-index:2147483647";
  const box = document.createElement("div");
  box.style.cssText =
    "background:#17273c;color:white;padding:14px;max-width:400px;max-height:50vh;overflow:auto;white-space:pre-wrap;font:16px system-ui";
  box.textContent =
    "Confirm " +
    action +
    " on " +
    (nameOf(el) || el.tagName) +
    "\n" +
    JSON.parse(details)
      .at(-1)
      .map(([name, text]) => name + " " + text)
      .join("\n");
  host.attachShadow({ mode: "closed" }).append(box);
  document.documentElement.append(host);
  active.preview = host;
  return false;
}
function keyCheck(el, msg) {
  if (el.matches("input[type=password],iframe") || !visible(el)) return {};
  if (el.isContentEditable && !el.contains(document.getSelection()?.anchorNode))
    return {};
  if (["send", "auto"].includes(msg.mode)) {
    if (
      !el.matches(editors) ||
      !value(el)?.trim() ||
      el.matches("[readonly],:disabled")
    )
      return {};
    if (
      msg.mode === "auto" &&
      (revision !== active.inserted?.revision ||
        value(el) !== active.inserted.after)
    )
      return { note: "Auto-send cancelled" };
  } else if (msg.review) {
    if (!consent(el, "Press " + msg.key, msg.confirmed))
      return msg.confirmed ? {} : { confirm: true };
  }
  active.before = value(el);
  return { expires: Date.now() + 250 };
}
function handle(msg) {
  const el = document.activeElement;
  if (msg.op === "clear") {
    if (msg.token === active?.token) {
      active.preview?.remove();
      active = null;
    }
    return;
  }
  if (msg.op === "mark") {
    if (!document.hasFocus() || lastChange > msg.started) return {};
    marked = { el, token: msg.token, url: location.href };
    return { ok: true };
  }
  if (msg.op === "capture") {
    if (
      marked?.token !== msg.token ||
      marked.el !== el ||
      marked.url !== location.href ||
      !document.hasFocus() ||
      lastChange > msg.started
    )
      return {};
    active = {
      ...observe(),
      token: msg.token,
      el,
      started: msg.started,
      url: location.href,
    };
    return { scope: location.origin, rows: active.rows };
  }
  if (!active || active.token !== msg.token) return {};
  if (msg.op === "effect")
    return {
      note:
        el !== active.el || value(el) !== active.before
          ? "Key effect observed"
          : "Key sent. Effect unverified.",
    };
  if (
    !document.hasFocus() ||
    active.el !== el ||
    lastChange > active.started ||
    active.url !== location.href
  )
    return {};
  if (
    document.querySelector(
      ":modal, [role=dialog][aria-modal=true]:not([hidden])",
    ) !== active.modal
  )
    return {};
  if (
    visible(active.modal) &&
    !active.modal.contains(el) &&
    ["insert", "key"].includes(msg.op)
  )
    return {};
  if (msg.op === "check") return { ok: true };
  if (msg.op === "insert") return insert(el, msg.text);
  if (msg.op === "key") return keyCheck(el, msg);
  const ref = active.refs[msg.target];
  if (!ref || !ref.el.isConnected || nameOf(ref.el) !== ref.label) return {};
  const target = ref.el;
  if (ref.kind === "pane") return paneAction(target, msg.op);
  if (!visible(target) || target.matches(":disabled,[aria-disabled=true]"))
    return {};
  if (msg.op === "focus") return focusEditor(target);
  if (
    msg.op === "select" &&
    (target.checked || target.getAttribute("aria-selected") === "true")
  )
    return { note: "Already selected" };
  const ordinary =
    ((target.matches("a[href]") &&
      ["http:", "https:"].includes(target.protocol)) ||
      target.matches(
        "summary,[role=tab],[role=option],[aria-haspopup]:not([aria-haspopup=false]),[aria-expanded],input[type=radio]",
      )) &&
    !(target.form && ["submit", "reset"].includes(target.type));
  if ((msg.confirmed || !ordinary) && !consent(target, msg.op, msg.confirmed))
    return msg.confirmed ? {} : { confirm: true };
  target.click();
  return { note: "Click issued. Check the result." };
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.op) reply(handle(msg));
});
