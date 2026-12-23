const $ = id => document.getElementById(id);
const KEY = 'prebook-web-v1';
const LANG_KEY = 'prebook-lang-v1';
let LANG = localStorage.getItem(LANG_KEY) || 'ru';
let timer = null;

const I18N = {
  ru: {
    page_title: 'PreBook — разметка текста', title: 'подготовка текста для озвучки',
    hint: 'Нужен запущенный сервер LLM с OpenAI-совместимым API. Drama 3 → <|speaker:N|> и ремарки; Tiny-Vanya → ♂/♀, ремарки отбрасываются.',
    input_dir: 'Папка input', output_dir: 'Папка output', profile: 'Формат',
    endpoint: 'llama-server URL', model: 'Модель (alias)', chunk_chars: 'Фрагмент, симв.',
    temperature: 'Temperature', timeout: 'Таймаут, с', do_normalize: 'Нормализация',
    do_yo: 'Ё-фикация', do_llm_norm: 'LLM-нормализация', do_intonation: 'Интонация [ремарки]',
    do_voices: 'Голоса', run: 'Обработать папку', stop: 'Стоп', exit: 'Выход', journal: 'Журнал',
    st_idle: 'ожидание', st_running: 'обработка…', st_done: 'готово',
    st_error: 'ошибка', st_cancelled: 'остановлено',
    files: 'файлов', errors: 'ошибок', busy: 'уже идёт обработка',
    closed: 'Приложение закрыто. Можно закрыть вкладку.',
  },
  en: {
    page_title: 'PreBook — text markup', title: 'text preparation for narration',
    hint: 'A running LLM server with an OpenAI-compatible API is required. Drama 3 → <|speaker:N|> and intonation tags; Tiny-Vanya → ♂/♀, intonation tags are dropped.',
    input_dir: 'Input folder', output_dir: 'Output folder', profile: 'Format',
    endpoint: 'llama-server URL', model: 'Model (alias)', chunk_chars: 'Chunk, chars',
    temperature: 'Temperature', timeout: 'Timeout, s', do_normalize: 'Normalization',
    do_yo: 'Restore ё', do_llm_norm: 'LLM normalization', do_intonation: 'Intonation [tags]',
    do_voices: 'Voices', run: 'Process folder', stop: 'Stop', exit: 'Exit', journal: 'Log',
    st_idle: 'idle', st_running: 'processing…', st_done: 'done',
    st_error: 'error', st_cancelled: 'stopped',
    files: 'files', errors: 'errors', busy: 'processing is already running',
    closed: 'Application closed. You can close the tab.',
  },
};

function t(key) {
  return (I18N[LANG] && I18N[LANG][key]) || I18N.ru[key] || key;
}

function applyLang(lang) {
  LANG = lang;
  localStorage.setItem(LANG_KEY, lang);
  document.documentElement.lang = lang;
  document.title = t('page_title');
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
  const btn = $('btn_lang');
  if (btn) {
    btn.textContent = lang === 'ru' ? 'EN' : 'RU';
    btn.title = lang === 'ru' ? 'Switch to English' : 'Переключиться на русский';
  }
}

function saveDirs() {
  localStorage.setItem(KEY, JSON.stringify({
    input_dir: $('input_dir').value, output_dir: $('output_dir').value,
  }));
}

async function loadSettings() {
  try {
    const s = await (await fetch('/api/settings')).json();
    const dirs = JSON.parse(localStorage.getItem(KEY) || '{}');
    $('input_dir').value = dirs.input_dir || s.input_dir;
    $('output_dir').value = dirs.output_dir || s.output_dir;
    $('profile').value = s.profile || 'drama3';
    $('endpoint').value = s.endpoint;
    $('model').value = s.model;
    $('chunk_chars').value = s.chunk_chars;
    $('temperature').value = s.temperature;
    $('timeout').value = s.timeout;
    $('do_normalize').checked = !!s.do_normalize;
    $('do_yo').checked = s.do_yo !== false;
    $('do_llm_norm').checked = s.do_llm_norm !== false;
    $('do_intonation').checked = !!s.do_intonation;
    $('do_voices').checked = !!s.do_voices;
    if (s.version) $('version').textContent = 'v' + s.version;
  } catch (e) {}
}

function show(j) {
  $('log').textContent = (j.log || []).join('\n');
  let text = t('st_' + j.status) || j.status;
  if (j.done || j.errors) text += ` · ${t('files')} ${j.done}, ${t('errors')} ${j.errors}`;
  $('status').textContent = text;
  const active = j.status === 'running';
  $('run').disabled = active;
  $('stop').disabled = !active;
  if (!active && timer) { clearInterval(timer); timer = null; }
}

async function poll() {
  try { show(await (await fetch('/api/status')).json()); } catch (e) {}
}

document.addEventListener('DOMContentLoaded', async () => {
  applyLang(LANG);
  $('btn_lang').addEventListener('click', () => applyLang(LANG === 'ru' ? 'en' : 'ru'));
  await loadSettings();
  ['input_dir', 'output_dir'].forEach(id => $(id).addEventListener('change', saveDirs));
  $('run').addEventListener('click', async () => {
    saveDirs();
    const r = await fetch('/api/run', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        input_dir: $('input_dir').value.trim(), output_dir: $('output_dir').value.trim(),
        profile: $('profile').value, endpoint: $('endpoint').value.trim(),
        model: $('model').value.trim(), chunk_chars: Number($('chunk_chars').value),
        temperature: Number($('temperature').value), timeout: Number($('timeout').value),
        do_normalize: $('do_normalize').checked, do_yo: $('do_yo').checked,
        do_llm_norm: $('do_llm_norm').checked,
        do_intonation: $('do_intonation').checked,
        do_voices: $('do_voices').checked,
      }),
    });
    const j = await r.json();
    if (!j.ok) { alert(j.code === 'busy' ? t('busy') : j.message); return; }
    if (!timer) timer = setInterval(poll, 1000);
    poll();
  });
  $('stop').addEventListener('click', async () => {
    await fetch('/api/cancel', { method: 'POST' });
  });
  $('exit').addEventListener('click', async () => {
    await fetch('/api/shutdown', { method: 'POST' });
    document.body.innerHTML = '<div class="wrap"><p data-i18n="closed"></p></div>';
    applyLang(LANG);
  });
  poll();
});