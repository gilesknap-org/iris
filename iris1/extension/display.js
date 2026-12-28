const panel = document.createElement("div");
panel.style.cssText =
  "all:initial;position:fixed;top:12px;right:12px;z-index:2147483647";
const root = panel.attachShadow({ mode: "open" });
root.innerHTML = `
  <style>
    section { background:#17273c;color:white;font:16px/1.45 system-ui;
      padding:16px;border-radius:10px;width:min(390px,100vw - 64px);
      box-shadow:0 3px 15px #0004;border-top:5px solid var(--tone) }
    section.guide { width:390px }
    section.guide.wide { width:1000px }
    .guide main { max-height:none;overflow:visible;grid-template-columns:1fr;gap:12px }
    .wide main { grid-template-columns:repeat(3,minmax(0,1fr)) }
    .wide main > div { display:grid;gap:12px;align-content:start }
    .guide article { padding:8px 10px }
    .guide p { margin:4px 0 }
    .guide footer { margin-top:12px;padding-top:8px }
    button { float:right;margin-left:12px;font:inherit;cursor:pointer }
    header, b { color:var(--tone);font-weight:700 }
    main { display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));
      gap:14px;max-height:min(60vh,100vh - 160px);overflow:auto;margin-top:10px }
    article { padding:10px;background:#ffffff0d;border-radius:6px }
    p { margin:6px 0 } em { color:#b8cede;font-style:normal }
    footer { border-top:1px solid #ffffff66;margin-top:18px;padding-top:10px }
    footer:empty,main:empty { display:none }
  </style>
  <section role="status"><button type="button">Stop</button><header></header>
  <main></main><footer></footer></section>`;
root.querySelector("button").onclick = stopListening;
function stopListening(event) {
  if (event.isTrusted) chrome.runtime.sendMessage("stop");
}

function messageCard(root, box, final, confirmation = false) {
  const card = document.createElement("div");
  const tone = final ? "#83ede1" : "#ffda83";
  card.style.cssText =
    "overflow-wrap:anywhere;font:16px/1.45 system-ui;background:#17273c;color:white;padding:14px;border-radius:10px;max-width:min(440px,100vw - 56px);border-top:5px solid " +
    tone;
  box.style.maxHeight = "min(60vh, 100vh - 190px)";
  const stop = document.createElement("button");
  stop.style.cssText = "float:right;font:inherit;cursor:pointer";
  stop.textContent = "Stop";
  stop.onclick = stopListening;
  const title = document.createElement("b");
  title.style.color = tone;
  title.textContent = confirmation
    ? "Waiting for approval"
    : final
      ? "Answer · Finished"
      : "Waiting for you";
  const footer = document.createElement("footer");
  footer.style.cssText =
    "border-top:1px solid #ffffff66;margin-top:18px;padding-top:10px";
  footer.textContent = confirmation
    ? "Say Yes to approve or Cancel to dismiss."
    : final
      ? "Normal dictation resumed. Say Stop to dismiss."
      : "Speak your reply or say Stop to dismiss.";
  card.append(stop, title, box, footer);
  root.append(card);
}

const basics = [
  ["Scroll down", "or Down a bit"],
  ["Click …", "Press a named button or link"],
  ["Go back", "or Go to next tab"],
  ["Press …", "Use a key, such as Press Escape"],
  ["Send it", "Send your message"],
  ["Cancel", "Remove your last dictation"],
  ["Iris …", "Ask for anything else"],
  ["Stop", "Stop, or close Help"],
];
const topics = {
  Typing: [
    ["Dictate …", "Type the exact words"],
    ["Wait", "Hold auto-send, keep the draft"],
    ["Cancel all", "Clear the box after confirmation"],
    ["Undo · Redo", "Step back or forward"],
    ["Recover draft", "Bring back unsent words"],
  ],
  Moving: [
    ["Go forward", "Next page"],
    ["Go to previous tab", "One tab left"],
    ["Open …", "Follow a link"],
    ["Iris, refresh", "Reload this tab. Save drafts first"],
    ["Focus main chat", "Return to writing"],
  ],
  Panels: [
    ["Scroll left pane down", "Move one panel"],
    ["Scroll to top", "or bottom"],
    ["More · Again", "Repeat the last scroll"],
    ["Hide … · Close …", "Or Toggle, Collapse"],
    ["Resize left panel", "Say how much, e.g. 20% smaller"],
  ],
  Keys: [
    ["Press control plus", "Zoom in"],
    ["Press control zero", "Normal zoom"],
    ["Press Tab", "Next control"],
  ],
  Learned: [
    ["Remember that", "Save what you just did"],
    ["Learned commands", "See, rename or forget"],
  ],
  Listening: [
    ["Iris off · Iris on", "Sleep and wake"],
    ["Yes · One", "Answer a question"],
    ["Right-click the icon", "Privacy, screenshots, auto-send"],
  ],
};

