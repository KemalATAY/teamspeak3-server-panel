'use strict';
async function communityPage(){
  const tr=document.documentElement.lang==='tr';
  const t=(en,turkish)=>tr?turkish:en;
  const title=t('Community statistics','Topluluk istatistikleri');
  $('#crumb').textContent=title;
  content.innerHTML=heading(title,t('Release downloads and voluntary registrations.','Sürüm indirmeleri ve isteğe bağlı kurulum kayıtları.'))+
    '<section class="card settings-card"><h2>'+t('Release downloads','Sürüm indirmeleri')+'</h2><p id="download-stats">…</p></section>'+
    '<section class="card settings-card"><h2>'+t('Installation sharing','Kurulum paylaşımı')+'</h2><div id="sharing">…</div></section>'+
    '<section class="card settings-card" id="owner-registry" hidden><h2>'+t('Active installations · last seven days','Etkin kurulumlar · son yedi gün')+'</h2><div id="registry-results"></div></section>';
  const sharing=$('#sharing');
  try{
    const s=await api('/api/community');
    if(!sharing.isConnected)return;
    if(!s.endpoint)sharing.textContent=t('Sharing is off. This installation has no registry address configured.','Paylaşım kapalı. Bu kurulumda kayıt hizmeti adresi tanımlanmamış.');
    else{
      sharing.innerHTML='<p>'+t('If enabled, the version and an installation identifier are sent daily to','Etkinleştirirsen sürüm ve kurulum kimliği her gün şu adrese gönderilir')+' <strong>'+esc(s.endpoint)+'</strong>. '+t('Leave the voice address empty to keep it private. Turning sharing off requests deletion.','Ses adresini paylaşmak istemiyorsan boş bırak. Paylaşımı kapatmak kayıt silme isteği gönderir.')+'</p><form><label><input type="checkbox" name="enabled"> '+t('Share this installation','Bu kurulumu paylaş')+'</label><label>'+t('Optional public TS3 voice address','İsteğe bağlı herkese açık TS3 ses adresi')+'<input name="voice" maxlength="260" placeholder="voice.example.org:9987"></label><button class="primary">'+t('Save','Kaydet')+'</button></form><p role="status"></p>';
      const form=sharing.querySelector('form'),msg=sharing.querySelector('[role=status]');
      form.elements.enabled.checked=s.enabled;form.elements.voice.value=s.voice;
      if(s.pending)msg.textContent=t('Deletion pending. The panel will retry.','Silme isteği bekliyor. Panel tekrar deneyecek.');
      form.onsubmit=async e=>{e.preventDefault();try{const r=await api('/api/community','PUT',{enabled:form.elements.enabled.checked,voice:form.elements.voice.value.trim()});msg.textContent=r.pending?t('Saved locally. Delivery pending.','Yerelde kaydedildi. İletim bekliyor.'):t('Saved.','Kaydedildi.');}catch(error){msg.textContent=error.message;}};
    }
    if(s.reader){
      $('#owner-registry').hidden=false;
      const r=await api('/api/community/installs');
      if(!sharing.isConnected)return;
      $('#registry-results').innerHTML='<strong>'+Number(r.active)+'</strong><ul>'+r.installations.map(row=>'<li>'+esc(row.voice||t('Address withheld','Adres paylaşılmamış'))+' · v'+esc(row.version)+'</li>').join('')+'</ul>';
    }
  }catch(error){if(sharing.isConnected)sharing.textContent=error.message;}
  try{const d=await api('/api/community/downloads');const target=$('#download-stats');if(target)target.textContent=Number(d.total)+' · '+t('English and Turkish ZIP downloads on GitHub. Repeat downloads count.','GitHub’daki İngilizce ve Türkçe ZIP indirmeleri. Tekrar indirmeler dahildir.');}
  catch(error){const target=$('#download-stats');if(target)target.textContent=error.message;}
}
