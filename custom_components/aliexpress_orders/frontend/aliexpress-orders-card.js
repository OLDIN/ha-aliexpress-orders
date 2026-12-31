// «Посилки» card for the AliExpress Orders integration (design: docs/card-design.md, variant A3).
// Data comes from the `aliexpress_orders/subscribe` WebSocket feed; everything from AliExpress or a
// carrier is escaped before it reaches the page.

const STRINGS = {
  uk: {
    title: 'Посилки',
    updated: 'оновлено',
    refresh: 'Оновити',
    pickup: 'Чекають у пункті видачі',
    moving: 'В дорозі',
    awaiting: 'Очікують відправки',
    delivered: 'Отримані за 14 днів',
    arrives: 'прибуде',
    copy: 'Скопіювати номер',
    order: 'Замовлення',
    empty: 'Посилок немає',
    notSetUp: 'Інтеграція AliExpress Orders не налаштована',
    starting: 'Home Assistant запускається…',
    authFailed: 'Сесія AliExpress закінчилась — встав cookies заново',
    captcha: 'AliExpress просить капчу — відкрий сайт у браузері',
    more: (n) => `ще ${n} ${plural(n, 'подія', 'події', 'подій')}`,
    carriers: { aliexpress: 'AliExpress', ukrposhta: 'Укрпошта', novaposhta: 'Нова пошта', meest: 'Meest', unknown: '—' },
  },
  en: {
    title: 'Parcels',
    updated: 'updated',
    refresh: 'Refresh',
    pickup: 'Waiting for pickup',
    moving: 'In transit',
    awaiting: 'Awaiting shipment',
    delivered: 'Received in the last 14 days',
    arrives: 'arrives',
    copy: 'Copy the number',
    order: 'Order',
    empty: 'No parcels',
    notSetUp: 'AliExpress Orders is not set up',
    starting: 'Home Assistant is starting…',
    authFailed: 'AliExpress session expired — paste fresh cookies',
    captcha: 'AliExpress asks for a captcha — open the site in your browser',
    more: (n) => `${n} more ${n === 1 ? 'event' : 'events'}`,
    carriers: { aliexpress: 'AliExpress', ukrposhta: 'Ukrposhta', novaposhta: 'Nova Poshta', meest: 'Meest', unknown: '—' },
  },
};

function plural(n, one, few, many) {
  const tens = n % 100;
  const ones = n % 10;
  if (ones === 1 && tens !== 11) return one;
  if (ones >= 2 && ones <= 4 && (tens < 12 || tens > 14)) return few;
  return many;
}

const GROUPS = [
  { key: 'pickup', statuses: ['at_pickup_point'] },
  { key: 'moving', statuses: ['in_transit', 'problem', 'returning', 'unknown'] },
  { key: 'awaiting', statuses: ['awaiting_shipment'] },
  { key: 'delivered', statuses: ['delivered'], folded: true },
];
const CARRIER_DOT = { aliexpress: '#ff5a1f', ukrposhta: '#f2b705', novaposhta: '#e53935', meest: '#1e88e5', unknown: '#9e9e9e' };
const ROUTE_STEP = 4;

const esc = (value) =>
  String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const safeImage = (url) => (typeof url === 'string' && /^(https?:|data:image\/)/i.test(url) ? url : null);