function helpCard(examples, title) {
  const card = document.createElement("article");
  if (title) {
    const heading = document.createElement("b");
    heading.textContent = title;
    card.append(heading);
  }
  for (const [phrase, effect] of examples) {
    const row = document.createElement("p");
    const note = document.createElement("em");
    note.textContent = " · " + effect;
    row.append(phrase, note);
    card.append(row);
  }
  return card;
}

// Keep the complete page in the viewport, including at high browser zoom.
function fitHelp() {
  section.style.zoom = "";
  if (!helpOpen || !panel.isConnected) return;
  const rect = section.getBoundingClientRect();
  section.style.zoom = Math.min(1, (innerWidth - 24) / rect.width, (innerHeight - 24) / rect.height);
}
window.addEventListener("resize", fitHelp);

// Each timer owns just its own node. A ready message cannot restart its lifetime.
let toast;
function showToast(text, until, offer) {
  toast?.remove();
  if (offer) {
    text = `Heard “${offer}”. Say “Remember that” to keep this.`;
    until = Infinity; // The next utterance removes it.
  }
  const remaining = until - Date.now();
  if (!text || !(remaining > 0)) return;
  const host = document.createElement("div");
  toast = host;
  host.style.cssText =
    "all:initial;position:fixed;bottom:10px;left:8px;z-index:2147483647;pointer-events:none";
  const line = document.createElement("div");
  line.setAttribute("role", "status");
  line.style.cssText =
    "background:#17273c;color:white;border-radius:8px;padding:8px;white-space:nowrap;font:16px system-ui";
  if (offer) line.style.whiteSpace = "normal";
  line.style.overflowWrap = "anywhere";
  const root = host.attachShadow({ mode: offer ? "closed" : "open" });
  if (offer) privateText(root, line, text);
  else line.textContent = text;
  root.append(line);
  document.documentElement.append(host);
  if (host.offsetWidth > innerWidth - 16)
    line.style.fontSize =
      Math.max(
        1,
        Math.floor((16 * (innerWidth - 32)) / (host.offsetWidth - 16)),
      ) + "px";
  if (!offer) setTimeout(() => host.remove(), remaining);
}

const section = root.querySelector("section");
const body = root.querySelector("main");

// Keep the local list out of page scripts and page observations.
const listHost = document.createElement("div");
const list = listHost.attachShadow({ mode: "closed" });
listHost.style.overflowWrap = "anywhere";

let commandPage = 0;
const pageSize = 6;
function showCommands(commands, note) {
  const pages = Math.max(1, Math.ceil(commands.length / pageSize));
  commandPage = Math.min(commandPage, pages - 1);
  const start = commandPage * pageSize;
  list.replaceChildren();
  if (note) {
    const prompt = document.createElement("b");
    prompt.style.cssText = "display:block;position:sticky;top:0;background:#17273c;color:#83ede1";
    prompt.textContent = note;
    list.append(prompt);
  }
  if (!commands.length)
    list.append(
      "No learned commands here. Close Help, navigate by voice, then say “Remember that”.",
    );
  if (pages > 1) list.append("Page " + (commandPage + 1) + " of " + pages);
  for (const [index, [phrase, slot]] of commands.slice(start, start + pageSize).entries()) {
    const row = document.createElement("div");
    row.style.marginTop = "10px";
    row.append(start + index + 1 + ". Iris " + phrase);
    if (slot) {
      const example = slot === "number" ? "forty two" : "blue sky";
      row.append(" [" + slot + "] · e.g. Iris " + phrase + " " + example);
    }
    list.append(row);
  }
  fitHelp();
}

// Help status is broadcast to every tab. Keep the return target in the
// focused document only, across topic changes and list updates.
let helpOpen = false,
  helpTarget;
// A later click on Stop must not undo an editor switch made during Help.
document.addEventListener("focusin", (event) => {
  const el = event.composedPath()[0];
  if (helpTarget && el.matches?.(editors)) helpTarget.el = el;
});
function helpFocus(open, activeTab) {
  if (helpOpen === open) return;
  helpOpen = open;
  if (open) {
    if (activeTab && document.hasFocus())
      helpTarget = { el: focusedElement(), url: location.href };
    return;
  }
  const target = helpTarget;
  helpTarget = null;
  if (
    target &&
    activeTab &&
    document.hasFocus() &&
    target.url === location.href &&
    [document.body, panel].includes(document.activeElement) &&
    target.el !== document.body &&
    visible(target.el)
  ) {
    if (target.el.isContentEditable) focusEditor(target.el);
    else target.el.focus({ preventScroll: true });
  }
}

