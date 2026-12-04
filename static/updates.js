'use strict';
let updateTicket=null,updateBusy=false,updateUploading=false;
function updates(){
  content.innerHTML=heading('Güncellemeler','Yeni özellikleri ve düzeltmeleri ayarlarını koruyarak uygula.')+`<div class="settings-grid"><section class="card settings-card"><h2>Güncelleme paketi</h2><div class="release-box"><strong>Kurulu sürüm · <span id="update-version">${esc(state.version)}</span></strong><span id="update-service">Güncelleme servisi kontrol ediliyor…</span></div><p>Sana verdiğimiz ZIP dosyasını seç. Paket doğrulandıktan sonra sürümünü görüp güncellemeyi başlatabilirsin.</p><form id="update-upload-form"><label for="update-file">İmzalı güncelleme ZIP’i</label><input id="update-file" type="file" accept=".zip,application/zip" required><p class="hint">ZIP’i açmana veya sunucuya ayrıca dosya aktarmana gerek yok. En fazla128 MB.</p><div class="settings-actions"><button class="primary" id="update-upload-button" type="submit">Paketi yükle ve kontrol et</button></div></form><progress id="update-progress" max="100" value="0" hidden></progress><p id="update-progress-text" role="status"></p><div id="update-preview"></div></section><section class="card settings-card"><h2>Güvenli güncelleme</h2><ul class="detail-list"><li>Paketin imzası ve bütün dosyaları kontrol edilir.</li><li>Güncellemeden önce ayarların ve verilerin yedeklenir.</li><li>Şifreler, oda seçimleri ve bot izinleri korunur.</li><li>Açılış kontrolü başarısız olursa önceki sürüm geri getirilir.</li></ul><p class="hint">Güncelleme sırasında panel kısa süreli yeniden bağlanabilir. Yeni TeamSpeak yetkisi veya ses motoru kurulumu gerektiren paketler ayrıca bildirilir.</p><div class="settings-actions"><button data-update-rollback disabled>Önceki sürüme dön</button><button data-update-refresh>Sayfayı yenile</button></div><p class="hint">Geri dönüş, bu ekranı destekleyen bir önceki sürüm yedeği bulunduğunda açılır.</p></section></div><section class="card settings-card update-status-card"><h2>İşlem durumu</h2><p id="update-message">Hazırlanıyor…</p><pre id="update-log" class="update-log"></pre></section>`;
  loadUpdateStatus();
}
async function loadUpdateStatus(){
  if(view!=='updates'||updateBusy||!$('#update-message'))return;
  updateBusy=true;
  try{
    const result=await api('/api/updates/status');
    $('#update-version').textContent=result.current_version||state.version;
    $('#update-service').textContent=result.available?'Panelden güncelleme hazır':result.message;
    $('#update-message').textContent=result.message||'Güncelleme sistemi hazır.';
    $('#update-log').textContent=(result.logs||[]).join('\n');
    $('#update-upload-button').disabled=!result.available||result.running||updateUploading;
    $('[data-update-rollback]').disabled=!result.can_rollback||result.running;
    const apply=$('[data-update-apply]');if(apply)apply.disabled=result.running;
  }catch(error){
    if($('#update-message'))$('#update-message').textContent='Panel yeniden bağlanıyor. Güncelleme durumunu tekrar kontrol ediyoruz…';
  }finally{updateBusy=false;}
}
async function uploadUpdate(file){
  if(!file||!file.name.toLowerCase().endsWith('.zip'))throw Error('Güncelleme ZIP’ini seç.');
  if(file.size>128*1024*1024)throw Error('Paket en fazla128 MB olabilir.');
  updateUploading=true;$('#update-upload-button').disabled=true;$('#update-progress').hidden=false;$('#update-progress').value=0;
  $('#update-preview').innerHTML='';updateTicket=null;
  let ticket;
  try{
    const upload=await api('/api/updates/uploads','POST',{name:file.name,size:file.size});ticket=upload.ticket;
    for(let offset=0;offset<file.size;offset+=upload.chunk_size){
      const response=await fetch(`/api/updates/uploads/${ticket}/chunk`,{method:'PUT',headers:{'X-CSRF-Token':$('meta[name="csrf-token"]').content,'X-Upload-Offset':String(offset),'Content-Type':'application/octet-stream'},body:file.slice(offset,offset+upload.chunk_size)});
      const result=await response.json();if(!response.ok)throw Error(result.error||'Yükleme tamamlanamadı.');
      const progress=Math.round(result.received/file.size*100);$('#update-progress').value=progress;$('#update-progress-text').textContent=`Yükleniyor · %${progress}`;
    }
    $('#update-progress-text').textContent='İmza ve dosyalar doğrulanıyor…';
    const result=await api(`/api/updates/uploads/${ticket}/finish`,'POST',{});updateTicket=ticket;
    $('#update-progress-text').textContent='Paketin imzası ve dosyaları doğrulandı.';
    const warning=result.missing_permissions?.length?'Bu paket yeni TeamSpeak yetkileri gerektiriyor; terminalden yönetici doğrulaması yapılmalı.':result.audio_files?'Bu paket ses motoru dosyaları içeriyor. Panel için küçük güncelleme ZIP’ini kullan.':'';
    $('#update-preview').innerHTML=`<div class="release-box"><strong>${esc(result.current_version)} → ${esc(result.version)}</strong>${esc(result.files)} dosya</div><p class="update-notes">${esc(result.notes||'Yeni sürüm hazır.')}</p>${warning?`<p class="error">${esc(warning)}</p>`:`<button class="primary" data-update-apply data-version="${esc(result.version)}">Yedek al ve güncelle</button>`}`;
  }catch(error){
    if(ticket)try{await api(`/api/updates/uploads/${ticket}`,'DELETE');}catch(ignore){}
    throw error;
  }finally{updateUploading=false;await loadUpdateStatus();}
}
document.addEventListener('submit',async event=>{
  if(event.target.id!=='update-upload-form')return;event.preventDefault();
  try{await uploadUpdate($('#update-file').files[0]);}catch(error){toast(error.message,true);if($('#update-progress-text'))$('#update-progress-text').textContent=error.message;}
});
document.addEventListener('click',async event=>{
  const button=event.target.closest('button');if(!button)return;
  if(button.hasAttribute('data-update-refresh'))location.reload();
  if(button.hasAttribute('data-update-apply')){
    modal('Güncelleme uygulansın mı?',`<p>${esc(button.dataset.version)} sürümü uygulanacak. Önce tam yedek alınır. Ayarların korunur; panel kısa süreli yeniden bağlanabilir.</p>`,async()=>{await api('/api/updates/apply','POST',{ticket:updateTicket});await loadUpdateStatus();toast('Güncelleme başlatıldı. Durumu bu ekrandan takip edebilirsin.');},'Yedek al ve güncelle');
  }
  if(button.hasAttribute('data-update-rollback')){
    modal('Önceki sürüme dönülsün mü?','<p>Önceki sürüm ve o güncellemeden önceki ayar yedeği geri getirilecek. Şu anki veriler de saklanır.</p>',async()=>{await api('/api/updates/rollback','POST',{});await loadUpdateStatus();},'Önceki sürüme dön');
  }
});
setInterval(loadUpdateStatus,4000);
