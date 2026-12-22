// Only this worker writes history. A new recording ID invalidates pending replies.
let recording;
let writes = chrome.storage.local.get("recording").then((s) => {
  recording = s.recording;
});
chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
chrome.runtime.onMessage.addListener(({ action }, sender, respond) => {
  if (sender.url !== chrome.runtime.getURL("diagnostics.html")) return;
  writes = writes
    .then(async () => {
      const next =
        action === "start" || (action === "clear" && recording)
          ? crypto.randomUUID()
          : null;
      await chrome.storage.local.set(
        action === "clear"
          ? { recording: next, events: [] }
          : { recording: next },
      );
      recording = next;
      respond(true);
    })
    .catch(() => respond(false));
  return true;
});

// Shared by diagnostics and the request-only Haiku path. Keep in sync with
// the page filter, which runs in a separate Chrome execution context.
const sensitive =
  /pass[ -]?word|passphrase|pass[ -]?code|security.code|\b(cvv|otp)\b|secret|credential|private[ _-]?key|api[ _-]?key|token\b|bearer\s|authorization|one.time.code|verification.code|recovery.code|cookie\s*[:=]|seed phrase|\bpin\b|\bsk[-_]|gh[pousr]_|github_pat_|AKIA|xox[baprs]-|\w+:\/\/|[\w+/=-]{24,}|\d{6,}|(?:\d[ -]?){13,}/i;

function logEntry(transcript, command, stage = "speech") {
  if (!recording || transcript == null) return;
  const session = recording;
  const started = Date.now();
  const manifest = chrome.runtime.getManifest();
  const entry = {
    build: manifest.version_name || manifest.version,
    time: new Date(started).toISOString(),
    heard: transcript || "(no words recognized)",
    command,
    route: "local",
    stage,
  };
  return {
    entry,
    finish(outcome, response) {
      Object.assign(entry, { outcome, response, ms: Date.now() - started });
      if (
        entry.editor === "blocked" ||
        (entry.stage === "insert" && outcome !== "completed") ||
        [entry.heard, entry.command, entry.proposal, entry.response].some(
          (v) => typeof v === "string" && sensitive.test(v),
        )
      ) {
        entry.heard = "[sensitive text withheld]";
        if (sensitive.test(entry.response))
          entry.response = "[sensitive text withheld]";
        delete entry.command;
        delete entry.proposal;
      }
      writes = writes
        .then(async () => {
          if (session !== recording) return;
          const { events = [] } = await chrome.storage.local.get("events");
          const recent = [entry, ...events].sort((a, b) =>
            b.time.localeCompare(a.time),
          );
          await chrome.storage.local.set({ events: recent.slice(0, 200) });
        })
        .catch(() => feedback("!", "Could not save diagnostics"));
    },
  };
}
