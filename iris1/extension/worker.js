// A distinct toolbar symbol when both voice extensions are pinned.
const icon = new OffscreenCanvas(32, 32);
const pen = icon.getContext("2d");
for (const [radius, color] of [
  [16, "#b14116"],
  [11, "#83ede1"],
  [6, "#231548"],
]) {
  pen.beginPath();
  pen.arc(16, 16, radius, 0, 2 * Math.PI);
  pen.fillStyle = color;
  pen.fill();
}
chrome.action.setIcon({ imageData: pen.getImageData(0, 0, 32, 32) });

let port;
let current = { state: "off" };
const labels = {
  off: ["", "Click to listen"],
  starting: ["…", "Starting local speech"],
  listening: ["ON", "Listening · Say Show help"],
  stopped: ["ON", "Stopped · Listening"],
  help: ["ON", "Listening · Help"],
  question: ["?", "Waiting for your answer"],
  processing: ["…", "Processing speech"],
  countdown: ["↵", "Auto-send · Say Wait to cancel"],
  standby: ["ZZ", "Standby · Click or say Iris on to wake"],
  lost: ["!", "Disconnected · Click to retry"],
};

function display({ calls, elapsedMs, trace = [], ...message }) {
  if (message.toast) message.toastUntil = Date.now() + 4000;
  current = message;
  if (!message.scrolling) scrollTab = undefined;
  if (message.screenshots !== undefined)
    chrome.contextMenus.update("screenshots", {
      checked: message.screenshots,
      enabled: true,
    });
  if (message.auto !== undefined)
    chrome.contextMenus.update("auto", {
      checked: message.auto,
      enabled: true,
    });
  if (["lost", "off", "starting"].includes(message.state)) {
    clearView();
    chrome.contextMenus.update("screenshots", { enabled: false });
    chrome.contextMenus.update("auto", { enabled: false });
  }
  if (message.offer && changed > lastView.started) leavePage();
  const [text, title] = labels[message.state];
  chrome.action.setBadgeText({ text: message.scrolling ? "↕" : text });
  const timing =
    calls === undefined
      ? ""
      : " · Haiku attempts " + calls + " · " + elapsedMs + " ms";
  const detail = message.toast ? " · " + message.toast : "";
  const tools = trace.length ? "\n" + trace.join(" → ") : "";
  chrome.action.setTitle({
    title: "Iris 2.0.0 Beta 2 · " + title + detail + tools + timing,
  });
  chrome.tabs.query({}).then((tabs) => {
    for (const tab of tabs) {
      chrome.tabs.sendMessage(tab.id, view(tab)).catch(() => {}); // Restricted pages
    }
  });
}

function view(tab) {
  return {
    ...current,
    // These are the user's words. Other tabs do not need them.
    offer: tab?.id === lastView?.id ? current.offer : null,
    activeTab: tab?.active,
    title: labels[current.state][1],
  };
}

const defaults = { debugMode: false, historyLength: 20, toolLimit: 15, matchThreshold: 90 };
const revisions = { debugMode: 0, historyLength: 0, toolLimit: 0, matchThreshold: 0 };
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  for (const key of Object.keys(defaults)) {
    if (!changes[key]) continue;
    revisions[key]++;
    port?.postMessage({ [key]: changes[key].newValue ?? defaults[key] });
  }
});

