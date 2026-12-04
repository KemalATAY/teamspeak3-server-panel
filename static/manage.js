'use strict';
function bytesText(n){return n==null?'—':n>=1073741824?(n/1073741824).toFixed(1)+' GB':(n/1048576).toFixed(0)+' MB';}
function systemStatus(){
  const r=state.resources||{},usage=(label,value,detail)=>`<div class="resource-row"><div><span>${label}</span><strong>${value==null?'Ölçülüyor…':esc(value)+'%'}</strong></div><progress max="100" value="${Number(value)||0}"></progress><small>${esc(detail)}</small></div>`;
  return `<section class="card" id="system-resources"><div class="card-header"><div><h2>Sunucu durumu</h2><p>Kaynaklar birkaç saniyede bir ölçülür.</p></div><span class="pill">${esc(r.cores||'—')} çekirdek</span></div><div class="card-body">`+
    usage('CPU',r.cpu_percent,'Anlık işlemci kullanımı')+usage('RAM',r.memory?.percent,bytesText(r.memory?.used)+' / '+bytesText(r.memory?.total))+usage('Disk',r.disk?.percent,bytesText(r.disk?.free)+' boş')+
    `<div class="info-row"><span>Sunucu yükü · 1 / 5 / 15 dk</span><strong>${r.load?r.load.map(n=>Number(n).toFixed(2)).join(' / '):'—'}</strong></div><div class="info-row"><span>Panel bağlantısı</span><strong>${state.snapshot.connected?'Aktif':'Yeniden bağlanıyor'}</strong></div><div class="info-row"><span>Görünür botlar</span><strong>${(state.music?.bots||[]).filter(b=>b.connected).length} müzik botu bağlı</strong></div></div></section>`;
}
function accountPage(){
  content.innerHTML=heading('Panel şifresi','Şifreni buradan güncelle; mevcut açık oturumlar yenilensin.')+`<section class="card settings-card narrow-card"><h2>Şifreyi değiştir</h2><form id="password-form"><label>Mevcut şifre<input name="current" type="password" autocomplete="current-password" maxlength="200" required></label><label>Yeni şifre<input name="password" type="password" autocomplete="new-password" minlength="12" maxlength="200" required></label><label>Yeni şifre tekrar<input name="confirmation" type="password" autocomplete="new-password" minlength="12" maxlength="200" required></label><p class="hint">En az 12 karakter kullan. Değişiklikten sonra diğer cihazlardaki oturumlar kapanır.</p><div class="settings-actions"><button class="primary">Şifreyi güncelle</button></div></form></section>`;
}
function managePage(name){
  const names={'account':'Panel şifresi','channels':'Oda yönetimi','banner':'Sunucu bannerı','ts3-backups':'TeamSpeak yedekleri'};
  $('#crumb').textContent=names[name];
  if(name==='account')return accountPage();
  if(name==='channels')return channelManager();
  if(name==='banner')return bannerManager();
  return serverBackups();
}
function updateScheduleFields(root=document){
  $$('.announcement-row',root).forEach(row=>{
    const daily=$('[data-part="mode"]',row).value==='daily';
    $('[data-part="minutes"]',row).closest('label').hidden=daily;
    $('[data-part="at"]',row).closest('label').hidden=!daily;
  });
}
document.addEventListener('submit',async event=>{
  if(event.target.id!=='password-form')return;
  event.preventDefault();const form=event.target,button=$('button',form);button.disabled=true;
  try{
    const values=Object.fromEntries(new FormData(form));
    const result=await api('/api/account/password','POST',values);
    $('meta[name="csrf-token"]').content=result.csrf;form.reset();toast('Panel şifresi değiştirildi. Diğer oturumlar kapatıldı.');
  }catch(error){toast(error.message,true);}finally{button.disabled=false;}
});
document.addEventListener('change',event=>{if(event.target.dataset.part==='mode')updateScheduleFields();});
const manageObserver=new MutationObserver(()=>{
  if($('#module-form')?.dataset.module==='announcements')updateScheduleFields();
  if((view==='overview'||!view)&&!$('#system-resources')&&$('.right-stack'))$('.right-stack').insertAdjacentHTML('afterbegin',systemStatus());
});
document.addEventListener('DOMContentLoaded',()=>manageObserver.observe(document.getElementById('content'),{childList:true}));

