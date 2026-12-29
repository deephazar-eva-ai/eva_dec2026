// Clicking the toolbar icon opens the side panel. The icon's right-click menu opens the LLM console.
import { openConsole } from './open-console.js';

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: 'open-console', title: 'Open the LLM console', contexts: ['action'] });
});

chrome.contextMenus.onClicked.addListener((info) => {
  if (info.menuItemId === 'open-console') openConsole();
});
