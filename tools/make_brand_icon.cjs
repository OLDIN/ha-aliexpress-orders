// Renders the integration icon (original artwork: a parcel with a route pin on an orange tile) into brand/.
// Run from the repo root: node tools/make_brand_icon.cjs custom_components/aliexpress_orders/brand
const path = require('path');
const puppeteer = require('puppeteer');
const mdi = require('@mdi/js');
const OUT = process.argv[2];
const svg = (size) => `
<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#ff8a1f"/><stop offset="1" stop-color="#e8370d"/>
    </linearGradient>
    <filter id="s" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="4" stdDeviation="6" flood-color="#7a1c00" flood-opacity=".35"/></filter>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#bg)"/>
  <g filter="url(#s)">
    <g transform="translate(34 44) scale(6.2)"><path fill="#fff" d="${mdi.mdiPackageVariantClosed}"/></g>
  </g>
  <path d="M60 214 C 96 214, 112 196, 150 196 S 196 182, 196 168" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-dasharray="2 16" opacity=".9"/>
  <g transform="translate(166 120) scale(2.6)"><path fill="#ffffff" d="${mdi.mdiMapMarker}"/></g>
  <circle cx="197.2" cy="143.4" r="6.5" fill="#e8370d"/>
</svg>`;
(async () => {
  const browser = await puppeteer.launch({ headless: true });
  const page = await browser.newPage();
  for (const [name, size] of [['icon.png', 256], ['icon@2x.png', 512]]) {
    await page.setViewport({ width: size, height: size, deviceScaleFactor: 1 });
    await page.setContent(`<html><body style="margin:0;background:transparent">${svg(size)}</body></html>`);
    const el = await page.$('svg');
    await el.screenshot({ path: path.join(OUT, name), omitBackground: true });
  }
  await browser.close();
  console.log('done');
})();
