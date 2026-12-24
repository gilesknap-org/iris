// All references, editor contents and consent previews stay in this document.
const editors =
  'textarea,input:not([type]),input:is([type=text],[type=search],[type=url],[type=email],[type=tel]),[contenteditable=true],[contenteditable=""],[contenteditable=plaintext-only]';
const panes =
  "main,aside,section,details,[role=main],[role=region],[role=complementary],[role=tabpanel]";
const controls =
  "button,a[href],input,select,summary,[role=button],[role=link],[role=menuitem],[role=treeitem],[role=tab],[role=checkbox],[role=option],[role=switch],[role=radio]";
const savedCarets = new WeakMap();
const marks = new Map();
let active,
  lastChange = performance.timeOrigin,
  revision = 0;

window.navigation?.addEventListener("currententrychange", (event) => {
  if (event.from.url !== location.href)
    chrome.runtime.sendMessage("pageLeft").catch(() => {});
});

function focusedElement() {
  let el = document.activeElement;
  while (el?.shadowRoot?.activeElement) el = el.shadowRoot.activeElement;
  return el;
}

function parentOf(el) {
  return el.parentElement || el.getRootNode().host;
}

function closestAcrossRoots(el, selector) {
  while (el) {
    const match = el.closest(selector);
    if (match) return match;
    el = el.getRootNode().host;
  }
}

// Walk open components in place, including when inspecting a host directly.
function* descendants(area) {
  if (area.shadowRoot && area !== panel && area !== share)
    yield* descendants(area.shadowRoot);
  for (const el of area.querySelectorAll("*")) {
    if (el === panel || el === share) continue;
    yield el;
    if (el.shadowRoot) yield* descendants(el.shadowRoot);
  }
}