function toggle() {
  if (port) {
    if (current.state === "standby") return port.postMessage("wake");
    port.disconnect();
    port = undefined;
    display({ state: "off" });
    return;
  }
  display({ state: "starting" });
  const session = chrome.runtime.connectNative("org.gilesknap.iris1_beta");
  port = session;
  // Embedded in the running script so a cached worker cannot claim a newer manifest.
  session.postMessage({ workerBuild: "2.0.0.10" });
  const initial = { ...revisions };
  chrome.storage.local.get(defaults).then((settings) => {
    if (port !== session) return;
    for (const key of Object.keys(defaults)) {
      if (initial[key] === revisions[key])
        session.postMessage({ [key]: settings[key] });
    }
  });
  refreshSite();
  session.onMessage.addListener((message) => {
    if (session !== port) return;
    if ("debugDeleted" in message) {
      debugReply?.(message.debugDeleted);
      debugReply = undefined;
    } else if (message.editCommands) {
      const started = message.editCommands;
      onsets.get(started)?.then((tab) => {
        if (tab && port === session && changed <= started)
          chrome.tabs
            .sendMessage(tab.id, { editCommands: started, token: tab.token }, { frameId: 0 })
            .catch(() => {});
      });
    } else if (message.commands) {
      // Never put site-specific commands in the status broadcast or ready reply.
      chrome.tabs
        .sendMessage(
          message.tab,
          { commands: message.commands, commandNote: message.commandNote },
          { documentId: message.document },
        )
        .catch(() => {});
    } else if ("site" in message) {
      if (message.site === menuSite)
        chrome.contextMenus.update("local", {
          checked: message.disabled,
          enabled: true,
        });
    } else if ("progress" in message) sendOverlay(message);
    else if ("onset" in message) markOnset(message.onset);
    else if ("focusHint" in message) {
      onsets.get(message.focusHint)?.then((tab) => {
        if (tab && port === session && changed <= tab.started)
          chrome.tabs
            .sendMessage(tab.id, { op: "focusHint", token: tab.token }, { frameId: 0 })
            .catch(() => {});
      });
    } else if ("reset" in message) {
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
let debugReply;
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message === "deleteDebug") {
    if (sender.url !== chrome.runtime.getURL("options.html") || !port || debugReply) {
      reply(false);
      return;
    }
    debugReply = reply;
    port.postMessage({ debugMode: false, deleteDebug: true });
    setTimeout(() => {
      if (debugReply === reply) {
        debugReply = undefined;
        reply(false);
      }
    }, 3000);
    return true;
  }
  if (
    (message === "commands" || message.editCommands) &&
    sender.tab?.active &&
    !sender.tab.incognito
  )
    port?.postMessage({
      commandsFor: sender.origin,
      started: message.editCommands,
      document: sender.documentId,
      tab: sender.tab.id,
    });
  if (message === "pageLeft" && sender.tab?.id === scrollTab) leavePage();
  if (message === "offerLeft") leavePage();
  if (message === "stop") port?.postMessage("stop");
  if (message === "ready") {
    if (sender.tab && sender.frameId === 0) tabConnection(sender.tab.id, false);
    reply(view(sender.tab));
    refreshSite();
  }
});

const unreachable = new Set();
chrome.tabs.onRemoved.addListener((id) => unreachable.delete(id));

function tabConnection(tabId, missing) {
  if (missing === unreachable.has(tabId)) return;
  if (missing) unreachable.add(tabId);
  else unreachable.delete(tabId);
  chrome.action.setBadgeText({ tabId, text: missing ? "!" : null });
  chrome.action.setTitle({
    tabId,
    title: missing
      ? "Iris cannot reach this tab. Save your work, then say Iris, refresh. Some pages block extensions."
      : "",
  });
}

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
    id: "screenshots",
    title: "Allow unmasked screenshots for Haiku (includes visible secrets)",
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
  if (info.menuItemId === "screenshots" && port) {
    current.screenshots = info.checked;
    port.postMessage({ screenshots: info.checked });
  }
  if (info.menuItemId === "auto") port?.postMessage({ auto: info.checked });
});

let request,
  viewTab,
  lastView, // The tab of the finished request, where an offer belongs.
  scrollTab,
  lastStep = 0,
  changed = 0;
function leavePage() {
  if (!current.scrolling && !current.offer) return;
  current.scrolling = false;
  current.offer = null;
  chrome.action.setBadgeText({ text: labels[current.state][0] });
  port?.postMessage({ pageLeft: true });
}
function changeFocus() {
  changed = Date.now();
  leavePage();
}
chrome.tabs.onActivated.addListener(changeFocus);
chrome.windows.onFocusChanged.addListener(changeFocus);
let lastActiveLoad = 0;
chrome.tabs.onUpdated.addListener((id, change, tab) => {
  if (tab.active && change.status === "loading") lastActiveLoad = Date.now();
  if (id === scrollTab && change.status === "loading") leavePage();
});

