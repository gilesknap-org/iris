importScripts("keys.js", "page.js", "editor.js", "history.js");
// A distinct toolbar symbol when both voice extensions are pinned.
const icon = new OffscreenCanvas(32, 32);
const pen = icon.getContext("2d");
for (const [radius, color] of [
  [16, "#4430a0"],
  [11, "#83ede1"],
  [6, "#231548"],
]) {
  pen.beginPath();
  pen.arc(16, 16, radius, 0, 2 * Math.PI);
  pen.fillStyle = color;
  pen.fill();
}
chrome.action.setIcon({ imageData: pen.getImageData(0, 0, 32, 32) });

let listener;
let pending;
chrome.runtime.onMessage.addListener(({ cancelledDraft }, sender) => {
  if (
    pending &&
    pending.id === cancelledDraft &&
    sender.tab?.id === pending.target.tabId
  ) {
    pending = null;
    feedback("OK", "Draft kept");
  }
});
function interruptSend(action = "cancel", active) {
  const draft = pending;
  pending = null;
  if (draft) return finishDraft(draft, action, active);
}
let standby = false;
const help =
  "Say “Help” for commands. Say “Iris off” or “Iris stop” for standby. Click to turn off the mic.";

function status(text, title, color = "#126451") {
  chrome.action.setBadgeBackgroundColor({ color });
  chrome.action.setBadgeText({ text });
  chrome.action.setTitle({ title: "Iris • " + title });
}

async function feedback(
  badge,
  message,
  context = {},
  log,
  outcome = "completed",
) {
  message = message
    .replace(/\b(?:https?|file|chrome-extension):\/\/\S+/gi, "[address]")
    .replace(/[ \t]+(?=•\s|\d+[.)]\s)/g, "\n");
  const color =
    badge === "!" ? "#963021" : badge === "?" ? "#995900" : "#126451";
  status(badge, message + ". " + help, color);
  try {
    if (log) log.entry.display = "toolbar";
    if (context.keepNotice) return;
    let target = context.target;
    if (!target) {
      const [tab] = await chrome.tabs.query({
        active: true,
        lastFocusedWindow: true,
      });
      if (!tab || !/^https?:/.test(tab.url || "")) return;
      target = { tabId: tab.id };
    }
    if (context.active && !context.active()) return;
    const [notice] = await chrome.scripting.executeScript({
      target,
      func: showNotice,
      args: [message, badge === "OK" && !context.answer],
    });
    if (log && notice?.result) log.entry.display = "toast";
  } catch {
    // Chrome blocks injection on restricted pages and during some navigations.
    // The toolbar still carries the result.
  } finally {
    log?.finish(outcome, message);
  }
}