function visible(el) {
  return (
    !!el?.isConnected &&
    el.checkVisibility({ visibilityProperty: true, opacityProperty: true }) &&
    el.getClientRects().length > 0 &&
    !closestAcrossRoots(el, "[hidden],[inert],[aria-hidden=true]") &&
    !closestAcrossRoots(
      el.getRootNode().host,
      editors + ",pre,select,[contenteditable]," + protectedFields,
    )
  );
}
function nameOf(el) {
  const ids = el.getAttribute("aria-labelledby")?.split(/\s+/) || [];
  return (
    ids
      .map((id) => el.getRootNode().getElementById(id)?.innerText)
      .join(" ")
      .trim() ||
    el.getAttribute("aria-label") ||
    el.labels?.[0]?.innerText ||
    el.getAttribute("placeholder") ||
    el.title ||
    (el.matches("input[type=image]") && el.alt) ||
    (el.matches("input:is([type=submit],[type=reset],[type=button])") &&
      el.value) ||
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
  // Inputs and textareas retain their own current selection across focus changes.
  if (!el.isContentEditable) return;
  const selection = document.getSelection();
  if (selection?.rangeCount && el.contains(selection.focusNode))
    savedCarets.set(el, {
      node: selection.focusNode,
      offset: selection.focusOffset,
      text: value(el),
    });
  else savedCarets.delete(el);
}
function changedFocus() {
  pendingKey = null;
  draft = null;
  lastChange = Date.now();
  revision++;
}
document.addEventListener(
  "focusout",
  (event) => {
    remember(event.composedPath()[0]);
    changedFocus();
  },
  true,
);
// Caret history alone cannot distinguish a composer from a file editor.
let confirmedMain, unresolvedEditor;
const usedPrimary = new WeakSet();
document.addEventListener(
  "focusin",
  (event) => {
    const target = event.composedPath()[0];
    changedFocus();
    unresolvedEditor = null;
    if (target.matches?.(editors) && primaryEditor(target))
      usedPrimary.add(target);
  },
  true,
);
document.addEventListener(
  "click",
  (event) => {
    if (event.isTrusted && unresolvedEditor?.contains(event.composedPath()[0]))
      unresolvedEditor = null;
  },
  true,
);
window.addEventListener("popstate", changedFocus);
window.addEventListener("hashchange", changedFocus);
window.addEventListener("blur", changedFocus);
window.addEventListener("pageshow", changedFocus);
document.addEventListener(
  "input",
  (event) => {
    const target = event.composedPath()[0];
    if (target === draft?.el) draft = null;
    if (
      pendingKey?.pressed &&
      target === pendingKey.el &&
      !event.inputType?.startsWith("history")
    )
      recordAddition(pendingKey);
    pendingKey = null;
    revision++;
  },
  true,
);
document.addEventListener(
  "keydown",
  (event) => {
    const pending = pendingKey;
    if (pending) {
      if (
        !event.isTrusted ||
        pending.released ||
        event.repeat ||
        event.composedPath()[0] !== pending.el ||
        Date.now() > pending.expires ||
        fieldText(pending.el) !== pending.before
      )
        pendingKey = null;
      else if (!pending.pressed) {
        pending.pressed = true;
        // Some editors apply a suggestion asynchronously without firing input.
        setTimeout(() => {
          if (pendingKey !== pending) return;
          recordAddition(pending);
          pendingKey = null;
        }, 150);
      }
    }
    if (event.key === "Enter") draft = null;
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
  const returning = focusedElement() !== el && el.isContentEditable;
  el.focus();
  if (focusedElement() !== el)
    return { note: "Could not focus that destination." };
  if (returning) {
    // A live DOM range can grow across blocks when the page redraws a draft.
    const saved = savedCarets.get(el);
    const selection = document.getSelection();
    if (
      saved &&
      el.contains(saved.node) &&
      saved.text === value(el) &&
      saved.offset <= (saved.node.length ?? saved.node.childNodes.length)
    )
      selection.collapse(saved.node, saved.offset);
    else selection.collapse(el, el.childNodes.length);
  }
  unresolvedEditor = null;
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
function editableFields(area) {
  return [...area.querySelectorAll(editors)].filter(
    (el) => visible(el) && !el.matches(":disabled,[readonly]"),
  );
}

function primaryEditor(el) {
  if (
    el.closest(
      "header,[role=banner],search,[role=search],[role=searchbox],input[type=search],aside,[role=complementary],details,dialog,[role=dialog]",
    )
  )
    return false;
  const pane = el.closest(panes);
  return !pane || !disclosure(pane);
}

// A named region alone can also be the main workspace. Look for an active
// view control bearing its name or heading before treating it as a panel.
function activePanelName(region) {
  if (!region?.matches("[role=region]")) return "";
  const name = nameOf(region);
  if (!name) return "";
  const heading = region.querySelector("h1,h2,h3,h4,h5,h6,[role=heading]");
  const title =
    heading?.parentElement.closest(panes) === region
      ? visibleText(heading, { name: true })
      : "";
  for (const button of document.querySelectorAll(
    "button[aria-pressed=true],[role=button][aria-pressed=true]",
  )) {
    if (!visible(button)) continue;
    const label = nameOf(button);
    if (
      label &&
      (label === title ||
        label === name ||
        (region.contains(button) && name.endsWith(": " + label)))
    )
      return label;
  }
  return "";
}

function mainCandidate(fields = editableFields(document)) {
  const eligible = fields.filter(primaryEditor);
  // Separate named regions may share the main landmark with the main editor.
  const outside = eligible.filter(
    (el) => !activePanelName(el.closest("[role=region]")),
  );
  // An active panel cannot stand in for a missing main editor.
  if (!outside.length) return null;
  const primary =
    outside.length === 1 &&
    outside[0].closest("main,[role=main]") &&
    (outside[0].isContentEditable || outside[0].matches("textarea"))
      ? outside
      : eligible;
  const candidates =
    primary.length === 1
      ? primary
      : primary.filter((el) => usedPrimary.has(el));
  const el = candidates.length === 1 ? candidates[0] : null;
  if (!el) return null;
  const pane = el.closest(panes);
  return {
    el,
    primary,
    url: location.href,
    parent: el.parentElement,
    pane,
    label: nameOf(el),
    context: pane ? nameOf(pane) : "",
  };
}

// The candidate and the competing fields must still be the ones shown.
function sameCandidate(a, b) {
  return (
    !!a &&
    !!b &&
    a.el === b.el &&
    a.url === b.url &&
    a.parent === b.parent &&
    a.pane === b.pane &&
    a.label === b.label &&
    a.context === b.context &&
    a.primary.length === b.primary.length &&
    a.primary.every((el, i) => el === b.primary[i])
  );
}

function requestMain(confirmed) {
  const candidate = active.main;
  if (active.el.matches(editors)) unresolvedEditor = active.el;
  confirmedMain = null;
  if (!sameCandidate(candidate, mainCandidate()))
    return {
      note: "No unique main editor. Choose an editor before dictating.",
    };
  const { el, primary } = candidate;
  if (primary.length > 1 && !confirmed) {
    const ring = { outline: "4px solid #ff9d00" };
    active.highlight = el.animate([ring, ring], {
      duration: 30000,
      fill: "both",
    });
    return {
      confirm: true,
      position: primary.indexOf(el) + 1,
      count: primary.length,
    };
  }
  const result = focusEditor(el);
  if (confirmed && focusedElement() === el) confirmedMain = candidate;
  return result;
}

function observe() {
  const ids = new Map();
  const rows = [],
    refs = [];
  function add(el, name, ops, kind = "control") {
    if (!name) return;
    let id = ids.get(el);
    if (id === undefined) {
      id = refs.push({ el, kind, label: nameOf(el) }) - 1;
      ids.set(el, id);
    }
    rows.push({ id, name, ops, field: el.matches(editors) });
  }
  const modal = document.querySelector(
    ":modal, [role=dialog][aria-modal=true]:not([hidden])",
  );
  const area = visible(modal) ? modal : document;
  const fields = editableFields(area);
  const paneButtons = new Set();

  const main = area === document ? mainCandidate(fields) : null;
  if (main) add(main.el, "main", ["main"]);
  for (const pane of area.querySelectorAll(panes)) {
    const button = disclosure(pane);
    const name = nameOf(pane) || (button && nameOf(button));
    if (!name) continue;
    if (button && nameOf(button) === name) paneButtons.add(button);
    add(
      pane,
      name,
      button || visible(pane) ? ["hide", "close", "toggle"] : ["hide", "close"],
      "pane",
    );
    if (!visible(pane)) continue;
    const inside = fields.filter((el) => pane.contains(el));
    const title = inside.length && activePanelName(pane);
    for (const field of inside) {
      if (name !== nameOf(field)) add(field, name, ["focus"]);
      if (title && title !== name) add(field, title, ["focus"]);
    }
  }
  for (const el of descendants(area)) {
    if (!el.matches(controls + "," + editors)) continue;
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
    const name = nameOf(el);
    add(el, name, ops);
    // A tooltip or accessible description can mask the short visible tab name.
    if (el.matches("[role=tab],[aria-pressed]") && !el.matches(editors)) {
      const text = visibleText(el, { name: true, omitStatus: true });
      if (text && text !== name) {
        add(
          el,
          text,
          ops.filter((op) => op !== "focus"),
        );
        refs[ids.get(el)].caption = text;
      }
    }
  }
  return { rows, refs, main, modal };
}
// Observe a single dispatched effect through a short asynchronous redraw.
async function settled(check, view, timeout = 192) {
  const deadline = performance.now() + timeout;
  while (active === view && performance.now() < deadline) {
    if (check()) return true;
    await new Promise((resolve) => setTimeout(resolve, 16));
  }
  return false;
}

function restoreAfterClose(view, control) {
  const { el, main } = view;
  if (
    active !== view ||
    !document.hasFocus() ||
    location.href !== view.url ||
    ![document.body, control, el].includes(focusedElement()) ||
    document.querySelector(":modal,[role=dialog][aria-modal=true]")
  )
    return;
  if (visible(el)) {
    if (
      el !== focusedElement() &&
      el.matches(editors) &&
      !el.matches(protectedFields + ",:disabled,[readonly]")
    )
      return focusEditor(el);
  } else if (
    main &&
    (main.primary.length === 1 || sameCandidate(main, confirmedMain)) &&
    sameCandidate(main, mainCandidate())
  )
    return focusEditor(main.el);
}

async function paneAction(pane, op) {
  const view = active;
  const toggle = disclosure(pane);
  const open = pane.matches("details") ? pane.open : visible(pane);
  if (!open && op !== "toggle") return { note: "Already hidden" };
  if (
    !toggle ||
    (!pane.matches("details") &&
      toggle.getAttribute("aria-expanded") !== String(open))
  )
    return { note: "No safe dismissal available." };
  const inside = open && pane.contains(document.activeElement);
  toggle.click();
  if (inside && view.main && !pane.contains(view.main.el)) {
    if (
      !(await settled(
        () => (pane.matches("details") ? !pane.open : !visible(pane)),
        view,
        1000,
      ))
    )
      return { note: "", status: "dispatched" };
  } else if (open && view.el.matches(editors))
    await new Promise((resolve) => setTimeout(resolve, 120));
  if (open && (inside || view.el.matches(editors))) {
    const result = restoreAfterClose(view, toggle);
    if (result) return result;
  }
  return { note: open ? "Hidden" : "Opened" };
}

// Keep only the uninterrupted run of Iris text in this document.
// Text offsets exclude rich-editor markup and placeholder line breaks.
let draft, pendingKey;
document.addEventListener(
  "keyup",
  () => {
    if (pendingKey?.pressed) pendingKey.released = true;
  },
  true,
);
document.addEventListener(
  "beforeinput",
  () => {
    if (pendingKey?.released) pendingKey = null;
  },
  true,
);
for (const type of ["pointerdown", "drop", "compositionstart"])
  document.addEventListener(
    type,
    () => {
      pendingKey = null;
    },
    true,
  );

function snapshot(el) {
  const before = fieldText(el);
  const prior =
    draft?.el === el && draft.url === location.href && draft.after === before
      ? draft
      : null;
  return { el, before, prior, url: location.href, start: insertionStart(el) };
}

// A pure insertion leaves both sides of the old caret intact.
function recordAddition({ el, url, before, prior, start }) {
  if (focusedElement() !== el || location.href !== url) return;
  const after = fieldText(el);
  const added = after.length - before.length;
  if (added <= 0) return;
  if (
    start == null ||
    after.slice(0, start) + after.slice(start + added) !== before
  ) {
    start = 0;
    while (start < before.length && before[start] === after[start]) start++;
    if (after.slice(start + added) !== before.slice(start)) return;
  }
  const continuing = prior && prior.start <= start && start <= prior.end;
  draft = {
    el,
    url,
    after,
    start: continuing ? prior.start : start,
    end: (continuing ? prior.end : start) + added,
  };
}

// Use the same offsets for text, caret position and removal. Chromium
// keeps a trailing placeholder BR after an actual soft line break.
function* textParts(root) {
  const nodes = document.createTreeWalker(
    root,
    NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT,
  );
  for (let node; (node = nodes.nextNode());) {
    if (node.nodeType === Node.TEXT_NODE) yield [node, node.data];
    else if (node.localName === "br") yield [node, "\n"];
  }
}
function richText(root) {
  let text = "";
  for (const [, part] of textParts(root)) text += part;
  return text;
}
function fieldText(el) {
  if (!el.isContentEditable) return el.value;
  const text = richText(el);
  let last = el;
  while (last.lastChild) last = last.lastChild;
  return last.localName === "br" ? text.slice(0, -1) : text;
}
function insertionStart(el) {
  if (!el.isContentEditable) return el.selectionStart;
  const selection = document.getSelection();
  if (!selection.rangeCount || !el.contains(selection.anchorNode)) return null;
  const prefix = document.createRange();
  prefix.selectNodeContents(el);
  const range = selection.getRangeAt(0);
  prefix.setEnd(range.startContainer, range.startOffset);
  return richText(prefix.cloneContents()).length;
}

function selectDraft(el, start, end) {
  const rangeStart = start,
    rangeEnd = end;
  if (!el.isContentEditable) {
    el.setSelectionRange(start, end);
    return true;
  }
  const range = document.createRange();
  for (const [node, part] of textParts(el)) {
    if (start >= 0 && start < part.length) {
      if (node.localName === "br") range.setStartBefore(node);
      else range.setStart(node, start);
    }
    if (end <= part.length) {
      if (node.localName === "br") range.setEndAfter(node);
      else range.setEnd(node, end);
      const contents = range.cloneContents();
      if (
        contents.querySelector("img,[contenteditable]") ||
        richText(contents) !== fieldText(el).slice(rangeStart, rangeEnd)
      )
        return false;
      const selection = document.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      return true;
    }
    start -= part.length;
    end -= part.length;
  }
  return false;
}

async function erase(el, all, confirmed) {
  const view = active;
  if (
    !visible(el) ||
    !el.matches(editors) ||
    el.matches(":disabled,[readonly]")
  )
    return { note: "Focus an editable field." };
  const text = fieldText(el);
  if (!text) return { note: "Field already empty." };
  let start = 0,
    end = text.length;
  if (all) {
    if (!confirmed) {
      view.clearText = text;
      view.clearRevision = revision;
      const ring = { outline: "4px solid #ff9d00" };
      view.highlight = el.animate([ring, ring], {
        duration: 30000,
        fill: "both",
      });
      return { confirm: true };
    }
    if (text !== view.clearText || revision !== view.clearRevision)
      return { note: "Field changed. Try again." };
  } else {
    if (draft?.el !== el || draft.url !== location.href || draft.after !== text)
      return { note: "No unchanged dictation here." };
    ({ start, end } = draft);
  }
  const expected = text.slice(0, start) + text.slice(end);
  if (el.isContentEditable && all)
    document.getSelection().selectAllChildren(el);
  else if (!el.isContentEditable && all) el.select();
  else if (!selectDraft(el, start, end))
    return { note: "Cannot isolate dictation." };
  if (focusedElement() !== el || !document.hasFocus() || fieldText(el) !== text)
    return {};
  draft = null;
  document.execCommand("delete");
  if (!(await settled(() => visible(el) && fieldText(el) === expected, view)))
    return { note: "Removal unverified. Check the field." };
  return {
    status: "changed",
    note: all ? "Field cleared." : "Dictation removed.",
  };
}

async function insert(el, text) {
  const view = active;
  if (
    !visible(el) ||
    !el.matches(editors) ||
    el.matches(":disabled,[readonly]")
  )
    return {};
  const before = value(el);
  const original = snapshot(el);
  draft = null;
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
  // Chromium execCommand skips beforeinput. A rich editor may cancel
  // the default and perform its own asynchronous insertion instead.
  const handled =
    el.isContentEditable &&
    !el.dispatchEvent(
      new InputEvent("beforeinput", {
        inputType: "insertText",
        data: text,
        bubbles: true,
        cancelable: true,
        composed: true,
      }),
    );
  if (
    !handled &&
    value(el) === before &&
    focusedElement() === el &&
    document.hasFocus()
  )
    document.execCommand("insertText", false, text);
  const baseline = revision;
  // Editors may own beforeinput, update later and never emit input.
  const verified = await settled(() => {
    const after = value(el);
    return expected !== undefined
      ? after === expected && after !== before
      : after !== before && after.includes(text);
  }, view);
  if (!verified || active !== view) return {};
  // Rich editors may also have received a manual edit while settling.
  const { before: old, start } = original;
  if (
    start != null &&
    fieldText(el) === old.slice(0, start) + text + old.slice(start)
  )
    recordAddition(original);
  view.inserted = { revision: baseline, after: value(el) };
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
  const selection = document.getSelection();
  const caret =
    el.isContentEditable && focusedElement() === el
      ? [
          selection.anchorNode,
          selection.anchorOffset,
          selection.focusNode,
          selection.focusOffset,
        ]
      : [];
  if (confirmed)
    return (
      active.preview?.isConnected &&
      active.approval === details &&
      active.caret?.length === caret.length &&
      caret.every((part, i) => part === active.caret[i]) &&
      active.subject === el
    );
  const { region, status, bounds } = describe(el);
  const context = [region, status, "at " + bounds.slice(0, 2).join(", ")]
    .filter(Boolean)
    .join(" · ");
  active.approval = details;
  active.caret = caret;
  active.subject = el;
  const ring = { outline: "4px solid #ff9d00" };
  active.highlight = el.animate([ring, ring], {
    duration: 30000,
    fill: "both",
  });
  const host = document.createElement("div");
  host.style.cssText =
    "all:initial;position:fixed;top:12px;right:12px;z-index:2147483647";
  const box = document.createElement("div");
  box.style.cssText =
    "background:#17273c;color:white;padding:14px;max-width:400px;max-height:50vh;overflow:auto;white-space:pre-wrap;font:16px system-ui";
  box.textContent =
    "Confirm " +
    action +
    " on " +
    (nameOf(el) || el.tagName) +
    "\n" +
    context +
    "\n" +
    JSON.parse(details)
      .at(-1)
      .map(([name, text]) => name + " " + text)
      .join("\n");
  messageCard(host.attachShadow({ mode: "closed" }), box, false, true);
  document.documentElement.append(host);
  active.previewBox = box;
  active.preview = host;
  return false;
}
function keyCheck(el, msg) {
  if (el.matches("input[type=password],iframe") || !visible(el)) return {};
  if (el.isContentEditable && !el.contains(document.getSelection()?.anchorNode))
    return {};
  const sending = ["send", "auto"].includes(msg.mode);
  if (sending) {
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
  if (sending) draft = null;
  const expires = Date.now() + 250;
  pendingKey =
    !sending && el.matches(editors) && !closestAcrossRoots(el, protectedFields)
      ? { ...snapshot(el), expires }
      : null;
  return { expires };
}
function handle(msg) {
  const el = focusedElement();
  if (msg.op === "site") return location.origin;
  if (msg.op === "clear") {
    if (msg.token === active?.token) {
      if (!pendingKey?.pressed) pendingKey = null;
      dismissNotice();
      active.release?.();
      active.preview?.remove();
      active.highlight?.cancel();
      if (
        active.temporary === el &&
        active.el !== el &&
        active.url === location.href &&
        document.hasFocus() &&
        active.el.matches(editors) &&
        visible(active.el) &&
        !active.el.matches(protectedFields + ",:disabled,[readonly]")
      )
        focusEditor(active.el);
      active = null;
    }
    return;
  }
  if (msg.op === "mark") {
    if (!document.hasFocus() || lastChange > msg.started) return {};
    marks.set(msg.token, { el, url: location.href });
    if (marks.size > 128) marks.delete(marks.keys().next().value);
    return { ok: true };
  }
  if (msg.op === "capture") {
    const marked = marks.get(msg.token);
    marks.delete(msg.token);
    if (
      !marked ||
      marked.el !== el ||
      marked.url !== location.href ||
      !document.hasFocus() ||
      lastChange > msg.started
    )
      return {};
    dismissNotice();
    if (
      msg.scroll === "ordinary" &&
      answerBox?.scrollHeight > answerBox?.clientHeight
    )
      noticeBox = answerBox;
    active = {
      ...observe(),
      unsupported: new WeakSet(),
      token: msg.token,
      el,
      started: msg.started,
      modelURL: location.href,
      modelFocus: el,
      modelRevision: revision,
      url: location.href,
    };
    active.modelModal = active.modal;
    return {
      regions: msg.scroll ? scrollRegions() : undefined,
      scope: location.origin,
      rows: active.rows,
      private: protectedFocus(),
    };
  }
  if (!active || active.token !== msg.token) return {};
  if (["learn", "finish", "interpret", "replay"].includes(msg.op)) {
    if (!document.hasFocus() || protectedFocus()) return {};
    if (msg.op === "replay") return replay(msg);
    if (msg.op === "learn") return beginLesson(msg);
    if (lesson?.id !== msg.lesson) return {};
    lesson.finished = true;
    lesson.box.textContent = msg.text || "Interpreting recorded steps…";
    return msg.op === "interpret" ? { ok: true } : { steps: lesson.steps };
  }
  if (msg.op === "dialogScroll") {
    scrollBox(active.previewBox || noticeBox, msg.direction);
    return {};
  }
  if (msg.op === "dismiss") {
    dismissNotice();
    return { ok: true };
  }
  const model =
    msg.model ||
    ["notice", "cloudCheck", "observe", "validate", "modelAct"].includes(
      msg.op,
    );
  const modal = document.querySelector(
    ":modal, [role=dialog][aria-modal=true]:not([hidden])",
  );
  if (
    model &&
    (!document.hasFocus() ||
      protectedFocus() ||
      active.modelURL !== location.href ||
      active.modelModal !== modal)
  )
    return {};
  if (msg.op === "mask" && msg.view === active.view) return maskPlan();
  if (msg.op === "shared" && msg.view === active.view) return indicateShare();
  if (msg.op === "notice") return showNotice(msg);
  if (msg.op === "cloudCheck") return { ok: true };
  if (msg.op === "observe") {
    active.observedFocus = el;
    active.observedRevision = revision;
    return modelView(msg);
  }
  if (!document.hasFocus()) return {};
  if (model) {
    if (
      msg.op === "key" &&
      (active.modelFocus !== el || active.modelRevision !== revision)
    )
      return {};
    if (
      msg.op === "modelAct" &&
      msg.operation === "type" &&
      (active.observedFocus !== el || active.observedRevision !== revision)
    )
      return {};
  } else if (
    active.el !== el ||
    lastChange > active.started ||
    active.url !== location.href ||
    modal !== active.modal
  )
    return {};
  if (
    visible(modal) &&
    !modal.contains(document.activeElement) &&
    ["insert", "key", "cancel", "clear_field"].includes(msg.op)
  )
    return {};
  if (msg.op === "validate") {
    active.choice = msg.id;
    return { ok: !!lookup(msg.id) };
  }
  if (msg.op === "modelAct") {
    const view = active;
    return modelAct(msg).then((result) => {
      if (
        active === view &&
        ["changed", "dispatched"].includes(result.status)
      ) {
        const nextModal = document.querySelector(
          ":modal, [role=dialog][aria-modal=true]:not([hidden])",
        );
        // A dispatched click permits another observation, not reuse of
        // controls or implicit keystrokes from the preceding view.
        if (view.modelURL !== location.href || view.modelModal !== nextModal) {
          view.handles.clear();
          view.modelFocus = null;
          view.modelURL = location.href;
          view.modelModal = nextModal;
        }
        if (msg.operation === "focus" || msg.operation === "type") {
          view.modelFocus = focusedElement();
          view.modelRevision = revision;
        }
        view.highlight?.cancel();
        view.preview?.remove();
      }
      return result;
    });
  }
  if (msg.op === "scroll") {
    const box = active.regions[msg.target];
    return scrollBox(box, msg.direction, msg.size);
  }
  if (msg.op === "check") return { ok: true };
  if (msg.op === "main") return requestMain(msg.confirmed);
  if (
    el === unresolvedEditor &&
    (["insert", "cancel", "clear_field"].includes(msg.op) ||
      msg.key === "Enter")
  )
    return { note: "Choose an editor first." };
  if (msg.op === "cancel" || msg.op === "clear_field")
    return erase(el, msg.op === "clear_field", msg.confirmed);
  if (msg.op === "insert") return insert(el, msg.text);
  if (msg.op === "key") return keyCheck(el, msg);
  const ref = active.refs[msg.target];
  if (!ref || !ref.el.isConnected || nameOf(ref.el) !== ref.label) return {};
  const target = ref.el;
  if (
    ref.caption &&
    visibleText(target, { name: true, omitStatus: true }) !== ref.caption
  )
    return {};
  if (ref.kind === "pane" && ["hide", "close", "toggle"].includes(msg.op))
    return paneAction(target, msg.op);
  if (!visible(target) || target.matches(":disabled,[aria-disabled=true]"))
    return {};
  if (msg.op === "focus") return focusEditor(target);
  if (
    msg.op === "select" &&
    (target.checked || target.getAttribute("aria-selected") === "true")
  )
    return { note: "Already selected" };
  const ordinary =
    msg.op === "click"
      ? !formAction(target)
      : ordinaryClick(target) ||
        (msg.op === "toggle" && panelToggle(target, ref.label));
  if ((msg.confirmed || !ordinary) && !consent(target, msg.op, msg.confirmed))
    return msg.confirmed ? {} : { confirm: true };
  target.click();
  return { note: "Click issued. Check the result." };
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (["off", "lost", "starting"].includes(msg.state)) confirmedMain = null;
  if (msg.state && lesson && msg.lesson !== lesson.id) discardLesson();
  if (!msg.op) return;
  const result = handle(msg);
  if (result instanceof Promise) {
    result.then(reply, () => reply({}));
    return true;
  }
  reply(result);
});

function formAction(target) {
  // A component's inner button can submit the form around its host.
  return (
    ["submit", "reset", "image"].includes(target.type) &&
    (target.form || closestAcrossRoots(target, "form"))
  );
}

// Pressed state alone can also represent a consequential setting.
function panelToggle(target, label) {
  return (
    target.matches(
      ":is(button,[role=button]):is([aria-pressed=true],[aria-pressed=false])",
    ) &&
    !target.matches("a[href]") &&
    !formAction(target) &&
    /^(?:toggle\s+)?(?:(?:left|right|top|bottom|side)\s+)?(?:panel|pane|sidebar|drawer)$/i.test(
      label,
    )
  );
}

function ordinaryClick(target) {
  return target.matches("a[href]")
    ? !target.matches("[role=button],[onclick],[download]") &&
        !["", "#"].includes(target.getAttribute("href").trim()) &&
        ["http:", "https:"].includes(target.protocol)
    : target.matches(
        "summary,[role=tab],[role=option],[aria-haspopup]:not([aria-haspopup=false]),[aria-expanded],input[type=radio]",
      ) && !formAction(target);
}
