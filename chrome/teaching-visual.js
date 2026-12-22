// Separate from the navigation/list checkbox. Read again before sending an
// image, since the user can change either permission while capture is pending.
async function teachingScreenshotMode() {
  const { teachingScreenshots } = await chrome.storage.local.get("teachingScreenshots");
  if (!["on-demand", "always"].includes(teachingScreenshots)) return "never";
  const granted = await chrome.permissions.contains({ origins: ["<all_urls>"] });
  return granted ? teachingScreenshots : "never";
}

// Only the local prompt for this capture can supply approved.
function shareTeachingImage(mode, requested, approved) {
  return mode === "always" ||
    (mode === "on-demand" && requested === true && approved === true);
}
