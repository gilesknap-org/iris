// One lesson belongs to one document. Only trusted clicks enter its buffer.
let lesson;
function discardLesson() {
  lesson?.press?.abort();
  lesson?.host.remove();
  lesson = null;
}
function showLesson(note = "") {
  const { box, phrase, steps } = lesson;
  box.textContent = [
    "Learning “" + phrase + "” · Say Done or Cancel",
    steps.map(({ label }, i) => i + 1 + ". " + label).join(" → "),
    note,
  ]
    .filter(Boolean)
    .join("\n");
}
function beginLesson({ lesson: id, phrase }) {
  discardLesson();
  const host = document.createElement("div");
  host.style.cssText =
    "all:initial;position:fixed;top:10px;left:50%;transform:translateX(-50%);z-index:2147483647;pointer-events:none";
  const box = document.createElement("div");
  box.style.cssText =
    "background:#17273c;color:#83ede1;border-radius:10px;padding:9px 14px;font:15px/1.5 system-ui;white-space:pre-line;text-align:center;overflow-wrap:anywhere";
  host.attachShadow({ mode: "closed" }).append(box);
  lesson = { id, phrase, host, box, steps: [] };
  showLesson();
  document.documentElement.append(host);
  return { ok: true };
}

function stepFor(el, numericReplay = false) {
  const search = el?.matches("input[type=search],input[role=searchbox]");
  if (
    !el ||
    !visible(el) ||
    el.matches(":disabled,[aria-disabled=true]") ||
    (el.matches("a[href]") && !["http:", "https:"].includes(el.protocol)) ||
    !el.matches(controls + "," + rowControls) ||
    (!search &&
      el.matches(
        editors +
          ",select,input:not([type=button],[type=submit],[type=checkbox],[type=radio])",
      )) ||
    closestAcrossRoots(el, protectedFields + ",[contenteditable],pre")
  )
    return;
  const label = modelName(el).trim().replace(/\s+/g, " ");
  // Keep the teaching limit. A long local title still counts when
  // checking whether a numeric identifier is unique during replay.
  if (
    !label ||
    (!numericReplay && label.length > 100) ||
    (search && label === "Editor")
  )
    return;
  const parent = closestAcrossRoots(
    parentOf(el),
    "nav,aside,main,ul,ol,[role=tree],[role=menu],[role=listbox],[role=tabpanel],[role=tablist],[role=group],[role=region]",
  );
  const context = parent
    ? [
        parent.getAttribute("role") || parent.localName,
        parent.getAttribute("aria-label") || "",
      ]
    : [];
  return {
    role: search ? "searchbox" : el.getAttribute("role") || el.localName,
    label,
    context,
  };
}

