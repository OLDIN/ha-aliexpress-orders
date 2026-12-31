import { describe, it, expect, beforeAll, afterAll, beforeEach, vi } from 'vitest';
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'fs';
import { resolve, dirname } from 'path';
import { fileURLToPath } from 'url';
import puppeteer from 'puppeteer';
import pixelmatch from 'pixelmatch';
import { PNG } from 'pngjs';
import * as mdi from '@mdi/js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const CARD_PATH = resolve(__dirname, '../../custom_components/aliexpress_orders/frontend/aliexpress-orders-card.js');
const CARD_CODE = readFileSync(CARD_PATH, 'utf-8');

// Invented parcels (docs/card-design.md): every name, number, place and time is made up
const img = (a, b) =>
  'data:image/svg+xml,' +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="88" height="88"><defs><linearGradient id="g" x2="1" y2="1">` +
      `<stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>` +
      `<rect width="88" height="88" fill="url(#g)"/></svg>`,
  );
const order = (n) => `https://www.aliexpress.com/p/order/detail.html?orderId=80000000000000${n}`;
const item = (title, image, n, quantity = 1, sku = null) => ({ title, image, quantity, sku, order_url: order(n) });
const ev = (time, source, text) => ({ time, source, text });
const parcel = (fields) => ({
  carrier_since: null,
  eta: null,
  delivered_at: null,
  updated_at: '2026-11-30T10:40:00+00:00',
  location: null,
  history: [],
  ...fields,
});

const DATA = {
  accounts: [{ entry_id: 'e1', title: 'AliExpress', state: 'ok', last_sync: '2026-11-30T10:40:00+00:00' }],
  parcels: [
    parcel({
      id: 'RC000000002EE', title: 'Паяльник T12', mail_no: 'RC000000002EE', carrier: 'ukrposhta', status: 'in_transit',
      status_text: 'Оброблено на міжнародному терміналі', location: 'Естонія',
      items: [item('Паяльник T12', img('#ff8a65', '#e64a19'), '01', 1, 'Колір: чорний')],
      history: [
        ev('2026-11-20T08:00:00+00:00', 'aliexpress', 'Ваша посилка готується'),
        ev('2026-11-21T09:00:00+00:00', 'aliexpress', 'Виїхало зі складу'),
        ev('2026-11-24T00:10:00+00:00', 'aliexpress', 'Виїхало з країни відправлення'),
        ev('2026-11-27T16:00:00+00:00', 'aliexpress', 'Посилка прибула до транзитного центру'),
        ev('2026-11-28T07:00:00+00:00', 'aliexpress', 'Прийнято до перевезення поштовою службою'),
        ev('2026-11-28T08:19:00+00:00', 'ukrposhta', 'Відправлення прийняте'),
        ev('2026-11-28T09:05:00+00:00', 'ukrposhta', 'Оброблено на міжнародному терміналі'),
      ],
    }),
    parcel({
      id: 'RK000000001LV', title: 'Кабель USB-C і ще 1', mail_no: 'RK000000001LV', carrier: 'ukrposhta',
      status: 'at_pickup_point', status_text: 'Прибуло до Відділення', location: 'Київ 1',
      items: [item('Кабель USB-C', img('#4fc3f7', '#0277bd'), '02', 2), item('Чохол', img('#ce93d8', '#7b1fa2'), '03')],
      history: [ev('2026-11-26T13:10:00+00:00', 'ukrposhta', 'Випущено митницею'), ev('2026-11-29T12:05:00+00:00', 'ukrposhta', 'Прибуло до Відділення')],
    }),
    parcel({
      id: 'AENM0000000003', title: 'Лампа', mail_no: 'AENM0000000003', carrier: 'novaposhta', status: 'in_transit',
      status_text: 'Митне оформлення завершено', location: 'Львів', eta: '2026-12-04T19:00:00+00:00',
      items: [item('Лампа', img('#ffe082', '#ff8f00'), '04')],
      history: [ev('2026-12-01T08:42:00+00:00', 'novaposhta', 'Митне оформлення завершено')],
    }),
    parcel({
      id: 'AENM0000000004', title: 'Набір свердел', mail_no: 'AENM0000000004', carrier: 'novaposhta', status: 'problem',
      status_text: 'Потрібні дані одержувача', location: 'Київ',
      items: [item('Набір свердел', null, '05')],
      history: [ev('2026-11-30T07:12:00+00:00', 'novaposhta', 'Потрібні дані одержувача')],
    }),
    parcel({
      id: 'LP00000000000001', title: 'Шуруповерт', mail_no: 'LP00000000000001', carrier: 'aliexpress', status: 'in_transit',
      status_text: 'Розпочато митне оформлення',
      items: [item('Шуруповерт', img('#a5d6a7', '#2e7d32'), '06')],
      history: [ev('2026-11-27T06:00:00+00:00', 'aliexpress', 'Розпочато митне оформлення')],
    }),
    parcel({
      id: 'order:8000000000000007', title: 'Фільтр', mail_no: null, carrier: 'aliexpress', status: 'awaiting_shipment',
      status_text: 'Очікує відправки', items: [item('Фільтр', img('#80cbc4', '#00695c'), '07')],
    }),
    parcel({
      id: 'RK000000009LV', title: 'Чохол для навушників', mail_no: 'RK000000009LV', carrier: 'ukrposhta', status: 'delivered',
      status_text: 'Вручено Одержувачу', location: 'Київ 1', delivered_at: '2026-11-25T15:00:00+00:00',
      items: [item('Чохол для навушників', img('#b0bec5', '#455a64'), '08')],
      history: [ev('2026-11-25T15:00:00+00:00', 'ukrposhta', 'Вручено Одержувачу')],
    }),
  ],
};

