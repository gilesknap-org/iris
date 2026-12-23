// A fresh observation invalidates the previous handles. No editor values,
// element IDs, attributes containing URLs, or page scripts leave this adapter.
let serial = 0,
  notice;
const protectedFields =
  'iframe,input[type=password],[autocomplete*="password" i],[autocomplete*="one-time-code" i],[autocomplete*="cc-" i]';
function protectedFocus() {
  return (
    document.activeElement.matches(protectedFields) ||
    chrome.extension.inIncognitoContext
  );
}
function dismissNotice() {
  notice?.remove();
  notice = null;
}
// Out-of-flow boxes escape overflow between them and their containing block.
function clipParent(node) {
  if (node.nodeType === Node.TEXT_NODE) return node.parentElement;
  const position = getComputedStyle(node).position;
  if (position === "absolute") return node.offsetParent;
  if (position !== "fixed") return node.parentElement;
  if (node.matches(":modal,:popover-open")) return null;
  for (let p = node.parentElement; p; p = p.parentElement) {
    const css = getComputedStyle(p);
    if (
      css.transform !== "none" ||
      css.filter !== "none" ||
      css.perspective !== "none" ||
      /layout|paint|content|strict/.test(css.contain) ||
      css.willChange.includes("transform")
    )
      return p;
  }
  return null;
}

function clipBox(node) {
  const box = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
  const root = document.documentElement;
  for (let p = clipParent(node); p && p !== root; p = clipParent(p)) {
    // With visible root overflow the body overflow applies to the viewport.
    if (p === document.body && getComputedStyle(root).overflow === "visible")
      break;
    const style = getComputedStyle(p);
    if (
      style.overflow === "visible" ||
      style.display === "inline" ||
      style.display === "contents"
    )
      continue;
    const bounds = p.getBoundingClientRect();
    const left = bounds.left + p.clientLeft,
      top = bounds.top + p.clientTop;
    if (style.overflowX !== "visible") {
      box.left = Math.max(box.left, left);
      box.right = Math.min(box.right, left + p.clientWidth);
    }
    if (style.overflowY !== "visible") {
      box.top = Math.max(box.top, top);
      box.bottom = Math.min(box.bottom, top + p.clientHeight);
    }
  }
  return box;
}

function intersects(rect, box) {
  return (
    Math.min(rect.right, box.right) > Math.max(rect.left, box.left) &&
    Math.min(rect.bottom, box.bottom) > Math.max(rect.top, box.top)
  );
}
function inView(el) {
  const rect = el.getBoundingClientRect();
  return (
    rect.bottom > 0 &&
    rect.right > 0 &&
    rect.top < innerHeight &&
    rect.left < innerWidth &&
    intersects(rect, clipBox(el))
  );
}