function toggle() {
  if (listener) {
    if (standby) {
      listener.postMessage({ wake: true });
      return;
    }
    clearPrompt();
    interruptSend();
    listener.disconnect();
    listener = undefined;
    status("", "Click to start listening");
    return;
  }
  status("…", "Starting local microphone");
  standby = false;
  const port = chrome.runtime.connectNative("org.gilesknap.iris");
  listener = port;
  port.onDisconnect.addListener(() => {
    const error = chrome.runtime.lastError?.message;
    if (port !== listener) return;
    clearPrompt();
    interruptSend();
    listener = undefined;
    feedback(
      "!",
      error || "Microphone stopped. Click to retry.",
      {},
      logEntry("[microphone]", undefined, "microphone"),
      "disconnected",
    );
  });
  let revision = 0;
  let editor;
  let retained;
  let interrupted = false;
  let answering;
  let lastInsertion = 0,
    onset = 0;
  port.onMessage.addListener(
    async ({
      ready,
      awake,
      command,
      speaking,
      phrase,
      draft,
      unmatched,
      check,
      transcript,
      addressed,
    }) => {
      if (listener !== port) return;
      const current = ++revision;
      const active = () => listener === port && current === revision;
      if (speaking) {
        answering = confirmation;
        onset = performance.now();
        interrupted =
          !!pending ||
          (performance.now() - lastInsertion < 2000 && lastInsertion > 0);
        lastInsertion = 0;
        if (pending) retained = pending;
        const pause = interruptSend("pause");
        editor = Promise.resolve(pause)
          .then(captureEditor)
          .catch(() => ({ mode: "blocked" }));
        return status("MIC", "Hearing speech…", "#3846b5");
      }
      if (answering || confirmation) {
        editor = null;
        const approve =
          answering && answering === confirmation && phrase === "confirm";
        answering = null;
        if (confirmation) await answerShortcut(approve);
        else status("OK", "Shortcut cancelled");
        if (!awake && awake !== false && !ready) return;
      }
      const start = editor;
      editor = null;
      standby = awake === false;
      if (standby || ready || awake || check) {
        clearPrompt();
        interruptSend();
        const result = standby
          ? "Standby"
          : check
            ? "Microphone and speech recognition working"
            : "Listening";
        const log = logEntry(transcript);
        if (check) return feedback("OK", result, { active }, log, "mode");
        log?.finish("mode", result);
        if (standby)
          return status(
            "ZZ",
            "Standby. Click or say “Hey Iris” to wake.",
            "#54506c",
          );
        return status("ON", result + ". " + help);
      }
      const log = logEntry(transcript, command);
      const target = (await start) || { mode: "missed" };
      if (log) {
        log.entry.editor = target.mode;
        log.entry.onsetMs = Math.round(performance.now() - onset);
      }
      const superseded = () =>
        log?.finish("superseded", "New speech or microphone stopped");
      if (!active()) return superseded();
      if (target.mode === "hints") {
        const [frame] = await chrome.scripting
          .executeScript({
            target: target.target,
            func: pageCommand,
            args: [hintLetters(phrase) || "cancel", "hint"],
          })
          .catch(() => []);
        const action = frame?.result;
        return feedback(
          action?.text ? "OK" : "?",
          action?.text || action?.error || "Hints cancelled",
          { active, target: target.target },
          log,
        );
      }
      if (target.mode === "guide") {
        await chrome.scripting
          .executeScript({
            target: target.target,
            func: (word) => globalThis.irisPage?.guide?.render(word),
            args: [phrase || draft || "help"],
          })
          .catch(() => {});
        status("OK", "Help");
        return log?.finish("completed", "Help");
      }
      if (phrase?.startsWith("click ") && hintLetters(phrase))
        return feedback(
          "?",
          "Hints expired. Say Iris show links first",
          { active },
          log,
          "cancelled",
        );
      if (interrupted && !transcript) {
        status("ON", "Listening");
        return log?.finish("cancelled", "Empty follow-up. Draft kept");
      }
      if (/^(press|hit) enter$/.test(phrase)) draft = "send it";
      if (draft) {
        if (draft === "wait" || draft === "cancel send")
          return feedback("OK", "Draft kept", { active }, log, "cancelled");
        const saved = retained;
        retained = null;
        const erase = draft === "cancel";
        const done =
          saved &&
          saved.target.documentIds[0] === target.target?.documentIds[0] &&
          (await finishDraft(saved, erase ? "erase" : "now", active));
        return feedback(
          done ? "OK" : "?",
          done
            ? erase
              ? "Dictation removed"
              : "Pressed Enter"
            : "No unchanged draft available for that action",
          { active },
          log,
          done ? "completed" : "not completed",
        );
      }
      const focus = command?.match(
        /^(?:set focus (?:to|on)|focus(?: on)?) (?:the )?(.+)$/,
      );
      const dictate =
        !addressed &&
        transcript &&
        !isBrowserCommand(command) &&
        (!command ||
          ["editable", "preferred", "missing", "sole", "blocked"].includes(
            target.mode,
          ));
      const context = { active };
      try {
        let result;
        const chord = phrase && parseKey(phrase);
        if (command === "help" || (addressed && command === "show links")) {
          result = await navigate(command, port, active, log?.entry, context);
        } else if (
          addressed &&
          ["dictate here", "clear dictation target"].includes(command)
        ) {
          if (!target.site) throw Error("Focus a web page first");
          if (command === "dictate here") {
            const [frame] = await chrome.scripting.executeScript({
              target: target.target,
              func: (id) =>
                globalThis.irisCaret?.id === id &&
                globalThis.irisCaret.preference,
              args: [target.id],
            });
            if (!frame?.result || !active())
              throw Error("Focus a safe editor first");
            await chrome.storage.local.set({ [target.site]: frame.result });
            result = "Dictation target saved for this site";
          } else {
            await chrome.storage.local.remove(target.site);
            result = "Dictation target cleared";
          }
        } else if (chord) {
          if (chord.action) {
            context.keepNotice = true;
            result = await requestShortcut(
              target,
              phrase,
              () => listener === port && !standby,
            );
          } else result = await shortcut(target, phrase, active);
        } else if (focus && (addressed || isBrowserCommand(command))) {
          if (!target.target) throw Error("Focus a web page first");
          const [frame] = await chrome.scripting.executeScript({
            target: target.target,
            func: editorAction,
            args: [target.id, null, false, focus[1]],
          });
          if (frame?.result !== true)
            throw Error(
              frame?.result === "blocked"
                ? "Field unavailable or protected"
                : frame?.result || "Focus changed",
            );
          result = "Focused " + focus[1];
        } else if (dictate) {
          context.target = target.target;
          if (log) {
            log.entry.route = "dictation";
            log.entry.stage = "insert";
            delete log.entry.command;
          }
          if (!["editable", "preferred", "sole"].includes(target.mode)) {
            if (log) log.entry.stage = "target";
            throw Error(
              {
                missing: "Focus the preferred editor. No unique safe match",
                blocked: "Field unavailable or protected",
                multiple:
                  "Several text boxes are visible. Focus the one to dictate into",
                none: "No visible text box. Focus a text box and repeat",
                selection:
                  "Selection active. Place the caret where you want to dictate",
                control:
                  "Another control has focus. Focus a text box and repeat",
                unfocused: "Focus the Chrome page and repeat",
                unsupported: "Dictation unavailable on this page",
                missed:
                  "No target captured at speech start. Focus a text box and repeat",
              }[target.mode],
            );
          }
          const { autoSend = true } =
            await chrome.storage.local.get("autoSend");
          if (!active()) return superseded();
          lastInsertion = performance.now();
          const [insert] = await chrome.scripting.executeScript({
            target: target.target,
            func: editorAction,
            args: [target.id, transcript, autoSend, null, target.preferred],
          });
          const schedule = {
            pending: "Enter scheduled",
            background: "Background editor",
            unverified: "Draft could not be verified",
            draft: autoSend ? "Existing text preserved" : "Auto Enter disabled",
          }[insert?.result];
          if (log) log.entry.schedule = schedule || "Insertion failed";
          if (!schedule)
            throw Error(
              "Could not insert. " + (insert?.result || "insertion rejected"),
            );
          if (insert.result === "draft") retained = target;
          if (insert?.result === "pending") {
            if (log) log.entry.stage = "send";
            if (!active()) {
              await finishDraft(target, "cancel");
              return superseded();
            }
            pending = target;
            status(
              "2s",
              "Sending in two seconds. Press Escape or say Wait to cancel.",
            );
            setTimeout(() => {
              if (active() && pending === target)
                status(
                  "1s",
                  "Sending in one second. Press Escape or say Wait to cancel.",
                );
            }, 1000);
            await new Promise((resolve) => setTimeout(resolve, 2000));
            const enabled =
              (await chrome.storage.local.get("autoSend")).autoSend !== false;
            context.keepNotice = pending !== target;
            const sent =
              pending === target &&
              (await interruptSend(
                active() && enabled ? "send" : "cancel",
                active,
              ));
            result = sent ? "Pressed Enter" : "Draft kept";
          } else result = "Inserted dictation. " + schedule;
        } else {
          if (unmatched || !command)
            throw Error(
              transcript
                ? "No matching Iris command"
                : "No speech recognized. Please repeat",
            );
          result = await navigate(command, port, active, log?.entry, context);
        }
        if (!result) return superseded();
        const outcome = result === "Draft kept" ? "cancelled" : "completed";
        if (active()) return feedback("OK", result, context, log, outcome);
        log?.finish(outcome, result);
      } catch (error) {
        if (!active()) return log?.finish("superseded", error.message);
        const clarification =
          log?.entry.proposal === "clarify" &&
          !error.message.startsWith("Haiku unavailable");
        return feedback(
          "?",
          error.message,
          context,
          log,
          clarification ? "clarification" : "not completed",
        );
      }
    },
  );
}
chrome.action.onClicked.addListener(toggle);