const clone = (value) => JSON.parse(JSON.stringify(value));

function fakeHass({ data = DATA, error, language = 'uk', state = 'RUNNING' } = {}) {
  const hass = {
    language,
    locale: { language },
    config: { time_zone: 'Europe/Kyiv', state },
    callService: vi.fn(async () => {}),
    unsubscribed: false,
    push: undefined,
    connection: {
      subscribeMessage: vi.fn(async (callback, message) => {
        hass.message = message;
        if (error) throw error;
        hass.push = callback;
        callback(clone(data));
        return () => {
          hass.unsubscribed = true;
        };
      }),
    },
  };
  return hass;
}

async function mount(config = {}, hassOptions) {
  const card = document.createElement('aliexpress-orders-card');
  card.setConfig(config);
  document.body.appendChild(card);
  const hass = fakeHass(hassOptions);
  card.hass = hass;
  await vi.waitFor(() => expect(hass.connection.subscribeMessage).toHaveBeenCalled());
  await new Promise((r) => setTimeout(r, 0));
  return { card, hass, root: card.shadowRoot };
}

const text = (el) => el.textContent.replace(/\s+/g, ' ').trim();
const row = (root, id) => root.querySelector(`.parcel[data-id="${id}"]`);

describe('aliexpress-orders-card', () => {
  beforeAll(() => {
    window.eval(CARD_CODE);
  });

  beforeEach(() => {
    document.body.innerHTML = '';
  });

  it('subscribes to the parcel feed and shows the sections in order with counts', async () => {
    const { root, hass } = await mount();
    expect(hass.message).toEqual({ type: 'aliexpress_orders/subscribe' });
    expect(text(root.querySelector('.heading'))).toBe('Посилки');
    expect(text(root.querySelector('.updated'))).toBe('оновлено 12:40');
    expect([...root.querySelectorAll('.section-title')].map(text)).toEqual([
      'Чекають у пункті видачі 1',
      'В дорозі 4',
      'Очікують відправки 1',
      'Отримані за 14 днів 1',
    ]);
    const moving = root.querySelectorAll('.group[data-group="moving"] .parcel');
    expect([...moving].map((p) => p.dataset.id)).toEqual(['RC000000002EE', 'AENM0000000003', 'AENM0000000004', 'LP00000000000001']);
  });

  it('shows the latest event, its place and time, the carrier and the number in every row', async () => {
    const { root } = await mount();
    const cable = row(root, 'RK000000001LV');
    expect(text(cable.querySelector('.title'))).toBe('Кабель USB-C і ще 1');
    expect(text(cable.querySelector('.chip'))).toBe('Укрпошта');
    expect(text(cable.querySelector('.status'))).toBe('Прибуло до Відділення');
    expect(text(cable.querySelector('.place'))).toBe('Київ 1 · 29.11 14:05');
    expect(text(cable.querySelector('.track'))).toBe('RK000000001LV');
    expect(text(row(root, 'LP00000000000001').querySelector('.place'))).toBe('27.11 08:00');
    expect(text(row(root, 'LP00000000000001').querySelector('.chip'))).toBe('AliExpress');
    const waiting = row(root, 'order:8000000000000007');
    expect(text(waiting.querySelector('.status'))).toBe('Очікує відправки');
    expect(waiting.querySelector('.track')).toBeNull();
  });

  it('fills the stage bar from the status', async () => {
    const { root } = await mount();
    const stage = (id) => row(root, id).querySelectorAll('.seg span.on').length;
    expect(stage('order:8000000000000007')).toBe(0);
    expect(stage('LP00000000000001')).toBe(1);
    expect(stage('RC000000002EE')).toBe(2);
    expect(stage('AENM0000000004')).toBe(2);
    expect(stage('RK000000001LV')).toBe(3);
    root.querySelector('.section[data-group="delivered"]').click();
    expect(stage('RK000000009LV')).toBe(4);
  });

  it('shows an arrival date only when the carrier gave one', async () => {
    const { root } = await mount();
    expect(text(row(root, 'AENM0000000003').querySelector('.status'))).toBe('Митне оформлення завершено · прибуде 04.12');
    expect(text(row(root, 'RC000000002EE').querySelector('.status'))).not.toContain('прибуде');
  });

  it('marks parcels to pick up and parcels with a problem', async () => {
    const { root } = await mount();
    expect(row(root, 'RK000000001LV').classList.contains('pickup')).toBe(true);
    expect(row(root, 'RK000000001LV').querySelector('.status').classList.contains('ok')).toBe(true);
    expect(row(root, 'AENM0000000004').classList.contains('problem')).toBe(true);
    expect(row(root, 'AENM0000000004').querySelector('.status').classList.contains('bad')).toBe(true);
    expect(row(root, 'RC000000002EE').className).not.toMatch(/pickup|problem/);
  });

  it('shows a photo, two stacked photos, or an icon', async () => {
    const { root } = await mount();
    expect(row(root, 'RC000000002EE').querySelectorAll('.thumb img')).toHaveLength(1);
    expect(row(root, 'RK000000001LV').querySelectorAll('.thumb img')).toHaveLength(2);
    expect(row(root, 'AENM0000000004').querySelectorAll('.thumb img')).toHaveLength(0);
    expect(row(root, 'AENM0000000004').querySelector('.thumb ha-icon').getAttribute('icon')).toBe('mdi:package-variant-closed');
  });

  it('opens the route newest first, then all of it, with the items and their orders', async () => {
    const { root } = await mount();
    const solder = row(root, 'RC000000002EE');
    expect(solder.querySelector('.route')).toBeNull();
    solder.querySelector('.head').click();
    const opened = row(root, 'RC000000002EE');
    const events = opened.querySelectorAll('.route .ev');
    expect(events).toHaveLength(4);
    expect(text(events[0])).toBe('28.11 11:05 Укрпошта Оброблено на міжнародному терміналі');
    expect(text(events[3])).toBe('27.11 18:00 AliExpress Посилка прибула до транзитного центру');
    expect(text(opened.querySelector('.more'))).toBe('ще 3 події');
    opened.querySelector('.more').click();
    expect(row(root, 'RC000000002EE').querySelectorAll('.route .ev')).toHaveLength(7);
    const link = row(root, 'RC000000002EE').querySelector('.items a');
    expect(text(link)).toBe('Паяльник T12 · Колір: чорний');
    expect(link.getAttribute('href')).toBe(order('01'));
    expect(link.getAttribute('target')).toBe('_blank');
    row(root, 'RC000000002EE').querySelector('.head').click();
    expect(row(root, 'RC000000002EE').querySelector('.route')).toBeNull();
  });

  it('copies the tracking number without opening the row', async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    const { root } = await mount();
    row(root, 'RC000000002EE').querySelector('.track').click();
    expect(writeText).toHaveBeenCalledWith('RC000000002EE');
    expect(row(root, 'RC000000002EE').querySelector('.route')).toBeNull();
  });

  it('keeps the received parcels folded until their header is tapped', async () => {
    const { root } = await mount();
    expect(row(root, 'RK000000009LV')).toBeNull();
    root.querySelector('.section[data-group="delivered"]').click();
    expect(row(root, 'RK000000009LV')).not.toBeNull();
  });

  it('warns about an expired AliExpress session or a captcha', async () => {
    const data = clone(DATA);
    data.accounts = [
      { ...data.accounts[0], state: 'auth_failed' },
      { entry_id: 'e2', title: 'AliExpress', state: 'captcha', last_sync: null },
    ];
    const { root } = await mount({}, { data });
    expect([...root.querySelectorAll('.warning')].map(text)).toEqual([
      'Сесія AliExpress закінчилась — встав cookies заново',
      'AliExpress просить капчу — відкрий сайт у браузері',
    ]);
  });

  it('refreshes through the integration action', async () => {
    const { root, hass } = await mount();
    root.querySelector('.refresh').click();
    expect(hass.callService).toHaveBeenCalledWith('aliexpress_orders', 'refresh', {});
  });

  it('re-renders when the integration pushes new data', async () => {
    const { root, hass } = await mount();
    const next = clone(DATA);
    next.parcels[0].status = 'at_pickup_point';
    next.parcels[0].status_text = 'Прибуло до Відділення';
    hass.push(next);
    expect(text(root.querySelector('.section-title'))).toBe('Чекають у пункті видачі 2');
  });

  it('speaks English to English users', async () => {
    const { root } = await mount({}, { language: 'en' });
    expect(text(root.querySelector('.heading'))).toBe('Parcels');
    expect([...root.querySelectorAll('.section-title')].map(text)[0]).toBe('Waiting for pickup 1');
    expect(text(row(root, 'AENM0000000003').querySelector('.status'))).toBe('Митне оформлення завершено · arrives 04.12');
    expect(text(row(root, 'RK000000001LV').querySelector('.chip'))).toBe('Ukrposhta');
  });

  it('uses the configured title', async () => {
    const { root } = await mount({ title: 'Мої посилки' });
    expect(text(root.querySelector('.heading'))).toBe('Мої посилки');
  });

  it('escapes everything that comes from AliExpress', async () => {
    const data = clone(DATA);
    data.parcels[0].title = '<img src=x onerror="window.hacked=1">';
    data.parcels[0].items[0].image = 'javascript:alert(1)';
    data.parcels[0].items[0].order_url = 'javascript:alert(2)';
    const { root } = await mount({}, { data });
    const solder = row(root, 'RC000000002EE');
    expect(text(solder.querySelector('.title'))).toBe('<img src=x onerror="window.hacked=1">');
    expect(solder.querySelector('.title img')).toBeNull();
    expect(solder.querySelector('.thumb img')).toBeNull();
    solder.querySelector('.head').click();
    expect(row(root, 'RC000000002EE').querySelector('.items a')).toBeNull();
  });

  it('says so when there are no parcels', async () => {
    const { root } = await mount({}, { data: { accounts: DATA.accounts, parcels: [] } });
    expect(text(root.querySelector('.empty'))).toBe('Посилок немає');
  });

  it('shows a clear message when the integration is not set up', async () => {
    const { root } = await mount({}, { error: { code: 'unknown_command' } });
    expect(text(root.querySelector('.empty'))).toBe('Інтеграція AliExpress Orders не налаштована');
  });

  it('waits while Home Assistant starts and fills in without a reload', async () => {
    const { card, root } = await mount({}, { error: { code: 'unknown_command' }, state: 'STARTING' });
    expect(text(root.querySelector('.empty'))).toBe('Home Assistant запускається…');

    card.hass = fakeHass();
    await vi.waitFor(() => expect(root.querySelector('.parcel')).not.toBeNull());
    expect(root.textContent).not.toContain('запускається');
  });

  it('unsubscribes when removed from the page', async () => {
    const { card, hass } = await mount();
    card.remove();
    expect(hass.unsubscribed).toBe(true);
  });
});

