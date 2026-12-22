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
        if (popup?.id !== id) return;
        if (word === null) popup.interrupt();
        else popup.answer(word, onset);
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
  if (!message.save) return status("OK", session.correction
    ? "Correction cancelled. The saved route is unchanged." : "Learning stopped. Nothing saved");
  saveNavigation(session, message.save, message.intent);
});

async function saveNavigation(session, steps, intent) {
  try {
    const result = await chrome.runtime.sendNativeMessage(navigationHost, {
      ...session.scope,
      intent,
      save: steps,
      correction: session.correction,
    });
    if (!result.saved) throw Error();
    status("OK", "Remembered " + session.scope.command);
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
  }).catch(error => {
    if (intent) throw error;
    return [];
  });
  if (!frame?.result) return;
  const scope = { ...frame.result, command };
  const target = { ...context.target, documentIds: [frame.documentId] };
  context.target = target;
  const correctable = !!context.correctable && !sensitive.test(scope.application) && !sensitive.test(command);
  if (correctable && context.retainCorrection) context.originalScope = { ...scope };
  const options = context.correctionOnly ? { correctionOnly: true }
    : intent ? {} : { lookupPhrase: true, checkPhrase: correctable && context.checkPhrase };
  const route = await chrome.runtime
    .sendNativeMessage(navigationHost, { ...scope, ...options, correctable })
    .catch(() => null);
  if (route?.conflict)
    throw Error("Conflicting navigation commands. Try a different phrase.");
  // Share the failed-step guard across equivalent wording in this document.
  if (route?.command) scope.command = route.command;
  if (route) return { id, scope, target, intent, route };
  if (intent) context.navigationUnavailable = true;
}

async function runNavigation(session, context, active) {
  const { target, id, scope, route, intent } = session;
  await chrome.scripting.executeScript({ target, files: ["page.js", "conversation.js", "teaching-visual.js"] });
  // A tab switch during alias removal can precede the learning listener.
  if (session.correction !== undefined) {
    const tab = await chrome.tabs.get(target.tabId).catch(() => null);
    if (!tab?.active) return;
  }
  if (!active()) return;
  if (!route.steps) learning = session;
  const [frame] = await chrome.scripting
    .executeScript({
      target,
      func: navigation,
      args: [id, scope, { intent, ...route, replacement: session.correction }],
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
    context.keepNotice = true;
    throw Error(frame.result.invitation);
  }
  if (learning === session) cancelLearning();
  if (!frame?.result?.text)
    throw Error(frame?.result?.error || "Navigation interrupted");
  interpretation(context, route, intent);
  // Keep only the known opener from a successful route, for the next turn.
  if (context.interpretation && route.steps?.[0][0] === "pane")
    context.interpretation.opener = route.steps[0];
  return frame.result.text;
}

// Bind every turn to the same document and the still-current speech/click.
// A visual request never substitutes for either Chrome or user permission.
chrome.runtime.onMessage.addListener((message, sender, respond) => {
  const session = learning;
  if (!session || sender.documentId !== session.target.documentIds[0]) return;
  if (message.teachingMode === session.id)
    teachingScreenshotMode().then(respond, () => respond("never"));
  else if (message.teachingTurn === session.id)
    askTeaching(session, sender.tab, message).then(respond, () => respond(null));
  else return;
  return true;
});

async function askTeaching(session, tab, { token, turn, capture, approved }) {
  const active = () => learning === session;
  async function current() {
    if (!active()) return false;
    const [frame] = await chrome.scripting.executeScript({
      target: session.target,
      func: (token) => globalThis.irisPage?.learning?.current(token),
      args: [token],
    });
    return active() && frame?.result;
  }
  if (!await current()) return null;
  const authorized = async () =>
    shareTeachingImage(await teachingScreenshotMode(), turn.requestVisual, approved);
  const image = capture && await navigationImage(
    tab, session.target, session.scope.command, token, null, active, authorized,
  ).catch(() => undefined);
  if (!await current()) return null;
  return chrome.runtime.sendNativeMessage("org.gilesknap.iris.haiku", {
    teaching: turn,
    ...(image && { image }),
  });
}

// One turn in worker memory. Never retain a page snapshot, model reply,
// transcript, full route or editor data for correction.
function interpretation(context, route, requested) {
  const scope = context.originalScope;
  if (!scope) return;
  const different = route.steps && !route.command && route.intent !== requested;
  const understood = route.correction || different ? "open " + route.intent : route.command;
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
  const session = {
    target, id: crypto.randomUUID(), scope, intent: scope.command,
    correction: previous.correction ?? "", route: { explanation, opener: previous.opener },
  };
  try {
    await runNavigation(session, context, active);
  } catch (error) {
    if (active()) return feedback("?", error.message, context);
  }
}
