const LABELS = { logged_in: 'залогінений', logged_out: 'просить логін', unknown: 'незрозуміло', error: 'помилка' };
const PUSH = {
  ok: 'передано в HA',
  not_set: 'HA не налаштовано',
  no_permission: 'нема доступу до HA, збережи налаштування ще раз',
  unauthorized: 'HA не прийняв токен',
  no_webhook: 'HA не знає цієї адреси',
  wrong_account: 'інший акаунт AliExpress',
  invalid_auth: 'AliExpress не прийняв cookies',
  invalid_cookie: 'HA не прийняв cookies',
  captcha: 'AliExpress просить капчу',
  cannot_connect: 'HA не достукався до AliExpress',
  too_soon: 'щойно передавали',
  reloading: 'HA саме перезавантажував інтеграцію',
  error: 'помилка в HA, дивись його лог',
  unreachable: 'HA недоступний',
};
const check = document.getElementById('check');

async function render() {
  const { log = [] } = await chrome.storage.local.get('log');
  const items = log.slice().reverse().map((e) => {
    const li = document.createElement('li');
    const sent = e.push ? `, ${PUSH[e.push] ?? e.push}` : '';
    li.textContent = `${new Date(e.at).toLocaleString('uk-UA')}: ${LABELS[e.result] ?? e.result}${sent}`;
    li.title = e.error || e.url;
    return li;
  });
  document.getElementById('log').replaceChildren(...items);
}

check.addEventListener('click', async () => {
  check.disabled = true;
  check.textContent = 'Перевіряю…';
  await chrome.runtime.sendMessage('check-now');
  check.disabled = false;
  check.textContent = 'Перевірити зараз';
});
document.getElementById('copy').addEventListener('click', async () => {
  const { log = [] } = await chrome.storage.local.get('log');
  await navigator.clipboard.writeText(JSON.stringify(log, null, 1));
});
document.getElementById('settings').addEventListener('click', () => chrome.runtime.openOptionsPage());
chrome.storage.onChanged.addListener(render);
render();