// ------------------------------------------------------------------ image snapshots
// The card is rendered in headless Chromium with Home Assistant's theme variables and compared with
// reference PNGs in __snapshots__/. Inter is embedded so the pictures are the same on macOS, Linux and CI.
// Re-take after intentional UI changes: rm tests/js/__snapshots__/*.png && npm test

const SNAPSHOT_DIR = resolve(__dirname, '__snapshots__');
const FONTS_DIR = resolve(__dirname, 'fonts');
const fontFace = (file) =>
  `@font-face { font-family: "TestInter"; font-weight: 100 900; src: url(data:font/woff2;base64,${readFileSync(
    resolve(FONTS_DIR, file),
  ).toString('base64')}) format('woff2'); }`;

const ICON_NAMES = [
  'mdi:refresh', 'mdi:alert', 'mdi:map-marker-outline', 'mdi:content-copy', 'mdi:chevron-right',
  'mdi:chevron-down', 'mdi:package-variant-closed', 'mdi:alert-circle-outline', 'mdi:open-in-new',
];
const iconKey = (name) => 'mdi' + name.replace('mdi:', '').split('-').map((p) => p[0].toUpperCase() + p.slice(1)).join('');
const ICON_PATHS = Object.fromEntries(ICON_NAMES.map((name) => [name, mdi[iconKey(name)]]));
const HA_ICON_STUB = `const ICONS = ${JSON.stringify(ICON_PATHS)};
if (!customElements.get('ha-icon')) customElements.define('ha-icon', class extends HTMLElement {
  connectedCallback() {
    const path = ICONS[this.getAttribute('icon')] || '';
    this.style.cssText = 'display:inline-flex;width:var(--mdc-icon-size,24px);height:var(--mdc-icon-size,24px);flex:none';
    this.innerHTML = '<svg viewBox="0 0 24 24" width="100%" height="100%"><path fill="currentColor" d="' + path + '"/></svg>';
  }
});`;

