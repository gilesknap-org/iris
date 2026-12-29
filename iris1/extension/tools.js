// A fresh observation invalidates the previous handles. No editor values,
// element IDs, attributes containing URLs, or page scripts leave this adapter.
let serial = 0,
  notice,
  noticeBox,
  answerHost,
  answerBox;
const protectedFields =
  'iframe,input[type=password],[autocomplete*="password" i],[autocomplete*="one-time-code" i],[autocomplete*="cc-" i]';
function protectedFocus() {
  return (
    !!closestAcrossRoots(innermostFocus(), protectedFields) ||
    chrome.extension.inIncognitoContext
  );
}
// A task indicator is independent of the question and answer cards.
let progress;
function clearProgress() {
  if (!progress) return;
  clearTimeout(progress.timer);
  progress.box.remove();
  progress = null;
  updateCorner();
}
function canShowProgress(token, checking) {
  return active?.token === token && document.hasFocus() && !protectedFocus() &&
    (!checking || (writing(active.el) && active.el === focusedElement() &&
      active.modelRevision === revision && active.url === location.href));
}
function showProgress(msg) {
  const checking = !!msg.transcript;
  if (!msg.progress || !canShowProgress(msg.token, checking))
    return clearProgress();
  if (!progress) {
    const box = document.createElement("div");
    box.style.cssText =
      "font:14px/1.4 system-ui;color:white;background:#17273c;padding:8px 12px;border-radius:6px;max-width:min(360px, 100vw - 48px);overflow-wrap:anywhere;max-height:min(25vh, 130px);overflow:hidden";
    privateText(cornerRoot, box, "");
    progress = { box };
    const token = msg.token;
    progress.timer = setTimeout(() => {
      if (!canShowProgress(token, progress.checking)) return clearProgress();
      cornerRoot.prepend(box);
      updateCorner();
    }, 800);
  }
  progress.checking = checking;
  progress.box.dataset.text = checking
    ? `Checking… ${msg.transcript}`
    : `Working: ${msg.activity} (step ${msg.progress}). Say Stop.`;
}
function dismissNotice() {
  notice?.remove();
  notice = noticeBox = null;
}
// Out-of-flow boxes escape overflow between them and their containing block.
function clipParent(node) {
  if (node.nodeType === Node.TEXT_NODE) return parentOf(node);
  const position = getComputedStyle(node).position;
  if (position === "absolute") return node.offsetParent;
  if (position !== "fixed") return parentOf(node);
  if (node.matches(":modal,:popover-open")) return null;
  for (let p = parentOf(node); p; p = parentOf(p)) {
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
let drafts = new Set(); // Refreshed once for each model view.
function visibleText(el, { name = false, omitStatus = false } = {}) {
  if (
    !visible(el) ||
    el.closest(
      editors + ",input,select,pre,[contenteditable]," + protectedFields,
    )
  )
    return "";
  const range = name ? null : document.createRange();
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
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
      !inDraft(parent, el) &&
      !parent.closest(
        editors + ",input,select,pre,[contenteditable]," + protectedFields,
      )
    ) {
      const part = (
        name ? node.data : clippedText(node, range, 300 - text.length)
      ).trim();
      if (part) text += " " + part;
    }
  }
  return text.trim().slice(0, 300);
}
const contexts =
  panes +
  ",[role=group],article,[role=article],li,[role=listitem],tr,[role=row]";
const rowControls =
  "[onclick]:not(label),[role=row][tabindex],[role=row][aria-selected]";
