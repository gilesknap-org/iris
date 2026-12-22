importScripts(
  "keys.js",
  "page.js",
  "editor.js",
  "history.js",
  "navigation.js",
  "routes.js",
);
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
let dialogue;
function clearDialogue() {
  if (!dialogue) return;
  const { target, id } = dialogue;
  dialogue = null;
  chrome.scripting
    .executeScript({
      target,
      func: (id) => {
        const state = globalThis.irisPage;
        if (state?.dialogue?.id === id) {
          state.closedAt = Date.now();
          state.dialogue.box?.remove();
          delete state.dialogue;
        }
      },
      args: [id],
    })
    .catch(() => {});
}
function offerDialogue(menu) {
  dialogue = menu;
  menu.timer = setTimeout(
    () => {
      if (dialogue === menu) clearDialogue();
    },
    Math.max(0, menu.expires - Date.now()),
  );
}
chrome.runtime.onMessage.addListener(({ dismissedDialogue }, sender) => {
  if (
    dialogue &&
    dismissedDialogue === dialogue.id &&
    sender.documentId === dialogue.target.documentIds[0]
  )
    clearDialogue();
});
chrome.tabs.onActivated.addListener(({ tabId, windowId }) => {
  if (dialogue?.windowId === windowId && dialogue.target.tabId !== tabId)
    clearDialogue();
});
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (
    dialogue?.target.tabId === tabId &&
    (change.url || change.status === "loading")
  )
    clearDialogue();
});
chrome.tabs.onRemoved.addListener((tabId) => {
  if (dialogue?.target.tabId === tabId) clearDialogue();
});
let pending;
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.autoSend?.newValue === false && pending) {
    interruptSend("auto-send disabled");
    status("OK", "Draft kept. Auto-send disabled");
  }
});

function draftFeedback(reason, action) {
  if (action === "erase" && ["focus changed", "caret changed"].includes(reason))
    return "Draft kept. Focus or caret moved. Review and remove text manually";
  if (reason === "form submission attempted")
    return "Form submission attempted. Check the app before sending again";
  if (reason === "pointer activity" || reason === "navigation key")
    return "Countdown stopped. Check whether the app already sent the text. If unsent, return to the end of the unchanged dictation";
  if (reason === "focus changed" || reason === "caret changed")
    return (
      "Draft kept. The " +
      reason +
      ". Check the app first. If unsent, return to the end of the unchanged dictation and say “Send it”"
    );
  if (action === "countdown") return "Draft kept. Countdown stopped. " + reason;
  if (
    [
      "keyboard activity",
      "content changed",
      "destination changed",
      "draft expired",
      "draft tracking lost",
    ].includes(reason)
  )
    return (
      "Cannot verify draft (" +
      reason +
      "). Review the text in the editor"
    );
  return reason;
}

