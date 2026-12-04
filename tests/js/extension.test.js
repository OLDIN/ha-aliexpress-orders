import { readFileSync } from 'node:fs';
import { describe, expect, test } from 'vitest';
import {
  MIN_INTERVAL_MS,
  classify,
  cookieHeader,
  originPattern,
  pushOutcome,
  safeUrl,
  settingsError,
  shouldVisit,
} from '../../extension/logic.js';

const ORDERS = 'https://www.aliexpress.com/p/order/index.html';
const HOOK = 'https://ha.example.org/api/webhook/abc';

describe('keep-alive', () => {
  test('never visits while the person is at the computer', () => {
    expect(shouldVisit(MIN_INTERVAL_MS * 2, null, 'active')).toBe(false);
  });

  test('visits when idle or locked, at most once per interval', () => {
    expect(shouldVisit(1000, undefined, 'idle')).toBe(true);
    expect(shouldVisit(MIN_INTERVAL_MS, 1, 'locked')).toBe(false);
    expect(shouldVisit(MIN_INTERVAL_MS + 1, 1, 'locked')).toBe(true);
  });

  test('a login page or form means logged out', () => {
    const url = 'https://www.aliexpress.com/p/ug-login-page/login.html?return_url=x';
    expect(classify({ url, orderItems: 0, hasPassword: false })).toBe('logged_out');
    expect(classify({ url: ORDERS, orderItems: 0, hasPassword: true })).toBe('logged_out');
  });

  test('logged in only with orders on the page', () => {
    expect(classify({ url: ORDERS, orderItems: 3, hasPassword: false })).toBe('logged_in');
    expect(classify({ url: ORDERS, orderItems: 0, hasPassword: false })).toBe('unknown');
    expect(classify({ url: 'nonsense', orderItems: 3, hasPassword: false })).toBe('unknown');
  });

  test('the log keeps no query string', () => {
    expect(safeUrl(`${ORDERS}?t=1`)).toBe('www.aliexpress.com/p/order/index.html');
  });
});

describe('push to Home Assistant', () => {
  test('cookies become one header value', () => {
    expect(cookieHeader([{ name: 'a', value: '1' }, { name: 'b', value: 'x=y' }])).toBe('a=1; b=x=y');
  });

  test('only an https webhook address and a token are accepted', () => {
    expect(settingsError({ url: HOOK, token: 't' })).toBe(null);
    expect(settingsError({ url: 'http://ha.local:8123/api/webhook/abc', token: 't' })).toBe('not_https');
    expect(settingsError({ url: 'https://ha.example.org/api/states', token: 't' })).toBe('not_webhook');
    expect(settingsError({ url: 'nonsense', token: 't' })).toBe('not_webhook');
    expect(settingsError({ url: HOOK, token: '' })).toBe('no_token');
  });

  test('access is asked for the Home Assistant host only', () => {
    expect(originPattern('https://ha.example.org:8123/api/webhook/abc')).toBe('https://ha.example.org/*');
  });

  test('only the explicit ok body is success', () => {
    expect(pushOutcome(200, { result: 'ok' })).toBe('ok');
    // Home Assistant answers an unknown webhook with an empty 200
    expect(pushOutcome(200, null)).toBe('no_webhook');
    expect(pushOutcome(409, { result: 'wrong_account' })).toBe('wrong_account');
    expect(pushOutcome(502, null)).toBe('http_502');
  });

  // chrome.cookies hides a cookie without the Secure flag unless its http address is allowed too
  test('reads every AliExpress cookie, and no other site is allowed up front', () => {
    const manifest = JSON.parse(readFileSync('extension/manifest.json', 'utf8'));
    expect(manifest.host_permissions).toEqual(['*://*.aliexpress.com/*']);
  });

  test('every icon the manifest names is in the extension', () => {
    const manifest = JSON.parse(readFileSync('extension/manifest.json', 'utf8'));
    const files = [...Object.values(manifest.icons), ...Object.values(manifest.action.default_icon)];
    for (const file of files) expect(readFileSync(`extension/${file}`).subarray(1, 4).toString()).toBe('PNG');
  });
});
