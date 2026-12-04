import { originPattern, settingsError } from './logic.js';

const ERRORS = {
  not_https: 'Адреса має починатися з https://: cookies не можна передавати відкритим текстом.',
  not_webhook: 'Це не адреса з Home Assistant (у ній має бути /api/webhook/).',
  no_token: 'Бракує токена.',
};
const url = document.getElementById('url');
const token = document.getElementById('token');
const status = document.getElementById('status');

document.querySelector('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const ha = { url: url.value.trim(), token: token.value.trim() };
  const error = settingsError(ha);
  if (error) {
    status.textContent = ERRORS[error];
    return;
  }
  // Must be the first await: Chrome grants access only straight from a click.
  const granted = await chrome.permissions.request({ origins: [originPattern(ha.url)] });
  if (!granted) {
    status.textContent = 'Без доступу до адреси HA передавати не вийде.';
    return;
  }
  await chrome.storage.local.set({ ha });
  status.textContent = 'Збережено. Тепер натисни «Перевірити зараз» у значку розширення.';
});

chrome.storage.local.get('ha').then(({ ha }) => {
  url.value = ha?.url ?? '';
  token.value = ha?.token ?? '';
});