function botOptions(value){
  const helper=moduleById('helper'),music=moduleById('music');
  const bots=[{id:'aka_destek',name:helper?.config.name||'BOT'},...(music?.config.bots||[])];
  return bots.map(b=>`<option value="${esc(b.id)}" ${b.id===value?'selected':''}>${esc(b.name)}</option>`).join('');
}
function speechEditor(){return `<br><section class="card settings-card"><h2>Metin seslendir</h2><p>Bot, yukarıda seçtiğin TeamSpeak kimliğinin bulunduğu odaya gelir. Metni okuduktan sonra önceki odasına döner. Devam eden bir parça baştan başlayabilir.</p><form id="speech-form"><label>Bot<select id="speech-bot">${botOptions(moduleById('speech').config.bot)}</select></label><label>Okunacak metin<textarea id="speech-text" maxlength="20000" required placeholder="Merhaba, sunucumuza hoş geldiniz."></textarea></label><div class="settings-actions"><button class="primary">Seslendir</button><button type="button" data-speech-stop>Durdur</button></div></form><p class="hint">TeamSpeak’te botun özel mesajına <code>!seslendir Merhaba</code> yazarsan bot senin odana gelir. İzinler yukarıdaki UID/grup ayarları ve seçili botun müzik kontrol izinleriyle belirlenir.</p><p id="speech-result" role="status"></p></section>`;}
function permissionNotice(){return state.extended_authorized?'':`<div class="notice"><strong>Yeni TS3 işlemleri için tek seferlik yetkilendirme gerekiyor.</strong><p>Oda, banner ve klan tagı kontrolü için güncellemeyle verilen özellik yetkilendirme adımını tamamla.</p></div>`;}
function channelManager(){
  content.innerHTML=heading('Oda yönetimi','Normal oda aç veya bir klanın tüm odalarını tek seferde oluştur.')+permissionNotice()+`<div class="settings-grid"><section class="card settings-card"><h2>Oda oluştur</h2><form id="channel-create-form"><label>Oda türü<select id="channel-kind"><option value="normal">Normal oda</option><option value="clan">Klan odaları</option></select></label><label><span id="channel-name-label">Oda adı</span><input id="channel-name" maxlength="40" required></label><label>Üst oda<select id="channel-parent">${channelOptions(0,'Ana kanal listesi',true)}</select></label><div class="two-columns"><label>Yerleştirme<select id="channel-position"><option value="last">En sona</option><option value="before">Seçtiğim odanın üstüne</option><option value="after">Seçtiğim odanın altına</option></select></label><label id="channel-anchor-wrap" hidden>Konum<select id="channel-anchor"></select></label></div><p id="normal-template-info" class="hint">Game Room şablonu seçilmişse o odanın izinleri kopyalanır.</p><div id="clan-create-info" class="release-box" hidden><strong>Bir klan adı yeterli</strong>Üst çizgi, ortalanmış klan başlığı, Misafir, Özel, Game Room, Game Room 2, Müzik ve alt çizgi hazırlanır. Seçilen şablonların izinleri kullanılır, klan tagı ve yönlendirme eşleştirmesi oluşturulur.</div><div class="settings-actions"><button class="primary">Oluştur</button></div></form><p id="channel-result" role="status"></p></section><section class="card settings-card"><h2>Oda sil</h2><p>Silmeden önce hangi odaların etkileneceğini göreceksin.</p><form id="channel-delete-form"><label>Seçim<select id="channel-delete-kind"><option value="normal">Normal oda</option><option value="clan">Klan ve alt odaları</option></select></label><label>Silinecek oda<select id="channel-delete-target"></select></label><div class="settings-actions"><button>Silinecek odaları önizle</button></div></form><p class="hint">Saat odaları ve aktif botların seçili odaları korunur. Önce bu seçimleri değiştirebilirsin.</p></section></div>`;
  const chosen=state.channel_templates||{};
  const roles={header:'Klan başlığı',guest:'Misafir',private:'Özel',game1:'Game Room',game2:'Game Room 2',music:'Müzik'};
  content.insertAdjacentHTML('beforeend','<section class="card settings-card"><h2>Oda şablonları</h2><p>Kendi sunucundan örnek odaları ve yalnızca klan etiketi olarak kullandığın grubu seç.</p><form id="template-form">'+Object.entries(roles).map(([key,label])=>'<label>'+label+'<select name="'+key+'">'+channelOptions(chosen[key]||0,'Oda seçin',true)+'</select></label>').join('')+'<label>Klan etiketi<select name="group">'+groupOptions(chosen.group||0)+'</select></label><button class="primary">Kaydet</button></form></section>');
  $('#template-form').onsubmit=async event=>{
    event.preventDefault();
    try{const values=Object.fromEntries([...new FormData(event.target)].map(([key,v])=>[key,Number(v)]));
      await api('/api/channels/templates','PUT',values);state.channel_templates=values;toast('Kaydedildi.');
    }catch(error){toast(error.message,true);}
  };
  rebuildPlacement();rebuildDeleteChannels();
}
function rebuildPlacement(){
  if(!$('#channel-parent'))return;
  const parent=Number($('#channel-parent').value),value=$('#channel-anchor').value;
  $('#channel-anchor').innerHTML=state.snapshot.channels.filter(c=>Number(c.pid||0)===parent).map(c=>`<option value="${Number(c.cid)}">${esc(c.channel_name)}</option>`).join('');
  if([...$('#channel-anchor').options].some(o=>o.value===value))$('#channel-anchor').value=value;
  $('#channel-anchor-wrap').hidden=$('#channel-position').value==='last';
}
function rebuildDeleteChannels(){
  if(!$('#channel-delete-target'))return;
  const clan=$('#channel-delete-kind').value==='clan',channels=state.snapshot.channels;
  const ids=new Set(channels.filter(c=>/misafir|guest/i.test(c.channel_name)).map(c=>Number(c.pid)));
  $('#channel-delete-target').innerHTML=channels.filter(c=>!clan||ids.has(Number(c.cid))).map(c=>`<option value="${Number(c.cid)}">${esc(c.channel_name)}</option>`).join('');
}
async function uploadFile(file,kind,onProgress){
  const start=await api('/api/files','POST',{kind,size:file.size});
  try{
    for(let offset=0;offset<file.size;offset+=start.chunk_size){
      const response=await fetch('/api/files/'+start.ticket,{method:'PUT',headers:{'X-CSRF-Token':$('meta[name="csrf-token"]').content,'X-Upload-Offset':String(offset),'Content-Type':'application/octet-stream'},body:file.slice(offset,offset+start.chunk_size)});
      const result=await response.json();if(!response.ok)throw Error(result.error||'Dosya yüklenemedi.');
      if(onProgress)onProgress(Math.round(result.received/file.size*100));
    }
    return start.ticket;
  }catch(error){try{await api('/api/files/'+start.ticket,'DELETE');}catch(ignore){}throw error;}
}
function bannerManager(){
  content.innerHTML=heading('Sunucu bannerı','TS3 sağ üst bannerını yükle ve oranını koruyarak düzenle.')+permissionNotice()+`<section class="card settings-card"><h2>Banner yükle</h2><form id="banner-form"><label>Görsel<input type="file" id="banner-file" accept="image/png,image/jpeg,image/webp,image/gif" required></label><p class="hint">PNG, JPG, WebP veya GIF · En fazla 16 MB. Görsel kırpılmadan, oranı korunarak 921 × 236 alana yerleştirilir. Yeni banner TS3’e uygulandıktan sonra eskisi silinir.</p><div id="banner-preview" class="banner-preview"></div><div class="settings-actions"><button class="primary">Yükle ve uygula</button><button type="button" id="remove-main-banner" hidden>Ana bannerı kaldır</button></div></form><p id="banner-result" role="status"></p><p class="hint">Bannerın görünümü TS3 pencere alanına uyarlanır. İstemcide banner gösterimi kapalıysa görsel görünmez.</p></section>`;
  entryBannerManager();
  api('/api/banner').then(r=>{
    const preview = $('#banner-preview'), remove = $('#remove-main-banner');
    if(!r.url || !preview || !remove) return;
    preview.innerHTML = `<img src="${esc(r.url)}?preview=1" alt="Mevcut sunucu bannerı">`;
    remove.hidden = false;
    remove.onclick = () => modal('Ana banner kaldırılsın mı?', '<p>Kişiye özel giriş bannerlarını kullanmaya devam edebilirsin.</p>', async () => {
      await api('/api/banner', 'DELETE', {name:r.name}); toast('Ana banner kaldırma isteği alındı.');
      preview.replaceChildren(); remove.hidden = true;
    }, 'Kaldır');
  }).catch(e=>toast(e.message,true));
}
let backupLoading=false;
function serverBackups(){
  content.innerHTML=heading('TeamSpeak yedekleri','Odalar, yetkiler, kullanıcı kayıtları ve sunucu dosyalarını birlikte sakla.')+`<section class="card settings-card"><div class="section-heading"><div><h2>Otomatik yedek</h2><p>Her 7 günde bir · En fazla 2 tamamlanmış yedek</p></div><label class="check-label"><input type="checkbox" id="backup-enabled"> Otomatik yedekleme açık</label></div><div class="release-box"><strong>Yedek konumu</strong><span id="backup-directory">…</span></div><p class="hint">Yedekler tarih ve saatle kaydedilir. Yeni yedek tamamlanmadan önceki yedekler silinmez.</p><div class="settings-actions"><button class="primary" data-server-backup>Şimdi yedekle</button><label class="upload-label" for="server-backup-file">Yedek yükle</label><input type="file" id="server-backup-file" accept=".gz,.tar.gz" hidden><button data-backup-refresh>Yenile</button></div><p id="backup-message" role="status">Kontrol ediliyor…</p><p id="backup-next" class="hint"></p><div id="server-backup-list"></div><p class="hint">Geri yükleme sırasında TS3 kısa süreli durur. Seçilen yedek doğrulanır ve mevcut veriler için kurtarma yedeği alınır. Bu ekranın TeamSpeak yedeği, Ayarlar bölümündeki panel ayar yedeğinden farklıdır.</p></section>`;
  pollBackups();
}
async function pollBackups(){
  if(view!=='ts3-backups'||backupLoading||!$('#backup-message'))return;backupLoading=true;
  try{
    const r=await api('/api/server-backups');if(view!=='ts3-backups'||!$('#backup-message'))return;
    $('#backup-enabled').checked=!!r.enabled;$('#backup-directory').textContent=r.directory||'…';
    $('#backup-message').textContent=r.message||'Yedekleme hazır.';
    $('#backup-next').textContent=r.enabled&&r.next_at?'Sonraki otomatik yedek: '+new Date(r.next_at*1000).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul'}):'Otomatik yedekleme kapalı.';
    $('[data-server-backup]').disabled=r.running||!r.available;
    $('#server-backup-list').innerHTML=`<div class="table-wrap"><table><thead><tr><th>YEDEK TARİHİ</th><th>BOYUT</th><th></th></tr></thead><tbody>${(r.backups||[]).map(b=>`<tr><td>${esc(new Date(b.created*1000).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul'}))}</td><td>${bytesText(b.size)}</td><td><div class="settings-actions"><a href="/api/server-backups/download/${encodeURIComponent(b.name)}" download>İndir</a><button data-backup-restore="${esc(b.name)}" ${r.running?'disabled':''}>Geri yükle</button></div></td></tr>`).join('')||'<tr><td colspan="3">Henüz tamamlanmış TS3 yedeği yok.</td></tr>'}</tbody></table></div>`;
  }catch(error){if($('#backup-message'))$('#backup-message').textContent=error.message;}finally{backupLoading=false;}
}
function showManageResult(){
  const kinds={channels:['channel_create','channel_delete'],banner:['banner_update','banner_delete'],'module:speech':['speech_action'],'module:helper':['bot_move'],'module:bot_calls':['bot_move']};
  const element={channels:'#channel-result',banner:'#banner-result','module:speech':'#speech-result','module:helper':'#bot-call-result','module:bot_calls':'#bot-call-result'}[view];
  if(!element||!$(element))return;
  const job=(state.jobs||[]).find(j=>(kinds[view]||[]).includes(j.kind));
  if(job)$(element).textContent=['done','failed'].includes(job.status)?job.result:'İşlem sürüyor…';
}
document.addEventListener('change',async event=>{
  const id=event.target.id;
  if(id==='channel-kind'){
    const clan=event.target.value==='clan';$('#normal-template-info').hidden=clan;$('#clan-create-info').hidden=!clan;
    $('#channel-name-label').textContent=clan?'Klan adı':'Oda adı';$('#channel-name').maxLength=clan?21:40;
  }
  if(['channel-parent','channel-position'].includes(id))rebuildPlacement();
  if(id==='channel-delete-kind')rebuildDeleteChannels();
  if(id==='backup-enabled'){
    event.target.disabled=true;try{await api('/api/server-backups/settings','PUT',{enabled:event.target.checked});toast('Otomatik yedek ayarı kaydedildi.');}
    catch(error){event.target.checked=!event.target.checked;toast(error.message,true);}finally{event.target.disabled=false;}
  }
  if(id==='server-backup-file'){
    const file=event.target.files[0];event.target.value='';if(!file)return;
    try{
      const ticket=await uploadFile(file,'ts3-backup',p=>{if($('#backup-message'))$('#backup-message').textContent='Yedek yükleniyor · %'+p;});
      let accepted=false;
      modal('TeamSpeak yedeği geri yüklensin mi?',`<p><strong>${esc(file.name)}</strong> doğrulandıktan sonra mevcut TeamSpeak verileri bu yedekle değişecek. Sunucudaki kullanıcılar kısa süreli ayrılacak. Önce kurtarma yedeği alınır.</p>`,async()=>{await api('/api/server-backups/restore','POST',{ticket,confirm:true});accepted=true;toast('Yedek doğrulama ve geri yükleme başlatıldı.');await pollBackups();},'Yedeği geri yükle');
      $('#dialog').addEventListener('close',()=>{if(!accepted)api('/api/files/'+ticket,'DELETE').catch(()=>{});},{once:true});
    }catch(error){toast(error.message,true);}
  }
});
document.addEventListener('submit',async event=>{
  const id=event.target.id;if(!['channel-create-form','channel-delete-form','banner-form','speech-form'].includes(id))return;
  event.preventDefault();const button=$('button',event.target);button.disabled=true;
  try{
    if(id==='channel-create-form'){
      await api('/api/channels','POST',{kind:$('#channel-kind').value,name:$('#channel-name').value,parent:Number($('#channel-parent').value),position:$('#channel-position').value,anchor:Number($('#channel-anchor').value||0)});toast('Oda oluşturma isteği alındı.');
    }
    if(id==='channel-delete-form'){
      const result=await api('/api/channels/delete-preview','POST',{cid:Number($('#channel-delete-target').value)});
      modal('Seçili odalar silinsin mi?',`<p>Aşağıdaki ${result.channels.length} oda silinecek. İçerideki kullanıcılar varsayılan odaya alınır.</p><div class="preview-list">${result.channels.map(c=>`<div>${esc(c.name)}</div>`).join('')}</div>${result.can_delete_group?'<label class="check-label"><input type="checkbox" id="delete-clan-tag"> Bu klanın panelde oluşturulan yetki grubunu da sil</label>':''}`,async()=>{await api('/api/channels/delete','POST',{delete_group:$('#delete-clan-tag')?.checked||false});toast('Oda silme isteği alındı.');},'Odaları sil');
    }
    if(id==='banner-form'){
      const file=$('#banner-file').files[0];if(!file)throw Error('Bir görsel seç.');
      const ticket=await uploadFile(file,'banner',p=>$('#banner-result').textContent='Yükleniyor · %'+p);
      const result=await api('/api/banner','POST',{ticket});$('#banner-preview').innerHTML=`<img src="${esc(result.preview)}" alt="Yeni banner önizlemesi">`;
      toast('Banner hazırlandı; TS3’e uygulanıyor.');
    }
    if(id==='speech-form'){await api('/api/speech','POST',{bot:$('#speech-bot').value,text:$('#speech-text').value});toast('Metin seslendirme sırasına alındı.');}
  }catch(error){toast(error.message,true);}finally{button.disabled=false;}
});
document.addEventListener('click',async event=>{
  const button=event.target.closest('button');if(!button)return;
  try{
    if(button.hasAttribute('data-server-backup')){await api('/api/server-backups','POST',{});await pollBackups();}
    if(button.hasAttribute('data-backup-refresh'))await pollBackups();
    if(button.dataset.backupRestore)modal('TeamSpeak yedeği geri yüklensin mi?',`<p><strong>${esc(button.dataset.backupRestore)}</strong> geri yüklenecek. Mevcut veriler değişir ve TS3 kısa süreli durur. Önce kurtarma yedeği alınır.</p>`,async()=>{await api('/api/server-backups/restore','POST',{name:button.dataset.backupRestore,confirm:true});await pollBackups();},'Yedeği geri yükle');
    if(button.hasAttribute('data-speech-stop')){await api('/api/speech/stop','POST',{bot:$('#speech-bot').value});toast('Seslendirme durduruluyor.');}
  }catch(error){toast(error.message,true);}
});
setInterval(()=>{pollBackups();if(state)showManageResult();},4000);

function botCallEditor(preferred){return `<br><section class="card settings-card"><h2>Botu odaya çağır</h2><p>Çalma devam eder. Çağrıldığı oda boşalınca bot kendi odasına döner.</p><label>Bot<select id="call-bot">${botOptions(preferred)}</select></label><label>Hedef oda<select id="call-room">${channelOptions(0,'Oda seç')}</select></label><div class="settings-actions"><button data-bot-call>Seçili odaya çağır</button><button data-bot-home>Varsayılan odasına gönder</button></div><p class="hint">TS3 özel mesaj: !gel · !git. Çağırma yetkisi her botun müzik kontrol UID/grup izinlerini kullanır; yardım botu genel kontrol izinlerini kullanır.</p><p id="bot-call-result" role="status"></p></section>`;}
document.addEventListener('click',async event=>{
 const button=event.target.closest('[data-bot-call],[data-bot-home]');if(!button)return;
 button.disabled=true;
 try{await api('/api/bots/move','POST',{bot:$('#call-bot').value,cid:Number($('#call-room').value),home:button.hasAttribute('data-bot-home')});toast('Bot taşıma isteği alındı.');}
 catch(error){toast(error.message,true);}finally{button.disabled=false;}
});
