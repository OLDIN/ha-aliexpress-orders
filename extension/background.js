import {
  ORDERS_URL,
  classify,
  cookieHeader,
  originPattern,
  pushOutcome,
  safeUrl,
  settingsError,
  shouldVisit,
} from './logic.js';

const IDLE_SECONDS = 5 * 60;
const SETTLE_MS = 15000; // the login redirect and the order list are done by scripts after load
const LOG_LIMIT = 500;
const API_URL = 'https://acs.aliexpress.com/h5/'; // the cookies the integration's requests need
const PUSH_TIMEOUT_MS = 25000;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let running = null;

function inspect() {
  return {
    orderItems: document.querySelectorAll('[class*="order-item"]').length,
    hasPassword: !!document.querySelector('input[type="password"]'),
  };
}

async function probe() {
  const tab = await chrome.tabs.create({ url: ORDERS_URL, active: false });
  try {
    // Every extension API call keeps the service worker alive, so wait in short steps.
    for (let i = 0; i < 30; i++) {
      await sleep(1000);
      if ((await chrome.tabs.get(tab.id)).status === 'complete') break;
    }
    for (let waited = 0; waited < SETTLE_MS; waited += 1000) {
      await sleep(1000);
      await chrome.tabs.get(tab.id);
    }
    const { url } = await chrome.tabs.get(tab.id);
    let page = { orderItems: 0, hasPassword: false };
    try {
      const [injected] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: inspect });
      page = injected.result;
    } catch {
      // outside aliexpress.com: the URL alone decides
    }
    return { result: classify({ url, ...page }), url: safeUrl(url), orderItems: page.orderItems };
  } finally {
    // Leave the tab alone if the person has switched to it.
    const left = await chrome.tabs.get(tab.id).catch(() => null);
    if (left && !left.active) await chrome.tabs.remove(tab.id);
  }
}

// Returns what happened; never anything taken from the cookies.
async function push() {
  const { ha } = await chrome.storage.local.get('ha');
  if (!ha || settingsError(ha)) return 'not_set';
  if (!(await chrome.permissions.contains({ origins: [originPattern(ha.url)] }))) return 'no_permission';
  const cookie = cookieHeader(await chrome.cookies.getAll({ url: API_URL }));
  try {
    const response = await fetch(ha.url, {
      method: 'POST',
      headers: { Authorization: `Bearer ${ha.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ cookie }),
      credentials: 'omit',
      redirect: 'error',
      signal: AbortSignal.timeout(PUSH_TIMEOUT_MS),
    });
    return pushOutcome(response.status, await response.json().catch(() => null));
  } catch {
    return 'unreachable';
  }
}

async function visit(trigger) {
  const startedAt = Date.now();
  await chrome.storage.local.set({ lastVisit: startedAt });
  let entry;
  try {
    entry = await probe();
  } catch (error) {
    entry = { result: 'error', url: '', orderItems: 0, error: String(error.message || error) };
  }
  if (entry.result === 'logged_in') entry.push = await push();
  const { log = [] } = await chrome.storage.local.get('log');
  log.push({ at: new Date(startedAt).toISOString(), trigger, ...entry });
  await chrome.storage.local.set({ log: log.slice(-LOG_LIMIT) });
  const fine = entry.result === 'logged_in' && ['ok', 'not_set', 'too_soon'].includes(entry.push);
  await chrome.action.setBadgeText({ text: fine ? '' : '!' });
}

// One visit at a time: the alarm and the idle event can fire together.
function visitOnce(trigger) {
  running ??= visit(trigger).finally(() => (running = null));
  return running;
}

async function maybeVisit(trigger) {
  const state = await chrome.idle.queryState(IDLE_SECONDS);
  const { lastVisit } = await chrome.storage.local.get('lastVisit');
  if (!running && shouldVisit(Date.now(), lastVisit, state)) await visitOnce(trigger);
}

async function ensureAlarm() {
  if (!(await chrome.alarms.get('tick'))) await chrome.alarms.create('tick', { periodInMinutes: 15 });
}

chrome.idle.setDetectionInterval(IDLE_SECONDS);
chrome.alarms.onAlarm.addListener(() => maybeVisit('alarm'));
chrome.idle.onStateChanged.addListener((state) => state !== 'active' && maybeVisit('idle'));
chrome.runtime.onInstalled.addListener(ensureAlarm);
chrome.runtime.onStartup.addListener(ensureAlarm);
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message !== 'check-now') return false;
  visitOnce('manual').then(() => reply(true));
  return true;
});
ensureAlarm();