// Bisect only partially clipped runs. Skip entire invisible prefixes before
// applying the label budget, even for a single large wrapped text node.
function clippedText(node, range, limit) {
  const box = clipBox(node);
  let text = "";
  function visit(start, end) {
    if (start >= end || text.length >= limit) return;
    range.setStart(node, start);
    range.setEnd(node, end);
    const rect = range.getBoundingClientRect();
    if (!intersects(rect, box)) return;
    if (
      end - start === 1 ||
      (rect.top >= box.top &&
        rect.bottom <= box.bottom &&
        rect.left >= box.left &&
        rect.right <= box.right)
    ) {
      text += node.substringData(
        start,
        Math.min(end - start, limit - text.length),
      );
      return;
    }
    const middle = Math.floor((start + end) / 2);
    visit(start, middle);
    visit(middle, end);
  }
  visit(0, node.length);
  return text;
}
// innerText can include aria-hidden descendants or an embedded rich draft.
// A visible control can have a one-pixel label or an ellipsized name.
// Only page content needs character-level clipping.
function visibleText(
  el,
  { name = false, omitStatus = false, item = false } = {},
) {
  if (
    !visible(el) ||
    el.closest(editors + ",input,select,pre,[contenteditable]")
  )
    return "";
  const range = name ? null : document.createRange();
  // An item's own text can identify it. Nested lists and action buttons
  // belong to separate targets and must not become part of that identity.
  const walker = document.createTreeWalker(
    el,
    NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT,
    (node) => {
      if (node.nodeType === Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
      if (
        item &&
        node.matches(
          contexts +
            ",ol,ul,table,[role=list],[role=grid],button,[role=button],pre," +
            editors,
        )
      )
        return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_SKIP;
    },
  );
  let text = "";
  for (
    let node = walker.nextNode();
    node && text.length < 300;
    node = walker.nextNode()
  ) {
    const parent = node.parentElement;
    const live = omitStatus && parent.closest("[role=status],time,[aria-live]");
    if (live && live !== el && el.contains(live)) continue;
    if (
      visible(parent) &&
      !parent.closest(editors + ",input,select,pre,[contenteditable]")
    ) {
      const part = (
        name ? node.data : clippedText(node, range, 300 - text.length)
      ).trim();
      if (part) text += " " + part;
    }
  }
  return text.trim().slice(0, 300);
}
const items = "li,[role=listitem],tr,[role=row],article,[role=article]";
const contexts = items + ",[role=group]," + panes;
function modelName(el, container = false) {
  if (el.closest("pre")) return "";
  const omitStatus = ordinaryClick(el) || el.matches(contexts);
  const nameOfLabel = (label) => visibleText(label, { name: true, omitStatus });
  const ids = el.getAttribute("aria-labelledby")?.split(/\s+/) || [];
  const label =
    ids
      .map((id) => nameOfLabel(document.getElementById(id)))
      .join(" ")
      .trim() ||
    el.getAttribute("aria-label") ||
    nameOfLabel(el.labels?.[0]) ||
    el.getAttribute("placeholder") ||
    el.title;
  if (label) return label.slice(0, 300);
  if (el.matches(editors)) return "Editor";
  const headings = "h1,h2,h3,h4,h5,h6,[role=heading],summary";
  if (el.matches(panes + ",article,[role=article],nav,[role=group]")) {
    const heading = el.querySelector(headings);
    if (
      heading &&
      inView(heading) &&
      heading.parentElement.closest(contexts + ",nav") === el
    )
      return nameOfLabel(heading);
    if (!el.matches(items)) return "";
  }
  if (el.matches(controls + "," + headings))
    return (
      nameOfLabel(el) || (omitStatus ? visibleText(el, { name: true }) : "")
    );
  return container
    ? ""
    : visibleText(el, { omitStatus, item: el.matches(items) });
}
function destination(el) {
  const id = el.getAttribute("aria-controls");
  return id ? document.getElementById(id) : null;
}
function stateOf(el) {
  if (el.matches("input[type=checkbox],input[type=radio]")) return el.checked;
  if (el.matches("summary")) return el.parentElement.open;
  const dest = destination(el);
  if (dest && el.hasAttribute("aria-expanded")) return visible(dest);
  if (dest && el.hasAttribute("aria-selected"))
    return visible(dest) && el.getAttribute("aria-selected") === "true";
  for (const attr of [
    "aria-expanded",
    "aria-checked",
    "aria-selected",
    "aria-pressed",
  ])
    if (el.hasAttribute(attr)) return el.getAttribute(attr) === "true";
  return null;
}
// Collect one level at a time. Discard a level shared with another matching
// action. Unstructured sibling text stays in the local preview and checks.
function neighbors(parent, branch, label) {
  const local = [],
    shared = [];
  const range = document.createRange();
  let remaining = 64;
  let afterAction = false;
  const skip =
    editors +
    ",input,select,pre,[contenteditable],[role=status],time,ul,ol,table,[role=list],[role=grid],svg";
  function visit(node) {
    if (node === branch) {
      afterAction = true;
      return;
    }
    if (node.nodeType === Node.TEXT_NODE) {
      const owner = node.parentElement;
      if (!node.data.trim() || !visible(owner)) return;
      // Unlabelled trailing text is often progress. Keep leading item text
      // and explicit names on either side verbatim, including digits and times.
      if (
        afterAction &&
        !owner.closest("label,th,[role=rowheader],[aria-live]")
      )
        return;
      const text = clippedText(node, range, 300).trim();
      if (!text) return;
      local.push(text);
      if (
        owner.closest(
          "p,th,td,li,[role=listitem],[role=cell],h1,h2,h3,h4,h5,h6,[role=heading],[role=group],[aria-live]",
        )
      )
        shared.push(text);
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE || node.matches(skip)) return;
    if (node.matches(controls + ",img[alt],h1,h2,h3,h4,h5,h6,[role=heading]")) {
      if (!visible(node) || !inView(node)) return;
      const name = node.matches("img")
        ? node.alt.slice(0, 300)
        : modelName(node);
      if (name === label && node.matches(controls)) return false;
      if (name) {
        local.push(name);
        shared.push(name);
      }
      return;
    }
    return children(node);
  }
  function children(node) {
    for (const child of node.childNodes) {
      if (--remaining < 0) break;
      if (visit(child) === false) return false;
    }
    return true;
  }
  return children(parent) ? { local, shared } : null;
}

function describe(el, ancestorNames) {
  const role = el.getAttribute("role") || el.localName;
  const label = modelName(el);
  const local = [],
    shared = [];
  const review =
    el.matches(controls) && !el.matches(editors) && !ordinaryClick(el);
  let status = el.querySelector("[role=status],time,[aria-live]");
  for (
    let branch = el;
    branch.parentElement && branch.parentElement !== document.body;
    branch = branch.parentElement
  ) {
    const parent = branch.parentElement;
    const landmark = parent.matches(
      "main,[role=main],aside,[role=complementary],nav",
    );
    const semantic = parent.matches(contexts);
    if (!semantic && !parent.matches("div,td,[role=cell],footer,header"))
      continue;
    // For reviewed actions the sibling walk supplies item text. Reading
    // it again as the container name would put ticking values back in.
    const name = !semantic
      ? ""
      : review
        ? modelName(parent, true)
        : (ancestorNames?.get(parent) ?? modelName(parent));
    if (semantic && !review) ancestorNames?.set(parent, name);
    if (review && !landmark) {
      const level = neighbors(parent, branch, label);
      if (!level) break;
      local.unshift(...level.local);
      shared.unshift(...level.shared);
    }
    if (name && name !== label) {
      local.unshift(name);
      shared.unshift(name);
    }
    if (landmark) break;
    if (!status && (semantic || parent === el.parentElement))
      status = parent.querySelector("[role=status]");
    if (
      parent.matches(items + ",section,[role=region]") &&
      local.length &&
      !parent.parentElement?.closest(items)
    )
      break;
  }
  const region = [...new Set(shared)].join(" · ");
  const identity = [...new Set(local)].join(" · ");
  const state = stateOf(el);
  const operations = [];
  if (el.matches(controls + "," + editors)) {
    operations.push("focus");
    if (
      !el.matches(editors) &&
      (!el.matches("a[href]") || ["http:", "https:"].includes(el.protocol))
    )
      operations.push("click");
    if (state !== null && operations.includes("click"))
      operations.push("set_state");
  }
  if (el.matches(editors) && !el.readOnly) operations.push("type");
  const scrollable =
    el.scrollHeight > el.clientHeight || el.scrollWidth > el.clientWidth;
  if (scrollable) operations.push("scroll");
  const { x, y, width, height } = el.getBoundingClientRect();
  const dest = destination(el);
  return {
    role,
    label,
    region,
    identity,
    status: visible(status) && inView(status) ? modelName(status) : "",
    state,
    focused: document.activeElement === el,
    bounds: [x, y, width, height].map(Math.round),
    operations,
    ...(scrollable
      ? {
          scroll: [
            el.scrollLeft,
            el.scrollTop,
            el.scrollWidth,
            el.scrollHeight,
          ],
        }
      : {}),
    ...(dest && visible(dest) && inView(dest)
      ? { destination: modelName(dest) }
      : {}),
  };
}
function modelView() {
  const view = "v" + ++serial,
    rows = [];
  // Share ancestor names only within this synchronous observation.
  const ancestorNames = new Map();
  const choice = lookup(active.choice);
  let selected;
  active.handles = new Map();
  const area = visible(active.modelModal) ? active.modelModal : document;
  const selectors = [
    controls,
    editors,
    panes,
    "article,nav,h1,h2,h3,h4,h5,h6,p,li,dt,dd,th,td,[role=listitem],[role=cell],[role=heading],[role=status],[role=group]",
  ];
  for (const el of area.querySelectorAll(selectors.join(","))) {
    if (
      !visible(el) ||
      !inView(el) ||
      el.matches(":disabled,[aria-disabled=true]," + protectedFields) ||
      el.closest("pre") ||
      el.parentElement?.closest(editors + ",[contenteditable]")
    )
      continue;
    const row = describe(el, ancestorNames);
    if (!row.label && !row.operations.includes("scroll")) continue;
    const id = view + "e" + rows.length;
    if (choice?.el === el) selected = id;
    active.handles.set(id, {
      el,
      row,
      href: el.href,
      controls: el.getAttribute("aria-controls"),
      parent: el.parentElement,
    });
    const { identity, ...publicRow } = row;
    rows.push({ id, ...publicRow });
    if (rows.length >= 250) break;
  }
  active.choice = selected;
  return { view, rows, selected };
}
function lookup(id) {
  const h = active.handles?.get(id);
  if (
    !h ||
    !visible(h.el) ||
    !inView(h.el) ||
    h.el.matches(":disabled,[aria-disabled=true]," + protectedFields) ||
    h.el.closest("pre") ||
    h.el.parentElement?.closest(editors + ",[contenteditable]")
  )
    return;
  const row = describe(h.el);
  if (
    h.href !== h.el.href ||
    h.controls !== h.el.getAttribute("aria-controls") ||
    h.parent !== h.el.parentElement ||
    row.label !== h.row.label ||
    row.role !== h.row.role ||
    row.identity !== h.row.identity ||
    row.region !== h.row.region
  )
    return;
  return h;
}
function showNotice(msg) {
  dismissNotice();
  const lines = [msg.text];
  const ids = (msg.ids || []).filter((id) => lookup(id));
  if (msg.ids?.length && !ids.length) return {};
  for (const [i, id] of ids.entries()) {
    const handle = lookup(id);
    if (!handle) return {};
    const r = describe(handle.el);
    lines.push(
      i +
        1 +
        ". " +
        [
          r.label,
          r.identity,
          r.status,
          r.role,
          "at " + r.bounds.slice(0, 2).join(", "),
        ]
          .filter(Boolean)
          .join(" · "),
    );
  }
  notice = document.createElement("div");
  notice.style.cssText =
    "all:initial;position:fixed;top:100px;right:12px;z-index:2147483647";
  const root = notice.attachShadow({ mode: "closed" });
  const box = document.createElement("section");
  box.style.cssText =
    "font:16px/1.5 system-ui;color:white;background:#17273c;padding:14px;max-width:420px;max-height:65vh;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere";
  for (const line of lines) {
    const item = document.createElement("div");
    item.textContent = line;
    item.style.padding = "5px";
    box.append(item);
  }
  root.append(box);
  document.documentElement.append(notice);
  active.final = msg.final;
  return { ok: true, ids };
}
chrome.runtime.onMessage.addListener((msg) => {
  if (["off", "lost", "stopped", "standby", "starting"].includes(msg.state))
    dismissNotice();
});

async function modelAct(msg) {
  const view = active,
    { operation: op, args } = msg;
  const handle = lookup(args.target ?? args.field ?? args.region);
  if (!handle || !describe(handle.el).operations.includes(op))
    return { status: "no_effect", effect: "Stale target. Observe again." };
  const el = handle.el;
  const state = stateOf(el);
  const desired = op === "set_state" ? args.state : true;
  const selected = el.matches("[role=tab],[role=option],input[type=radio]");
  if (
    (op === "focus" && el === document.activeElement) ||
    (op === "set_state" && state === desired) ||
    (op === "click" &&
      state &&
      (selected || el.hasAttribute("aria-expanded") || el.matches("summary")))
  )
    return { status: "satisfied", effect: "Already in requested state" };
  if (
    op === "set_state" &&
    el.matches("input[type=radio],[role=tab]") &&
    desired === false
  )
    return {
      status: "no_effect",
      effect: "Choose a different option instead.",
    };
  const review =
    msg.review ||
    op === "type" ||
    (["click", "set_state"].includes(op) && !ordinaryClick(el));
  const description =
    op === "type"
      ? "Type " + args.text
      : op === "set_state"
        ? "Set state " + desired
        : op === "scroll"
          ? "Scroll " + args.dx + ", " + args.dy
          : op;
  if ((review || msg.confirmed) && !consent(el, description, msg.confirmed))
    return msg.confirmed ? {} : { confirm: true };
  if (op === "scroll") {
    const x = el.scrollLeft,
      y = el.scrollTop;
    el.scrollBy({ left: args.dx, top: args.dy, behavior: "instant" });
    return {
      status:
        x === el.scrollLeft && y === el.scrollTop ? "no_effect" : "changed",
      effect: [el.scrollLeft - x, el.scrollTop - y],
    };
  }
  if (op === "focus" || op === "type") {
    if (el !== document.activeElement) focusEditor(el);
    if (document.activeElement !== el) return {};
    if (op === "type" && !(await insert(el, args.text)).inserted) return {};
    return {
      status: "changed",
      effect: op === "focus" ? "Focused" : "Inserted",
    };
  }
  const before = el.getAttribute("aria-controls");
  const wasVisible = visible(destination(el));
  const oldURL = location.href;
  const href = handle.href;
  el.click();
  // Check the linked destination, never unrelated status or layout changes.
  const reached = () => {
    if (before) {
      const dest = document.getElementById(before);
      if (!dest) return wasVisible && !desired;
      if (visible(dest) !== desired) return false;
      if (selected && el.isConnected && stateOf(el) !== desired) return false;
      if (wasVisible === desired && (!el.isConnected || stateOf(el) === state))
        return false;
      return true;
    }
    if (href && href !== oldURL && location.href === href) return true;
    return (
      el.isConnected &&
      state !== null &&
      stateOf(el) === (op === "set_state" ? desired : !state)
    );
  };
  if (!(await settled(reached, view, 1000))) return {};
  return {
    status: "changed",
    effect: before ? "Linked destination verified" : "Target state verified",
  };
}
