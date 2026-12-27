const form = document.querySelector("form");
const lengthInput = document.querySelector("#historyLength");
const limitInput = document.querySelector("#toolLimit");
const thresholdInput = document.querySelector("#matchThreshold");
const save = document.querySelector("button");
const statusText = document.querySelector("output");

async function loadOptions() {
  try {
    const { historyLength, toolLimit, matchThreshold } = await chrome.storage.local.get({
      historyLength: 20,
      toolLimit: 30,
      matchThreshold: 90,
    });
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
