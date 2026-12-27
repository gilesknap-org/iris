const panel = document.createElement("div");
panel.style.cssText =
  "all:initial;position:fixed;top:12px;right:12px;z-index:2147483647";
const root = panel.attachShadow({ mode: "open" });
root.innerHTML = `
  <style>
    section { background:#17273c;color:white;font:16px/1.45 system-ui;
      padding:16px;border-radius:10px;width:min(390px,100vw - 64px);
      box-shadow:0 3px 15px #0004;border-top:5px solid var(--tone) }
    section.wide { width:min(940px,100vw - 64px) }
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
      : "Speak your reply or say Back to dismiss.";
  card.append(stop, title, box, footer);
  root.append(card);
}

const topics = {
  "learned commands": [
    ["Iris learn …", "Teach a command"],
    ["Help learned commands", "See commands saved on this site"],
  ],
  voice: [
    ["Iris off", "Standby · mic stays on"],
    ["Iris on", "Wake"],
    ["Stop", "Dismiss and keep listening"],
    ["Click the ON icon", "Disconnect the microphone"],
  ],
  drafts: [
    ["Dictate …", "Insert literal words"],
    ["Wait", "Cancel ↵ and keep the draft"],
    ["Cancel", "Remove unchanged dictation"],
    ["Cancel all", "Confirm clearing the focused field"],
    ["Recover draft", "Restore unsent words without sending"],
    ["Send it", "Press Enter now"],
  ],
  navigation: [
    ["Click …", "Activate a labelled control"],
    ["Next tab", "Move one tab right"],
    ["Back", "Previous page"],
    ["Press Tab", "Move focus"],
  ],
  panes: [
    ["Focus main editor", "Return to writing"],
    ["Toggle side chat", "Show or hide a pane"],
    ["Scroll right pane down", "Move one pane"],
    ["Scroll to top", "Return to the start"],
  ],
  replies: [
    ["One", "Choose the first numbered item"],
    ["Yes", "Approve a reviewed action"],
    ["Cancel", "Dismiss the question"],
    ["Resume", "Continue after Hold on"],
  ],
  privacy: [
    ["Iris describe this page", "Share visible context with Haiku"],
    [
      "Right-click the icon",
      "Set local-only mode for a site, screenshot access or auto-send",
    ],
  ],
};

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

function showCommands(commands, note) {
  list.replaceChildren();
  if (note) {
    const prompt = document.createElement("b");
    prompt.style.cssText = "display:block;position:sticky;top:0;background:#17273c;color:#83ede1";
    prompt.textContent = note;
    list.append(prompt);
  }
  if (!commands.length)
    list.append(
      "No learned commands here. Say “Iris learn open files”, click the controls, then say Done and Save.",
    );
  for (const [index, [phrase, slot]] of commands.entries()) {
    const row = document.createElement("div");
    row.style.marginTop = "10px";
    row.append(index + 1 + ". Iris " + phrase);
    if (slot) {
      const example = slot === "number" ? "forty two" : "blue sky";
      row.append(" [" + slot + "] · e.g. Iris " + phrase + " " + example);
    }
    list.append(row);
  }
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

function show({ state, activeTab, help = "", helpScroll, paused, toast, toastUntil, offer }) {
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
  if (waiting && !paused && (notice || active?.preview?.isConnected))
    return panel.remove();
  if (guide && help === "learned commands" && listHost.isConnected) {
    if (helpScroll) body.scrollBy(0, helpScroll * body.clientHeight * 0.85);
    else {
      list.querySelector("b")?.remove();
      if (document.hasFocus()) chrome.runtime.sendMessage("commands");
    }
    return;
  }
  if (!guide && !waiting) return panel.remove();
  body.replaceChildren();
  section.classList.toggle("wide", guide && !help);
  section.style.setProperty(
    "--tone",
    guide ? "#83ede1" : waiting ? "#ffda83" : "#ffadad",
  );
  root.querySelector("header").textContent = guide
    ? "Iris 2.0.0 Beta 1 · Help"
    : "Waiting for you";
  const footer = root.querySelector("footer");
  footer.textContent = "";
  if (guide && help === "learned commands") {
    body.append(listHost);
    list.replaceChildren(
      "Learned commands · Open Help on this site to see your list.",
    );
    root.querySelector("header").textContent = "Learned commands · This site";
    footer.textContent =
      "Rename one to … · Forget one · Next · Previous · Back · Cancel edit or close Help";
    if (document.hasFocus()) chrome.runtime.sendMessage("commands");
  } else if (guide) {
    for (const [name, examples] of Object.entries(topics)) {
      if (help && help !== name) continue;
      const card = document.createElement("article");
      const title = document.createElement("b");
      title.textContent = "Help " + name;
      card.append(title);
      for (const [phrase, effect] of examples) {
        const row = document.createElement("p");
        const note = document.createElement("em");
        note.textContent = " · " + effect;
        row.append(phrase, note);
        card.append(row);
      }
      body.append(card);
    }
    footer.textContent = help
      ? "Say Back for all topics, or Stop or Cancel to dismiss."
      : "Say Help drafts or another topic. Back, Stop or Cancel dismisses Help.";
  } else {
    body.textContent = help;
    footer.textContent = paused
      ? "Say Resume or Cancel."
      : "Speak your reply or say Cancel.";
  }
  if (!panel.isConnected) document.documentElement.append(panel);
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

// Keep the share indicator independent of listening and dialogue updates.
let shares = 0,
  shareTimer;
const share = document.createElement("div");
share.style.cssText =
  "all:initial;position:fixed;bottom:12px;right:12px;z-index:2147483647;padding:10px;background:#17273c;color:white;font:16px system-ui";
const shareLabel = document.createElement("strong");
share.attachShadow({ mode: "open" }).append(shareLabel);
function indicateShare() {
  shareLabel.textContent = "Sharing masked screenshot " + ++shares;
  document.documentElement.append(share);
  clearTimeout(shareTimer);
  shareTimer = setTimeout(() => share.remove(), 3500);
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
        el === answerHost ||
        el === notice ||
        el === active.preview
      )
        mask(el.getBoundingClientRect());
    }
  }
  return { width: innerWidth, height: innerHeight, masks };
}
