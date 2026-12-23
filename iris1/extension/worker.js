let port;
let current = { state: "off" };
const labels = {
  off: ["", "Click to listen"],
  starting: ["…", "Starting local speech"],
  listening: ["ON", "Listening · Say Help"],
  stopped: ["ON", "Stopped · Listening"],
  help: ["ON", "Listening · Help"],
  unsupported: ["ON", "Listening · Only listening controls are available. Say Help."],
  standby: ["ZZ", "Standby · Click or say Iris on to wake"],
  lost: ["!", "Disconnected · Click to retry"],
};

function display(message) {
  current = message;
  const [text, title] = labels[message.state];
  chrome.action.setBadgeText({ text });
  chrome.action.setTitle({ title: "Iris 1 · " + title });
  chrome.tabs.query({}).then(tabs => {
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
  const session = chrome.runtime.connectNative("org.gilesknap.iris1_lab");
  port = session;
  session.onMessage.addListener(message => {
    if (session === port) display(message);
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
  if (message === "ready") reply(view());
});