const safeLink = (url) => (typeof url === 'string' && /^https:\/\//i.test(url) ? url : null);

function stage(parcel) {
  if (parcel.status === 'delivered') return 4;
  if (parcel.status === 'at_pickup_point') return 3;
  if (parcel.status === 'awaiting_shipment') return 0;
  return parcel.carrier === 'aliexpress' || parcel.carrier === 'unknown' ? 1 : 2;
}

class AliExpressOrdersCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._config = {};
    this._data = null;
    this._error = null;
    this._open = new Set();
    this._full = new Set();
    this._showDelivered = false;
    this.shadowRoot.addEventListener('click', (event) => this._onClick(event));
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    if (config !== undefined && (typeof config !== 'object' || config === null)) {
      throw new Error('aliexpress-orders-card: the config must be an object');
    }
    this._config = { ...(config || {}) };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._subscribe();
  }

  getCardSize() {
    return 6;
  }

  connectedCallback() {
    this._subscribe();
  }

  disconnectedCallback() {
    if (this._unsub) this._unsub();
    this._unsub = null;
    this._subscribing = false;
  }

  async _subscribe() {
    if (!this._hass || !this.isConnected || this._unsub || this._subscribing) return;
    this._subscribing = true;
    try {
      this._unsub = await this._hass.connection.subscribeMessage(
        (data) => {
          this._data = data;
          this._error = null;
          this._render();
        },
        { type: 'aliexpress_orders/subscribe' },
      );
    } catch (err) {
      this._error = err;
      this._render();
    } finally {
      this._subscribing = false;
    }
  }

  get _t() {
    const language = this._hass?.locale?.language || this._hass?.language || 'en';
    return language.startsWith('uk') ? STRINGS.uk : STRINGS.en;
  }

  _format(iso, withTime = true) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return '';
    const parts = Object.fromEntries(
      new Intl.DateTimeFormat('en-GB', {
        timeZone: this._hass?.config?.time_zone || undefined,
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
      })
        .formatToParts(date)
        .map((p) => [p.type, p.value]),
    );
    return withTime ? `${parts.day}.${parts.month} ${parts.hour}:${parts.minute}` : `${parts.day}.${parts.month}`;
  }

  _onClick(event) {
    const target = event.target.closest('[data-action]');
    if (!target) return;
    const { action, id } = target.dataset;
    if (action === 'copy') {
      event.stopPropagation();
      navigator.clipboard?.writeText(target.dataset.number);
      return;
    }
    if (action === 'refresh') {
      this._hass?.callService('aliexpress_orders', 'refresh', {});
      return;
    }
    if (action === 'toggle') {
      if (this._open.has(id)) this._open.delete(id);
      else this._open.add(id);
    } else if (action === 'more') {
      this._full.add(id);
    } else if (action === 'delivered') {
      this._showDelivered = !this._showDelivered;
    }
    this._render();
  }

  _render() {
    const t = this._t;
    const title = esc(this._config.title || t.title);
    let body = '';
    // The card file is served before the integration is loaded; _subscribe tries again on every state change
    const state = this._hass?.config?.state;
    const starting = state && state !== 'RUNNING';
    if (this._error) body = `<div class="empty">${esc(starting ? t.starting : t.notSetUp)}</div>`;
    else if (this._data) body = this._renderData(t);
    this.shadowRoot.innerHTML = `<style>${CSS}</style><ha-card>
      <div class="header"><span class="heading">${title}</span>${this._renderUpdated(t)}</div>
      ${body}</ha-card>`;
  }

  _renderUpdated(t) {
    const syncs = (this._data?.accounts || []).map((a) => a.last_sync).filter(Boolean).sort();
    const time = syncs.length ? this._format(syncs[syncs.length - 1]).split(' ')[1] : '';
    return `<button class="refresh" data-action="refresh" title="${esc(t.refresh)}">
      <ha-icon icon="mdi:refresh"></ha-icon><span class="updated">${time ? `${esc(t.updated)} ${time}` : ''}</span></button>`;
  }

  _renderData(t) {
    const warnings = (this._data.accounts || [])
      .filter((a) => a.state === 'auth_failed' || a.state === 'captcha')
      .map(
        (a) =>
          `<div class="warning"><ha-icon icon="mdi:alert"></ha-icon><span>${esc(a.state === 'captcha' ? t.captcha : t.authFailed)}</span></div>`,
      )
      .join('');
    const parcels = this._data.parcels || [];
    if (!parcels.length) return `${warnings}<div class="empty">${esc(t.empty)}</div>`;
    const groups = GROUPS.map((group) => {
      const items = parcels.filter((p) => group.statuses.includes(p.status));
      if (!items.length) return '';
      const folded = group.folded && !this._showDelivered;
      const toggle = group.folded ? ' data-action="delivered"' : '';
      const chevron = group.folded
        ? `<span class="grow"></span><ha-icon icon="mdi:chevron-${folded ? 'right' : 'down'}"></ha-icon>`
        : '';
      return `<div class="group" data-group="${group.key}">
        <div class="section" data-group="${group.key}"${toggle}>
          <span class="section-title">${esc(t[group.key])} <span class="count">${items.length}</span></span>${chevron}
        </div>
        ${folded ? '' : items.map((p) => this._renderParcel(p, t)).join('')}
      </div>`;
    }).join('');
    return `${warnings}${groups}`;
  }

  _renderParcel(p, t) {
    const problem = p.status === 'problem' || p.status === 'returning';
    const pickup = p.status === 'at_pickup_point';
    const history = p.history || [];
    const last = history[history.length - 1];
    const eta =
      p.eta && p.status !== 'delivered'
        ? ` <span class="eta">· ${esc(t.arrives)} <b>${this._format(p.eta, false)}</b></span>`
        : '';
    const place = [p.location ? esc(p.location) : '', last ? this._format(last.time) : ''].filter(Boolean).join(' · ');
    const pin = p.location ? '<ha-icon class="pin" icon="mdi:map-marker-outline"></ha-icon>' : '';
    const statusIcon = problem ? '<ha-icon class="status-icon" icon="mdi:alert-circle-outline"></ha-icon>' : '';
    const carrier = p.carrier in CARRIER_DOT ? p.carrier : 'unknown';
    const open = this._open.has(p.id);
    const track = p.mail_no
      ? `<button class="track" data-action="copy" data-number="${esc(p.mail_no)}" title="${esc(t.copy)}">${esc(p.mail_no)}<ha-icon icon="mdi:content-copy"></ha-icon></button>`
      : '';
    const segments = [0, 1, 2, 3].map((i) => `<span class="${i < stage(p) ? 'on' : ''}"></span>`).join('');
    return `<div class="parcel${pickup ? ' pickup' : ''}${problem ? ' problem' : ''}" data-id="${esc(p.id)}">
      <div class="head" data-action="toggle" data-id="${esc(p.id)}">
        ${this._renderThumb(p)}
        <div class="main">
          <div class="line"><span class="title">${esc(p.title)}</span>
            <span class="chip"><i style="background:${CARRIER_DOT[carrier]}"></i>${esc(t.carriers[carrier])}</span></div>
          <div class="status${pickup ? ' ok' : ''}${problem ? ' bad' : ''}">${statusIcon}<span class="text">${esc(p.status_text)}</span>${eta}</div>
          <div class="line meta"><span class="place">${pin}${place}</span>${track}</div>
          <div class="seg">${segments}</div>
        </div>
        <ha-icon class="chevron" icon="mdi:chevron-${open ? 'down' : 'right'}"></ha-icon>
      </div>
      ${open ? this._renderRoute(p, t) : ''}
    </div>`;
  }

  _renderThumb(p) {
    const images = (p.items || []).map((item) => safeImage(item.image)).filter(Boolean);
    const img = (src) => `<img src="${esc(src)}" alt="" loading="lazy" referrerpolicy="no-referrer">`;
    if (images.length >= 2) return `<div class="thumb stack">${img(images[0])}${img(images[1])}</div>`;
    if (images.length === 1) return `<div class="thumb">${img(images[0])}</div>`;
    return '<div class="thumb none"><ha-icon icon="mdi:package-variant-closed"></ha-icon></div>';
  }

  _renderRoute(p, t) {
    const history = [...(p.history || [])].reverse();
    const shown = this._full.has(p.id) ? history : history.slice(0, ROUTE_STEP);
    const events = shown
      .map((e) => {
        const source = e.source in t.carriers ? t.carriers[e.source] : e.source;
        return `<div class="ev"><span class="time">${this._format(e.time)}</span> <span class="src">${esc(source)}</span> <span class="text">${esc(e.text)}</span></div>`;
      })
      .join('');
    const hidden = history.length - shown.length;
    const more =
      hidden > 0 ? `<button class="more" data-action="more" data-id="${esc(p.id)}">${esc(t.more(hidden))}</button>` : '';
    const items = (p.items || [])
      .map((item) => {
        const label = [`${esc(item.title)}${item.quantity > 1 ? ` ×${item.quantity}` : ''}`, item.sku ? esc(item.sku) : '']
          .filter(Boolean)
          .join(' · ');
        const href = safeLink(item.order_url);
        return href
          ? `<a href="${esc(href)}" target="_blank" rel="noreferrer">${label}<ha-icon icon="mdi:open-in-new"></ha-icon></a>`
          : `<span>${label}</span>`;
      })
      .join('');
    return `<div class="route">${events}${more}</div><div class="items" title="${esc(t.order)}">${items}</div>`;
  }
}

