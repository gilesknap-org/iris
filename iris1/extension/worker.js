let port;
let current = { state: "off" };
const labels = {
  off: ["", "Click to listen"],
  starting: ["…", "Starting local speech"],
  listening: ["ON", "Listening · Say Help"],
  stopped: ["ON", "Stopped · Listening"],
  help: ["ON", "Listening · Help"],
  question: ["?", "Waiting for your answer"],
  countdown: ["2", "Auto-send"],
  standby: ["ZZ", "Standby · Click or say Iris on to wake"],
  lost: ["!", "Disconnected · Click to retry"],
};

function display({ calls, elapsedMs, ...message }) {
  current = message;
  if (message.auto !== undefined)
    chrome.contextMenus.update("auto", {
      checked: message.auto,
      enabled: true,
    });
  if (["lost", "off", "starting"].includes(message.state)) {
    clearView();
    chrome.contextMenus.update("auto", { enabled: false });
  }
  const [text, title] = labels[message.state];
  chrome.action.setBadgeText({ text });
  const timing =
    calls === undefined
      ? ""
      : " · Haiku attempts " + calls + " · " + elapsedMs + " ms";
  chrome.action.setTitle({ title: "Iris 1 · " + title + timing });
  chrome.tabs.query({}).then((tabs) => {
    for (const tab of tabs) {
      chrome.tabs.sendMessage(tab.id, view()).catch(() => {}); // Restricted pages
    }
  });
}

function view() {
  return { ...current, title: labels[current.state][1] };
}

function toggle() {
  if (port) {
    if (current.state === "standby") return port.postMessage("wake");
    port.disconnect();
    port = undefined;
    display({ state: "off" });
    return;
  }
  display({ state: "starting" });
  const session = chrome.runtime.connectNative("org.gilesknap.iris1_m3_lab");
  port = session;
  refreshSite();
  session.onMessage.addListener((message) => {
    if (session !== port) return;
    if ("site" in message) {
      if (message.site === menuSite)
        chrome.contextMenus.update("local", {
          checked: message.disabled,
          enabled: true,
        });
    } else if ("onset" in message) markOnset(message.onset);
    else if ("reset" in message) {
      clearView();
      request = message.reset;
    } else if (message.op) {
      dispatch(session, message);
    } else display(message);
  });
  session.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    if (session === port) {
      port = undefined;
      display({ state: "lost" });
    }
  });
}

chrome.action.onClicked.addListener(toggle);
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message === "stop") port?.postMessage("stop");
  if (message === "ready") {
    reply(view());
    refreshSite();
  }
});

let menuSite;
async function refreshSite() {
  menuSite = undefined;
  if (!port) return;
  chrome.contextMenus.update("local", { enabled: false });
  const [tab] = await chrome.tabs.query({
    active: true,
    lastFocusedWindow: true,
  });
  if (!tab || tab.incognito) return;
  const site = await chrome.tabs
    .sendMessage(tab.id, { op: "site" }, { frameId: 0 })
    .catch(() => null);
  if (site && port) {
    menuSite = site;
    port.postMessage({ site });
  }
}
chrome.tabs.onActivated.addListener(refreshSite);
chrome.windows.onFocusChanged.addListener(refreshSite);

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "local",
    title: "Keep this site local only",
    contexts: ["action"],
    type: "checkbox",
    enabled: false,
  });
  chrome.contextMenus.create({
    id: "auto",
    title: "Auto-send after two seconds",
    contexts: ["action"],
    type: "checkbox",
    enabled: false,
  });
});
chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId === "local" && port) {
    const site = await chrome.tabs
      .sendMessage(tab.id, { op: "site" }, { frameId: 0 })
      .catch(() => null);
    if (site && site === menuSite)
      port?.postMessage({ site, disabled: info.checked });
    refreshSite();
  }
  if (info.menuItemId === "auto") port?.postMessage({ auto: info.checked });
});

let request,
  viewTab,
  lastStep = 0,
  changed = 0;
chrome.tabs.onActivated.addListener(() => (changed = Date.now()));
chrome.windows.onFocusChanged.addListener(() => (changed = Date.now()));

function clearView() {
  if (viewTab)
    chrome.tabs
      .sendMessage(viewTab.id, { op: "clear", token: viewTab.token })
      .catch(() => {});
  viewTab = undefined;
  request = undefined;
  lastStep = 0;
}

// Bind the exact document and focus while recognition is still running.
const onsets = new Map();
function markOnset(started) {
  const binding = (async () => {
    const [tab] = await chrome.tabs.query({
      active: true,
      lastFocusedWindow: true,
    });
    if (!tab || changed > started) return;
    const token = crypto.randomUUID();
    await chrome.tabs
      .sendMessage(tab.id, { op: "mark", token, started }, { frameId: 0 })
      .catch(() => {});
    return { id: tab.id, token, started };
  })().catch(() => null);
  onsets.set(started, binding);
  // Recognition may finish while the following utterance is already starting.
  if (onsets.size > 128) onsets.delete(onsets.keys().next().value);
}

async function dispatch(session, msg) {
  const valid = () => port === session && request === msg.request;
  if (!valid() || msg.step <= lastStep) return;
  lastStep = msg.step;
  let result;
  try {
    const window = await chrome.windows.getLastFocused();
    const [tab] = await chrome.tabs.query({
      active: true,
      windowId: window.id,
    });
    if (!valid() || !window.focused || !tab) return;
    if (msg.op === "capture") {
      if (changed > msg.started) return;
      const binding = await onsets.get(msg.started);
      if (!valid() || binding?.started !== msg.started) return;
      viewTab = binding;
    }
    const target = viewTab;
    if (!target || target.id !== tab.id || changed > target.started) return;
    const send = (data) =>
      chrome.tabs.sendMessage(
        tab.id,
        { ...data, token: target.token },
        { frameId: 0 },
      );
    if (["next_tab", "previous_tab", "back", "forward"].includes(msg.op)) {
      const tabs = await chrome.tabs.query({ windowId: window.id });
      if (
        (msg.model || ["back", "forward"].includes(msg.op)) &&
        !(await send({ op: "check", model: msg.model }))?.ok
      )
        return;
      if (
        !valid() ||
        changed > target.started ||
        !tabs.some((t) => t.id === target.id && t.active)
      )
        return;
      if (msg.op === "back") await chrome.tabs.goBack(tab.id);
      else if (msg.op === "forward") await chrome.tabs.goForward(tab.id);
      else {
        const offset = msg.op === "next_tab" ? 1 : -1;
        await chrome.tabs.update(
          tabs[(tab.index + offset + tabs.length) % tabs.length].id,
          { active: true },
        );
      }
      result = { note: "Navigation requested" };
    } else {
      result = await send(msg);
      if (msg.op === "capture" && result)
        result.private = tab.incognito || result.private;
      if (msg.op === "cloudCheck" && tab.incognito) result = null;
      if (
        result?.expires &&
        (changed > target.started ||
          !(await chrome.windows.get(window.id)).focused)
      )
        result = null;
    }
  } catch {
    result = null;
  } finally {
    if (valid()) session.postMessage({ step: msg.step, result });
  }
}
