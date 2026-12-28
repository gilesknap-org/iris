// A selection spans voice turns, while each capture replaces active.regions.
let selectedPane;

function scrollPane({ target, direction, size }) {
  const box = target === null ? selectedPane?.deref() : active.regions[target];
  if (
    !visible(box) ||
    (box !== document.scrollingElement && !inView(box)) ||
    (active.modal && !active.modal.contains(box))
  )
    return {};
  selectedPane = new WeakRef(box);
  const result = direction ? scrollBox(box, direction, size) : { note: "" };
  return { ...result, bounds: bounds(box), scrollTop: box.scrollTop };
}

function verticalPane(el) {
  return (
    el.scrollHeight > el.clientHeight &&
    el.clientHeight &&
    /^(auto|scroll|overlay)$/.test(getComputedStyle(el).overflowY) &&
    !el.closest(editors + ",select,[contenteditable]") &&
    visible(el) &&
    inView(el)
  );
}

function scrollRegions(mode) {
  const area = active.modal || document;
  active.regions = noticeBox
    ? [noticeBox]
    : [...area.querySelectorAll("*")].filter(verticalPane);
  if (!noticeBox && active.modal && verticalPane(active.modal))
    active.regions.push(active.modal);
  if (!active.regions.length && !active.modal)
    active.regions.push(document.scrollingElement);
  // For an initial unnamed scroll, use the nearest group containing a pane.
  if (mode === "ordinary" && active.regions.length > 1) {
    for (let node = active.el; node; node = parentOf(node)) {
      const nearby = active.regions.filter((el) => node.contains(el));
      if (nearby.length) {
        active.regions = nearby;
        break;
      }
    }
  }
  return active.regions.map((el, id) => {
    const page = el === document.scrollingElement;
    const b = el.getBoundingClientRect();
    const clip = clipBox(el);
    const center = (b.left + b.right) / 2 / innerWidth;
    const side = center < 1 / 3 ? "left" : center > 2 / 3 ? "right" : "middle";
    const owner = el.closest(panes + ",nav,article");
    const names =
      page || noticeBox
        ? []
        : [
            el.getAttribute("aria-label"),
            el.title,
            visibleText(el.querySelector("h1,h2,h3,h4,h5,h6,[role=heading]"), {
              name: true,
            }),
            owner && modelName(owner),
            owner?.matches("aside,[role=complementary]") && "sidebar",
            owner?.matches("main,[role=main]") && "main",
            ...(el.getAttribute("aria-labelledby") || "")
              .split(/\s+/)
              .map((key) =>
                visibleText(document.getElementById(key), { name: true }),
              ),
          ].filter(Boolean);
    return {
      id,
      names,
      selected: selectedPane?.deref() === el,
      side: page || noticeBox ? null : side,
      area:
        (Math.min(clip.right, b.right) - Math.max(clip.left, b.left)) *
        (Math.min(clip.bottom, b.bottom) - Math.max(clip.top, b.top)),
    };
  });
}

function scrollBox(el, direction, size = 0.8) {
  if (!el?.isConnected) return {};
  const before = el.scrollTop;
  const step = el.clientHeight * size;
  if (direction === "up" || direction === "down") {
    const deltaY = direction === "up" ? -step : step;
    const wheel = new WheelEvent("wheel", {
      deltaY,
      deltaMode: WheelEvent.DOM_DELTA_PIXEL,
      bubbles: true,
      composed: true,
      cancelable: true,
    });
    if (el.dispatchEvent(wheel))
      el.scrollTo({ top: before + deltaY, behavior: "instant" });
  } else {
    el.scrollTo({
      top: { top: 0, bottom: el.scrollHeight }[direction],
      behavior: "instant",
    });
  }
  return {
    note: el.scrollTop === before ? "Already at the limit." : "Scrolled",
    dy: el.scrollTop - before,
  };
}

function bounds(el) {
  const { x, y, width, height } = el.getBoundingClientRect();
  return [x, y, width, height].map(Math.round);
}

const paint = () => new Promise((resolve) => setTimeout(resolve, 80));
async function resizePane(el, args) {
  const before = bounds(el);
  const original = new Map();
  for (const [i, key] of ["width", "height"].entries()) {
    if (!(key in args) || before[i + 2] === args[key]) continue;
    original.set(key, [
      el.style.getPropertyValue(key),
      el.style.getPropertyPriority(key),
    ]);
    const content = parseFloat(getComputedStyle(el)[key]);
    el.style.setProperty(
      key,
      Math.max(0, args[key] + content - before[i + 2]) + "px",
    );
  }
  if (!original.size)
    return { status: "satisfied", effect: { bounds: before } };
  await paint();
  if (!el.isConnected) return {};
  const after = bounds(el);
  const ineffective = [...original.keys()].filter((key) => {
    const i = key === "width" ? 2 : 3;
    return before[i] === after[i];
  });
  for (const key of ineffective)
    el.style.setProperty(key, ...original.get(key));
  if (ineffective.length) await paint();
  if (!el.isConnected) return {};
  const measured = bounds(el);
  if (ineffective.length === original.size) {
    if (String(measured) !== String(before)) return {};
    return {
      status: "no_effect",
      effect: { bounds: measured, restored: true },
    };
  }
  return { status: "changed", effect: { before, after: measured } };
}

function inside({ x, y }) {
  return x >= 0 && y >= 0 && x < innerWidth && y < innerHeight;
}
function pointer(el, type, point, buttons) {
  el.dispatchEvent(
    new PointerEvent(type, {
      clientX: point.x,
      clientY: point.y,
      pointerId: 1, // The mouse, so pages can capture it.
      pointerType: "mouse",
      isPrimary: true,
      button: type === "pointermove" ? -1 : 0,
      buttons,
      bubbles: true,
      cancelable: true,
      composed: true,
    }),
  );
}

async function gesture(handle, op, args, view) {
  const { el, row } = handle;
  const from = args.from || args.point;
  if (
    String(bounds(el)) !== String(row.bounds) ||
    !inside(from) ||
    !el.contains(document.elementFromPoint(from.x, from.y)) ||
    (args.to && !inside(args.to))
  )
    return { status: "no_effect", effect: "Point changed. Observe again." };
  if (op === "move") {
    pointer(el, "pointermove", from, 0);
    return {
      status: "changed",
      effect: "Synthetic pointermove dispatched. Observe to check hover.",
    };
  }
  const parts = [el.previousElementSibling, el, el.nextElementSibling].filter(
    Boolean,
  );
  const measure = () => parts.map(bounds);
  const before = measure();
  let last = from;
  let released = false;
  function release() {
    if (released) return;
    released = true;
    pointer(el.isConnected ? el : document, "pointerup", last, 0);
  }
  view.release = release;
  window.addEventListener("pagehide", release);
  window.addEventListener("blur", release);
  try {
    pointer(el, "pointerdown", from, 1);
    await paint();
    if (released || active !== view || !el.isConnected) return {};
    last = args.to;
    pointer(el, "pointermove", last, 1);
  } finally {
    release();
    window.removeEventListener("pagehide", release);
    window.removeEventListener("blur", release);
    delete view.release;
  }
  await paint();
  if (parts.some((part) => !part.isConnected)) return {};
  const after = measure();
  if (String(before) === String(after)) {
    view.unsupported.add(el);
    return {
      status: "no_effect",
      effect: "Synthetic drag unsupported or at limit. Try resize on the pane.",
    };
  }
  return { status: "changed", effect: { before, after } };
}
