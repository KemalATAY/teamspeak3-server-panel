from ..registry import Module, field, ValidationError


class Speech(Module):
    id='speech'
    name='Türkçe seslendirme'
    description='!seslendir metin komutunu ve panelden Türkçe okumayı yönetir. Ses yalnızca kullanımda üretilir.'
    order=115
    fields=[field('bot','Panelden seslendirecek bot','bot','aka_destek',max=50),
            field('panel_uid','Panelden seslendirirken odamı bulacak TeamSpeak kimliği','text','',max=100,names_key='panel_uid_names'),
            field('voice','Türkçe ses','choice','tr-TR-EmelNeural',options=[
                dict(value='en-US-GuyNeural',label='Guy · English'),dict(value='en-US-JennyNeural',label='Jenny · English'),
                dict(value='tr-TR-EmelNeural',label='Emel · Kadın'),dict(value='tr-TR-AhmetNeural',label='Ahmet · Erkek')]),
            field('volume','Seslendirme sesi','number',50,min=1,max=80),
            field('rate','Konuşma hızı (%)','number',-10,min=-30,max=30),
            field('max_chars','Bir metindeki en fazla karakter','number',5000,min=100,max=20000),
            field('max_seconds','Bir seslendirmenin en fazla süresi (saniye)','number',600,min=30,max=1800),
            field('inherit_music','Botun mevcut müzik kontrol izinlerini kullan','boolean',True),
            field('control_groups','Seslendirme izni olan ek gruplar','groups',[]),
            field('control_uids','Seslendirme izni olan kişiler','uids',[],names_key='control_uid_names')]

    def validate(self,data):
        result=super().validate(data)
        if not result['bot'].startswith('aka_'):raise ValidationError('Seslendirecek botu seçin.')
        result['panel_uid']=result['panel_uid'].strip()
        return result


MODULE=Speech()