const THEMES = {
  light: `--primary-color:#03a9f4; --primary-text-color:#212121; --secondary-text-color:#727272;
    --card-background-color:#ffffff; --primary-background-color:#fafafa; --secondary-background-color:#eef0f3;
    --divider-color:rgba(0,0,0,.12); --success-color:#2e7d32; --error-color:#db4437; --warning-color:#ffa600;`,
  dark: `--primary-color:#03a9f4; --primary-text-color:#e1e1e1; --secondary-text-color:#9b9b9b;
    --card-background-color:#1c1c1c; --primary-background-color:#111111; --secondary-background-color:#282828;
    --divider-color:rgba(225,225,225,.12); --success-color:#4caf50; --error-color:#ef5350; --warning-color:#ffa600;`,
};

const PAGE = ({ theme, width, data, expand }) => `<!doctype html><html><head><meta charset="utf-8"><style>
${fontFace('inter-latin-wght-normal.woff2')}
${fontFace('inter-cyrillic-wght-normal.woff2')}
html, body { margin: 0; }
body { --ha-font-family-body: TestInter; ${THEMES[theme]} background: var(--primary-background-color); }
#root { width: ${width}px; padding: 24px; }
</style></head><body><div id="root"></div>
<script>${HA_ICON_STUB}</script>
<script>${CARD_CODE}</script>
<script>
  const card = document.createElement('aliexpress-orders-card');
  card.setConfig({});
  document.getElementById('root').appendChild(card);
  card.hass = { language: 'uk', locale: { language: 'uk' }, config: { time_zone: 'Europe/Kyiv' }, callService: async () => {},
    connection: { subscribeMessage: async (cb) => { cb(${JSON.stringify(data)}); return () => {}; } } };
  ${expand ? `setTimeout(() => card.shadowRoot.querySelector('.parcel[data-id="${expand}"] .head').click(), 0);` : ''}
</script></body></html>`;