function show({ state, activeTab, help = "", helpScroll, toast, toastUntil, offer }) {
  if (!state) return;
  // Neither another site nor its dictation should meet an offer from this one.
  if (offer && offer[0] !== location.origin) {
    chrome.runtime.sendMessage("offerLeft");
    offer = null;
  }
  showToast(toast, toastUntil, offer?.[1]);
  const guide = state === "help";
  helpFocus(guide, activeTab);
  const waiting = state === "question";
  if (waiting && (notice || active?.preview?.isConnected))
    return panel.remove();
  if (guide && help === "learned commands" && listHost.isConnected) {
    if (helpScroll) commandPage = Math.max(0, commandPage + helpScroll);
    list.querySelector("b")?.remove();
    if (document.hasFocus()) chrome.runtime.sendMessage("commands");
    return;
  }
  if (!guide && !waiting) return panel.remove();
  body.replaceChildren();
  section.classList.toggle("guide", guide);
  section.classList.toggle("wide", guide && !!help && help !== "learned commands");
  section.style.setProperty(
    "--tone",
    guide ? "#83ede1" : waiting ? "#ffda83" : "#ffadad",
  );
  root.querySelector("header").textContent = guide
    ? "Iris 2.0.0 Beta 2 · Help"
    : "Waiting for you";
  const footer = root.querySelector("footer");
  footer.textContent = "";
  if (guide && help === "learned commands") {
    commandPage = 0;
    body.append(listHost);
    list.replaceChildren(
      "Learned commands · Open Help on this site to see your list.",
    );
    root.querySelector("header").textContent = "Learned commands · This site";
    footer.textContent =
      "Rename one to … · Forget one · Next · Previous · Back · Cancel edit or close Help";
    if (document.hasFocus()) chrome.runtime.sendMessage("commands");
  } else if (guide && help) {
    root.querySelector("header").textContent = "Iris · More help";
    for (const pair of [["Typing", "Learned"], ["Moving", "Listening"], ["Panels", "Keys"]]) {
      const column = document.createElement("div");
      for (const title of pair) column.append(helpCard(topics[title], title));
      body.append(column);
    }
    footer.textContent = "Say Back, or Stop to close.";
  } else if (guide) {
    body.append(helpCard(basics));
    footer.textContent = "Say “More help” for everything else.";
  } else {
    body.textContent = help;
    footer.textContent = "Speak your reply or say Stop.";
  }
  if (!panel.isConnected) document.documentElement.append(panel);
  fitHelp();
}

let displayRevision = 0;
chrome.runtime.onMessage.addListener((message) => {
  if (
    message.editCommands &&
    listHost.isConnected &&
    takeMark(message.token, message.editCommands, focusedElement())?.private === false &&
    !protectedFocus()
  )
    chrome.runtime.sendMessage(message);
  if (message.commands && listHost.isConnected)
    showCommands(message.commands, message.commandNote);
  if (message.state) {
    displayRevision++;
    show(message);
  }
});
window.addEventListener("pageshow", async () => {
  const revision = ++displayRevision;
  const message = await chrome.runtime.sendMessage("ready");
  if (revision === displayRevision) show(message);
});

// Stack independent notices so a long task cannot cover the privacy notice.
const corner = document.createElement("div");
corner.style.cssText =
  "all:initial;position:fixed;bottom:12px;right:12px;z-index:2147483647;pointer-events:none;display:flex;flex-direction:column;align-items:flex-end;gap:8px";
const cornerRoot = corner.attachShadow({ mode: "closed" });
function updateCorner() {
  if (!cornerRoot.childElementCount) corner.remove();
  else if (!corner.isConnected) document.documentElement.append(corner);
}
let shares = 0, shareTimer;
const shareLabel = document.createElement("strong");
shareLabel.style.cssText =
  "padding:10px;background:#17273c;color:white;font: bold 16px system-ui";
function indicateShare() {
  shareLabel.textContent = "Sharing unmasked screenshot " + ++shares;
  cornerRoot.append(shareLabel);
  updateCorner();
  clearTimeout(shareTimer);
  shareTimer = setTimeout(() => {
    shareLabel.remove();
    updateCorner();
  }, 3500);
  return { ok: true };
}