const CSS = `
  :host { display: block; container-type: inline-size; }
  ha-card { display: block; overflow: hidden; padding-bottom: 6px; font-family: var(--ha-font-family-body, Roboto, sans-serif);
    background: var(--ha-card-background, var(--card-background-color, #fff)); color: var(--primary-text-color);
    border-radius: var(--ha-card-border-radius, 12px); box-shadow: var(--ha-card-box-shadow, none);
    border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, #e0e0e0)); }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; }
  .header { display: flex; align-items: center; justify-content: space-between; padding: 16px 12px 6px 16px; }
  .heading { font-size: 22px; font-weight: 500; }
  .refresh { display: inline-flex; align-items: center; gap: 4px; color: var(--secondary-text-color); font-size: 12px;
    --mdc-icon-size: 16px; padding: 4px; border-radius: 8px; }
  .warning { display: flex; gap: 8px; align-items: center; margin: 4px 12px 6px; padding: 9px 12px; border-radius: 10px;
    font-size: 13px; font-weight: 500; --mdc-icon-size: 18px; color: var(--warning-color, #ffa600);
    background: rgba(255, 166, 0, 0.12); }
  .empty { padding: 12px 16px 16px; color: var(--secondary-text-color); font-size: 14px; }
  .section { display: flex; align-items: center; gap: 8px; padding: 14px 12px 6px 16px; color: var(--secondary-text-color);
    font-size: 11.5px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; --mdc-icon-size: 18px; }
  .section[data-action] { cursor: pointer; }
  .count { background: var(--secondary-background-color, #eef0f3); color: var(--primary-text-color); border-radius: 10px;
    padding: 1px 7px; margin-left: 4px; letter-spacing: 0; }
  .grow { flex: 1; }
  .parcel + .parcel { border-top: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .parcel.pickup { box-shadow: inset 3px 0 0 var(--success-color, #43a047); }
  .parcel.problem { box-shadow: inset 3px 0 0 var(--error-color, #db4437); }
  .head { display: flex; gap: 12px; align-items: flex-start; padding: 12px 8px 12px 16px; cursor: pointer; }
  .thumb { position: relative; flex: none; width: 44px; height: 44px; }
  .thumb img { width: 44px; height: 44px; border-radius: 10px; object-fit: cover; display: block; }
  .thumb.stack img { position: absolute; width: 34px; height: 34px; border: 2px solid var(--card-background-color, #fff); }
  .thumb.stack img:first-child { left: 0; top: 0; z-index: 1; }
  .thumb.stack img:last-child { right: 0; bottom: 0; }
  .thumb.none { display: grid; place-items: center; border-radius: 10px; background: var(--secondary-background-color, #eef0f3);
    color: var(--secondary-text-color); --mdc-icon-size: 24px; }
  .main { flex: 1; min-width: 0; }
  .line { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
  .title { flex: 1; min-width: 0; font-size: 14.5px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .chip { flex: none; display: inline-flex; align-items: center; gap: 5px; font-size: 11.5px; font-weight: 600;
    padding: 3px 8px 3px 7px; border-radius: 10px; background: var(--secondary-background-color, #eef0f3); white-space: nowrap; }
  .chip i { width: 7px; height: 7px; border-radius: 50%; }
  .status { display: flex; align-items: center; gap: 3px; margin-top: 4px; font-size: 13px; white-space: nowrap; overflow: hidden;
    --mdc-icon-size: 15px; }
  .status .text { overflow: hidden; text-overflow: ellipsis; }
  .status.ok { color: var(--success-color, #2e7d32); font-weight: 500; }
  .status.bad { color: var(--error-color, #db4437); font-weight: 500; }
  .eta { flex: none; color: var(--secondary-text-color); font-weight: 400; }
  .eta b { color: var(--primary-text-color); font-weight: 600; }
  .place { flex: 1; min-width: 0; margin-top: 3px; font-size: 12px; color: var(--secondary-text-color); white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; --mdc-icon-size: 13px; }
  .place .pin { vertical-align: -2px; margin-right: 2px; }
  .track { flex: none; display: inline-flex; gap: 4px; align-items: center; margin-top: 3px; font-size: 11px;
    font-variant-numeric: tabular-nums; letter-spacing: 0.02em; color: var(--secondary-text-color); --mdc-icon-size: 13px; }
  .seg { display: flex; gap: 3px; width: 150px; margin-top: 7px; }
  .seg span { flex: 1; height: 4px; border-radius: 2px; background: var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .seg span.on { background: var(--primary-color, #03a9f4); }
  .chevron { flex: none; color: var(--secondary-text-color); --mdc-icon-size: 20px; padding-top: 12px; }
  .route { margin: 0 16px 6px 72px; padding-left: 14px; border-left: 2px solid var(--divider-color, rgba(0, 0, 0, 0.12)); }
  .ev { position: relative; display: grid; grid-template-columns: 76px 78px 1fr; gap: 6px; padding: 4px 0; font-size: 12px;
    color: var(--secondary-text-color); }
  .ev::before { content: ''; position: absolute; left: -19px; top: 8px; width: 8px; height: 8px; border-radius: 50%;
    background: var(--divider-color, rgba(0, 0, 0, 0.2)); }
  .ev:first-child { color: var(--primary-text-color); }
  .ev:first-child::before { background: var(--primary-color, #03a9f4); }
  .src { font-weight: 500; }
  .more { padding: 4px 0; font-size: 12px; font-weight: 500; color: var(--primary-color, #03a9f4); }
  .items { display: flex; flex-direction: column; gap: 4px; margin: 0 16px 12px 72px; font-size: 12px; }
  .items a, .items span { color: var(--primary-color, #03a9f4); text-decoration: none; display: inline-flex; align-items: center;
    gap: 3px; --mdc-icon-size: 13px; }
  .items span { color: var(--secondary-text-color); }
  /* A narrow card (phone): the latest event may take two lines, the number moves under place and time */
  @container (max-width: 400px) {
    .status { white-space: normal; flex-wrap: wrap; }
    .status .text { overflow: visible; }
    .meta { flex-wrap: wrap; row-gap: 0; }
    .meta .place { flex-basis: 100%; }
    .route, .items { margin-left: 16px; }
  }
`;

if (!customElements.get('aliexpress-orders-card')) {
  customElements.define('aliexpress-orders-card', AliExpressOrdersCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: 'aliexpress-orders-card',
    name: 'AliExpress Orders',
    description: 'Parcels from AliExpress and their Ukrainian carriers',
  });
}