async function navigate(
  command,
  port,
  active = () => listener === port,
  trace,
  context = {},
) {
  if (trace) trace.stage = "browser";
  const win = await chrome.windows.getLastFocused();
  if (!win.focused) throw Error("Focus Chrome first");
  const tabs = await chrome.tabs.query({ windowId: win.id });
  const tab = tabs.find((t) => t.active);
  if (!tab || !active()) throw Error("Window changed");
  if (["next tab", "previous tab"].includes(command)) {
    const target = tabs.find(
      (t) => t.index === tab.index + (command === "next tab" ? 1 : -1),
    );
    if (!target) throw Error("No adjacent tab");
    await chrome.tabs.update(target.id, { active: true });
    return command;
  }
  if (!/^https?:/.test(tab.url || "")) throw Error("Focus a web page first");
  context.target = { tabId: tab.id };
  if (trace) trace.stage = "page";
  const id = crypto.randomUUID();
  const [first] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: pageCommand,
    args: [command, id],
  });
  if (!active()) return;
  if (!first?.result) throw Error("Page unavailable or focus changed");
  context.target.documentIds = [first.documentId];
  context.keepNotice = first.result.keepNotice;
  if (first.result.error) throw Error(first.result.error);
  context.answer = first.result.answer;
  if (!first.result.rows) return first.result.text;
  if (trace) {
    trace.route = "Haiku";
    trace.stage = "model";
    trace.visibleRows = Object.keys(first.result.rows).length;
  }
  status("AI", "Asking Haiku about the visible page", "#5941a8");
  const reply = await chrome.runtime.sendNativeMessage(
    "org.gilesknap.iris.haiku",
    { command, rows: first.result.rows, application: first.result.application },
  );
  if (!active()) return;
  if (trace) {
    if (!reply[2]?.startsWith("Haiku unavailable"))
      trace.stage = "page response";
    trace.proposal =
      reply[0] === "open"
        ? "open " + (first.result.rows[reply[1]]?.label || "unknown control")
        : reply[0];
  }
  const [last] = await chrome.scripting.executeScript({
    target: { tabId: tab.id, documentIds: [first.documentId] },
    func: pageCommand,
    args: [command, id, reply],
  });
  if (!last?.result) throw Error("Page changed. Please repeat the request");
  if (last.result.error) throw Error(last.result.error);
  context.answer = last.result.answer;
  return last.result.text;
}
