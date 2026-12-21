const navigationHost = "org.gilesknap.iris.navigation";
let learning,
  learningClosed = 0;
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

function cancelLearning() {
  if (!learning) return;
  finishLearning(learning, "cancel", Date.now());
  learningClosed = Date.now();
  learning = null;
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
  if (!message.save) return status("OK", "Learning stopped. Nothing saved");
  saveNavigation(session, message.save);
});

async function saveNavigation(session, steps) {
  try {
    const result = await chrome.runtime.sendNativeMessage(navigationHost, {
      ...session.scope,
      intent: session.intent,
      save: steps,
    });
    if (!result.saved) throw Error();
    status("OK", "Remembered " + session.scope.command);
  } catch {
    status("?", "Could not save navigation. Check the Iris native host");
  }
}
chrome.tabs.onActivated.addListener(({ tabId }) => {
  if (learning && learning.target.tabId !== tabId) cancelLearning();
});
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (
    learning?.target.tabId === tabId &&
    (change.url || change.status === "loading")
  )
    cancelLearning();
});
chrome.tabs.onRemoved.addListener((tabId) => {
  if (learning?.target.tabId === tabId) cancelLearning();
});

// Pin both the native lookup and subsequent injections to the same document.
async function lookupNavigation(command, context, id) {
  const intent = command.match(
    /^(?:open|show|switch to) (?:the )?([a-z]+(?: [a-z]+){0,3})$/,
  )?.[1];
  if (!intent || context.localOnly || command === "show links") return;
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
    .sendNativeMessage(navigationHost, scope)
    .catch(() => null);
  if (route) return { id, scope, target, intent, route };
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
  if (frame?.result?.invitation) {
    context.keepNotice = true;
    throw Error(frame.result.invitation);
  }
  if (learning === session) cancelLearning();
  if (!frame?.result?.text)
    throw Error(frame?.result?.error || "Navigation interrupted");
  return frame.result.text;
}
