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
  if (message.decline) declined.add(JSON.stringify(session.scope));
  if (message.reason)
    return feedback("?", interrupted(message.reason), { target: session.target });
  if (!message.save) return status("OK", "Learning stopped. Nothing saved");
  saveNavigation(session, message.save, message.intent);
});

async function saveNavigation(session, steps, intent) {
  try {
    const result = await chrome.runtime.sendNativeMessage(navigationHost, {
      ...session.scope,
      intent,
      save: steps,
    });
    if (!result.saved) throw Error();
    status("OK", "Remembered " + session.scope.command);
    // A separate one-shot host keeps optional wording off the save path.
    if (session.newCommand && intent === session.intent)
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
  const route = await chrome.runtime
    .sendNativeMessage(navigationHost, intent ? scope : { ...scope, lookupPhrase: true, checkPhrase: context.checkPhrase })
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
  await chrome.scripting.executeScript({ target, files: ["page.js", "conversation.js", "teaching-visual.js"] });
  if (!active()) return;
  if (!route.steps) learning = session;
  const [frame] = await chrome.scripting
    .executeScript({
      target,
      func: navigation,
      args: [id, scope, { intent, ...route }],
    })
    .catch(() => []);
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