chrome.runtime.onMessage.addListener(({ cancelledDraft, reason }, sender) => {
  if (
    pending &&
    pending.id === cancelledDraft &&
    sender.tab?.id === pending.target.tabId
  ) {
    interruptSend(reason);
    feedback("OK", draftFeedback(reason, "countdown"));
  }
});
function interruptSend(reason = "microphone stopped") {
  if (pending) pending.stopped = reason;
  pending = null;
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
    .replace(
      /[ \t]+(?=•\s|\d+[.)]\s)/g,
      context.dialogue || context.numbered ? " " : "\n",
    );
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
      args: [
        message,
        badge === "OK" && !context.answer,
        context.responseId ?? null,
        !!context.responseId && !context.answer,
      ],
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
    clearDialogue();
    cancelLearning();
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
    clearDialogue();
    cancelLearning();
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
  async function countdown(target, active, log) {
    const context = { active, target: target.target };
    if (log) log.entry.stage = "send";
    status(
      "2s",
      "Sending in two seconds. To keep the draft, say Hold on, Cancel send or Wait, or press Escape.",
    );
    setTimeout(() => {
      if (active() && pending === target)
        status(
          "1s",
          "Sending in one second. To keep the draft, say Hold on, Cancel send or Wait, or press Escape.",
        );
    }, 1000);
    await new Promise((resolve) => setTimeout(resolve, 2000));
    const enabled =
      (await chrome.storage.local.get("autoSend")).autoSend !== false;
    if (!active() || pending !== target)
      return log?.finish(
        "cancelled",
        "Countdown stopped. " + (target.stopped || "speech detected"),
      );
    pending = null;
    const reason = !enabled
      ? "auto-send disabled"
      : await finishDraft(target, "send", active);
    if (target.used && retained === target) retained = null;
    if (reason === unknownDelivery) {
      if (!active()) return log?.finish("delivery unknown", reason);
      return feedback("?", reason, context, log, "delivery unknown");
    }
    const result = reason ? draftFeedback(reason, "countdown") : enterDispatched;
    const outcome = reason ? "cancelled" : "completed";
    if (active()) return feedback("OK", result, context, log, outcome);
    log?.finish(outcome, result);
  }

  let revision = 0;
  let editor, insertion;
  let retained;
  let interrupted = false;
  let answering;
  let choosing, teaching, replyStart;
  let lastInsertion = 0,
    onset = 0;
  port.onMessage.addListener(
    async ({
      keyResult,
      ready,
      awake,
      command,
      speaking,
      speechStart,
      phrase,
      draft,
      unmatched,
      check,
      transcript,
      addressed,
      aliasPhrase,
    }) => {
      if (listener !== port) return;
      if (keyResult) return settleKey(keyResult);
      const current = ++revision;
      const active = () => listener === port && current === revision;
      if (speaking) {
        // A second onset without a result cannot complete the first utterance.
        if (editor) interruptSend("missing recognition");
        replyStart = speechStart ?? Date.now();
        teaching =
          replyStart <= Math.max(learningClosed, promptEnded, readingUntil)
            ? "closed"
            : learning;
        if (teaching) {
          editor = null;
          return status("MIC", "Listening for a learning reply");
        }
        // The deadline is for starting a reply, not finishing recognition.
        if (dialogue && (speechStart ?? Date.now()) >= dialogue.expires)
          clearDialogue();
        choosing = dialogue;
        if (choosing) {
          clearTimeout(choosing.timer);
          editor = null;
          interruptSend("choosing a destination");
          return status("MIC", "Listening for a destination or Cancel");
        }
        answering = confirmation;
        if (answering) return status("MIC", "Listening for Yes or No");
        onset = performance.now();
        interrupted =
          !!pending ||
          (performance.now() - lastInsertion < 2000 && lastInsertion > 0);
        lastInsertion = 0;
        editor = captureEditor(speechStart);
        return status("MIC", "Hearing speech…", "#3846b5");
      }
      // Explicit “dictate …” has no phrase and keeps its literal text.
      const filler =
        unmatched &&
        phrase &&
        /^[\s\p{P}]*(?:mm|umm?|ah|hmm)[\s\p{P}]*$/iu.test(transcript);
      const start = editor;
      editor = null;
      const paused = pending;
      const resume = paused && start && (filler || (unmatched && transcript === ""));
      if (!resume) interruptSend("speech detected");
      // Recognition can finish before Chrome returns the insertion result.
      // Wait for it to establish both eligibility and continuation ownership.
      if (insertion) {
        await insertion.catch(() => {});
        if (!active()) return;
      }
      if (resume) {
        const captured = await start;
        if (!active()) return;
        const log = logEntry(transcript);
        const same = captured.mode === "editable" &&
          captured.target.documentIds[0] === paused.target.documentIds[0];
        const reason = same && pending === paused
          ? await finishDraft(paused, "resume", active)
          : "draft unavailable";
        if (!active()) return log?.finish("superseded", "New speech");
        if (!reason && pending === paused) return countdown(paused, active, log);
        interruptSend(reason);
        status("ON", "Listening");
        return log?.finish("cancelled", "Draft kept. " + (reason || paused.stopped));
      }
      if (filler) {
        // Restore any paused choice deadline.
        if (choosing && choosing === dialogue) offerDialogue(choosing);
        teaching = choosing = answering = null;
        return status("ON", "Listening");
      }
      if ((teaching || learning) && awake === undefined && !ready) {
        const session = teaching;
        teaching = null;
        if (session && session === learning) {
          const word =
            (phrase || draft) &&
            transcript
              ?.trim()
              .toLowerCase()
              .replace(/[.!?]+$/, "");
          // Empty VAD segments are noise. Dictation escapes and other
          // nonempty transcripts must still dismiss the prompt.
          if (transcript !== "" || phrase !== "")
            await finishLearning(session, word || "", replyStart);
          if (session === learning) status("OK", "Learning");
        } else status("OK", "Learning reply ignored");
        return;
      }
      teaching = null;
      if (answering || confirmation) {
        const prompt = answering;
        answering = null;
        if (awake === undefined && !ready) {
          if (!confirmation) return status("OK", "Confirmation cancelled");
          // Match the complete utterance, before command prefixes or dictation escapes.
          const reply = transcript
            ?.trim()
            .toLowerCase()
            .replace(/[.!?]+$/, "");
          if (
            prompt !== confirmation ||
            (!phrase && !draft) ||
            !["yes", "no", "cancel", "back"].includes(reply)
          )
            return status("OK", confirmation.question + " Say Yes or No");
          return answerConfirmation(reply === "yes");
        }
      }
      const menu = choosing || dialogue;
      choosing = null;
      const fromStandby = standby;
      standby = awake === false;
      if (standby || ready || awake) {
        cancelLearning();
        clearDialogue();
        clearPrompt();
        interruptSend();
        retained = null;
        const result = standby ? "Standby" : "Listening";
        const log = logEntry(transcript);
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
      if (menu) {
        const context = { active, target: menu.target };
        const cancel = /^(cancel|back|never mind|nevermind|stop)$/.test(
          aliasPhrase || phrase || draft,
        );
        try {
          if (log) log.entry.stage = "destination choice";
          if (menu !== dialogue)
            return feedback("?", "Choices closed", context, log, "cancelled");
          if (cancel) {
            clearDialogue();
            return feedback(
              "OK",
              "Choices cancelled",
              context,
              log,
              "cancelled",
            );
          }
          const [frame] = await chrome.scripting.executeScript({
            target: menu.target,
            func: pageCommand,
            args: [menu.command, menu.id, null, { answer: phrase || "", aliasPhrase }],
          });
          if (!active()) return log?.finish("superseded", "New speech");
          const result = frame?.result;
          if (!result) throw Error();
          dialogue = null;
          if (result.error)
            return feedback("?", result.error, context, log, "cancelled");
          context.answer = result.answer;
          if (result.answer) context.responseId = menu.id;
          if (result.dialogue) {
            context.dialogue = { ...menu, expires: result.dialogue };
            offerDialogue(context.dialogue);
          }
          return feedback(
            result.dialogue ? "?" : "OK",
            result.text,
            context,
            log,
          );
        } catch {
          if (!active()) return log?.finish("superseded", "New speech");
          clearDialogue();
          return feedback(
            "?",
            "Choices expired or page changed. Ask for a new list.",
            context,
            log,
            "cancelled",
          );
        }
      }
      const target = (await start) || { mode: "missed" };
      if (log) {
        log.entry.editor = target.mode;
        log.entry.onsetMs = Math.round(performance.now() - onset);
      }
      const superseded = () =>
        log?.finish("superseded", "New speech or microphone stopped");
      if (!active()) return superseded();
      if (target.mode === "closed") {
        status("OK", "Dialog closed");
        return log?.finish("cancelled", "Dialog closed");
      }
      // A possible recognition alias never authorizes a free-form request.
      // Strip it only for controls that this worker can handle locally.
      if (
        aliasPhrase &&
        (parseKey(aliasPhrase) ||
          ((target.mode === "hints" || aliasPhrase.startsWith("click ")) &&
            hintLetters(aliasPhrase)) ||
          historyDirection.test(aliasPhrase) ||
          localReply.test(aliasPhrase))
      ) {
        phrase = aliasPhrase;
        addressed = true;
      }
      if (target.mode === "hints" || target.mode === "response") {
        // Literal dictation and mic checks have no command phrase. Never
        // interpret their transcript as a choice or dismissal.
        const word = phrase || draft || (transcript ? "unsupported" : "");
        const hint =
          hintLetters(phrase) ||
          (["back", "cancel", "escape"].includes(word) ? "cancel" : "repeat");
        const [frame] = await chrome.scripting
          .executeScript({
            target: target.target,
            func: pageCommand,
            args: target.mode === "hints" ? [hint, "hint"] : [word, "response"],
          })
          .catch(() => []);
        const action = frame?.result;
        return feedback(
          action?.text ? "OK" : "?",
          action?.text || action?.error || "Dialog closed",
          { active, target: target.target, keepNotice: action?.keepNotice },
          log,
        );
      }
      if (target.mode === "guide") {
        await chrome.scripting
          .executeScript({
            target: target.target,
            func: (word, alias) => globalThis.irisPage?.guide?.render(word, alias),
            args: [phrase || draft || "", aliasPhrase || ""],
          })
          .catch(() => {});
        status("OK", "Help");
        return log?.finish("completed", "Help");
      }
      if (check) {
        retained = null;
        return feedback(
          "OK",
          "Microphone and speech recognition working",
          { active },
          log,
          "mode",
        );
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
        return log?.finish("cancelled", transcript === ""
          ? "Empty follow-up. Draft kept"
          : "Missing recognition. Draft kept");
      }
      if (/^(press|hit) enter$/.test(phrase)) draft = "now";
      // Addressed controls arrive as phrases. Only accept holds this way.
      const hold = draft || (interrupted && addressed && phrase);
      if (["wait", "hold on", "cancel send"].includes(hold))
        return feedback("OK", "Draft kept", { active }, log, "cancelled");
      if (draft) {
        if (draft === "cancel all") {
          const saved = retained;
          if (target.mode !== "editable")
            return feedback(
              "?",
              target.reason ||
                "Focus an editable field before saying Cancel all",
              { active },
              log,
              "not completed",
            );
          try {
            const question = await requestConfirmation(
              target,
              null,
              () => listener === port && !standby,
              async () => {
                const reason = await clearField(target);
                if (!reason && retained === saved) retained = null;
                return reason;
              },
            );
            status("OK", question);
            return log?.finish("awaiting confirmation", question);
          } catch {
            clearPrompt();
            return feedback(
              "?",
              "Confirmation unavailable. Text kept",
              { active },
              log,
              "not completed",
            );
          }
        }
        const saved = retained;
        const erase = draft === "cancel";
        let reason;
        if (draft === "send it") {
          reason = await finishDraft(target, "explicit", active);
        } else if (!saved || saved.used) {
          reason = "No unchanged draft available for that action";
        } else if (saved.target.documentIds[0] !== target.target?.documentIds[0]) {
          reason = "Draft destination changed";
        } else {
          reason = await finishDraft(saved, erase ? "erase" : "now", active, target.id);
        }
        if (
          !reason &&
          erase &&
          saved.learned &&
          learnedEditors.get(saved.learningKey) === saved.learned
        ) {
          if (saved.previous)
            learnedEditors.set(saved.learningKey, saved.previous);
          else learnedEditors.delete(saved.learningKey);
        }
        if (retained === saved && (!reason || saved?.used || target.used))
          retained = null;
        const message = reason
          ? draftFeedback(reason, erase ? "erase" : "send")
          : erase
            ? "Dictation removed"
            : enterDispatched;
        const outcome = !reason
          ? "completed"
          : reason === unknownDelivery
            ? "delivery unknown"
            : "not completed";
        if (!active()) return log?.finish(outcome, message);
        return feedback(reason ? "?" : "OK", message, { active }, log, outcome);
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
      const context = {
        active,
        addressed: !!addressed && !aliasPhrase,
        localOnly: target.learnedMiss && !addressed && !isBrowserCommand(command),
      };
      try {
        let result;
        const chord = phrase && parseKey(phrase);
        // Long requests can exceed the page-command limit. The explicit
        // “dictate” escape omits phrase, so it still inserts literal text.
        const direction = phrase?.match(historyDirection)?.[1];
        if (direction || newTabRequest.test(phrase)) {
          if (log) log.entry.stage = "browser";
          const destination = direction ? undefined : newTabDestination(transcript);
          if (destination === null)
            return feedback(
              "?",
              "Repeat the full command. Say “open a new browser tab” alone or add a domain like example dot org",
              context,
              log,
              "clarification",
            );
          const win = await chrome.windows.getLastFocused();
          if (!win.focused) throw Error("Focus Chrome first");
          const [source] = await chrome.tabs.query({
            windowId: win.id,
            active: true,
          });
          if (!active()) return superseded();
          // Standby has no speech-onset tab. Only a blank tab needs no
          // original page or destination in the focused Chrome window.
          const blankWake = fromStandby && !direction && destination === undefined;
          if (!source || (!blankWake && source.id !== target.sourceTabId))
            throw Error("Focus changed. Repeat the browser request");
          if (direction) {
            try {
              if (direction === "back") await chrome.tabs.goBack(source.id);
              else await chrome.tabs.goForward(source.id);
            } catch {
              throw Error("Cannot go " + direction + " in this tab");
            }
            result = "Went " + direction;
          } else {
            await chrome.tabs.create({
              windowId: win.id,
              active: true,
              url: destination,
            });
            result = "Opened a new browser tab";
          }
          context.keepNotice = true;
        } else if (addressed && /^close pop ?up$/.test(command)) {
          if (!target.target) throw Error("Focus the popup first");
          context.target = target.target;
          const [frame] = await chrome.scripting.executeScript({
            target: target.target,
            func: (id) => globalThis.irisKeys?.dismiss(id),
            args: [target.id],
          });
          if (!frame?.result?.text)
            throw Error(frame?.result?.error || "Popup changed. Try again.");
          result = frame.result.text;
        } else if (command === "help" || (addressed && command === "show links")) {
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
            learnedEditors.delete(target.learningKey);
            await chrome.storage.local.remove(target.site);
            result = "Dictation target cleared";
          }
        } else if (chord) {
          if (chord.action) {
            context.keepNotice = true;
            result = await requestConfirmation(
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
            throw Error(frame?.result || "Focus changed");
          result = "Focused " + focus[1];
        } else if (addressed && !aliasPhrase && phrase && generalQuestion(command, phrase)) {
          if (sensitive.test(transcript) || sensitive.test(phrase))
            throw Error("Sensitive request withheld");
          if (!command && /\b(this|the|my|current) (page|screen|site|website)\b/.test(phrase))
            throw Error("Try asking “What is on this page?” or “Summarize this page”");
          context.target = target.target;
          if (log) {
            log.entry.route = "Haiku";
            log.entry.stage = "model";
          }
          status("AI", "Asking Haiku", "#5941a8");
          const reply = await chrome.runtime.sendNativeMessage(
            "org.gilesknap.iris.haiku",
            { question: transcript },
          );
          if (!active()) return superseded();
          if (reply?.[0] === "clarify") throw Error(reply[2]);
          if (
            reply?.[0] !== "answer" ||
            typeof reply[2] !== "string" ||
            !reply[2].trim()
          )
            throw Error("No answer from Haiku. Please try again");
          context.answer = true;
          context.responseId = crypto.randomUUID();
          return feedback("OK", reply[2].trim().slice(0, 500), context, log);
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
                blocked: target.reason || "Could not verify the field",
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
          if (autoSend) pending = target;
          insertion = chrome.scripting.executeScript({
            target: target.target,
            func: editorAction,
            args: [
              target.id,
              { transcript, literal: !phrase },
              autoSend,
              null,
              target.preferred,
              null,
              retained?.used ? null : (retained?.id ?? null),
              target.usingLearned,
            ],
          });
          let insert;
          try {
            [insert] = await insertion;
          } finally {
            insertion = null;
            if (pending === target && insert?.result?.status !== "pending")
              interruptSend("insertion did not schedule Enter");
          }
          const statusCode = insert?.result?.status ?? insert?.result;
          const schedule = {
            pending: "Enter scheduled",
            background: "Background editor",
            replacement: "Selection replaced",
            moved: "Focus or destination changed during insertion",
            unverified: "Could not verify inserted text",
            draft: insert?.result?.prefixDraft
              ? "Prefix inserted. Continue dictating"
              : autoSend
                ? "Existing text preserved"
                : "Auto Enter disabled",
          }[statusCode];
          if (log) log.entry.schedule = schedule || "Insertion failed";
          if (!schedule)
            throw Error(
              "Could not insert. " + (insert?.result || "insertion rejected"),
            );
          if (["replacement", "moved", "unverified"].includes(statusCode)) {
            if (!active()) return superseded();
            retained = null;
            return feedback(
              "?",
              schedule +
                ". No Enter scheduled. Check the editor before sending manually",
              context,
              log,
              "not completed",
            );
          }
          if (["draft", "pending"].includes(statusCode)) {
            if (!target.pinned && target.mode === "editable") {
              // Recheck the shape each time, but Cancel rolls back the whole
              // uninterrupted draft, even if its editor has become ambiguous.
              const current = learnedEditors.get(target.learningKey);
              target.previous =
                insert.result.continuing && current && current === retained?.learned
                  ? retained.previous
                  : current;
              // Dialog and ambiguous insertions retire the old destination.
              // A null shape matches nothing.
              target.learned = { shape: insert.result.preference };
              learnedEditors.set(target.learningKey, target.learned);
            }
            retained = target;
          }
          if (statusCode === "pending") {
            if (!active() || pending !== target) return superseded();
            return countdown(target, active, log);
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
        if (active() && context.dialogue) offerDialogue(context.dialogue);
        const outcome = result.startsWith("Draft kept")
          ? "cancelled"
          : "completed";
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

const historyDirection = /^(?:go )?(back|forward)$/;
const localReply =
  /^(wait|hold on|cancel( all| send)?|send it|back|close|escape|yes|no|never mind|nevermind|(?:number |option )?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten))$/;
const newTabRequest =
  /^(?:(?:can|could) you (?:please )?)?open (?:a )?new (?:browser )?tab(?: |$)/;

// Speech normalization removes punctuation. Only navigate when the original
// suffix names a single host. Never reconstruct a URL from stripped words.
function newTabDestination(transcript) {
  const suffix = transcript
    .toLowerCase()
    .match(/\btab\b(.*)$/)?.[1]?.trim()
    .replace(/[.!?]+$/, "")
    .replace(/^[,.]\s+/, "")
    .replace(/(?:^|,? )please$/, "");
  if (suffix === undefined) return null;
  if (/^(?:now|right now|here|for me|in (?:this |the )?browser|in this window)?$/.test(suffix))
    return undefined;
  const host = suffix
    .replace(/^please,? /, "")
    .replace(/^(?:(?:and (?:then )?)?(?:go to|open|visit)|to|for|at|with|on) /, "")
    .replace(/ dot /g, ".")
    .replace(/^https:\/\//, "")
    .replace(/\/$/, "");
  if (
    host.length > 253 ||
    !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(host)
  )
    return null;
  return "https://" + host;
}

// Keep explicit page questions and polite commands on the page route.
// Decide before pageCommand builds any visible rows.
function generalQuestion(command, phrase) {
  if (!command) {
    // A stray wake word must not send intended dictation to Haiku.
    if (/^dictate\b/.test(phrase)) return false;
    // Standalone draft controls and late dialog replies stay local.
    return !localReply.test(phrase);
  }
  const request = command.replace(/^(can|could) you (please )?/, "");
  // Page references take priority over general descriptions and questions.
  if (
    /^(describe|summari[sz]e) (page|screen|site|website)$/.test(request) ||
    /\b(is|are) (available|unread|enabled|disabled|open|checked|missing|active)$/.test(request) ||
    /\b(this|these|selected|highlighted|needs? (my )?(review|attention)|waiting for (my |your )?input)\b/.test(request) ||
    /\b((this|the|my|current) (page|screen|site|website)|on screen|can you see|do you see|what am i looking at|what can i click|what's visible|is visible$|are visible$)\b/.test(command) ||
    /\b(^(?:is|are) there|which|what(?! is | are )|this|the|my|current|these|those|any|how many|^describe|^summari[sz]e) (\w+ ){0,3}(buttons?|controls?|links?|panes?|panels?|tabs?|windows?|threads?|menus?|dialogs?|sidebar|fields?|search box)\b/.test(request)
  )
    return false;

  if (/^find (me )?(a |an )?(synonym|antonym|rhyme|word|translation) (for|of|that) /.test(request))
    return true;
  if (/^(describe|summari[sz]e) /.test(request))
    return !/^(describe|summari[sz]e) (the|my|visible|open|current|all|unread) /.test(request);

  // Preserve the existing page grammar, including polite action requests.
  if (request !== command)
    return !/^(open|show|list|switch|click|select|choose|find|read|scroll|focus|set focus|go|navigate|take|jump|expand|toggle|view|turn on|turn off|add|give me (a |the )?list) /.test(request);
  return /^(which|what|what's|where|where's|who|how|is|are|do|does|tell) /.test(command);
}

// captureVisibleTab addresses a window. Discard even a brief switch away and
// back, and bind both privacy scans to the document that supplied the rows.
async function navigationImage(tab, target, command, id, request, active) {
  const enabled = async () =>
    (await chrome.storage.local.get("screenshots")).screenshots === true &&
    await chrome.permissions.contains({ origins: ["<all_urls>"] });
  if (!await enabled()) return;
  let switched = false;
  const activation = (info) => {
    if (info.windowId === tab.windowId) switched = true;
  };
  chrome.tabs.onActivated.addListener(activation);
  try {
    async function inspect() {
      const [frame] = await chrome.scripting.executeScript({
        target, func: pageCommand, args: [command, id, null, request, false, null, "inspect"],
      });
      if (!frame?.result || switched || !active()) throw Error("Page changed");
      return frame.result;
    }
    const before = await inspect();
    const url = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
    const after = await inspect();
    if (JSON.stringify(before) !== JSON.stringify(after)) return;
    const bitmap = await createImageBitmap(await (await fetch(url)).blob());
    const scale = Math.min(1, 1280 / bitmap.width, 900 / bitmap.height);
    const width = Math.round(bitmap.width * scale);
    const height = Math.round(bitmap.height * scale);
    const canvas = new OffscreenCanvas(width, height);
    const ctx = canvas.getContext("2d");
    ctx.drawImage(bitmap, 0, 0, width, height);
    bitmap.close();
    const sx = width / before.width, sy = height / before.height;
    if (Math.abs(sx / sy - 1) > 0.01) return;
    for (const [x, y, w, h] of before.masks)
      ctx.fillRect(x * sx - 4, y * sy - 4, w * sx + 8, h * sy + 8);
    const jpeg = await canvas.convertToBlob({ type: "image/jpeg", quality: 0.85 });
    if (jpeg.size > 1400000 || !await enabled() || switched || !active()) return;
    const data = new Uint8Array(await jpeg.arrayBuffer()).toBase64();
    return { data, width, height, sx, sy };
  } finally {
    chrome.tabs.onActivated.removeListener(activation);
  }
}

function mapPoint(reply, image) {
  if (reply[0] !== "point") return reply;
  if (image && /^\d{1,4},\d{1,4}$/.test(reply[1])) {
    const [x, y] = reply[1].split(",").map(Number);
    if (x < image.width && y < image.height)
      return ["point", [x / image.sx, y / image.sy], ""];
  }
  return ["clarify", "", "Please name a visible control."];
}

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
  let scope = command
    .match(
      /^(?:can you |could you )?(?:list|(?:give me|show(?: me)?) (?:a |the )?list of) (?:the )?(?:visible )?(.+)$/,
    )?.[1]
    .replace(
      / (?:that )?i (?:can|could) (?:switch to|open|go to|navigate to|choose from|select)$/,
      "",
    );
  if (!scope) {
    // Match a singular list name to a plural region or role.
    scope = command.match(
      /^(?:can you |could you )?show (?:me )?(?:the |a )?(?:visible )?(.+) list$/,
    )?.[1];
    if (scope && !scope.endsWith("s")) scope += "s";
  }
  const request = scope ? { scope } : null;
  function response(result) {
    if (result.answer || result.prompt) context.responseId = id;
    if (result.numbered) context.numbered = true;
    if (result.error) throw Error(result.error);
    if (result.dialogue)
      context.dialogue = {
        id,
        command,
        target: context.target,
        windowId: win.id,
        expires: result.dialogue,
      };
    context.answer = result.answer;
    return result.text;
  }
  const session = scope ? null : await lookupNavigation(command, context, id);
  if (!active()) return;
  const stored = session?.route.steps;
  if (stored) {
    const result = await runNavigation(session, context, active);
    if (result !== null || !active()) return result;
    // No step matched and nothing was activated. Try ordinary local
    // resolution (including links), never a model call on replay.
    session.route = {};
  }
  let [first] = await chrome.scripting.executeScript({
    target: context.target,
    func: pageCommand,
    args: [command, id, null, request],
  });
  if (!active()) return;
  if (!first?.result) throw Error("Page unavailable or focus changed");
  context.target.documentIds = [first.documentId];
  const attempted = first.result.outcome === "acted";
  if (first.result.reveal) {
    await new Promise((resolve) => setTimeout(resolve, 300));
    if (!active()) return;
    if (trace) trace.category = "pane-changed";
    [first] = await chrome.scripting.executeScript({
      target: context.target,
      func: pageCommand,
      args: [command, id, null, null, true],
    });
    if (!first?.result || !active())
      throw Error("Pane changed. Please repeat the request");
    if (trace) delete trace.category;
  }
  if (trace && first.result.category) trace.category = first.result.category;
  context.keepNotice = first.result.keepNotice;
  function invite() {
    if (context.navigationUnavailable) throw Error(navigationSetup);
    if (declined.has(JSON.stringify(session.scope)))
      throw Error("I can’t locate that destination. Open it manually.");
    return runNavigation(session, context, active);
  }
  const lookupAttempted = session || context.navigationUnavailable;
  const teachable = lookupAttempted && first.result.teachable;
  if (!first.result.rows) {
    if (teachable || (lookupAttempted && first.result.category === "pane-missing"))
      return invite();
    return response(first.result);
  }
  if (stored) {
    if (teachable) return invite();
    throw Error("Navigation changed. Check the visible destination.");
  }
  if (context.localOnly)
    throw Error("Focus the intended editor or say Iris before a page request");
  const observation = first.result.navigation && !request && {
    outcome: first.result.outcome,
    attempted,
    addressed: context.addressed,
    teachable: !!teachable,
  };
  const visibleRows = Object.keys(first.result.rows).length;
  // With no candidates and no explicit wake word, send only local
  // routing metadata. Never capture pixels or include speech in that case.
  const includePage = visibleRows > 0 || context.addressed;
  if (includePage) {
    status("AI", "Asking Haiku about the visible page", "#5941a8");
    if (trace) {
      trace.route = "Haiku";
      trace.stage = "model";
      trace.visibleRows = visibleRows;
    }
  }
  const image = first.result.navigation && visibleRows > 0
    ? await navigationImage(tab, context.target, command, id, request, active).catch(() => undefined)
    : undefined;
  if (!active()) return;
  let reply = await chrome.runtime.sendNativeMessage(
    "org.gilesknap.iris.haiku",
    {
      ...(includePage && { command, application: first.result.application }),
      ...(observation && { observation }),
      choices: !!request,
      rows: first.result.rows,
      ...(image && { image }),
    },
  ).catch((error) => {
    if (!teachable && !observation) throw error;
    return ["clarify", "", "Haiku unavailable. Check the Iris native host."];
  });
  if (!active()) return;
  reply = mapPoint(reply, image);
  if (trace) {
    if (!reply[2]?.startsWith("Haiku unavailable"))
      trace.stage = "page response";
    trace.proposal =
      reply[0] === "open"
        ? "open " + (first.result.rows[reply[1]]?.label || "unknown control")
        : reply[0];
  }
  // A background tab can still report document focus in Chromium.
  const currentTab = await chrome.tabs.get(tab.id).catch(() => null);
  if (!active()) return;
  if (!currentTab?.active)
    throw Error("Tab closed or switched. Return to the intended page and repeat the request.");
  const [last] = await chrome.scripting.executeScript({
    target: { tabId: tab.id, documentIds: [first.documentId] },
    func: pageCommand,
    args: [command, id, reply, request, false, null, !!image],
  }).catch(() => []);
  if (!last?.result)
    throw Error("Original page unavailable. Check the tab and repeat the request.");
  if (trace && last.result.category) trace.category = last.result.category;
  if (!active()) return;
  if (last.result.category === "page-interrupted") return response(last.result);
  if (reply[0] === "teach") return invite();
  if (reply[0] === "stop") throw Error(reply[2]);
  if (teachable && reply[0] === "clarify" && reply[2]?.startsWith("Haiku unavailable")) {
    // Only show fixed recovery guidance, never arbitrary host/model text.
    if (context.navigationUnavailable) throw Error(navigationSetup);
    const reason = reply[2];
    session.route.outage = "Haiku unavailable. " + (
      reason.includes("CLAUDE_API_KEY") ? "Check CLAUDE_API_KEY in ~/.env." :
      reason.includes("rate limit") ? "Rate limit reached. Try again shortly." :
      reason.includes("native host") ? "Check the Iris native host." :
      "Try again later or use an exact label."
    );
    if (declined.has(JSON.stringify(session.scope))) throw Error(session.route.outage);
    return invite();
  }
  if (teachable && last.result.category === "destination-hidden") return invite();
  return response(last.result);
}
