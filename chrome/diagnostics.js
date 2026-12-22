const $ = (id) => document.getElementById(id);
const manifest = chrome.runtime.getManifest();
$("build").textContent = manifest.version_name || manifest.version;
let events = [],
  enabled = false;
async function render() {
  const settings = await chrome.storage.local.get([
    "autoSend",
    "chime",
    "screenshots",
    "recording",
    "events",
  ]);
  $("autoSend").checked = settings.autoSend !== false;
  $("screenshots").checked = settings.screenshots === true && await chrome.permissions.contains({ origins: ["<all_urls>"] });
  $("chime").checked = !!settings.chime;
  enabled = !!settings.recording;
  events = settings.events || [];
  $("toggle").textContent = enabled ? "Stop logging" : "Start logging";
  $("state").textContent =
    (enabled ? "Logging on" : "Logging off") +
    " · " +
    events.length +
    " entries";
  $("save").disabled = $("clear").disabled = !events.length;
  const main = document.querySelector("main");
  main.replaceChildren();
  for (const e of events) {
    const row = document.createElement("article");
    function line(tag, text) {
      const element = document.createElement(tag);
      element.textContent = text;
      row.append(element);
    }
    line(
      "small",
      [
        new Date(e.time).toLocaleString(),
        e.build && "Iris " + e.build,
        e.route,
        e.stage,
        e.category,
        e.outcome,
        e.display,
        e.ms + " ms",
        e.onsetMs != null && e.onsetMs + " ms from speech start",
        e.schedule,
      ]
        .filter(Boolean)
        .join(" · "),
    );
    line("strong", e.heard);
    if (e.editor || e.visibleRows != null)
      line(
        "small",
        [
          e.editor && "Editor — " + e.editor,
          e.visibleRows != null && e.visibleRows + " visible items",
        ]
          .filter(Boolean)
          .join(" · "),
      );
    if (e.command && e.command !== e.heard)
      line("small", "Interpreted as “" + e.command + "”");
    if (e.proposal) line("small", "Haiku proposed " + e.proposal);
    line("div", e.response);
    main.append(row);
  }
}
async function change(action) {
  if (!(await chrome.runtime.sendMessage({ action })))
    $("state").textContent = "Could not update logging.";
}
$("toggle").onclick = () => change(enabled ? "stop" : "start");
$("chime").onchange = () =>
  chrome.storage.local.set({ chime: $("chime").checked });
$("autoSend").onchange = () =>
  chrome.storage.local.set({ autoSend: $("autoSend").checked });
$("clear").onclick = () => {
  if (confirm("Delete all Iris diagnostic entries?")) change("clear");
};
$("save").onclick = () => {
  const a = document.createElement("a");
  a.download = "iris-diagnostics.json";
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(events, null, 2)], { type: "application/json" }),
  );
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
chrome.storage.onChanged.addListener(render);
render();
$("screenshots").onchange = async () => {
  const access = { origins: ["<all_urls>"] };
  const requested = $("screenshots").checked;
  const granted = requested && await chrome.permissions.request(access).catch(() => false);
  // Removing <all_urls> can also revoke required HTTP(S) access until restart.
  // The capture path checks this setting before and after taking the image.
  await chrome.storage.local.set({ screenshots: granted });
  $("permission").textContent = requested && !granted ? "Permission denied. Screenshots remain off." : "";
  await render();
};

const teachingMode = $("teachingScreenshots");
async function showTeachingMode() {
  teachingMode.value = await teachingScreenshotMode();
}
teachingMode.onchange = async () => {
  const mode = teachingMode.value;
  teachingMode.disabled = true;
  try {
    const denied = mode !== "never" &&
      !await chrome.permissions.request({ origins: ["<all_urls>"] }).catch(() => false);
    await chrome.storage.local.set({ teachingScreenshots: denied ? "never" : mode });
    $("teachingPermission").textContent = denied
      ? "Permission denied. Teaching screenshots remain off."
      : "";
  } finally {
    teachingMode.disabled = false;
    await showTeachingMode();
  }
};
chrome.storage.onChanged.addListener((changes) => {
  if (changes.teachingScreenshots) showTeachingMode();
});
chrome.permissions.onRemoved.addListener(showTeachingMode);
chrome.permissions.onAdded.addListener(showTeachingMode);
showTeachingMode();
