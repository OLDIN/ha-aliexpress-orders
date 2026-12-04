export const ORDERS_URL = 'https://www.aliexpress.com/p/order/index.html';
export const MIN_INTERVAL_MS = 6 * 60 * 60 * 1000;

// Visit only while nobody is at the computer, at most once per interval.
export function shouldVisit(now, lastVisit, idleState) {
  if (idleState === 'active') return false;
  return !lastVisit || now - lastVisit >= MIN_INTERVAL_MS;
}

// "logged_in" needs positive evidence (orders on the page), so a changed page never passes as success.
export function classify({ url, orderItems, hasPassword }) {
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return 'unknown';
  }
  if (/login/i.test(parsed.hostname + parsed.pathname) || hasPassword) return 'logged_out';
  if (parsed.pathname.startsWith('/p/order/') && orderItems > 0) return 'logged_in';
  return 'unknown';
}

// Host and path only: query strings may carry account data.
export function safeUrl(url) {
  try {
    const { host, pathname } = new URL(url);
    return host + pathname;
  } catch {
    return '';
  }
}

export function cookieHeader(cookies) {
  return cookies.map(({ name, value }) => `${name}=${value}`).join('; ');
}

// null when the settings are usable. Cookies must never travel over plain http.
export function settingsError({ url, token }) {
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return 'not_webhook';
  }
  if (parsed.protocol !== 'https:') return 'not_https';
  if (!parsed.pathname.startsWith('/api/webhook/')) return 'not_webhook';
  return token ? null : 'no_token';
}

export function originPattern(url) {
  return `https://${new URL(url).hostname}/*`;
}

export function pushOutcome(status, body) {
  if (typeof body?.result === 'string') return body.result;
  return status === 200 ? 'no_webhook' : `http_${status}`;
}