describe('aliexpress-orders-card snapshots', () => {
  let browser;

  beforeAll(async () => {
    try {
      browser = await puppeteer.launch({
        headless: true,
        args: ['--no-sandbox', '--font-render-hinting=none'],
        defaultViewport: { width: 900, height: 900, deviceScaleFactor: 2 },
        ...(process.env.PUPPETEER_EXECUTABLE_PATH ? { executablePath: process.env.PUPPETEER_EXECUTABLE_PATH } : {}),
      });
    } catch (err) {
      console.warn('Chromium is not available, image snapshots are skipped:', err.message);
    }
    mkdirSync(SNAPSHOT_DIR, { recursive: true });
  });

  afterAll(async () => {
    await browser?.close();
  });

  async function shoot(options) {
    const page = await browser.newPage();
    try {
      await page.setContent(PAGE({ theme: 'light', width: 430, data: DATA, ...options }), { waitUntil: 'load' });
      await page.evaluate(() => document.fonts.ready);
      await page.waitForFunction(() => document.querySelector('aliexpress-orders-card').shadowRoot.querySelector('.parcel'));
      if (options.expand) {
        await page.waitForFunction(() => document.querySelector('aliexpress-orders-card').shadowRoot.querySelector('.route'));
      }
      await page.evaluate(() => Promise.all([...document.querySelector('aliexpress-orders-card').shadowRoot.querySelectorAll('img')].map((i) => i.decode().catch(() => {}))));
      const root = await page.$('#root');
      return Buffer.from(await root.screenshot());
    } finally {
      await page.close();
    }
  }

  function compare(actual, name) {
    const path = resolve(SNAPSHOT_DIR, `${name}.png`);
    if (!existsSync(path)) {
      writeFileSync(path, actual);
      console.log(`Created snapshot ${name}.png`);
      return;
    }
    const expected = PNG.sync.read(readFileSync(path));
    const got = PNG.sync.read(actual);
    if (expected.width !== got.width || expected.height !== got.height) {
      writeFileSync(resolve(SNAPSHOT_DIR, `${name}-actual-diff.png`), actual);
      throw new Error(`${name}: size ${got.width}x${got.height} != ${expected.width}x${expected.height}`);
    }
    const diff = new PNG({ width: got.width, height: got.height });
    const changed = pixelmatch(expected.data, got.data, diff.data, got.width, got.height, { threshold: 0.2 });
    if (changed / (got.width * got.height) > 0.005) {
      writeFileSync(resolve(SNAPSHOT_DIR, `${name}-actual-diff.png`), actual);
      writeFileSync(resolve(SNAPSHOT_DIR, `${name}-diff.png`), PNG.sync.write(diff));
      throw new Error(`${name}: ${changed} pixels differ`);
    }
  }

  it('list, light theme', async (ctx) => {
    if (!browser) ctx.skip();
    compare(await shoot({}), 'list');
  });

  it('list, dark theme', async (ctx) => {
    if (!browser) ctx.skip();
    compare(await shoot({ theme: 'dark' }), 'list-dark');
  });

  it('a row opened with its route', async (ctx) => {
    if (!browser) ctx.skip();
    compare(await shoot({ expand: 'RC000000002EE' }), 'expanded');
  });

  it('phone width', async (ctx) => {
    if (!browser) ctx.skip();
    compare(await shoot({ width: 340 }), 'mobile');
  });
});
