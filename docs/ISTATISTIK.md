# İndirme ve isteğe bağlı kurulum sayıları

[English](STATISTICS.md)

Giriş yaptıktan sonra **Topluluk istatistikleri** menüsünü aç. İndirme kartı GitHub Sürümler API’sinden İngilizce ve Türkçe ZIP’lerin indirilme sayısını alır. Sonuç bir saat önbellekte tutulur. Aynı kişi iki kere indirirse iki indirme sayılır. Git ile kopyalama ve GitHub’ın otomatik kaynak arşivleri bu sayıya girmez. [GitHub sürüm dosyaları](https://docs.github.com/en/rest/releases/assets)

Mevcut panelde güncelleme yapmadan sayıları görmek için [tek dosyalık sayacı](https://github.com/KemalATAY/teamspeak3-server-panel/raw/refs/heads/main/docs/downloads.html) indirip tarayıcıda aç. Yalnızca GitHub’ın herkese açık API’sinden okur.

## Hangi bilgiler paylaşılır?

Yeni kurulumda paylaşım kapalıdır. Bir kayıt hizmeti tanımlandıktan sonra yerel yönetici, hedef HTTPS adresini panelde görür ve isterse paylaşımı açar. Panel rastgele bir kurulum anahtarı oluşturur ve yaklaşık günde bir kez sürümünü bildirir. Ayrı bir alana isteğe bağlı olarak herkese açık TS3 **ses** adresi ve portu girilebilir. Varsayılan alan boştur. Üyeler, isimler, Query parolası ve yönetim paneli adresi bu bildirime eklenmez.

Kayıt hizmeti anahtarın tek yönlü özetini, sürümü, varsa ses adresini ve son bildirim zamanını saklar. Son yedi günde bildirenler etkin sayılır. 90 günü geçen kayıtlar hizmet kullanılırken silinir. Paylaşımı kapatınca yeni bildirimler durur ve silme isteği gönderilir. Hizmete ulaşılamazsa panel silmeyi tekrar dener. Veritabanı kopyalanmış iki kurulum aynı kaydı kullanabilir. Bu değerler kendi isteğiyle bildirim yapan kurulumların sayısıdır.

## İsteğe bağlı kayıt hizmetini kurma

Bu iş için ayrı bir Ubuntu sunucusu ve ayrı bir HTTPS adı kullan. Pakette önceden tanımlı bir kayıt adresi yoktur. Genel depoyu bu makineye kopyalayıp sanal ortamı oluştur. Okuma anahtarını gizli tut. İlk denemede hizmet terminalde çalışır.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
umask 077
openssl rand -hex 32 > registry-reader.key
REGISTRY_READ_TOKEN="$(cat registry-reader.key)" PYTHONPATH="$PWD" .venv/bin/python tools/registry.py
```

Sürekli kullanım için aynı programı işletim sisteminin servis yöneticisiyle çalıştır. `PYTHONPATH` depo klasörü, `REGISTRY_DATA` yazılabilir özel veri klasörü olmalı. Hizmet `127.0.0.1:8077` üzerinde dinler. HTTPS ters vekilinde yalnızca `/v1/report` ve `/v1/summary` yollarını bu adrese yönlendir. İstek sınırını ve vekilin erişim kayıtlarını ayrıca ayarla. Her kurulum yalnız kendi anahtarıyla bildirim yapar. Özet ekranı ayrı okuma anahtarını ister.

Katılmak isteyen kurulumun sunucu ayarlarında `usage_registry` değerini kayıt hizmetinin HTTPS adresine ayarla ve paneli yeniden başlat. Yönetici artık menüden katılabilir, ses adresini boş bırakabilir veya kaydını geri çekebilir. `usage_reader_token` **yalnızca kayıtları görecek özel yönetici paneline** eklenir. Özel anahtarlar sürüm paketinin dışında durur. Sadece GitHub indirmelerini görmek için kurulum paylaşımını açman gerekmez.

Bildirim hizmeti başka bir kurulumu yönetme veya uzaktan komut çalıştırma erişimi sağlamaz.
