const $ = id => document.getElementById(id);
const KEY = 'prebook-web-v1';
let timer = null;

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
    $('do_intonation').checked = !!s.do_intonation;
    $('do_voices').checked = !!s.do_voices;
    if (s.version) $('version').textContent = 'v' + s.version;
  } catch (e) {}
}

function show(j) {
  $('log').textContent = (j.log || []).join('\n');
  const labels = { idle: 'ожидание', running: 'обработка…', done: 'готово',
                   error: 'ошибка', cancelled: 'остановлено' };
  $('status').textContent = labels[j.status] || j.status;
  if (j.done || j.errors) $('status').textContent += ` · файлов ${j.done}, ошибок ${j.errors}`;
  const active = j.status === 'running';
  $('run').disabled = active;
  $('stop').disabled = !active;
  if (!active && timer) { clearInterval(timer); timer = null; }
}

async function poll() {
  try { show(await (await fetch('/api/status')).json()); } catch (e) {}
}

document.addEventListener('DOMContentLoaded', async () => {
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
        do_normalize: $('do_normalize').checked, do_intonation: $('do_intonation').checked,
        do_voices: $('do_voices').checked,
      }),
    });
    const j = await r.json();
    if (!j.ok) { alert(j.message); return; }
    if (!timer) timer = setInterval(poll, 1000);
    poll();
  });
  $('stop').addEventListener('click', async () => {
    await fetch('/api/cancel', { method: 'POST' });
  });
  $('exit').addEventListener('click', async () => {
    await fetch('/api/shutdown', { method: 'POST' });
    document.body.innerHTML = '<div class="wrap"><p>Приложение закрыто. Можно закрыть вкладку.</p></div>';
  });
  poll();
});