function modelName(el) {
  if (closestAcrossRoots(el, "pre," + protectedFields)) return "";
  const omitStatus = ordinaryClick(el) || el.matches(contexts);
  const nameOfLabel = (label) => visibleText(label, { name: true, omitStatus });
  const ids = el.getAttribute("aria-labelledby")?.split(/\s+/) || [];
  const label =
    ids
      .map((id) => nameOfLabel(el.getRootNode().getElementById(id)))
      .join(" ")
      .trim() ||
    el.getAttribute("aria-label") ||
    nameOfLabel(el.labels?.[0]) ||
    el.getAttribute("placeholder") ||
    el.title;
  if (label) return label.slice(0, 300);
  if (el.matches(editors)) return "Editor";
  const headings = "h1,h2,h3,h4,h5,h6,[role=heading],summary";
  if (
    el.matches(panes + ",article,[role=article],nav,[role=group]") ||
    (el.localName === "div" && verticalPane(el))
  ) {
    const heading = el.querySelector(headings);
    if (
      heading &&
      inView(heading) &&
      heading.parentElement.closest(contexts + ",nav") === el
    )
      return nameOfLabel(heading);
    return Array.from(el.childNodes)
      .filter((n) => n.nodeType === 3)
      .map((n) => n.data.trim())
      .join(" ")
      .trim()
      .slice(0, 300);
  }
  if (el.matches(controls + "," + headings + "," + rowControls))
    return (
      nameOfLabel(el) || (omitStatus ? visibleText(el, { name: true }) : "")
    );
  return visibleText(el, { omitStatus, name: !inView(el) });
}
function destination(el) {
  const id = el.getAttribute("aria-controls");
  return id ? el.getRootNode().getElementById(id) : null;
}
function stateOf(el) {
  if (el.matches("input[type=checkbox],input[type=radio]")) return el.checked;
  if (el.matches("summary")) return el.parentElement?.open;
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
function describe(el) {
  const role = el.getAttribute("role") || el.localName;
  const label = modelName(el);
  // The nearest semantic region and status are display hints only.
  const parent = closestAcrossRoots(parentOf(el), contexts);
  const region = parent ? modelName(parent) : "";
  const status =
    el.querySelector("[role=status],time,[aria-live]") ||
    parent?.querySelector("[role=status]");
  const state = stateOf(el);
  const operations = [];
  if (el.matches(controls + "," + editors + "," + rowControls)) {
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
  const style = getComputedStyle(el);
  const canScroll = (overflow) =>
    el === document.scrollingElement || /^(auto|scroll|overlay)$/.test(overflow);
  const scrollable =
    (el.scrollHeight > el.clientHeight && canScroll(style.overflowY)) ||
    (el.scrollWidth > el.clientWidth && canScroll(style.overflowX));
  if (scrollable) operations.push("scroll");
  if (typeof PointerEvent === "function") {
    operations.push("move");
    if (
      (el.matches("[role=separator]") ||
        /-resize$/.test(getComputedStyle(el).cursor)) &&
      !active.unsupported.has(el)
    )
      operations.push("drag");
  }
  const dest = destination(el);
  return {
    role,
    label,
    region,
    status: visible(status) && inView(status) ? modelName(status) : "",
    state,
    focused: focusedElement() === el,
    ...(el.hasAttribute("aria-pressed") ? { pressed: state } : {}),
    ...(el.hasAttribute("aria-haspopup")
      ? { popup: el.getAttribute("aria-haspopup") }
      : {}),
    ...(el.matches("summary,[aria-expanded]") ? { expanded: state } : {}),
    bounds: bounds(el),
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
// Only include offscreen boxes reachable by scrolling. A clipped drawer or
// an absolutely positioned label outside the document is not a list item.
function reachable(el) {
  const rect = el.getBoundingClientRect();
  if (!rect.width || !rect.height) return false;
  let x = rect,
    y = rect;
  for (let p = el; p; p = clipParent(p)) {
    const css = getComputedStyle(p);
    if (p !== el && p !== document.scrollingElement) {
      const box = p.getBoundingClientRect();
      if (
        (/hidden|clip/.test(css.overflowY) &&
          (y.bottom <= box.top || y.top >= box.bottom)) ||
        (/hidden|clip/.test(css.overflowX) &&
          (x.right <= box.left || x.left >= box.right))
      )
        return false;
      // A scrollable ancestor can bring its children into its own box.
      if (/auto|scroll/.test(css.overflowY)) y = box;
      if (/auto|scroll/.test(css.overflowX)) x = box;
    }
    if (css.position === "fixed" && !clipParent(p))
      return (
        y.bottom > 0 &&
        y.top < innerHeight &&
        x.right > 0 &&
        x.left < innerWidth
      );
  }
  return y.bottom + scrollY > 0 && x.right + scrollX > 0;
}

// Some editors capture keys in a hidden textarea and draw the draft beside it.
function drawnEditors() {
  const found = new Set();
  for (const el of descendants(document)) {
    if (customEditor(el)) found.add(el);
    if (!el.matches("textarea") || !el.getClientRects().length) continue;
    const box = el.getBoundingClientRect();
    if (visible(el) && box.width > 2 && box.height > 2) continue;
    let p = parentOf(el);
    // Skip empty wrappers to reach the box that also holds the drawn text.
    while (p && (p.offsetWidth < 20 || p.offsetHeight < 10)) p = parentOf(p);
    if (p && !p.matches("body,html")) found.add(p);
  }
  return found;
}

// A custom editor can render its draft as ordinary paragraphs.
function customDraft(el) {
  if (el.matches(editors)) return false;
  for (let p = parentOf(el); p; p = parentOf(p))
    if (customEditor(p)) return true;
  return false;
}

function inDraft(el, end) {
  for (let p = el; p; p = parentOf(p)) {
    if (drafts.has(p)) return true;
    if (p === end) break;
  }
  return false;
}

function modelView({ inspect, more } = {}) {
  const view = "v" + ++serial,
    rows = [];
  const choice = lookup(active.choice);
  const root = more
    ? active.continuation?.root
    : inspect
      ? lookup(inspect)?.el
      : null;
  const start = more ? active.continuation?.start : 0;
  if (start === undefined || (inspect && !root) || (root && !visible(root)))
    return modelView();
  active.continuation = null;
  let selected;
  active.view = view;
  active.handles = new Map();
  const area =
    root || (visible(active.modelModal) ? active.modelModal : document);
  const parents = new Map();
  const candidates = [
    controls,
    editors,
    panes,
    rowControls,
    "[role],article,nav,h1,h2,h3,h4,h5,h6,p,li,dt,dd,th,td,label,[title],[aria-label]",
  ].join(",");
  const prose = new Set();
  drafts = drawnEditors();
  for (const el of descendants(area)) {
    if (
      el.matches("script,style,svg *,[role=none],[role=presentation]") ||
      closestAcrossRoots(el, "pre," + protectedFields) ||
      closestAcrossRoots(
        parentOf(el),
        editors + ",[contenteditable],select,button,a[href]",
      ) ||
      el.matches(":disabled,[aria-disabled=true]") ||
      customDraft(el) ||
      !visible(el)
    )
      continue;
    if (
      !el.matches(candidates) &&
      !verticalPane(el) &&
      !(el === document.scrollingElement && el.scrollHeight > el.clientHeight)
    ) {
      // Expose an anonymous prose block once, never individual fragments.
      // CSS can turn a label and its value into separate flex/grid items.
      if (prose.has(el.parentElement)) {
        prose.add(el);
        continue;
      }
      if (
        !el.childElementCount ||
        el.matches("body,html") ||
        closestAcrossRoots(
          parentOf(el),
          controls + "," + rowControls + ",p,li,label,h1,h2,h3,h4,h5,h6",
        ) ||
        el.querySelector(candidates) ||
        inDraft(el) ||
        !Array.from(el.childNodes).some((n) =>
          n.nodeType === 3
            ? n.data.trim()
            : n.nodeType === 1 && !n.childElementCount && visible(n),
        )
      )
        continue;
      prose.add(el);
    }
    const offscreen = !inView(el);
    if (offscreen && !reachable(el)) continue;
    const row = describe(el);
    // Keep pane geometry available for planning a drag on the page's divider.
    const pane = el.matches(panes + ",article,nav") || verticalPane(el);
    if (
      !pane &&
      !row.label &&
      !row.operations.some((op) =>
        ["scroll", "drag", "click"].includes(op),
      )
    )
      continue;
    const id = view + "e" + rows.length;
    let parent = parentOf(el);
    while (parent && !parents.has(parent)) parent = parentOf(parent);
    if (parent) row.parent = parents.get(parent);
    parents.set(el, id);
    if (choice?.el === el) selected = id;
    if (offscreen) row.offscreen = true;
    if (el.title && el.title !== row.label)
      row.tooltip = el.title.slice(0, 300);
    if (
      el.matches(controls + "," + rowControls) &&
      !el.matches(editors) &&
      (el.title ||
        el.hasAttribute("aria-label") ||
        el.hasAttribute("aria-labelledby"))
    ) {
      const text = visibleText(el, { name: true, omitStatus: true });
      if (text && text !== row.label) row.text = text;
    }
    if (el.matches("input[type=search]")) row.kind = "search";
    if (!row.focused) delete row.focused;
    if (!row.status) delete row.status;
    if (!row.region) delete row.region;
    if (row.state === null) delete row.state;
    if (
      offscreen ||
      (!pane && !row.operations.some((op) => ["drag", "scroll"].includes(op)))
    ) {
      delete row.bounds;
      row.operations = row.operations.filter((op) => op !== "move");
    }
    const peer = active.clickPeers?.get(activationTarget(el));
    if (peer && peer.role === row.role && peer.label === row.label)
      row.distinctFrom = peer.clicked;
    active.handles.set(id, {
      el,
      row,
      href: el.href,
      controls: el.getAttribute("aria-controls"),
    });
    rows.push({ id, ...row });
  }
  active.choice = selected;
  // Fold long runs of offscreen siblings. Keep both ends and a reference
  // to the container for a full, fresh inspection.
  for (const row of rows) {
    const dest = destination(active.handles.get(row.id).el);
    if (parents.has(dest)) row.controls = parents.get(dest);
  }
  const output = [];
  for (let i = 0; i < rows.length;) {
    const first = rows[i];
    let end = i + 1;
    if (!root && first.parent && first.offscreen)
      while (rows[end]?.offscreen && rows[end].parent === first.parent) end++;
    if (
      end - i > 16 &&
      !rows.slice(i, end).some((r) => r.focused || r.id === selected)
    ) {
      output.push(
        first,
        {
          role: "gap",
          label: "",
          operations: [],
          parent: first.parent,
          inspect: first.parent,
          omitted: end - i - 2,
        },
        rows[end - 1],
      );
    } else output.push(...rows.slice(i, end));
    i = end;
  }
  // Keep the native message below the host limit even for dense pages.
  // Rebuild on continuation, so IDs always refer to the current document.
  let size = 0,
    end = start;
  while (end < output.length && size < 90000)
    size += JSON.stringify(output[end++]).length;
  if (end < output.length) active.continuation = { root, start: end };
  const page = output.slice(start, end);
  if (start) {
    // Carry context across page boundaries, including sensitive ancestors.
    const byId = new Map(rows.map((row) => [row.id, row]));
    const included = new Set(page.map((row) => row.id));
    const context = [];
    for (const row of page) {
      for (
        let id = row.parent;
        id && !included.has(id);
        id = byId.get(id).parent
      ) {
        included.add(id);
        context.push(byId.get(id));
      }
    }
    page.unshift(...context.reverse());
  }
  return {
    view,
    title: document.title,
    rows: page,
    partial: !!root || start > 0,
    selected,
    remaining: output.length - end,
  };
}
function lookup(id) {
  const h = active.handles?.get(id);
  if (
    !h ||
    !visible(h.el) ||
    (!inView(h.el) && (!h.row.offscreen || !reachable(h.el))) ||
    h.el.matches(":disabled,[aria-disabled=true]," + protectedFields) ||
    closestAcrossRoots(h.el, "pre," + protectedFields) ||
    closestAcrossRoots(
      parentOf(h.el),
      editors + ",[contenteditable],button,a[href]",
    )
  )
    return;
  if (
    h.href !== h.el.href ||
    h.controls !== h.el.getAttribute("aria-controls") ||
    modelName(h.el) !== h.row.label ||
    (h.el.getAttribute("role") || h.el.localName) !== h.row.role
  )
    return;
  return h;
}
// Page scripts can search and select text, even in a closed shadow root.
// They cannot do either with generated content.
function privateText(root, el, text) {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync("[data-text]::before{content:attr(data-text)}");
  root.adoptedStyleSheets = [sheet];
  el.dataset.text = text;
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
          r.region,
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
    "all:initial;position:fixed;top:12px;right:12px;z-index:2147483647";
  const root = notice.attachShadow({ mode: "closed" });
  const box = document.createElement("section");
  box.style.cssText =
    "font:16px/1.5 system-ui;color:white;background:#17273c;padding:14px;max-width:420px;max-height:65vh;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere";
  for (const line of lines) {
    const item = document.createElement("div");
    // An answer can be copied. Questions and failures may repeat speech.
    if (msg.final && !msg.private) item.textContent = line;
    else privateText(root, item, line);
    item.style.padding = "5px";
    box.append(item);
  }
  noticeBox = box;
  messageCard(root, box, msg.final);
  document.documentElement.append(notice);
  if (msg.final) {
    answerHost?.remove();
    answerHost = notice;
    answerBox = box;
    notice = noticeBox = null;
  }
  return { ok: true, ids };
}
chrome.runtime.onMessage.addListener((msg) => {
  if (["off", "lost", "stopped", "standby", "starting"].includes(msg.state)) {
    dismissNotice();
    answerHost?.remove();
    answerHost = answerBox = null;
  } else if (msg.state && answerHost) {
    answerHost.style.display =
      ["question", "help"].includes(msg.state) ? "none" : "block";
  }
});

// A click on a nested icon or tracking span can activate the enclosing button.
function activationTarget(el) {
  return closestAcrossRoots(el, "button,input,a[href]") || el;
}

function needsReview(el) {
  el = activationTarget(el);
  if (el.matches("a[href]") && ordinaryClick(el)) return false;
  return (
    formAction(el) ||
    /\b(send|submit|delete|remove|erase|discard|publish|buy|pay|reset|clear|destroy)\b/i.test(
      modelName(el),
    )
  );
}

async function modelAct(msg) {
  const view = active,
    { operation: op, args } = msg;
  const handle = lookup(
    args.target ??
      args.region ??
      args.from?.target ??
      args.point?.target,
  );
  if (!handle || !describe(handle.el).operations.includes(op))
    return { status: "no_effect", effect: "Stale target. Observe again." };
  const el = handle.el;
  const lastLimit = view.scrollLimit;
  view.scrollLimit = null;
  if (!inView(el)) {
    el.scrollIntoView({
      block: "center",
      inline: "nearest",
      behavior: "instant",
    });
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)),
    );
    if (
      active !== view ||
      !document.hasFocus() ||
      protectedFocus() ||
      location.href !== view.modelURL ||
      !inView(el) ||
      lookup(args.target ?? args.region) !== handle
    )
      return {
        status: "no_effect",
        effect: "List changed before action. Inspect fresh rows.",
      };
  }
  const state = stateOf(el);
  const desired = op === "set_state" ? args.state : true;
  const selected = el.matches("[role=tab],[role=option],input[type=radio]");
  if (
    (op === "focus" && el === focusedElement()) ||
    (op === "set_state" && state === desired) ||
    (op === "click" &&
      !msg.explicitClick &&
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
  // Focus handlers can select the entire value. Inspect the actual selection
  // after focus, before asking for consent or dispatching any input.
  if (op === "type" && el !== focusedElement()) {
    if (msg.confirmed) return {};
    focusEditor(el);
    if (
      active !== view ||
      el !== focusedElement() ||
      protectedFocus() ||
      !document.hasFocus() ||
      location.href !== view.modelURL ||
      lookup(args.target) !== handle
    )
      return { status: "no_effect", effect: "Field changed on focus." };
    view.observedFocus = el;
    view.observedRevision = revision;
  }
  const review =
    msg.review ||
    (op === "type" &&
      (el.isContentEditable
        ? !document.getSelection()?.isCollapsed
        : el.selectionStart == null
          ? !!el.value
          : el.selectionStart !== el.selectionEnd)) ||
    (["click", "set_state"].includes(op) && needsReview(el));
  const description =
    op === "type"
      ? "Type " + args.text
      : op === "set_state"
        ? "Set state " + desired
        : op === "scroll"
          ? "Scroll " + args.dx + ", " + args.dy
          : ["move", "drag"].includes(op)
            ? op + " " + JSON.stringify(args)
            : op;
  const subject = ["click", "set_state"].includes(op)
    ? activationTarget(el)
    : el;
  if (
    (review || msg.confirmed) &&
    !consent(subject, description, msg.confirmed)
  )
    return msg.confirmed ? {} : { confirm: true };
  if (op === "drag" || op === "move") return gesture(handle, op, args, view);
  if (op === "scroll") {
    const x = el.scrollLeft,
      y = el.scrollTop;
    // Row IDs change on every observation. Only suppress a repeat on the
    // same element if the requested edge has not moved.
    const atLimit = () =>
      !args.dx &&
      ((args.dy < 0 && y === 0) ||
        (args.dy > 0 && y + el.clientHeight >= el.scrollHeight - 1));
    const note = args.dy < 0 ? "Already at the top." : "Already at the bottom.";
    if (
      lastLimit?.el === el &&
      lastLimit.y === y &&
      lastLimit.direction === Math.sign(args.dy) &&
      atLimit()
    )
      return { status: "no_effect", note, repeatedLimit: true };
    el.scrollBy({ left: args.dx, top: args.dy, behavior: "instant" });
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)),
    );
    const effect = [el.scrollLeft - x, el.scrollTop - y];
    if (effect[0] || effect[1]) return { status: "changed", effect };
    // No movement alone can also mean scroll snapping or a small delta.
    if (atLimit()) {
      view.scrollLimit = { el, y, direction: Math.sign(args.dy) };
      return {
        status: "no_effect",
        note,
        effect:
          "Do not retry this direction in this pane. Continue other requested steps or explain the limit briefly.",
      };
    }
    return { status: "no_effect", effect };
  }
  if (op === "focus" || op === "type") {
    if (
      msg.temporary ||
      (op === "type" && el.matches("input[type=search],[role=searchbox]"))
    )
      view.temporary = el;
    else if (op === "focus") view.temporary = null;
    if (el !== focusedElement()) focusEditor(el);
    if (focusedElement() !== el) return {};
    if (op === "type" && !(await insert(el, args.text)).inserted) return {};
    return {
      status: "changed",
      effect: op === "focus" ? "Focused" : "Inserted",
    };
  }
  // A step is reported only if a learned command could repeat this click.
  // Replay starts at the furthest step it can find. It would skip an earlier
  // click that did not make this control available.
  const step =
    review || msg.confirmed || desired === false || alreadyActive(el)
      ? null
      : stepFor(el);
  const key = (s) => JSON.stringify([s.role, s.label]);
  const repeats =
    step && findStep(step) === el && !view.available?.has(key(step));
  view.available ??= new Set();
  for (const node of descendants(document)) {
    const other = node.matches(controls + "," + rowControls) && stepFor(node);
    if (other) view.available.add(key(other));
  }
  // Two same-named controls may be separate choices. Only the original
  // nodes seen together can prove this. A redraw loses that evidence.
  if (review || msg.confirmed) {
    view.clickPeers = null;
  } else if (handle.row.distinctFrom) {
    // Shrink the original set. Never admit a replacement after a redraw.
    view.clickPeers.delete(subject);
  } else {
    view.clickPeers = new WeakMap();
    for (const other of view.handles.values()) {
      const node = activationTarget(other.el);
      if (
        node !== subject &&
        other.row.role === handle.row.role &&
        other.row.label === handle.row.label &&
        inView(other.el)
      )
        view.clickPeers.set(node, {
          clicked: args.target,
          role: other.row.role,
          label: other.row.label,
        });
    }
  }
  highlightClick(el);
  el.click();
  if (msg.closing && (op === "click" || !desired)) await returnToEditor(view);
  // Give intermediate controls a chance to mount before the next observation.
  if (msg.more && !msg.confirmed)
    await new Promise((resolve) => setTimeout(resolve, 120));
  return { status: "dispatched", ...(repeats ? { step } : {}) };
}