function clearView() {
  lastView = viewTab ?? lastView;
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
      if (msg.scroll) scrollTab = tab.id;
    }
    const target = viewTab;
    if (!target || target.id !== tab.id || changed > target.started) return;
    const send = (data) =>
      chrome.tabs.sendMessage(
        tab.id,
        { ...data, token: target.token },
        { frameId: 0 },
      );
    if (msg.op === "refresh" && !msg.model) {
      if (lastActiveLoad > target.started) return;
      await chrome.tabs.reload(tab.id);
      result = { note: "Refresh requested" };
    } else if (msg.op === "replyCheck") {
      if (tab.incognito || !(msg.started > target.started)) return;
      const binding = await onsets.get(msg.started);
      if (!valid() || binding?.id !== target.id || changed > target.started)
        return;
      const reply = await send({ ...msg, replyToken: binding.token });
      if (changed <= target.started) result = reply;
    } else if (msg.op === "screenshot") {
      result = await screenshot(
        tab,
        msg,
        send,
        () => valid() && current.screenshots && changed <= target.started,
      );
    } else if (
      ["next_tab", "previous_tab", "back", "forward"].includes(msg.op)
    ) {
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
      if (msg.op === "back" || msg.op === "forward") {
        try {
          result = await send(msg);
        } catch (error) {
          // Chrome can cache the outgoing page before its pagehide reply.
          // This signals departure, not verification of the destination.
          if (
            error.message !==
            "The page keeping the extension port is moved into back/forward cache, so the message channel is closed."
          )
            throw error;
          result = { status: "dispatched", note: "Navigation requested" };
        }
      } else {
        const offset = msg.op === "next_tab" ? 1 : -1;
        await chrome.tabs.update(
          tabs[(tab.index + offset + tabs.length) % tabs.length].id,
          { active: true },
        );
        result = { note: "Navigation requested" };
      }
    } else {
      if (msg.op === "capture") {
        try {
          result = await send(msg);
          tabConnection(tab.id, false);
          if (result) result.private = tab.incognito || result.private;
        } catch (error) {
          if (!error.message.includes("Receiving end does not exist")) throw error;
          tabConnection(tab.id, true);
          result = { unreachable: true, private: true };
        }
      } else result = await send(msg);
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

function sendOverlay(message) {
  if (viewTab && message.request === request)
    return chrome.tabs
      .sendMessage(
        viewTab.id,
        {
          op: "progress",
          progress: message.progress,
          activity: message.activity,
          transcript: message.preview,
          token: viewTab.token,
        },
        { frameId: 0 },
      )
      .catch(() => {});
}

// No tabs or permanent host permission. A URL is visible here only while
// Chrome grants access to this tab. captureVisibleTab enforces the grant too.
async function screenshot(tab, msg, send, valid) {
  const permitted = async () => {
    const now = await chrome.tabs.get(tab.id);
    return (
      valid() &&
      now.active &&
      !now.incognito &&
      now.url &&
      new URL(now.url).origin === msg.scope
    );
  };
  const viewport = () => send({ op: "viewport", model: true, view: msg.view });
  if (!(await permitted())) return;
  const before = await viewport();
  if (!before?.width || !before.height || !(await permitted())) return;
  const url = await chrome.tabs.captureVisibleTab(tab.windowId, {
    format: "png",
  });
  if (!(await permitted()) || JSON.stringify(before) !== JSON.stringify(await viewport()))
    return;

  const bitmap = await createImageBitmap(await (await fetch(url)).blob());
  let image = url.split(",")[1];
  let width = bitmap.width;
  try {
    if (Math.abs(bitmap.height - before.height * (width / before.width)) > 2)
      return;
    // Keep the full viewport within the native message limit, including base64.
    while (image.length > 1024 * 1024 - 4096) {
      width = Math.floor(width * 0.75);
      if (!width || !valid()) return;
      const height = Math.max(1, Math.round(bitmap.height * width / bitmap.width));
      const canvas = new OffscreenCanvas(width, height);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, width, height);
      const png = await canvas.convertToBlob({ type: "image/png" });
      image = new Uint8Array(await png.arrayBuffer()).toBase64();
    }
  } finally {
    bitmap.close();
  }
  if (
    !(await permitted()) ||
    !(await send({ op: "shared", model: true, view: msg.view }))?.ok ||
    !valid()
  )
    return;
  return { view: msg.view, scale: width / before.width, image };
}
