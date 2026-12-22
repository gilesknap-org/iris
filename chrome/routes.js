const navigationHost = "org.gilesknap.iris.navigation";
let learning,
  learningClosed = 0;
const navigationSetup =
  "Navigation host unavailable. Run ./install from the Iris checkout, reload the extension and retry. If already registered, check the navigation host and local database.";
const declined = new Set();

function finishLearning(session, word, onset) {
  return chrome.scripting
    .executeScript({
      target: session.target,
      func: (id, word, onset) => {
        const popup = globalThis.irisPage?.learning;
        if (popup?.id === id) popup.answer(word, onset);
      },
      args: [session.id, word, onset],
    })
    .catch(() => {});
}

function interrupted(reason) {
  return "Learning stopped. " + reason + ". Nothing saved. Return to the view and repeat the request.";
}

function cancelLearning(reason) {
  if (!learning) return;
  const { target } = learning;
  finishLearning(learning, "cancel", Date.now());
  learningClosed = Date.now();
  learning = null;
  if (reason) feedback("?", interrupted(reason), { target });
}

chrome.runtime.onMessage.addListener((message, sender) => {
  const session = learning;
  if (
    !session ||
    message.learning !== session.id ||
    sender.documentId !== session.target.documentIds[0]
  )
    return;
  learningClosed = message.closed;
  learning = null;
  if (message.decline && session.correction === undefined) declined.add(JSON.stringify(session.scope));
  if (message.reason)
    return feedback("?", interrupted(message.reason), { target: session.target });
  if (!message.save) return status("OK", "Learning stopped. Nothing saved");
  saveNavigation(session, message.save);
});

async function saveNavigation(session, steps) {
  try {
    const result = await chrome.runtime.sendNativeMessage(navigationHost, {
      ...session.scope,
      intent: session.intent,
      save: steps,
      correction: session.correction,
    });
    if (!result.saved) throw Error();
    status("OK", "Remembered " + session.scope.command);
    // A separate one-shot host keeps optional wording off the save path.
    if (session.newCommand && !session.route.outage)
      chrome.runtime
        .sendNativeMessage(navigationHost, { ...session.scope, learn: true })
        .catch(() => {});
  } catch {
    status("?", "Could not save navigation. Check the navigation host and local database");
  }
}
chrome.tabs.onActivated.addListener(({ tabId }) => {
  if (learning && learning.target.tabId !== tabId) cancelLearning("Tab switched");
});
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (
    learning?.target.tabId === tabId &&
    (change.url || change.status === "loading")
  )
    cancelLearning("Page or address changed");
});
chrome.tabs.onRemoved.addListener((tabId) => {
  if (learning?.target.tabId === tabId) cancelLearning("Tab closed");
});

// Pin both the native lookup and subsequent injections to the same document.
async function lookupNavigation(command, intent, context, id) {
  const [frame] = await chrome.scripting.executeScript({
    target: context.target,
    func: () => {
      const app =
        document
          .querySelector('meta[name="application-name"]')
          ?.content.trim() || "";
      if (document.hasFocus() && /^[a-z0-9 -]{0,32}$/i.test(app))
        return { origin: location.origin, application: app };
    },
  });
  if (!frame?.result) return;
  const scope = { ...frame.result, command };
  const target = { ...context.target, documentIds: [frame.documentId] };
  context.target = target;
  const correctable = !!context.correctable && !sensitive.test(scope.application) && !sensitive.test(command);
  if (correctable && context.retainCorrection) context.originalScope = { ...scope };
  const options = context.correctionOnly ? { correctionOnly: true }
    : intent ? {} : { lookupPhrase: true, checkPhrase: context.checkPhrase };
  const route = await chrome.runtime
    .sendNativeMessage(navigationHost, { ...scope, ...options, correctable })
    .catch(() => null);
  if (route?.conflict)
    throw Error("Conflicting navigation commands. Try a different phrase.");
  // Share the failed-step guard across equivalent wording in this document.
  if (route?.command) scope.command = route.command;
  if (route) return { id, scope, target, intent, route, newCommand: !route.steps };
  if (intent) context.navigationUnavailable = true;
}

async function runNavigation(session, context, active) {
  const { target, id, scope, route, intent } = session;
  await chrome.scripting.executeScript({ target, files: ["page.js"] });
  if (!active()) return;
  if (!route.steps) learning = session;
  const [frame] = await chrome.scripting
    .executeScript({
      target,
      func: navigation,
      args: [id, scope, { intent, ...route }],
    })
    .catch(() => []);
  const failed = frame?.result?.stale || frame?.result?.error;
  if (failed && (route.correction || route.binding)) interpretation(context, route);
  if (route.correction && failed) {
    const reason = frame.result.error || "Corrected route changed. Check the view.";
    throw Error(reason + (context.interpretation ? " Say “Iris, that was wrong” to teach it again." : ""));
  }
  if (frame?.result?.stale && active()) {
    // Never retry the spoken alias as a visible target or save a repair under it.
    if (route.command)
      throw Error("Navigation changed. Try “" + route.command + "” to repair it.");
    if (!frame.result.prefix) return null;
    if (declined.has(JSON.stringify(scope)))
      throw Error("Navigation changed. Open the view manually.");
    return runNavigation(
      { ...session, route: { prefix: frame.result.prefix || [] } },
      context,
      active,
    );
  }
  if (frame?.result?.invitation) {
    speakLearning(session, false);
    context.keepNotice = true;
    throw Error(frame.result.invitation);
  }
  if (learning === session) cancelLearning();
  if (!frame?.result?.text)
    throw Error(frame?.result?.error || "Navigation interrupted");
  interpretation(context, route);
  return frame.result.text;
}

