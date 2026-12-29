// Opens the LLM console in its own window, docked to the right of the screen, or brings it to
// the front if it is already open. Its position and size are remembered (console.js saves them).

export async function openConsole() {
  const url = chrome.runtime.getURL('console.html');
  const [existing] = await chrome.runtime.getContexts({ contextTypes: ['TAB'], documentUrls: [url] });
  if (existing) {
    await chrome.windows.update(existing.windowId, { focused: true });
    return;
  }
  const { consoleBounds } = await chrome.storage.local.get('consoleBounds');
  const bounds = consoleBounds ?? (await defaultBounds());
  try {
    await chrome.windows.create({ url, type: 'popup', focused: true, ...bounds });
  } catch {
    // Off screen (a monitor was unplugged, or the screen is smaller): forget the place, let Chrome choose.
    await chrome.storage.local.remove('consoleBounds');
    await chrome.windows.create({ url, type: 'popup', focused: true });
  }
}

/** The right third of the screen the current Chrome window is on. */
async function defaultBounds() {
  try {
    const w = await chrome.windows.getLastFocused();
    const width = Math.max(460, Math.round(w.width / 3));
    return { left: w.left + w.width - width, top: w.top, width, height: w.height };
  } catch {
    return { width: 560, height: 900 };
  }
}
