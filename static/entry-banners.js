'use strict';

function entryBannerManager() {
  content.insertAdjacentHTML('beforeend', `<section class="card settings-card entry-banners">
    <div class="section-heading"><h2>Kişiye özel giriş bannerları</h2><button type="button" id="new-entry-banner">Kişi ekle</button></div>
    <p class="hint">Seçilen kişi TeamSpeak’e girdiğinde sunucudaki herkes onun bannerını görür. Süre dolunca ana banner geri gelir.</p>
    <div id="entry-list" aria-live="polite"></div><p class="hint" id="entry-status"></p>
    <div id="entry-editor"></div></section>`);
  const list = $('#entry-list'), editor = $('#entry-editor'), status = $('#entry-status');
  let entries = [];
  const person = {key:'trigger', names_key:'names', type:'text', label:'Giriş yapacak kişi'};
  const recipients = {key:'recipients', names_key:'names', type:'uids', label:'Poke alacak kişiler'};

  async function refresh() {
    try {
      const data = await api('/api/banner/entries');
      if (!list.isConnected) return;
      entries = data.entries;
      list.innerHTML = entries.length ? entries.map((entry, i) => `<article class="entry-rule">
        <img src="${esc(entry.url)}" alt=""><div><strong>${esc(entry.name || entry.uid)}</strong>
        <small>${entry.seconds} saniye · Anons ${entry.announce ? 'açık':'kapalı'} · Poke ${entry.poke ? Object.keys(entry.recipients).length+' alıcı':'kapalı'}</small></div>
        <div class="entry-actions"><button type="button" data-edit="${i}">Düzenle</button><button type="button" data-remove="${i}">Sil</button></div>
        </article>`).join('') : '<p>Henüz kişiye özel banner eklenmedi.</p>';
      status.textContent = [data.active && 'Şimdi gösterilen: '+data.active, data.last_audio].filter(Boolean).join(' · ');
    } catch (error) { if (list.isConnected) status.textContent = error.message; }
  }

  function open(entry = {}) {
    const uid = entry.uid || '', targets = entry.recipients || {};
    editor.innerHTML = `<form class="entry-form">
      <h3>${uid ? esc(entry.name || uid)+' · Düzenle' : 'Yeni karşılama'}</h3>
      ${voicePeopleField(person,uid,{[uid]:entry.name || ''})}
      <div class="entry-fields"><label>Giriş görseli<input name="image" type="file" accept="image/png,image/jpeg,image/gif,image/webp" ${uid?'':'required'}></label>
      <label>Gösterim süresi (saniye)<input name="seconds" type="number" min="1" max="86400" value="${entry.seconds || 20}" required></label></div>
      ${uid ? '<p class="hint">Görseli değiştirmek için yeni bir dosya seç.</p>' : ''}
      <label class="check-label"><input name="announce" type="checkbox" ${entry.announce ? 'checked':''}> AKA botları sesli anons yapsın</label>
      <div data-audio-settings><label>Anons sesi<select name="voice"><option value="tr-TR-AhmetNeural">Ahmet · Türkçe erkek sesi</option>
      <option value="tr-TR-EmelNeural">Emel · Türkçe kadın sesi</option><option value="en-US-GuyNeural">Guy · English</option><option value="en-US-JennyNeural">Jenny · English</option></select></label>
      <label>Anons metni<textarea name="text" maxlength="300" rows="2">${esc(entry.text || '')}</textarea></label>
      <p class="hint">Botlar bulundukları odada anonsu okur, ardından önceki yayına döner.</p></div>
      <label class="check-label"><input name="poke" type="checkbox" ${entry.poke ? 'checked':''}> Seçtiğim kişilere poke gönder</label>
      <div data-poke-settings><label>Poke mesajı<input name="pokeText" maxlength="100" value="${esc(entry.poke_text || '')}"></label>
      ${voicePeopleField(recipients, Object.keys(targets), targets)}<p class="hint">Mesaj, giriş anında buradaki çevrimiçi kişilere bir kez gider.</p></div>
      <div class="settings-actions"><button class="primary" type="submit">Kaydet</button><button type="button" data-cancel>Vazgeç</button></div>
      <p role="status" data-result></p></form>`;
    const form = editor.querySelector('form'), el = form.elements;
    el.voice.value = entry.voice || 'tr-TR-AhmetNeural';
    function toggles() {
      form.querySelector('[data-audio-settings]').hidden = !el.announce.checked;
      form.querySelector('[data-poke-settings]').hidden = !el.poke.checked;
      el.text.required = el.announce.checked;
      el.pokeText.required = el.poke.checked;
    }
    toggles();
    el.announce.onchange = toggles;
    el.poke.onchange = toggles;
    form.querySelector('[data-cancel]').onclick = () => editor.replaceChildren();
    resolveVisibleVoicePeople(form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const button = form.querySelector('[type="submit"]'), result = form.querySelector('[data-result]');
      button.disabled = true;
      try {
        const who = {}, to = {};
        readVoicePeople(person,form.querySelector('[data-voice-people="trigger"]'),who);
        readVoicePeople(recipients,form.querySelector('[data-voice-people="recipients"]'),to);
        const data = {uid:who.trigger,name:who.names[who.trigger] || '',seconds:Number(el.seconds.value),
          announce:el.announce.checked,voice:el.voice.value,text:el.text.value,poke:el.poke.checked,poke_text:el.pokeText.value,
          recipients:Object.fromEntries(to.recipients.map(id => [id,to.names[id] || '']))};
        if (uid) Object.assign(data, {old_uid:uid, revision:entry.revision});
        if (el.image.files[0]) data.ticket = await uploadFile(el.image.files[0],'banner',n => result.textContent = 'Görsel yükleniyor · %'+n);
        result.textContent = data.announce ? 'Karşılama ve anons hazırlanıyor…' : 'Kaydediliyor…';
        await api('/api/banner/entries',uid?'PUT':'POST',data);
        toast('Giriş karşılaması kaydedildi.');
        editor.replaceChildren();
        await refresh();
      } catch (error) { result.textContent = error.message; } finally { button.disabled = false; }
    });
    form.scrollIntoView({block:'nearest'});
  }

  $('#new-entry-banner').onclick = () => open();
  list.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-edit')) return open(entries[Number(button.dataset.edit)]);
    const entry = entries[Number(button.dataset.remove)];
    if (entry) modal('Giriş karşılaması silinsin mi?',`<p>${esc(entry.name || entry.uid)} için banner, anons ve poke ayarları silinecek.</p>`,async () => {
      await api('/api/banner/entries','DELETE',{uid:entry.uid,revision:entry.revision});
      editor.replaceChildren(); await refresh(); toast('Giriş karşılaması silindi.');
    },'Sil');
  });
  refresh();
  const timer = setInterval(() => { if (list.isConnected) refresh(); else clearInterval(timer); }, 5000);
}