// Never pass a command, page label or preview to a synthesizer. Skip audio
// when Chrome can't identify a local voice or someone else is speaking.
let readingUntil = 0,
  promptEnded = 0;
async function speakLearning(session, review) {
  if (session !== learning || Date.now() < readingUntil) return;
  session.review ||= review;
  try {
    const voices = await chrome.tts.getVoices();
    const voice = voices.find(
      (v) =>
        v.remote === false &&
        v.voiceName &&
        /^en\b/i.test(v.lang) &&
        v.eventTypes?.includes("end"),
    );
    if (
      !voice ||
      (await chrome.tts.isSpeaking()) ||
      session !== learning ||
      Date.now() < readingUntil ||
      session.review !== review
    )
      return;
    const text = review
      ? "Remember how to open this view on this site?"
      : "I don’t know how to open this view yet. Show me how.";
    // Bound the microphone guard even if a voice provider never reports end.
    readingUntil = Date.now() + 10000;
    await chrome.tts.speak(text, {
      voiceName: voice.voiceName,
      lang: voice.lang,
      extensionId: voice.extensionId,
      enqueue: true,
      requiredEventTypes: ["end"],
      onEvent(event) {
        if (["end", "interrupted", "cancelled", "error"].includes(event.type)) {
          readingUntil = 0;
          promptEnded = Date.now();
          if (!review && session.review) speakLearning(session, true);
        }
      },
    });
  } catch {
    readingUntil = 0;
  }
}
chrome.runtime.onMessage.addListener(({ reviewLearning }, sender) => {
  if (
    learning &&
    reviewLearning === learning.id &&
    sender.documentId === learning.target.documentIds[0]
  ) {
    learning.review = true;
    speakLearning(learning, true);
  }
});

// One turn in worker memory. Never retain a page snapshot, model reply,
// transcript, route steps or editor data for correction.
function interpretation(context, route) {
  const scope = context.originalScope;
  if (!scope) return;
  const understood = route.correction ? "open " + route.intent : route.command;
  if (!understood || sensitive.test(understood)) return;
  context.interpretation = {
    scope, understood, binding: route.binding, correction: route.correction,
    target: context.target, selectedTab: context.selectedTab, pageAction: route.pageAction,
  };
}

async function askCorrection(previous, captured, active) {
  const context = { active, target: captured.target };
  const switched = previous?.selectedTab && captured.sourceTabId === previous.selectedTab;
  const sameDocument = captured.target?.documentIds[0] === previous?.target.documentIds[0];
  const changedPage = !sameDocument && previous?.pageAction && captured.sourceTabId === previous.target.tabId;
  if (!previous || Date.now() >= previous.expires ||
      (!sameDocument && !switched && !changedPage))
    return feedback("?", "I can’t identify a recent command to correct.", context);
  const { scope, understood, binding, target } = previous;
  // The destination may be an unrelated origin. Never repeat source wording there.
  if (changedPage)
    return feedback("?", "I tried to " + understood +
      ". The view changed. I can’t learn a replacement for this turn.", context);
  if (binding) {
    const result = await chrome.runtime.sendNativeMessage(navigationHost, {
      ...scope, removeBinding: binding,
    }).catch(() => null);
    if (!active()) return;
    if (!result?.removed)
      return feedback("?", "I couldn’t match the saved wording. Nothing changed.", context);
  }
  const explanation = "I understood “" + scope.command + "” as “" + understood + "”." +
    (binding ? " I removed that wording." : "");
  if (switched)
    return feedback("?", "I switched tabs." + (binding ? " I removed that wording." : "") +
      " The view changed. I can’t learn a replacement for this turn.", context);
  const id = crypto.randomUUID();
  const [frame] = await chrome.scripting.executeScript({
    target,
    func: (id, scope) => {
      if (!document.hasFocus() || location.origin !== scope.origin ||
          (document.querySelector('meta[name="application-name"]')?.content.trim() || "") !== scope.application)
        return false;
      (globalThis.irisPage ||= {}).dialogue = { id };
      return true;
    },
    args: [id, scope],
  }).catch(() => []);
  if (!active()) return;
  if (!frame?.result)
    return feedback("?", explanation + " The view changed. I can’t learn a replacement for this turn.", { active, target });
  const tab = await chrome.tabs.get(target.tabId).catch(() => null);
  if (!active() || !tab?.active) return;
  offerDialogue({
    target, id, windowId: tab.windowId, expires: Date.now() + 12000,
    followup: true, correction: previous,
  });
  const instructions = "Say “Iris, I mean” and the view name, or Cancel within 12 seconds.";
  return feedback("?", explanation + " What did you intend?\n" + instructions,
    { active, target, responseId: id });
}

async function teachCorrection(menu, answer, context) {
  const { scope, correction = "" } = menu.correction;
  clearDialogue();
  const intent = answer.replace(/^(?:(?:open|show|switch to) )?(?:the )?/, "");
  if (Date.now() >= menu.expires || !/^[a-z]+(?: [a-z]+){0,3}$/.test(intent))
    return feedback("?", "Correction cancelled. Name a short view next time.", context);
  const session = {
    target: menu.target, id: crypto.randomUUID(), scope, intent,
    correction, route: { replacing: true },
  };
  try {
    await runNavigation(session, context, context.active);
  } catch (error) {
    if (context.active()) return feedback("?", error.message, context);
  }
}
