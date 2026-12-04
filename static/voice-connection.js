'use strict';

let voiceReport = null;
let checkingVoice = false;

function voiceConnectionPage() {
  content.innerHTML = heading('Bot bağlantısı', 'Yardım ve müzik botlarının bağlanacağı TeamSpeak ses sunucusu.') +
    `<div class="settings-grid voice-settings">
      <section class="card settings-card"><h2>Sunucu bağlantısı</h2>
        <form id="voice-connection-form">
          <label>Sunucu adresi<input name="host" required maxlength="255" placeholder="IP adresi veya alan adı" autocomplete="off"></label>
          <label>Ses portu (UDP)<input name="port" type="number" required min="1" max="65535" value="9987"></label>
          <label>Sunucu parolası<select name="password_mode"><option value="keep">Mevcut ayarı koru</option><option value="set">Yeni parola gir</option><option value="clear">Parolayı kaldır</option></select></label>
          <label id="voice-password-row" hidden>Yeni sunucu parolası<input name="password" type="password" autocomplete="new-password" maxlength="256" disabled></label>
          <p class="hint">Botlar sunucuya girince kendi ayarlarında seçili odaya geçer.</p>
          <div class="settings-actions"><button class="primary" type="submit">Kaydet ve bağlan</button><button type="button" id="voice-retry">Şimdi yeniden dene</button></div>
          <p id="voice-save-result" role="status"></p>
        </form></section>
      <section class="card settings-card"><h2>Bağlantı durumu</h2><div id="voice-bot-list" aria-live="polite">Botlar kontrol ediliyor…</div></section>
    </div>`;
  const form = $('#voice-connection-form');
  form.elements.password_mode.onchange = () => {
    const enabled = form.elements.password_mode.value === 'set';
    $('#voice-password-row').hidden = !enabled;
    form.elements.password.disabled = !enabled;
    form.elements.password.required = enabled;
    if (!enabled) form.elements.password.value = '';
  };
  form.addEventListener('input', () => { form.dataset.edited = 'yes'; });
  form.onsubmit = async event => {
    event.preventDefault();
    const button = form.querySelector('[type=submit]');
    button.disabled = true;
    try {
      const value = {host:form.elements.host.value, port:form.elements.port.value,
        password_mode:form.elements.password_mode.value};
      if (value.password_mode === 'set') value.password = form.elements.password.value;
      const result = await api('/api/bot-connection', 'POST', value);
      form.elements.password_mode.value = 'keep';
      form.elements.password_mode.onchange();
      $('#voice-save-result').textContent = result.changed ? 'Kaydedildi. Etkin botlara uygulanıyor.' : 'Bu bağlantı ayarları zaten kayıtlı.';
      refreshVoiceConnections();
    } catch (error) { $('#voice-save-result').textContent = error.message; }
    finally { button.disabled = false; }
  };
  $('#voice-retry').onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api('/api/bot-connection/retry', 'POST', {});
      $('#voice-save-result').textContent = 'Çevrimdışı botlar için yeniden deneme istendi.';
      refreshVoiceConnections();
    } catch (error) { $('#voice-save-result').textContent = error.message; }
    finally { button.disabled = false; }
  };
  if (voiceReport) paintVoiceReport(voiceReport);
  refreshVoiceConnections();
}

function paintVoiceReport(report) {
  const offline = report.bots.filter(bot => bot.enabled && !bot.connected);
  const roomProblems = report.bots.filter(bot => bot.enabled && bot.connected && bot.detail);
  const alert = $('#voice-alert');
  if (alert) {
    const problem = offline[0] || roomProblems[0];
    alert.hidden = !problem || view === 'bot-connection';
    const title = offline.length ? `${offline.length} ses botu çevrimdışı.` : `${roomProblems.length} botun oda işlemi bekliyor.`;
    const summary = problem ? `<strong>${title}</strong> ${esc(problem.detail || problem.status)} <a href="#bot-connection">Bağlantıyı incele</a>` : '';
    if (alert.innerHTML !== summary) alert.innerHTML = summary;
  }
  const form = $('#voice-connection-form');
  if (!form) return;
  if (!form.dataset.filled && !form.dataset.edited) {
    form.elements.host.value = report.host;
    form.elements.port.value = report.port;
    form.dataset.filled = 'yes';
  }
  const list = $('#voice-bot-list');
  const rows = report.bots.map(bot => {
    const last = bot.last_problem;
    const history = last?.detail && last.detail !== bot.detail ?
      `<small>Son olay · ${esc(timeOf(last.at*1000))} · ${esc(last.detail)}</small>` : '';
    const retry = !bot.connected && bot.retry_at > Date.now()/1000 ?
      `<small>Sonraki deneme ${Math.max(1,Math.ceil(bot.retry_at-Date.now()/1000))} saniye içinde.</small>` : '';
    return `<div class="voice-row"><div><strong>${esc(bot.name)}</strong><span class="pill ${bot.connected?'':'gray'}">${esc(bot.status)}</span></div>
      ${bot.address?`<small>${esc(bot.address)}</small>`:''}${bot.detail?`<p>${esc(bot.detail)}</p>`:''}${retry}${history}</div>`;
  }).join('');
  const general = offline.length && report.native_notice?.detail ?
    `<p class="hint">Ses motorunun son bildirimi · ${esc(report.native_notice.detail)} (Bot adı bildirilmedi.)</p>` : '';
  if (list.innerHTML !== rows+general) list.innerHTML = rows+general;
}

async function refreshVoiceConnections() {
  if (checkingVoice || document.hidden || !state) return;
  checkingVoice = true;
  try {
    voiceReport = await api('/api/bot-connection');
    paintVoiceReport(voiceReport);
  } catch (error) {
    const list = $('#voice-bot-list');
    if (list) list.textContent = 'Bot durumu okunamadı. ' + error.message;
    const alert = $('#voice-alert');
    if (alert) { alert.hidden = false; alert.textContent = 'Ses botlarının güncel durumu okunamadı.'; }
  } finally { checkingVoice = false; }
}

window.addEventListener('hashchange', () => { if (voiceReport) paintVoiceReport(voiceReport); });
setInterval(refreshVoiceConnections, 2500);
