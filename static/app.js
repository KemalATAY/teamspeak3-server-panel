'use strict';
const $ = (s, root=document) => root.querySelector(s);
const $$ = (s, root=document) => [...root.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons = {clock:'◷',clans:'♧',afk:'◒',rooms:'▤',support:'◉',announcements:'♬',welcome:'✉',music:'♫',helper:'◈'};
const content = $('#content');
let state, view='', draft, toastTimer, loading=false, radioCatalogue=[], featuredRadios=[];
const clone = x => JSON.parse(JSON.stringify(x));
const moduleById = id => state.modules.find(m=>m.id===id);
const channelName = id => state.snapshot.channels.find(c=>Number(c.cid)===Number(id))?.channel_name || `Oda #${id}`;
const displayChannel = name => String(name).replace(/^\[[^\]]*spacer\d+\]/i,'');
const timeOf = at => at ? new Date(at).toLocaleTimeString('tr-TR',{timeZone:'Europe/Istanbul',hour:'2-digit',minute:'2-digit'}) : '—';
const prettyDate = () => new Date().toLocaleDateString('tr-TR',{timeZone:'Europe/Istanbul',day:'numeric',month:'long',year:'numeric'});
function toast(message, bad=false){ const el=$('#toast'); el.textContent=message; el.className='toast'+(bad?' bad':'');el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,5000); }
async function api(path, method='GET', data){
  const options={method,headers:{'X-CSRF-Token':$('meta[name="csrf-token"]').content}};
  if(data!==undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(data);}
  const response=await fetch(path,options);
  if(response.status===401){location.href='/login';throw Error('Oturum sona erdi.');}
  const result=await response.json();
  if(!response.ok)throw Error(result.error || 'İşlem tamamlanamadı.');
  return result;
}
function switchHTML(checked, attrs, label){return `<label class="switch"><input type="checkbox" ${checked?'checked':''} ${attrs} aria-label="${esc(label)}"><span></span></label>`;}
function heading(title,subtitle,action=''){return `<div class="page-heading"><div><div class="eyebrow">SUNUCU KONTROL MERKEZİ</div><h1>${esc(title)}</h1><p>${esc(subtitle)}</p></div>${action}</div>`;}
function moduleDescription(m){
  if(m.id==='clans')return `${m.config.routes.length} klan eşleştirmesi · Girişte otomatik taşıma`;
  if(m.id==='afk')return `${m.config.delay} saniye bekleme · Önceki odaya geri dönüş`;
  if(m.id==='rooms')return `Boş odalar ${m.config.empty_seconds} saniye sonra temizlenir`;
  if(m.id==='welcome')return 'Giriş geçmişi · Yetkiler · Kayıtlı oda ve yardım';
  if(m.id==='support')return 'Sıra takibi ve yetkili bildirimleri';
  if(m.id==='clock')return 'Dört satırlı saat · Tarih · Çevrimiçi sayacı';
  if(m.id==='announcements')return `${m.config.items.length} duyuru · Zamanlanmış gönderim`;
  if(m.id==='music')return `${m.config.bots.length} müzik botu · YouTube ve radyo`;
  return m.description;
}
function nav(){
  $('#nav').innerHTML=`<a href="#overview" data-nav="overview"><span>▦</span> Genel bakış</a>`+
    state.modules.map(m=>`<a href="#module:${esc(m.id)}" data-nav="module:${esc(m.id)}"><span>${icons[m.id]||'◇'}</span> ${esc(m.name.split(' ve ')[0])}</a>`).join('');
}
function feed(logs){return logs.map(l=>`<div class="feed-item"><span class="feed-dot"></span><div class="feed-text">${esc(l.message)}<div class="feed-kind">${esc(kindLabel(l.kind))}</div></div><time class="feed-time">${esc(timeOf(l.at))}</time></div>`).join('')||'<div class="empty">Henüz işlem yok.</div>';}
function kindLabel(kind){return ({clan:'Klan yönlendirmesi',afk:'AFK taşıması',afk_return:'Önceki odaya dönüş',settings:'Panel ayarı',personal_room:'Kişisel oda',room_delete:'Oda temizliği',connection:'Bağlantı',announcement:'Duyuru',support_take:'Destek görüşmesi',login:'Yönetici girişi',module_error:'Modül hatası',restore:'Yedek geri yükleme'})[kind]||kind;}
function overview(){
  const clients=state.snapshot.clients.filter(c=>!c.is_bot), active=state.modules.filter(m=>m.enabled).length;
  const clans=moduleById('clans'), routes=clans?.config.routes||[];
  const queue=state.queue.map(uid=>clients.find(c=>c.uid===uid)).filter(Boolean);
  const clockLines=state.snapshot.channels.filter(c=>/^\[[^\]]*spacer\d+\][░▀▄█]+$/.test(c.channel_name)).slice(0,4);
  const clockMarkup=clockLines.length?clockLines.map(c=>esc(displayChannel(c.channel_name))).join('\n'):'Saat odaları bekleniyor';
  const stat=(name,value,note,symbol,orange=false)=>`<div class="stat"><div class="stat-top">${name}<span class="stat-icon ${orange?'orange':''}">${symbol}</span></div><div class="stat-value">${value}</div><div class="stat-note ${orange?'green':''}">${note}</div></div>`;
  content.innerHTML=heading('Genel bakış',`${state.server_name} sunucusunda her şey tek bir yerde.`,
     `<div class="date-label">${esc(prettyDate())}<strong>${new Date().toLocaleTimeString('tr-TR',{timeZone:'Europe/Istanbul',hour:'2-digit',minute:'2-digit'})}</strong></div>`)+
    (!state.snapshot.connected?`<div class="notice">${esc(state.snapshot.error||'TeamSpeak bağlantısı bekleniyor.')} Ayarlarınızı hazırlamaya devam edebilirsiniz.</div>`:'')+
    ((state.movement_blocks||[]).length?`<div class="notice"><strong>${esc(state.movement_blocks.length)} kişinin taşıması izin bekliyor.</strong><p>Diğer üyelerin işlemleri devam ediyor. Kişi ve oda ayrıntıları İşlem geçmişi bölümünde.</p></div>`:'')+
    ((state.permission_notices||[]).length?`<div class="notice"><strong>Bazı korumalı hesaplarda işlem sınırı var.</strong><p>Hangi grup veya hesapta olduğunu İşlem geçmişi bölümündeki koruma kayıtlarından görebilirsin.</p></div>`:'')+
    `<div class="stats">${stat('Çevrimiçi kullanıcı',`${clients.length}<small>kişi</small>`,state.snapshot.connected?'Sunucu bağlantısı aktif':'Bağlantı bekleniyor','♧',true)}${stat('Aktif modüller',`${active}<small>/ ${state.modules.length}</small>`,'İhtiyacına göre aç, kapat','▦')}${stat('Kayıtlı klanlar',routes.length,'Yetki grubuna göre eşleştirme','◇')}${stat('Destek bekleyen',queue.length,'Sıradaki kişiyi panelden çağır','◉')}</div>`+
    `<div class="dashboard-grid"><div class="stack"><section class="card"><div class="card-header"><div><h2>Bot modülleri</h2><p>Sunucunun akışını sen belirle.</p></div><span class="pill">${active} aktif</span></div><div class="module-list">`+
    state.modules.map(m=>`<div class="module-row ${m.enabled?'enabled':''}"><a class="module-symbol" href="#module:${esc(m.id)}" aria-label="${esc(m.name)} ayarları">${icons[m.id]||'◇'}</a><div class="module-text"><a href="#module:${esc(m.id)}"><h3>${esc(m.name)}</h3></a><p>${esc(m.error?'Kontrol gerekiyor: '+m.error:moduleDescription(m))}</p></div><span class="module-state">${m.enabled?'Aktif':'Kapalı'}</span>${switchHTML(m.enabled,`data-toggle="${esc(m.id)}"`,m.name)}</div>`).join('')+
    `</div></section><section class="card"><div class="card-header"><div><h2>Klan eşleştirmeleri</h2><p>Üyeler girişte kendi odalarına ulaşır.</p></div><a href="#module:clans" class="text-link">Düzenle</a></div><div class="table-wrap"><table><thead><tr><th>KLAN</th><th>HEDEF ODA</th><th>ÇEVRİMİÇİ</th></tr></thead><tbody>`+
    routes.map(r=>`<tr><td><div class="clan-name"><span class="clan-avatar">${esc(r.name.slice(0,2))}</span>${esc(r.name)}</div></td><td>${esc(displayChannel(channelName(r.channel)))}</td><td><span class="pill">${clients.filter(c=>c.groups.includes(r.group)).length} kişi</span></td></tr>`).join('')+
    `</tbody></table>${routes.length?'':'<div class="empty">İlk klan grubunu ve odasını eşleştirerek başlayabilirsin.</div>'}</div></section></div>`+
    `<div class="stack right-stack"><section class="card"><div class="card-header"><div><h2>Sunucudaki saat</h2><p>Europe / Istanbul</p></div><span class="pill ${moduleById('clock').enabled?'':'gray'}">${moduleById('clock').enabled?'Canlı':'Kapalı'}</span></div><div class="card-body"><div class="clock-preview"><pre>${clockMarkup}</pre><div class="clock-caption">${esc(prettyDate())}</div></div><div class="info-row"><span>Çevrimiçi rekoru</span><strong>${state.record.count} kişi</strong></div><div class="info-row"><span>Kişisel odalar</span><strong>${Object.keys(state.rooms).length} oda</strong></div></div></section>`+
    `<section class="card"><div class="card-header"><div><h2>Destek sırası</h2><p>Bekleyen üyelerine hızlıca ulaş.</p></div><span class="pill gray">${queue.length} kişi</span></div><div class="card-body">`+
    queue.slice(0,4).map((c,i)=>`<div class="support-person"><span class="queue-number">${i+1}</span>${esc(c.name)}<small>Bekliyor</small></div>`).join('')+
    `${queue.length?'':'<div class="empty">Şu anda sırada kimse yok.</div>'}<button class="support-action secondary" data-action="support-next" ${!queue.length?'disabled':''}>Sıradaki kişiyi al</button></div></section>`+
    `<section class="card"><div class="card-header"><h2>Son işlemler</h2><a href="#logs" class="text-link">Tümünü gör</a></div><div class="feed">${feed(state.logs.slice(0,4))}</div></section></div></div>`;
}
function channelOptions(value,zeroLabel='Oda seçin',includeInfo=false){
  const choices=state.snapshot.channels.filter(c=>includeInfo||!/^\[[^\]]*spacer\d+\]/i.test(c.channel_name));
  return `<option value="0">${esc(zeroLabel)}</option>`+choices.map(c=>`<option value="${Number(c.cid)}" ${Number(value)===Number(c.cid)?'selected':''}>${esc(c.channel_name)} · #${Number(c.cid)}</option>`).join('')+
    (Number(value)&&!choices.some(c=>Number(c.cid)===Number(value))?`<option value="${Number(value)}" selected>Oda #${Number(value)} (listede yok)</option>`:'');
}
function groupOptions(value,multiple=false){
  const values=multiple?value:[Number(value)];
  const options=state.snapshot.groups.map(g=>`<option value="${g.id}" ${values.includes(g.id)?'selected':''}>${esc(g.name)} · #${g.id}</option>`).join('');
  const absent=values.filter(id=>id&&!state.snapshot.groups.some(g=>g.id===id)).map(id=>`<option value="${id}" selected>Grup #${id}</option>`).join('');
  return (multiple?'':'<option value="0">Grup seçin</option>')+options+absent;
}
function listEditor(field,value){
  const key=esc(field.key);
  if(field.type==='bots')return `<div class="repeat-list" data-list="${key}">`+value.map((r,i)=>`<div class="repeat-row bot-row" data-index="${i}"><input type="hidden" data-part="id" value="${esc(r.id)}"><label>Botun giriş adı<input data-part="name" value="${esc(r.name)}" maxlength="30" required></label><label>Bağlanacağı oda<select data-part="channel">${channelOptions(r.channel)}</select></label><label class="check-label"><input data-part="enabled" type="checkbox" ${r.enabled?'checked':''}> Açık</label><button type="button" class="icon-button" data-remove="${key}" data-index="${i}" aria-label="Botu listeden çıkar">×</button><div class="bot-access"><label>Bu botu kontrol edebilen yetki grupları<select data-part="control_groups" multiple>${groupOptions(r.control_groups||[],true)}</select></label><label>Bu botu kontrol edebilen Unique ID’ler<textarea data-part="control_uids" placeholder="UID’leri virgülle veya alt alta yaz">${esc((r.control_uids||[]).join('\n'))}</textarea></label><label class="check-label"><input data-part="inherit" type="checkbox" ${(r.inherit??true)?'checked':''}> Genel müzik izinlerini de kullan</label><p class="hint">Seçili gruplardan veya UID listesinden biriyle bu bota izin verilir. Genel izinler kapalıysa diğer botların izinleri burada geçmez.</p></div></div>`).join('')+`</div><button type="button" class="add-row" data-add="${key}">+ Müzik botu ekle</button><p class="hint">Giriş adını değiştirince botun kimliği korunur. Her bot bir TS3 bağlantısı kullanır; sayı sunucunun kaynaklarına bağlıdır.</p>`;
  if(field.type==='routes')return `<div class="repeat-list" data-list="${key}">`+value.map((r,i)=>`<div class="repeat-row" data-index="${i}"><label>Klan adı<input data-part="name" value="${esc(r.name)}" maxlength="60" required></label><label>Yetki grubu<select data-part="group">${groupOptions(r.group)}</select></label><label>Hedef oda<select data-part="channel">${channelOptions(r.channel)}</select></label><label>Öncelik<input data-part="priority" type="number" min="0" max="999" value="${r.priority}"></label><button type="button" class="icon-button" data-remove="${key}" data-index="${i}" aria-label="Klanı kaldır">×</button></div>`).join('')+`</div><button type="button" class="add-row" data-add="${key}">+ Klan eşleştirmesi ekle</button><p class="hint">Birden fazla klan grubu varsa öncelik sayısı küçük olan kullanılır.</p>`;
  return `<div class="repeat-list" data-list="${key}">`+value.map((r,i)=>`<div class="repeat-row announcement-row" data-index="${i}"><label>Kayıt adı<input data-part="id" value="${esc(r.id)}" pattern="[a-zA-Z0-9_-]{1,50}" required></label><label>Zamanlama<select data-part="mode"><option value="interval" ${r.mode==='interval'?'selected':''}>Aralıkla</option><option value="daily" ${r.mode==='daily'?'selected':''}>Her gün</option></select></label><label>Aralık (dakika)<input data-part="minutes" type="number" min="5" max="10080" value="${r.minutes}"></label><label>Günlük saat<input data-part="at" type="time" value="${esc(r.at)}"></label><button type="button" class="icon-button" data-remove="${key}" data-index="${i}" aria-label="Duyuruyu kaldır">×</button><label class="text">Mesaj<textarea data-part="text" maxlength="800">${esc(r.text)}</textarea></label><label>Hedef<select data-part="group">${groupOptions(r.group).replace('Grup seçin','Tüm sunucu')}</select></label><label class="check-label"><input data-part="enabled" type="checkbox" ${r.enabled?'checked':''}> Etkin</label></div>`).join('')+`</div><button type="button" class="add-row" data-add="${key}">+ Duyuru ekle</button><p class="hint">Kayıt adı yalnızca harf, sayı, - ve _ içerebilir. Saatler Türkiye saatidir.</p>`;
}
function fieldHTML(f,value){
  if(f.names_key)return voicePeopleField(f,value,draft.config[f.names_key]||{});
  const key=esc(f.key), label=esc(f.label), attrs=`name="${key}" id="f-${key}"`;
  if(f.type==='boolean')return `<div class="form-field"><label class="check-label">${switchHTML(value,attrs,label)}${label}</label></div>`;
  let input,full=false,hint='';
  if(f.type==='channel')input=`<select ${attrs}>${channelOptions(value,f.key==='parent'?'Ana kanal listesi':'Oda seçin',f.info_channel)}</select>`;
  else if(f.type==='channels'){input=`<select ${attrs} multiple>${state.snapshot.channels.map(c=>`<option value="${Number(c.cid)}" ${value.includes(Number(c.cid))?'selected':''}>${esc(c.channel_name)} · #${Number(c.cid)}</option>`).join('')}</select>`;hint='Birden fazla oda seçebilirsin.';}
  else if(f.type==='choice')input=`<select ${attrs}>${f.options.map(o=>`<option value="${esc(o.value)}" ${o.value===value?'selected':''}>${esc(o.label)}</option>`).join('')}</select>`;
  else if(f.type==='bot')input=`<select ${attrs}>${botOptions(value)}</select>`;
  else if(f.type==='groups'){input=`<select ${attrs} multiple>${groupOptions(value,true)}</select>`;hint='Birden fazla seçim için Ctrl tuşunu kullanabilirsin. Boş bırakılabilir.';}
  else if(f.type==='uids'){input=`<textarea ${attrs} placeholder="Her satıra bir benzersiz kimlik">${esc(value.join('\n'))}</textarea>`;}
  else if(f.type==='template'){input=`<textarea ${attrs} maxlength="900">${esc(value)}</textarea>`;full=true;hint='Kullanılabilir alanlar: '+(f.placeholders||['kullanici','klan','oda','sira']).map(p=>'{'+p+'}').join(', ')+'. Boş mesaj gönderilmez.';}
  else if(['routes','announcements','bots'].includes(f.type)){input=listEditor(f,value);full=true;}
  else input=`<input ${attrs} type="${f.type==='number'?'number':'text'}" value="${esc(value)}" ${f.min!==undefined?`min="${f.min}"`:''} ${f.max!==undefined?`max="${f.max}"`:''}>`;
  return `<div class="form-field ${full?'full':''}"><label for="f-${key}">${label}</label>${input}${hint?`<p class="hint">${hint}</p>`:''}</div>`;
}
function editor(id,reset=true){
  const m=moduleById(id);
  if(!m){content.innerHTML=heading('Modül bulunamadı','Bu özellik bu sürümde kurulu değil.');return;}
  if(reset)draft={enabled:m.enabled,config:clone(m.config)};
  const authorizationNotice=id==='clan_guard'&&!state.clan_guard_authorized?'<div class="notice"><strong>Tek klan tagı için ek denetim izni gerekiyor.</strong><p>Güncelleme rehberindeki tek seferlik özellik yetkilendirmesinden sonra bu modülü açabilirsin.</p></div>':'';
  content.innerHTML=heading(m.name,m.description)+`<div class="module-editor">${m.error?`<div class="error">${esc(m.error)}</div>`:''}`+
    authorizationNotice+`<form id="module-form" data-module="${esc(id)}" class="card"><div class="editor-header"><div><span class="module-symbol">${icons[id]||'◇'}</span><h2>Modül ayarları</h2></div><div><p>Modül etkin</p>${switchHTML(draft.enabled,'name="enabled"',m.name)}</div></div><div class="form-grid">${m.fields.map(f=>fieldHTML(f,draft.config[f.key]??f.default)).join('')}</div><div class="save-bar"><span>Değişiklikler kaydettiğinde uygulanır.</span><button class="primary" type="submit">Ayarları kaydet</button></div></form>`+
    (id==='clans'?'<div class="settings-actions"><button data-action="clan-preview">Üyeleri taşı · Önizleme</button></div>':'')+
    (id==='announcements'?pokeEditor():'')+(id==='music'?musicEditor()+radioEditor():'')+(id==='speech'?speechEditor():'')+(['music','helper','bot_calls'].includes(id)?botCallEditor(id==='music'?m.config.bots[0]?.id:'aka_destek'):'')+'</div>';
  if(id==='speech'||id==='voice_welcome')resolveVisibleVoicePeople(content);
  if(id==='music'){loadRadios();renderMusicResult();}
}
function readEditor(){
  const form=$('#module-form'),m=moduleById(form.dataset.module),config={};
  for(const f of m.fields){
    if(f.names_key){readVoicePeople(f,form.querySelector('[data-voice-people="'+f.key+'"]'),config);continue;}
    const el=form.elements.namedItem(f.key);
    if(['routes','announcements','bots'].includes(f.type)){
      config[f.key]=$$(`[data-list="${f.key}"] .repeat-row`,form).map(row=>{const r={};$$('[data-part]',row).forEach(p=>r[p.dataset.part]=p.type==='checkbox'?p.checked:p.multiple?[...p.selectedOptions].map(o=>Number(o.value)):p.dataset.part==='control_uids'?p.value.split(/[\n,]+/).map(s=>s.trim()).filter(Boolean):['group','channel','priority','minutes'].includes(p.dataset.part)?Number(p.value):p.value);return r;});
    }else config[f.key]=f.type==='boolean'?el.checked:f.type==='uids'?el.value.split(/[\n,]+/).map(s=>s.trim()).filter(Boolean):['groups','channels'].includes(f.type)?[...el.selectedOptions].map(o=>Number(o.value)):['number','channel'].includes(f.type)?Number(el.value):el.value;
  }
  return {enabled:form.elements.namedItem('enabled').checked,config};
}
function settings(){
  content.innerHTML=heading('Ayarlar ve güncelleme','Sunucuna özel ayarlar, yedekler ve yeni sürümler.')+`<div class="settings-grid"><div class="stack"><section class="card settings-card"><h2>Genel istisnalar</h2><p>Bu kullanıcılar ve gruplar otomatik klan ve AFK taşımalarından hariç tutulur.</p><form id="general-form"><label for="ignore-groups">Yetkili ve bot grupları</label><select id="ignore-groups" multiple>${groupOptions(state.general.ignore_groups,true)}</select><p class="hint">Birden fazla seçim için Ctrl tuşunu kullanabilirsin.</p><br><label for="ignore-uids">Benzersiz kimlikler (UID)</label><textarea id="ignore-uids">${esc(state.general.ignore_uids.join('\n'))}</textarea><div class="settings-actions"><button class="primary">İstisnaları kaydet</button></div></form></section><section class="card settings-card"><h2>Ayar yedeği</h2><p>Klan eşleştirmelerini, modül ayarlarını ve mesajlarını tek dosyada sakla. Query şifresi ve panel şifresi bu dosyaya eklenmez.</p><div class="settings-actions"><a class="upload-label" href="/api/backup" download>Ayar yedeğini indir</a><label class="upload-label" for="restore-file">Yedekten geri yükle</label><input id="restore-file" type="file" accept=".json,application/json" hidden></div></section></div><section class="card settings-card"><h2>Geliştirilebilir yapı</h2><div class="release-box"><strong>Kurulu sürüm · ${esc(state.version)}</strong>Ayarlar ve veriler güncellemelerden ayrı saklanır.</div><ul class="detail-list"><li>Özellikleri modül ekranından açıp kapatabilirsin.</li><li>Yeni sürümde klanlar, oda eşleştirmeleri ve şifreler korunur.</li><li>Güncellemeden önce tam yedek alınır.</li><li>Açılış kontrolü başarısız olursa önceki sürüm geri getirilir.</li><li>Yeni özellikleri güncelleme paketiyle ekleriz. Yeniden kurulum gerekmez.</li></ul><p class="hint">İndirilebilir ayar yedeği ile sunucudaki tam güncelleme yedeği farklıdır. Tam yedek sunucuda korunur.</p></section></div>`;
}
function logs(){content.innerHTML=heading('İşlem geçmişi','Taşımalar, mesaj sorunları ve ayar değişiklikleri kayıt altında.')+`<section class="card"><div class="card-header"><h2>Son 70 işlem</h2><input id="log-filter" aria-label="İşlemlerde ara" placeholder="İşlemlerde ara…"></div><div class="feed" id="all-logs">${feed(state.logs)}</div></section>`;}
function pokeEditor(){return `<br><section class="card"><div class="card-header"><div><h2>Anlık duyuru · Dürtme</h2><p>Mesajını yaz, alıcıları gör ve gönder.</p></div></div><form id="poke-form"><div class="form-grid"><div class="form-field full"><label for="poke-message">Dürtme mesajı</label><textarea id="poke-message" maxlength="100" required placeholder="Örneğin: Toplantı 5 dakika sonra başlayacak."></textarea><p class="hint">TeamSpeak dürtme mesajı en fazla 100 karakterdir.</p></div><div class="form-field"><label for="poke-mode">Kime gönderilsin?</label><select id="poke-mode"><option value="all">Çevrimiçi herkes</option><option value="groups">Seçtiğim yetki grupları</option><option value="users">Seçtiğim kişi veya kişiler</option></select></div><div class="form-field" id="poke-groups-wrap" hidden><label for="poke-groups">Yetki grupları</label><select id="poke-groups" multiple>${groupOptions([],true)}</select></div><div class="form-field full" id="poke-users-wrap" hidden><label for="poke-users">Çevrimiçi kişiler</label><select id="poke-users" multiple>${state.snapshot.clients.filter(c=>!c.is_bot).map(c=>`<option value="${esc(c.uid)}">${esc(c.name)}</option>`).join('')}</select></div></div><div class="save-bar"><span>Göndermeden önce alıcılar gösterilir.</span><button class="primary" type="submit">Alıcıları önizle</button></div></form></section>`;}
function musicEditor(){const m=moduleById('music');return `<br><section class="card"><div class="card-header"><div><h2>Müzik kumandası</h2><p>Önce bot ayarlarını kaydet ve modülü aç.</p></div><span class="pill ${state.music.ready?'':'gray'}">${state.music.ready?'Altyapı bağlı':'Altyapı bekleniyor'}</span></div><div class="form-grid"><div class="form-field"><label for="music-bot">Müzik botu</label><select id="music-bot">${m.config.bots.filter(b=>b.enabled).map(b=>`<option value="${esc(b.id)}">${esc(b.name)}</option>`).join('')}</select></div><div class="form-field"><label for="music-volume">Ses düzeyi (1–10)</label><input id="music-volume" type="number" value="5" min="1" max="10"></div><div class="form-field full"><label for="music-url">Şarkı adı, YouTube linki veya radyo yayını</label><input id="music-url" type="text" placeholder="Şarkı adı yaz veya bağlantı yapıştır"></div><div class="form-field full settings-actions"><button class="primary" data-music="play">Çal</button><button data-music="add">Sıraya ekle</button><button data-music="pause">Duraklat / Devam</button><button data-music="next">Sonraki</button><button data-music="queue">Çalma sırası</button><button data-music="clear">Sırayı temizle</button><button data-music="stop">Durdur</button><button data-music="volume">Sesi uygula</button><button data-music="repeat" data-value="one">Tekrarla</button><button data-music="repeat" data-value="off">Tekrarı kapat</button></div><div class="form-field full"><p class="hint">Link verilmezse YouTube’daki ilk sonuç seçilir. Özel mesaj komutları: !play şarkı adı veya link · !radyo (seçili 12 istasyon) · !ses 1-10 · !pause · !stop · !next · !sira · !gel · !git · !seslendir metin. Kontrol izni grup veya Unique ID listelerinden biriyle verilebilir.</p></div></div></section>`;}
function radioEditor(){return `<br><section class="card"><div class="card-header"><div><h2>Türkiye radyoları</h2><p id="radio-count">Radyo dizini yükleniyor…</p></div><button class="text-link" data-action="radio-refresh">Listeyi yenile</button></div><div class="card-body"><label>Hızlı seçim · Sohbetteki 12 radyo</label><div id="radio-featured" class="radio-featured"></div><label for="radio-search">Tüm radyolarda ara</label><input id="radio-search" placeholder="İstasyon adı…"><p class="hint">Seçim üstteki müzik botunda çalar. Kaynak: Radio Browser · Türkiye · Çalışır görünen yayınlar.</p></div><div class="table-wrap radio-table"><table><thead><tr><th>İSTASYON</th><th>YAYIN</th><th></th></tr></thead><tbody id="radio-rows"></tbody></table></div></section>`;}
function renderRadios(){if(!$('#radio-rows'))return;const term=($('#radio-search')?.value||'').toLocaleLowerCase('tr');const rows=radioCatalogue.filter(r=>r.name.toLocaleLowerCase('tr').includes(term));$('#radio-count').textContent=`${radioCatalogue.length} istasyon · ${rows.length} sonuç`;$('#radio-featured').innerHTML=featuredRadios.map(r=>`<button data-radio="${esc(r.id)}" ${r.available?'':'disabled'}>${esc(r.name)}</button>`).join('');$('#radio-rows').innerHTML=rows.map(r=>`<tr><td>${esc(r.name)}</td><td>${esc(r.codec)} ${r.bitrate?`${r.bitrate} kbps`:''}</td><td><button class="text-link" data-radio="${esc(r.id)}">Çal</button></td></tr>`).join('')||'<tr><td colspan="3">İstasyon bulunamadı.</td></tr>';}
async function loadRadios(refresh=false){try{if(!radioCatalogue.length||refresh){const result=await api('/api/radio/stations'+(refresh?'?refresh=1':''));radioCatalogue=result.stations;featuredRadios=result.featured||[];}renderRadios();}catch(error){if($('#radio-count'))$('#radio-count').textContent=error.message;}}
function renderMusicResult(){const job=state.jobs?.find(j=>j.kind==='music_action');if(!$('#music-bot'))return;let statusBox=$('#music-bot-status');if(!statusBox){statusBox=document.createElement('div');statusBox.id='music-bot-status';statusBox.className='card-body';$('#music-bot').closest('section').append(statusBox);}statusBox.innerHTML=(state.music.bots||[]).map(b=>`<div class="info-row"><strong>${esc(b.name||b.Name)}</strong><span>${esc(b.status||(b.Status===2?'Bağlı':'Bağlanıyor'))}</span></div>`).join('');if(!job)return;let output=$('#music-result');if(!output){output=document.createElement('pre');output.id='music-result';output.className='music-result';$('#music-bot').closest('section').append(output);}output.textContent=job.status==='done'||job.status==='failed'?job.result:'Müzik isteği işleniyor…';}
function render(){
  view=decodeURIComponent(location.hash.slice(1))||'overview';
  $$('.sidebar nav a').forEach(a=>a.classList.toggle('active',a.dataset.nav===view));
  $('#sidebar').classList.remove('open');
  if(view.startsWith('module:')){const id=view.split(':')[1];$('#crumb').textContent=moduleById(id)?.name||'Modül';editor(id);}
  else if(view==='bot-connection'){$('#crumb').textContent='Bot bağlantısı';voiceConnectionPage();}
  else if(view==='community')communityPage();
  else if(view==='settings'){$('#crumb').textContent='Ayarlar';settings();}
  else if(view==='updates'){$('#crumb').textContent='Güncellemeler';updates();}
  else if(view==='logs'){$('#crumb').textContent='İşlem geçmişi';logs();}
  else if(['channels','banner','ts3-backups','account'].includes(view))managePage(view);
  else{$('#crumb').textContent='Genel bakış';overview();}
}
async function load(initial=false){
  if(loading)return;loading=true;
  try{state=await api('/api/state');state.modules.forEach(m=>m.config=Object.assign(Object.fromEntries(m.fields.map(f=>[f.key,f.default])),m.config));
    const connected=state.snapshot.connected;$('#connection').textContent=connected?'Sunucuya bağlı':'Bağlantı kesildi';$('#connection').classList.toggle('online',connected);
    $('#last-update').textContent=`Son yenileme ${new Date().toLocaleTimeString('tr-TR')}`;
    if(initial){nav();render();}else if(view==='overview'||!view)overview();else if(view==='module:music')renderMusicResult();
  }catch(error){if(initial)content.innerHTML=`<div class="error">${esc(error.message)}</div><button data-action="reload">Tekrar dene</button>`;else toast(error.message,true);}finally{loading=false;}
}
function modal(title,body,onConfirm,label='Onayla'){
  $('#dialog-content').innerHTML=`<h2>${esc(title)}</h2>${body}<div class="dialog-actions"><button id="cancel-dialog">Vazgeç</button><button id="confirm-dialog" class="primary">${esc(label)}</button></div>`;
  const dialog=$('#dialog');dialog.showModal();$('#cancel-dialog').onclick=()=>dialog.close();$('#confirm-dialog').onclick=async()=>{const b=$('#confirm-dialog');b.disabled=true;try{await onConfirm();dialog.close();}catch(error){toast(error.message,true);}finally{b.disabled=false;}};
}
document.addEventListener('submit',async event=>{
  if(event.target.id==='poke-form'){
    event.preventDefault();try{const r=await api('/api/poke/preview','POST',{message:$('#poke-message').value,mode:$('#poke-mode').value,groups:[...$('#poke-groups').selectedOptions].map(o=>Number(o.value)),users:[...$('#poke-users').selectedOptions].map(o=>o.value)});modal('Dürtme gönderilsin mi?',`<p>${esc(r.message)}</p><div class="preview-list">${r.recipients.map(c=>`<div class="support-person">${esc(c.name)}</div>`).join('')||'<div class="empty">Çevrimiçi alıcı yok.</div>'}</div>`,async()=>{await api('/api/poke/send','POST',{});toast('Gönderim isteği alındı. Sonuç işlem geçmişine yazılacak.');},`${r.recipients.length} kişiye dürtme gönder`);}catch(error){toast(error.message,true);}return;
  }
  if(!['module-form','general-form'].includes(event.target.id))return;event.preventDefault();const button=$('button[type="submit"],button.primary',event.target);button.disabled=true;
  try{if(event.target.id==='module-form'){const data=readEditor();await api('/api/modules/'+event.target.dataset.module,'PUT',data);draft=data;}
    else await api('/api/general','PUT',{ignore_groups:[...$('#ignore-groups').selectedOptions].map(o=>Number(o.value)),ignore_uids:$('#ignore-uids').value.split(/[\n,]+/).map(s=>s.trim()).filter(Boolean)});
    toast('Ayarlar kaydedildi. Yeniden kurulum gerekmiyor.');await load();
  }catch(error){toast(error.message,true);}finally{button.disabled=false;}
});
document.addEventListener('change',async event=>{
  if(event.target.id==='poke-mode'){$('#poke-groups-wrap').hidden=event.target.value!=='groups';$('#poke-users-wrap').hidden=event.target.value!=='users';}
  const toggle=event.target.dataset.toggle;
  if(toggle){try{const m=moduleById(toggle);await api('/api/modules/'+toggle,'PUT',{enabled:event.target.checked,config:m.config});toast('Modül güncellendi.');await load();}catch(error){event.target.checked=!event.target.checked;toast(error.message,true);}}
  if(event.target.id==='restore-file'){
    const file=event.target.files[0];event.target.value='';if(!file)return;
    try{if(file.size>190000)throw Error('Yedek dosyası çok büyük.');const backup=JSON.parse(await file.text());modal('Ayar yedeği geri yüklensin mi?',`<p>Mevcut modül ayarları ve eşleştirmeleri seçtiğin yedekle değişecek. Panel şifren ve TeamSpeak bağlantısı korunacak.</p>`,async()=>{await api('/api/restore','POST',backup);await load();settings();toast('Ayarlar geri yüklendi.');},'Geri yükle');}catch(error){toast(error.message,true);}
  }
});
document.addEventListener('click',async event=>{
  const button=event.target.closest('button');if(!button)return;
  const add=button.dataset.add,remove=button.dataset.remove;
  if(add||remove){draft=readEditor();const key=add||remove;if(add)draft.config[key].push(key==='routes'?{name:'',group:0,channel:0,priority:10}:key==='bots'?{id:'aka_muzik_'+Date.now(),name:'Müzik Botu '+(draft.config[key].length+1),channel:0,enabled:true,inherit:false,control_groups:[],control_uids:[]}:{id:'duyuru_'+Date.now(),text:'',mode:'interval',minutes:60,at:'20:00',group:0,enabled:true});else draft.config[key].splice(Number(button.dataset.index),1);editor($('#module-form').dataset.module,false);return;}
  try{
    if(button.dataset.music){const level=Number($('#music-volume').value);if(button.dataset.music==='volume'&&(!Number.isInteger(level)||level<1||level>10))throw Error('Ses düzeyi 1–10 arasında olmalı.');await api('/api/music/action','POST',{bot:$('#music-bot').value,action:button.dataset.music,value:button.dataset.music==='volume'?Math.round(level*moduleById('music').config.maximum_volume/10):button.dataset.value||$('#music-url').value});toast('Müzik isteği alındı. Sonucu işlem geçmişinden görebilirsin.');}
    if(button.dataset.radio){await api('/api/music/action','POST',{bot:$('#music-bot').value,action:'radio_station',value:button.dataset.radio});toast('Radyo açma isteği alındı.');}
    if(button.dataset.action==='radio-refresh')await loadRadios(true);
    if(button.id==='logout'){await api('/api/logout','POST',{});location.href='/login';}
    if(button.id==='menu')$('#sidebar').classList.toggle('open');
    if(button.dataset.action==='reload')await load(true);
    if(button.dataset.action==='support-next'){await api('/api/support/next','POST',{});toast('Sıradaki kişiyi çağırma isteği alındı. Sonucu işlem kaydından görebilirsin.');}
    if(button.dataset.action==='clan-preview'){
      const result=await api('/api/clans/preview');modal('Klan odalarına toplu taşıma',`<p>Yalnızca aşağıdaki üyeler taşınacak. Sonradan bağlananlar bu işleme eklenmez.</p><div class="preview-list">${result.clients.map(c=>`<div class="support-person">${esc(c.name)}<small>${esc(c.clan)}</small></div>`).join('')||'<div class="empty">Taşınacak üye bulunamadı.</div>'}</div>`,async()=>{await api('/api/clans/move','POST',{});toast('Taşıma isteği alındı. Sonucu işlem kaydından görebilirsin.');},`${result.clients.length} kişiyi taşı`);
    }
  }catch(error){toast(error.message,true);}
});
document.addEventListener('input',event=>{if(event.target.id==='radio-search')renderRadios();if(event.target.id==='log-filter')$('#all-logs').innerHTML=feed(state.logs.filter(l=>(l.message+' '+kindLabel(l.kind)).toLocaleLowerCase('tr').includes(event.target.value.toLocaleLowerCase('tr'))));});
window.addEventListener('hashchange',()=>{if(state)render();});
load(true);setInterval(()=>load(),6000);
