importScripts(
  "keys.js",
  "page.js",
  "editor.js",
  "history.js",
  "navigation.js",
  "routes.js",
  "teaching-visual.js",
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
  clearTimeout(dialogue.timer);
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
    feedback("OK", draftFeedback(reason, "countdown"), {}, null, "cancelled");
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
  const fullMessage = context.retryHint ? message + "\n" + context.retryHint : message;
  status(badge, fullMessage + (context.retryHint ? " " : ". ") + help, color);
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
        badge !== "OK" ? "error" : context.answer || outcome === "cancelled" ? "info" : "success",
        context.retryHint ?? null,
      ],
    });
    if (log && notice?.result) log.entry.display = "toast";
  } catch {
    // Chrome blocks injection on restricted pages and during some navigations.
    // The toolbar still carries the result.
  } finally {
    log?.finish(outcome, fullMessage);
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
  let choosing, teaching, replyStart, recent;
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
      interaction,
      unmatched,
      check,
      transcript,
      addressed,
      aliasPhrase,
      localAlias,
      routes,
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
          replyStart <= learningClosed
            ? "closed"
            : learning;
        if (teaching) {
          editor = null;
          if (teaching === learning) finishLearning(teaching, null, replyStart);
          return status("MIC", "Listening for a teaching reply");
        }
        // Numbered choices pause during speech. Free-form replies have a hard deadline.
        if (dialogue && (speechStart ?? Date.now()) >= dialogue.expires)
          clearDialogue();
        choosing = dialogue;
        if (choosing) {
          if (!choosing.followup) clearTimeout(choosing.timer);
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
      const resume = interaction && paused && start && (filler || interaction.noise);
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
      const menu = choosing || dialogue;
      if (teaching && teaching === learning && interaction && (filler || interaction.noise || interaction.wakeAlias)) {
        const session = teaching;
        teaching = null;
        await finishLearning(session, "", replyStart);
        if (session === learning) status(interaction.noise ? "OK" : "ON", "Learning");
        return;
      }
      // Reasserting listening must leave a pending reply available.
      const keepPrompt = interaction?.wakeAlias && (menu || learning || confirmation);
      if (keepPrompt || filler || (interaction?.noise && menu?.followup) ||
          (!interaction && awake === undefined && !ready)) {
        // Restore any paused choice deadline.
        if (choosing && choosing === dialogue && !choosing.followup) offerDialogue(choosing);
        teaching = choosing = answering = null;
        if (menu?.processing) {
          if (menu === dialogue) clearDialogue();
          return feedback("?", "Clarification interrupted. Repeat the request", { active, target: menu.target });
        }
        if (!interaction)
          return status("?", "Restart the microphone and repeat the request");
        return status("ON", "Listening");
      }
      const previous = recent;
      if (!interaction?.noise) recent = null;
      if ((teaching || learning) && awake === undefined && !ready) {
        const session = teaching;
        teaching = null;
        if (session && session === learning) {
          // Explicit dictation has no phrase and may already have lost its
          // prefix. It must never confirm a save or reach the editor.
          if (!interaction.noise && transcript) {
            if ((!phrase && !draft) || sensitive.test(transcript))
              cancelLearning("Reply withheld");
            else await finishLearning(session, interaction.cancelChoice ? "cancel" : transcript, replyStart);
          }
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
          if (prompt !== confirmation || typeof interaction.confirm !== "boolean")
            return status("OK", confirmation.question + " Say Yes or No");
          return answerConfirmation(interaction.confirm);
        }
      }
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
      // Keep both the correction request and its replies out of diagnostics.
      // An “I mean” reply can arrive after the prompt has closed.
      const privateReply = interaction.correct || (!menu && interaction.destination);
      const log = privateReply ? null : logEntry(transcript, command);
      if (menu) {
        const context = { active, target: menu.target };
        try {
          if (log) log.entry.stage = "destination choice";
          if (menu !== dialogue)
            return feedback("?", "Choices closed", context, log, "cancelled");
          if (interaction.cancelChoice) {
            clearDialogue();
            return feedback(
              "OK",
              "Choices cancelled",
              context,
              log,
              "cancelled",
            );
          }
          if (menu.followup) {
            const answer = interaction.destination;
            if (!answer || sensitive.test(transcript) || sensitive.test(answer)) {
              clearDialogue();
              return feedback("?", "Clarification cancelled. Repeat the request.", context, log, "cancelled");
            }
            return await clarifyDestination(menu, answer, context, log);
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
            menu.followup
              ? "Clarification interrupted. Check the page before trying again."
              : "Choices expired or page changed. Ask for a new list.",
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
          localAlias)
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
          (interaction.cancelHint ? "cancel" : "repeat");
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
      if (interaction.correct) return askCorrection(previous, target, active);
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
      const draftAction = interaction.draft;
      if (draftAction === "hold" || (draftAction === "holdInterrupted" && interrupted))
        return feedback("OK", "Draft kept", { active }, log, "cancelled");
      if (["clear", "explicit", "erase", "now"].includes(draftAction)) {
        if (draftAction === "clear") {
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
        const erase = draftAction === "erase";
        let reason;
        if (draftAction === "explicit") {
          reason = await finishDraft(target, "explicit", active);
        } else if (!saved || saved.used) {
          reason = "No unchanged draft available for that action";
        } else if (saved.target.documentIds[0] !== target.target?.documentIds[0]) {
          reason = "Draft destination changed";
        } else {
          reason = await finishDraft(saved, draftAction, active, target.id);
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
      const context = { active, addressed: !!addressed && !aliasPhrase };
      try {
        let result;
        const chord = phrase && parseKey(phrase);
        // Apply the host's ordered alternatives only after prompt ownership
        // and draft controls. Never retry another route after execution.
        const route = routes?.find(
          (r) => (!r.whenShortcut || chord) && (!r.modes || r.modes.includes(target.mode)),
        );
        if (!route) throw Error("Restart the microphone and repeat the request");
        context.localOnly = target.learnedMiss && route.localOnLearnedMiss;
        const { action, direction } = route;
        const standbyWake = fromStandby && !start;
        let session;
        // Eligibility follows dispatch so command-shaped dictation never qualifies.
        context.retainCorrection = target.mode !== "blocked";
        context.correctable = !context.localOnly &&
          !sensitive.test(transcript) && !sensitive.test(phrase) &&
          (route.lookupPhrase || (action === "navigate" && !route.scope &&
            /^(?:click|open|show|switch to|choose|select|view|go to|jump to|take me to) [a-z]+(?: [a-z]+){0,7}$/.test(phrase)));
        context.correctionOnly = context.correctable && !route.lookupPhrase && !route.lookupIntent;
        let lookupTarget = target.target;
        if (route.lookupPhrase && context.correctable && !lookupTarget && standbyWake) {
          const tabId = await focusedWebTabId({ optional: action === "question" });
          if (tabId !== undefined) lookupTarget = { tabId };
        }
        if (route.lookupPhrase && context.correctable && lookupTarget) {
          // Standby can replay known wording. Leave target.id absent for
          // proposals that require a speech-onset capture.
          if (!active()) return superseded();
          context.checkPhrase = !!start && !fromStandby && !paused;
          const optional = { ...context, target: lookupTarget };
          session = await lookupNavigation(phrase, null, optional, crypto.randomUUID());
          if (!active()) return superseded();
          if (session) {
            context.originalScope = optional.originalScope;
            if (session.route.steps || session.route.builtin || action === "question" || phrase.startsWith("scroll "))
              context.target = session.target;
            else context.lookupDocument = session.target.documentIds[0];
          }
          if (session?.route.commands) {
            const commands = session.route.commands.filter(name => !sensitive.test(name));
            const focusValid = async () => {
              const [frame] = await chrome.scripting.executeScript({
                target: session.target,
                func: (id) => globalThis.irisKeys?.valid(id),
                args: [target.id],
              });
              return frame?.result === true;
            };
            context.assist = { commands, focusValid, select: async selected => {
              if (!commands.includes(selected)) throw Error("Unknown command");
              const proposal = await chrome.runtime.sendNativeMessage(navigationHost, {
                ...session.scope, lookupPhrase: true, selected,
              });
              if (!proposal?.proposal) throw Error("Command unavailable. Try the original command.");
              if (!await focusValid()) throw Error("Focus changed. Repeat the request.");
              if (!active()) return;
              session.route = proposal;
              session.scope.command = proposal.command;
              delete context.assist;
              return execute();
            }};
          }
        }
        async function execute() {
          if (session.route.steps) {
            if (await focusedWebTabId() !== session.target.tabId) throw Error("Tab changed");
            if (!active()) return;
            return runNavigation(session, context, active);
          }
          const { command, builtin, proposal } = session.route;
          context.verify = !!proposal;
          let completed;
          try {
            completed = await navigate(command, builtin, port, active, log?.entry, context);
            return completed;
          } finally {
            if (completed || session.route.binding) interpretation(context, session.route);
          }
        }
        if (session?.route.steps || session?.route.builtin) {
          result = await execute();
        } else if (action === "browser") {
          if (log) log.entry.stage = "browser";
          const destination = direction ? undefined : newTabDestination(transcript);
          if (destination === null)
            return feedback(
              "?",
              "Repeat the full command.",
              { ...context, retryHint: "Say “open a new browser tab” alone or add a domain like example dot org." },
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
        } else if (action === "dismiss") {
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
        } else if (action === "preference") {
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
        } else if (action === "shortcut") {
          if (chord.action) {
            context.keepNotice = true;
            result = await requestConfirmation(
              target,
              phrase,
              () => listener === port && !standby,
            );
          } else result = await shortcut(target, phrase, active);
        } else if (action === "focus") {
          if (!target.target) throw Error("Focus a web page first");
          const [frame] = await chrome.scripting.executeScript({
            target: target.target,
            func: editorAction,
            args: [target.id, null, false, route.label],
          });
          if (frame?.result !== true)
            throw Error(frame?.result || "Focus changed");
          result = "Focused " + route.label;
        } else if (action === "question" || (context.assist && phrase.startsWith("scroll "))) {
          if (sensitive.test(transcript) || sensitive.test(phrase))
            throw Error("Sensitive request withheld");
          if (!context.assist && !command && /\b(this|the|my|current) (page|screen|site|website)\b/.test(phrase))
            throw Error("Try asking “What is on this page?” or “Summarize this page”");
          context.target ??= target.target;
          const assist = await context.assist?.focusValid() ? context.assist : null;
          if (!active()) return superseded();
          result = action === "question" && session && (assist || !context.assist)
            ? await navigate(phrase, { contextual: true }, port, active, log?.entry, context)
            : null;
          if (!active()) return superseded();
          if (result === null) {
            if (log) {
              log.entry.route = "Haiku";
              log.entry.stage = "model";
            }
            status("AI", "Asking Haiku", "#5941a8");
            const reply = await chrome.runtime.sendNativeMessage(
              "org.gilesknap.iris.haiku",
              assist ? { command: transcript, commands: assist.commands } : { question: transcript },
            );
            if (!active()) return superseded();
            if (reply?.[0] === "clarify") throw Error(reply[2] || "Please clarify the command.");
            if (assist && reply?.[0] === "command") {
              result = await assist.select(reply[1]);
            } else {
              if (reply?.[0] !== "answer" || typeof reply[2] !== "string" || !reply[2].trim())
                throw Error("No answer from Haiku. Please try again");
              context.answer = true;
              context.responseId = crypto.randomUUID();
              return feedback("OK", reply[2].trim().slice(0, 500), context, log);
            }
          }
        } else if (action === "dictate") {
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
        } else if (action === "navigate") {
          result = await navigate(command, route, port, active, log?.entry, context);
        } else {
          throw Error(
            transcript ? "No matching Iris command" : "No speech recognized. Please repeat",
          );
        }
        if (!result) return superseded();
        if (active() && session?.route.proposal) {
          const saved = await chrome.runtime.sendNativeMessage(navigationHost, {
            ...session.scope, command: phrase, lookupPhrase: true, selected: session.route.command,
            verified: session.route.proposal,
          }).catch(() => {});
          if (context.interpretation) context.interpretation.binding = saved?.binding;
        }
        if (active() && context.dialogue) {
          offerDialogue(context.dialogue);
          if (context.dialogue.followup)
            return feedback("?", result, context, log, "clarification");
        }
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
      } finally {
        if (active() && context.interpretation) {
          recent = { ...context.interpretation, expires: Date.now() + 30000 };
          setTimeout(() => {
            if (recent && Date.now() >= recent.expires) recent = null;
          }, 30000);
        }
      }
    },
  );
}
chrome.action.onClicked.addListener(toggle);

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

// captureVisibleTab addresses a window. Discard even a brief switch away and
// back, and bind both privacy scans to the document that supplied the rows.
async function navigationImage(tab, target, command, id, request, active, authorization) {
  const enabled = authorization || (async () =>
    (await chrome.storage.local.get("screenshots")).screenshots === true &&
    await chrome.permissions.contains({ origins: ["<all_urls>"] }));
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

async function focusedWebTabId({ optional = false } = {}) {
  const win = await chrome.windows.getLastFocused({ populate: true });
  const tab = win.tabs.find((tab) => tab.active);
  if (!win.focused || !/^https?:/.test(tab?.url || "")) {
    if (optional) return undefined;
    throw Error("Focus a web page first");
  }
  return tab.id;
}

async function clarifyDestination(menu, destination, context, log) {
  const { target, command, id } = menu;
  async function inspect(reply) {
    const tab = await chrome.tabs.get(target.tabId);
    if (!tab.active || !context.active() || dialogue !== menu || Date.now() >= menu.expires)
      throw Error();
    // Consume before a possible click. Navigation can close the original document.
    if (reply[0] !== "resume") {
      clearTimeout(menu.timer);
      dialogue = null;
    }
    const [frame] = await chrome.scripting.executeScript({
      target, func: pageCommand, args: [command, id, reply],
    });
    if (!context.active() || !frame?.result) throw Error();
    return frame.result;
  }
  // Resume consumes the page prompt. New speech supersedes this attempt.
  menu.processing = true;
  const { rows } = await inspect(["resume", "", destination]);
  if (!rows || dialogue !== menu) throw Error();
  if (log) {
    log.entry.route = "Haiku";
    log.entry.stage = "model";
    log.entry.visibleRows = Object.keys(rows).length;
  }
  status("AI", "Checking the destination", "#5941a8");
  const reply = await chrome.runtime.sendNativeMessage(
    "org.gilesknap.iris.haiku", { command, destination, rows },
  );
  if (!context.active()) return log?.finish("superseded", "New speech");
  if (reply[0] !== "open" && reply[0] !== "clarify") throw Error();
  if (log) {
    if (!reply[2]?.startsWith("Haiku unavailable"))
      log.entry.stage = "page response";
    log.entry.proposal = reply[0];
  }
  const result = await inspect(reply);
  if (log && result.category) log.entry.category = result.category;
  if (result.numbered) context.numbered = true;
  context.retryHint = result.retryHint;
  context.answer = result.answer;
  if (result.prompt || result.answer) context.responseId = id;
  if (result.error) return feedback("?", result.error, context, log, "not completed");
  return feedback("OK", result.text, context, log);
}

async function navigate(
  command,
  { tabOffset, scope, lookupIntent, lookupPhrase, contextual },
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
  if (context.target) {
    if (context.target.tabId !== tab.id) throw Error("Tab changed");
    const [frame] = await chrome.scripting.executeScript({
      target: context.target,
      func: () => document.hasFocus(),
    });
    if (!active() || !frame?.result) throw Error("Focus changed");
  }
  if (tabOffset) {
    const target = tabs.find((t) => t.index === tab.index + tabOffset);
    if (!target) throw Error("No adjacent tab");
    await chrome.tabs.update(target.id, { active: true });
    context.selectedTab = target.id;
    if (context.verify) {
      const [selected] = await chrome.tabs.query({ lastFocusedWindow: true, active: true });
      if (selected?.id !== target.id || !(await chrome.windows.get(win.id)).focused)
        throw Error("Tab changed");
    }
    return command;
  }
  if (!/^https?:/.test(tab.url || "")) throw Error("Focus a web page first");
  context.target ??= { tabId: tab.id };
  if (trace) trace.stage = "page";
  const id = crypto.randomUUID();
  const request = context.verify ? { verifyScroll: true } : scope ? { scope } : null;
  function response(result) {
    if (result.answer || result.prompt || result.followup) context.responseId = id;
    if (result.numbered) context.numbered = true;
    context.retryHint = result.retryHint;
    if (result.error) throw Error(result.error);
    if (result.dialogue)
      context.dialogue = {
        id,
        command,
        target: context.target,
        windowId: win.id,
        expires: result.dialogue,
        followup: result.followup,
      };
    context.answer = result.answer;
    return result.text;
  }
  // An optional correction miss must leave ordinary page targeting alone.
  // Only a saved hit replays in the lookup document.
  const optional = context.correctionOnly ? { ...context } : null;
  if (optional) {
    const saved = await lookupNavigation(command, null, optional, id).catch(() => null);
    if (!active()) return;
    if (saved?.route.steps) {
      if (await focusedWebTabId() !== saved.target.tabId) throw Error("Tab changed");
      if (!active()) return;
      context.target = saved.target;
      context.originalScope = optional.originalScope;
      return runNavigation(saved, context, active);
    }
  }
  const session = lookupIntent && !context.localOnly
    ? await lookupNavigation(command, lookupIntent, context, id)
    : null;
  if (!active()) return;
  const stored = session?.route.steps;
  if (stored) {
    const result = await runNavigation(session, context, active);
    if (result !== null || !active()) return result;
    // No step matched and nothing was activated. Try ordinary local
    // resolution (including links), never a model call on replay.
    session.route = {};
  }
  // Keep the existing visible destination matcher, preserving the actual
  // request for the model, correction scope and vocabulary.
  const visible = context.addressed ? command.replace(/^take me to /, "go to ") : command;
  let [first] = await chrome.scripting.executeScript({
    target: context.target,
    func: pageCommand,
    args: [visible, id, null, request, false, null, false, contextual ? "context" : !!lookupPhrase],
  });
  if (!active()) return;
  if (!first?.result) throw Error("Page unavailable or focus changed");
  if (contextual && first.result.outcome === "context-free") return null;
  if (first.documentId && optional?.target.documentIds?.[0] === first.documentId)
    context.originalScope = optional.originalScope;
  if (context.lookupDocument && context.lookupDocument !== first.documentId) {
    delete context.assist;
    if (!session) delete context.originalScope;
  }
  context.target.documentIds = [first.documentId];
  if (context.verify) {
    if (!first.result.scrolled) throw Error(first.result.error || "Could not verify scrolling");
    return response(first.result);
  }
  const attempted = first.result.outcome === "acted";
  if (first.result.reveal) {
    await new Promise((resolve) => setTimeout(resolve, 300));
    if (!active()) return;
    if (trace) trace.category = "pane-changed";
    [first] = await chrome.scripting.executeScript({
      target: context.target,
      func: pageCommand,
      args: [visible, id, null, null, true],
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
  if (context.assist && attempted && !teachable)
    throw Error("Could not verify navigation. Check the visible destination.");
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
  const assist = observation?.outcome === "miss" && !attempted &&
    await context.assist?.focusValid() ? context.assist : null;
  if (!active()) return;
  const image = first.result.navigation && visibleRows > 0
    ? await navigationImage(tab, context.target, command, id, request, active).catch(() => undefined)
    : undefined;
  if (!active()) return;
  let reply = await chrome.runtime.sendNativeMessage(
    "org.gilesknap.iris.haiku",
    {
      ...(includePage && { command, application: first.result.application }),
      ...(observation && { observation }),
      ...(assist && { commands: assist.commands }),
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
    // Validate the original page without activating a control for a command selection.
    args: [command, id, reply[0] === "command" ? ["stop", "", ""] : reply, request, false, null, !!image],
  }).catch(() => []);
  if (!last?.result)
    throw Error("Original page unavailable. Check the tab and repeat the request.");
  if (trace && last.result.category) trace.category = last.result.category;
  if (!active()) return;
  if (last.result.category === "page-interrupted") return response(last.result);
  if (assist && reply[0] === "command" && last.result.outcome === "validated")
    return assist.select(reply[1]);
  if (reply[0] === "stop") {
    if (!includePage && teachable && !attempted) return invite();
    throw Error(reply[2]);
  }
  if (teachable && reply[0] === "clarify" && reply[2]?.startsWith("Haiku unavailable"))
    throw Error(last.result.error + " Repeat the request to retry.");
  if (teachable && last.result.category === "destination-hidden") return invite();
  if (!last.result.error && !last.result.dialogue && ["open", "point"].includes(reply[0]))
    interpretation(context, { pageAction: true, command: reply[0] === "open" ? "open a suggested control" : "click a suggested point" });
  return response(last.result);
}
