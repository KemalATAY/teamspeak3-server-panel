'use strict';

function voicePersonRow(uid = '', name = '', single = false) {
  return `<div class="voice-person-row" data-current-uid="${esc(uid)}">
    <label>TeamSpeak UID<input data-person-uid value="${esc(uid)}" maxlength="100" autocomplete="off" spellcheck="false" ${single ? 'required' : ''}></label>
    <label>İsim<input data-person-name value="${esc(name)}" maxlength="100" autocomplete="off" placeholder="TeamSpeak’ten bulunur veya yazabilirsin"></label>
    ${single ? '' : '<button type="button" data-person-remove>Kaldır</button>'}
    <small class="hint" data-person-status aria-live="polite"></small></div>`;
}

function voicePeopleField(field, value, names) {
  const single = field.type !== 'uids', ids = single ? [value] : value;
  return `<fieldset class="form-field full voice-people" data-voice-people="${esc(field.key)}" data-single="${single}">
    <legend>${esc(field.label)}</legend><label>İsimle kişi seç<input type="search" data-person-search placeholder="TeamSpeak’teki adını ara" maxlength="100" autocomplete="off"></label>
    <div class="people-results" data-person-results aria-live="polite"></div>
    <div data-person-rows>${ids.map(uid => voicePersonRow(uid, names[uid], single)).join('')}</div>
    ${single ? '' : '<button type="button" class="add-row" data-person-add>+ UID ile kişi ekle</button>'}</fieldset>`;
}

async function resolveVoicePerson(row) {
  const uid = row.querySelector('[data-person-uid]').value.trim();
  const name = row.querySelector('[data-person-name]'), status = row.querySelector('[data-person-status]');
  if (!uid || name.value.trim()) return;
  try {
    const response = await api('/api/speech/people?uid=' + encodeURIComponent(uid));
    if (!row.isConnected || row.querySelector('[data-person-uid]').value.trim() !== uid || name.value.trim()) return;
    name.value = response.people[0]?.name || '';
    status.textContent = name.value ? '' : 'Bu UID için kayıtlı isim bulunamadı. İsmi kendin yazabilirsin.';
  } catch (error) {
    if (row.isConnected && row.querySelector('[data-person-uid]').value.trim() === uid) status.textContent = error.message;
  }
}

function resolveVisibleVoicePeople(root) {
  root.querySelectorAll('.voice-person-row').forEach(row => resolveVoicePerson(row));
}

function readVoicePeople(field, root, config) {
  const ids = [], names = Object.create(null);
  for (const row of root.querySelectorAll('.voice-person-row')) {
    const uid = row.querySelector('[data-person-uid]').value.trim();
    const name = row.querySelector('[data-person-name]').value.trim();
    if (!uid && !name) continue;
    if (!uid) throw Error('İsim yazdığın kişinin UID’sini gir veya ismini aratarak kişiyi seç.');
    if (ids.includes(uid)) throw Error('Aynı UID listede iki kez bulunuyor.');
    ids.push(uid);
    if (name) names[uid] = name;
  }
  config[field.key] = field.type === 'uids' ? ids : (ids[0] || '');
  config[field.names_key] = names;
}

document.addEventListener('input', event => {
  const input = event.target, root = input.closest('[data-voice-people]');
  if (!root) return;
  if (input.matches('[data-person-uid]')) {
    const row = input.closest('.voice-person-row'), uid = input.value.trim();
    if (row.dataset.currentUid !== uid) {
      if (row.dataset.currentUid) row.querySelector('[data-person-name]').value = '';
      row.dataset.currentUid = uid;
      row.querySelector('[data-person-status]').textContent = '';
    }
    clearTimeout(row.lookupTimer);
    row.lookupTimer = setTimeout(() => resolveVoicePerson(row), 250);
  }
  if (!input.matches('[data-person-search]')) return;
  const results = root.querySelector('[data-person-results]'), term = input.value.trim();
  clearTimeout(input.searchTimer);
  results.replaceChildren();
  if (!term) return;
  input.searchTimer = setTimeout(async () => {
    try {
      const {people} = await api('/api/speech/people?q=' + encodeURIComponent(term));
      if (!input.isConnected || term !== input.value.trim()) return;
      results.innerHTML = people.map(person => `<button type="button" data-person-select="${esc(person.uid)}" data-name="${esc(person.name)}">
        <strong>${esc(person.name)}</strong><span>${person.online ? 'Çevrimiçi' : 'Son bilinen isim'} · ${esc(person.uid)}</span></button>`).join('');
      if (!people.length) results.textContent = 'Bu isimle kişi bulunamadı.';
    } catch (error) { if (term === input.value.trim()) results.textContent = error.message; }
  }, 200);
});

document.addEventListener('click', event => {
  const button = event.target.closest('button'), root = button?.closest('[data-voice-people]');
  if (!root) return;
  const rows = root.querySelector('[data-person-rows]');
  if (button.hasAttribute('data-person-remove')) button.closest('.voice-person-row').remove();
  if (button.hasAttribute('data-person-add')) {
    rows.insertAdjacentHTML('beforeend', voicePersonRow());
    rows.lastElementChild.querySelector('[data-person-uid]').focus();
  }
  if (!button.hasAttribute('data-person-select')) return;
  const uid = button.dataset.personSelect, name = button.dataset.name;
  const all = [...rows.querySelectorAll('.voice-person-row')];
  let row = all.find(r => r.querySelector('[data-person-uid]').value.trim() === uid);
  if (!row) {
    row = root.dataset.single === 'true' ? all[0] : all.find(r => !r.querySelector('[data-person-uid]').value.trim() && !r.querySelector('[data-person-name]').value.trim());
    if (!row) { rows.insertAdjacentHTML('beforeend', voicePersonRow()); row = rows.lastElementChild; }
    row.dataset.currentUid = uid;
    row.querySelector('[data-person-uid]').value = uid;
    row.querySelector('[data-person-name]').value = name;
  }
  root.querySelector('[data-person-search]').value = '';
  root.querySelector('[data-person-results]').replaceChildren();
  row.querySelector('[data-person-status]').textContent = '';
  row.querySelector('[data-person-name]').focus();
});
