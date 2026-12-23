// One lesson belongs to one document. Only trusted clicks enter its buffer.
let lesson;
function discardLesson() {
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

function stepFor(el) {
  if (
    !el ||
    !visible(el) ||
    !el.matches(controls) ||
    el.matches(
      editors +
        ",:disabled,[aria-disabled=true],select,input:not([type=button],[type=submit],[type=checkbox],[type=radio])",
    ) ||
    closestAcrossRoots(el, protectedFields + ",[contenteditable],pre")
  )
    return;
  const label = modelName(el).trim().replace(/\s+/g, " ");
  if (!label || label.length > 100) return;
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
  return { role: el.getAttribute("role") || el.localName, label, context };
}

function findStep(step) {
  const modal = document.querySelector(
    ":modal,[role=dialog][aria-modal=true]:not([hidden])",
  );
  let found;
  for (const el of descendants(visible(modal) ? modal : document)) {
    if ((el.getAttribute("role") || el.localName) !== step.role) continue;
    const candidate = stepFor(el);
    if (
      !candidate ||
      (step.context &&
        JSON.stringify(candidate.context) !== JSON.stringify(step.context))
    )
      continue;
    if (candidate.label !== step.label) continue;
    if (found) return;
    found = el;
  }
  return found;
}

function acceptStep(step) {
  if (lesson.steps.some((s) => s.role === step.role && s.label === step.label))
    return showLesson("Already recorded");
  lesson.steps.push(step);
  showLesson();
}

// Some popup triggers disappear on press before Chrome can deliver click.
for (const phase of ["pointerdown", "mousedown", "click"]) {
  window.addEventListener(
    phase,
    (event) => {
      if (!lesson || !event.isTrusted || event.button !== 0 || protectedFocus())
        return;
      if (phase === "pointerdown") lesson.pressed = false;
      if (lesson.pressed) return;
      const el = event.composedPath().find((node) => node.matches?.(controls));
      const step = stepFor(el);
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
      window.addEventListener(
        phase === "pointerdown" ? "mousedown" : "mouseup",
        () => {
          if (lesson !== current || lesson.pressed) return;
          if (!visible(el) || (!wasOpen && stateOf(el)) || menus() > count) {
            lesson.pressed = true;
            acceptStep({ ...step, phase });
          }
        },
        { capture: true, once: true },
      );
    },
    true,
  );
}

async function replay({ steps, start, confirmed }) {
  const view = active;
  const deadline = performance.now() + (start ? 850 : 0);
  do {
    if (view !== active || !document.hasFocus() || protectedFocus()) return {};
    for (let i = steps.length - 1; i >= start; --i) {
      const el = findStep(steps[i]);
      if (!el) continue;
      if (
        stateOf(el) ||
        el.matches("[aria-current]:not([aria-current=false])") ||
        (el.matches("a[href]") &&
          el.href === location.href &&
          !el.hasAttribute("aria-haspopup"))
      )
        return { next: i + 1 };
      if (
        confirmed ||
        formAction(el) ||
        /\b(send|submit|delete|remove|erase|discard|publish|buy|pay|reset|clear|destroy)\b/i.test(
          modelName(el),
        )
      ) {
        if (!consent(el, "click", confirmed))
          return confirmed ? {} : { confirm: true };
      }
      const phase = steps[i].phase;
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
      return { next: i + 1 };
    }
    if (performance.now() >= deadline) return {};
    await new Promise((resolve) => setTimeout(resolve, 60));
  } while (true);
}
