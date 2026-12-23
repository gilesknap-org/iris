const panel = document.createElement("div");
panel.style.cssText =
  "all:initial;position:fixed;top:12px;right:12px;z-index:2147483647";
const root = panel.attachShadow({ mode: "open" });
root.innerHTML = `
  <style>
    section { background:#17273c;color:white;font:16px/1.5 system-ui;
      padding:12px;border-radius:10px;max-width:330px;box-shadow:0 3px 15px #0004 }
    button { float:right;margin-left:12px;font:inherit;cursor:pointer }
  </style>
  <section><button type="button">Stop</button><span role="status"></span></section>`;
root.querySelector("button").onclick = (event) => {
  if (event.isTrusted) chrome.runtime.sendMessage("stop");
};

function show({ state, title, help }) {
  if (!state) return;
  if (state === "off" || state === "lost") return panel.remove();
  root.querySelector("span").textContent =
    "Iris 1 · " + title + (help ? " · " + help : "");
  if (!panel.isConnected) document.documentElement.append(panel);
}

chrome.runtime.onMessage.addListener((message) => {
  if (message.state) show(message);
});
window.addEventListener("pageshow", () =>
  chrome.runtime.sendMessage("ready").then(show),
);

// Keep the share indicator independent of listening and dialogue updates.
let shares = 0,
  shareTimer;
function indicateShare() {
  if (!panel.isConnected) return {};
  let label = root.querySelector("strong");
  if (!label) {
    label = document.createElement("strong");
    root.querySelector("section").append(label);
  }
  label.textContent = " · Sharing masked screenshot " + ++shares;
  clearTimeout(shareTimer);
  shareTimer = setTimeout(() => label.remove(), 3500);
  return { ok: true };
}

// Mask text runs even outside editor boxes (rich text and overflowing drafts).
// Only rectangles, never the strings under them, go to the worker.
function maskPlan() {
  if (visualViewport.scale !== 1 || document.designMode === "on") return {};
  const masks = [];
  function mask(r) {
    if (
      r.width &&
      r.height &&
      r.bottom > 0 &&
      r.right > 0 &&
      r.top < innerHeight &&
      r.left < innerWidth
    )
      masks.push([r.x, r.y, r.width, r.height]);
  }
  const range = document.createRange();
  // A shadow host may have no box, or its children can escape it.
  const scopes = [document];
  for (const scope of scopes) {
    const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      range.selectNodeContents(walker.currentNode);
      for (const r of range.getClientRects()) mask(r);
    }
    for (const el of scope.querySelectorAll("*")) {
      const shadow = chrome.dom.openOrClosedShadowRoot(el);
      if (shadow) scopes.push(shadow);
      for (const pseudo of ["::before", "::after"]) {
        const style = getComputedStyle(el, pseudo);
        if (["none", "normal", '""'].includes(style.content)) continue;
        // Generated text has no Range. Its host cannot mask a detached box.
        if (
          ["fixed", "absolute"].includes(style.position) ||
          style.float !== "none"
        )
          return {};
        mask(el.getBoundingClientRect());
      }
      if (
        shadow ||
        getComputedStyle(el).backgroundImage.includes("url(") ||
        el.localName.includes("-") ||
        el.matches(
          protectedFields +
            ",input,select,textarea,[contenteditable],[role=textbox],pre,canvas,video,img,svg,object,embed,[aria-hidden=true]",
        ) ||
        el === notice ||
        el === active.preview
      )
        mask(el.getBoundingClientRect());
    }
  }
  return { width: innerWidth, height: innerHeight, masks };
}
