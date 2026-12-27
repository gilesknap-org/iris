const form = document.querySelector("form");
const lengthInput = document.querySelector("#historyLength");
const limitInput = document.querySelector("#toolLimit");
const thresholdInput = document.querySelector("#matchThreshold");
const save = form.querySelector("button");
const statusText = form.querySelector("output");

const debug = document.querySelector("#debugMode");
const removeLogs = document.querySelector("#deleteDebug");
const debugStatus = document.querySelector("#debugStatus");

async function setDebug(enabled, erase) {
  debug.disabled = removeLogs.disabled = true;
  try {
    await chrome.storage.local.set({ debugMode: enabled });
    debug.checked = enabled;
    debugStatus.textContent = enabled ? "Debug mode on" : "Debug mode off";
    if (erase) {
      debugStatus.textContent = (await chrome.runtime.sendMessage("deleteDebug"))
        ? "Debug mode off. Logs deleted."
        : "Debug mode off. Connect Iris and retry deletion.";
    }
  } catch {
    debugStatus.textContent = "Could not verify the change. Reload Options and check.";
  } finally {
    debug.disabled = removeLogs.disabled = false;
  }
}
debug.onchange = () => setDebug(debug.checked, false);
removeLogs.onclick = () => setDebug(false, true);
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.debugMode)
    debug.checked = changes.debugMode.newValue === true;
});

async function loadOptions() {
  try {
    const { historyLength, toolLimit, matchThreshold, debugMode } = await chrome.storage.local.get({
      debugMode: false,
      historyLength: 20,
      toolLimit: 15,
      matchThreshold: 90,
    });
    debug.checked = debugMode;
    debug.disabled = removeLogs.disabled = false;
    thresholdInput.value = matchThreshold;
    limitInput.value = toolLimit;
    lengthInput.value = historyLength;
    lengthInput.disabled = limitInput.disabled = thresholdInput.disabled = save.disabled = false;
  } catch {
    statusText.textContent = "Could not load settings. Reload to retry.";
  }
}

form.addEventListener("input", () => (statusText.textContent = ""));
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  lengthInput.disabled = limitInput.disabled = thresholdInput.disabled = save.disabled = true;
  try {
    await chrome.storage.local.set({
      historyLength: lengthInput.valueAsNumber,
      toolLimit: limitInput.valueAsNumber,
      matchThreshold: thresholdInput.valueAsNumber,
    });
    statusText.textContent = "Saved";
  } catch {
    statusText.textContent = "Could not save. Try again.";
  } finally {
    lengthInput.disabled = limitInput.disabled = thresholdInput.disabled = save.disabled = false;
  }
});
loadOptions();
