const form = document.querySelector("form");
const lengthInput = document.querySelector("#historyLength");
const save = document.querySelector("button");
const statusText = document.querySelector("output");

async function loadOptions() {
  try {
    const { historyLength } = await chrome.storage.local.get({ historyLength: 20 });
    lengthInput.value = historyLength;
    lengthInput.disabled = save.disabled = false;
  } catch {
    statusText.textContent = "Could not load settings. Reload to retry.";
  }
}

form.addEventListener("input", () => (statusText.textContent = ""));
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  lengthInput.disabled = save.disabled = true;
  try {
    await chrome.storage.local.set({ historyLength: lengthInput.valueAsNumber });
    statusText.textContent = "Saved";
  } catch {
    statusText.textContent = "Could not save. Try again.";
  } finally {
    lengthInput.disabled = save.disabled = false;
  }
});
loadOptions();
