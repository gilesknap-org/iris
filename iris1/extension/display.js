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