function spoken(value) {
  const words = value.toLowerCase().match(/[\p{L}\p{N}_']+/gu) || [];
  return words
    .filter((w) => w !== "dot")
    .join(" ")
    .replace(/\b(\w) (?=\w\b)/g, "$1");
}

function replayModal() {
  return document.querySelector(
    ":modal,[role=dialog][aria-modal=true]:not([hidden])",
  );
}

function findStep(step, intermediate = false) {
  const modal = replayModal();
  const numeric = "argument" in step && "numberPrefix" in step;
  const navigation =
    intermediate && !step.variable && step.role !== "searchbox";
  const matches = [];
  for (const el of descendants(visible(modal) ? modal : document)) {
    if (
      step.role !== "searchbox" &&
      (el.getAttribute("role") || el.localName) !== step.role
    )
      continue;
    const candidate = stepFor(el, numeric);
    if (candidate?.role !== step.role) continue;
    if (numeric) {
      const key = step.numberPrefix + step.argument;
      if (
        !candidate.label.startsWith(key) ||
        !/^(?:$|[\s:–—-])/.test(candidate.label.slice(key.length))
      )
        continue;
    } else if (
      "argument" in step
        ? spoken(candidate.label) !== step.argument
        : step.variable
          ? candidate.label.toLowerCase() !== step.label.toLowerCase()
          : candidate.label !== step.label
    )
      continue;
    matches.push({ el, context: candidate.context });
  }
  const exact = matches.filter(
    ({ context }) =>
      !step.context || JSON.stringify(context) === JSON.stringify(step.context),
  );
  if (exact.length === 1) return exact[0].el;
  if (exact.length > 1) return null;
  if (!navigation || !matches.length) return;

  // A menu's surrounding region can be named after its current view.
  // Only ordinary intermediate openers may survive a changed context.
  const possible =
    matches.length === 1
      ? matches
      : matches.filter(
          ({ context }) => step.context?.[0] && context[0] === step.context[0],
        );
  if (possible.length !== 1) return null;
  const { el } = possible[0];
  const subject = activationTarget(el);
  if (
    needsReview(el) ||
    subject.matches("input,textarea,select,[contenteditable]")
  )
    return null;
  return step.phase ||
    subject.matches(
      "[aria-haspopup]:not([aria-haspopup=false]),[aria-expanded],summary",
    ) ||
    panelToggle(subject, modelName(subject))
    ? el
    : null;
}

function acceptStep(step) {
  if (lesson.steps.some((s) => s.role === step.role && s.label === step.label))
    return showLesson("Already recorded");
  lesson.steps.push(step);
  showLesson();
}

// Only a trusted edit to a dedicated search input can record this placeholder.
// Its value never enters the lesson. Replay derives the query from speech.
window.addEventListener(
  "input",
  (event) => {
    if (!lesson || lesson.finished || !event.isTrusted || protectedFocus())
      return;
    const el = event.composedPath()[0];
    if (!el.matches?.("input[type=search],input[role=searchbox]")) return;
    const step = stepFor(el);
    if (step && findStep(step) === el) acceptStep(step);
  },
  true,
);

// Some popup triggers disappear on press before Chrome can deliver click.
for (const phase of ["pointerdown", "mousedown", "click"]) {
  window.addEventListener(
    phase,
    (event) => {
      if (
        !lesson ||
        lesson.finished ||
        !event.isTrusted ||
        event.button !== 0 ||
        protectedFocus()
      )
        return;
      if (phase === "pointerdown") {
        lesson.press?.abort();
        lesson.press = new AbortController();
        lesson.pressed = false;
      }
      if (lesson.pressed) return;
      drafts = drawnEditors();
      const path = event.composedPath();
      const el =
        path.find((node) => node.matches?.(controls)) ??
        path.find((node) => node.matches?.(rowControls));
      const step = stepFor(el);
      if (step?.role === "searchbox") return;
      if (!step || findStep(step) !== el) {
        if (phase === "click")
          showLesson("Skipped · choose a uniquely named control");
        return;
      }
      if (phase === "click") return acceptStep(step);
      const current = lesson;
      const wasOpen = stateOf(el);
      const menus = () =>
        [...document.querySelectorAll("[role=menu],[role=listbox]")].filter(
          visible,
        ).length;
      const count = menus();
      // Inspect at the next input event, after the page's press handlers ran.
      const inspect = () => {
        if (lesson !== current || lesson.pressed || lesson.finished) return;
        if (!visible(el) || (!wasOpen && stateOf(el)) || menus() > count) {
          lesson.pressed = true;
          acceptStep({ ...step, phase });
        }
      };
      const options = {
        capture: true,
        once: true,
        signal: lesson.press?.signal,
      };
      if (phase === "pointerdown") {
        const fallback = () => inspect();
        window.addEventListener("pointerup", fallback, options);
        window.addEventListener(
          "mousedown",
          () => {
            window.removeEventListener("pointerup", fallback, true);
            inspect();
          },
          options,
        );
      } else window.addEventListener("mouseup", inspect, options);
    },
    true,
  );
}

// A popup anchored behind a strip's edge or sticky controls can open
// outside the usable area even when the synthetic press is delivered.
function openerExposed(el) {
  const rect = el.getBoundingClientRect();
  return el.contains(
    el
      .getRootNode()
      .elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2),
  );
}

// Replay takes these as already open and does not click them.
function alreadyActive(el) {
  return (
    stateOf(el) ||
    el.matches("[aria-current]:not([aria-current=false])") ||
    (el.matches("a[href]") &&
      el.href === location.href &&
      !el.hasAttribute("aria-haspopup"))
  );
}

async function replay({ steps, start, confirmed, variant }) {
  const view = active;
  const step = steps[start];
  if (!Number.isInteger(start) || !step) return {};
  let el;
  // A later step may still be waiting when the user navigates elsewhere.
  const leftView = () =>
    view.intervened &&
    (view.modelURL !== location.href || view.modelModal !== replayModal());
  const deadline = performance.now() + (start ? 850 : 0);
  do {
    if (view !== active || !document.hasFocus() || protectedFocus() || leftView())
      return {};
    drafts = drawnEditors();
    el = findStep(step, start < steps.length - 1);
    if (el === null) return {};
    if (el) break;
    if (confirmed) return {};
    if (
      step.role === "menuitem" &&
      !step.argument &&
      [...descendants(document)].some(
        (node) =>
          node.matches("[aria-selected=true],[aria-pressed=true]") &&
          visible(node) &&
          modelName(node) === step.label,
      )
    )
      return { next: start + 1, status: "satisfied" };
    if (performance.now() >= deadline) return { missing: true };
    await new Promise((resolve) => setTimeout(resolve, 60));
  } while (true);

  const subject = activationTarget(el);
  // A recognition variant is limited to navigation. An exact phrase
  // is still required for typing, reviewed actions and ordinary buttons.
  if (
    variant &&
    (needsReview(el) ||
      subject.matches("input,select,textarea,[contenteditable]") ||
      !(
        ordinaryClick(subject) ||
        panelToggle(subject, modelName(subject)) ||
        el.matches("[role=menuitem],[role=treeitem]")
      ))
  )
    return {};
  if (confirmed && view.subject !== subject) return {};
  if (step.role === "searchbox") {
    const query = step.query;
    if (!query || el.value || el.readOnly) return {};
    if (!consent(el, "Search for " + query, confirmed))
      return confirmed ? {} : { confirm: true };
    el.focus();
    if (active !== view || el.value || focusedElement() !== el) return {};
    if (!(await insert(el, query)).inserted) return {};
    return { next: start + 1, status: "changed" };
  }
  if (alreadyActive(el)) return { next: start + 1, status: "satisfied" };
  if (
    start < steps.length - 1 &&
    !step.variable &&
    !confirmed &&
    (step.phase || el.matches("[aria-haspopup]:not([aria-haspopup=false])")) &&
    !needsReview(el) &&
    !openerExposed(el)
  ) {
    const url = location.href;
    const href = subject.href;
    const controls = el.getAttribute("aria-controls");
    const focus = focusedElement();
    el.scrollIntoView({
      block: "nearest",
      inline: "center",
      behavior: "instant",
    });
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)),
    );
    if (
      active !== view ||
      leftView() ||
      location.href !== url ||
      !document.hasFocus() ||
      focusedElement() !== focus ||
      protectedFocus() ||
      findStep(step, true) !== el ||
      activationTarget(el) !== subject ||
      subject.href !== href ||
      el.getAttribute("aria-controls") !== controls ||
      needsReview(el) ||
      !openerExposed(el) ||
      stateOf(el)
    )
      return {};
  }
  if (confirmed || needsReview(el)) {
    if (!consent(subject, "click", confirmed))
      return confirmed ? {} : { confirm: true };
  }
  highlightClick(el);
  const phase = step.phase;
  if (phase) {
    const EventType = phase === "pointerdown" ? PointerEvent : MouseEvent;
    el.dispatchEvent(
      new EventType(phase, {
        bubbles: true,
        composed: true,
        cancelable: true,
        buttons: 1,
        pointerType: "mouse",
        isPrimary: true,
      }),
    );
  } else el.click();
  // As for modelAct, allow an intermediate dialog to mount before rebinding.
  if (start < steps.length - 1)
    await new Promise((resolve) => setTimeout(resolve, 120));
  if (active !== view || !document.hasFocus() || protectedFocus()) return {};
  return { next: start + 1, status: "dispatched" };
}
