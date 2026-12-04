# Ubuntu 24.04 üzerinde Türkçe kurulum

[English installation](INSTALL.md) · [Kullanım kılavuzu](KILAVUZ.md)

## Başlamadan önce

Ubuntu makinesine sudo ile girebilmen ve aynı makinedeki TeamSpeak 3 sunucusunu yönetebilmen gerekir. TS3 ses portunu (genellikle UDP 9987), yerel RAW ServerQuery portunu (genellikle TCP 10011) ve yönetici Query hesabını hazırla. RAW Query yerelde kalabilir. Yalnızca ses sunucusu kiraladıysan işletim sistemi erişimini sağlayıcından doğrula. Ses motoru Linux x86-64 için paketlenir.

## Paneli kur ve giriş yap

1. Aşağıdaki komutları Ubuntu sunucunda çalıştır. Son satırdaki `tr` Türkçe, `en` İngilizce kurulumu seçer.
2. Kurulum sorunca Query portunu ve TS3 ses portunu gir. Botları çevrimiçi sayacından çıkarmak istersen UID’lerini yaz. Yönetici Query şifresi terminalde görünmez. Panel bununla kendine ait çalışma hesabını, grubu ve altı bilgi odasını oluşturur.
3. Panel portunu seç ve en az 12 karakterlik yeni bir panel şifresi belirle.
4. **Kendi bilgisayarında** ikinci komut grubuyla SSH bağlantısını aç. Tarayıcıda `http://127.0.0.1:8098` adresine git. Farklı port seçtiysen iki tarafta da onu kullan.

```bash
sudo apt-get update
sudo apt-get install -y git
git clone https://github.com/KemalATAY/teamspeak3-server-panel.git
cd teamspeak3-server-panel
sudo bash install.sh tr
```

```bash
ssh -N -L 8098:127.0.0.1:8098 kendi-kullanicin@kendi-sunucun
```

Sürümler sayfasından Türkçe ZIP’i indirip boş bir klasöre çıkarman da mümkün. O klasörde `sudo bash kur.sh` çalıştır. Kurucu, ayrı bir panelin bulunduğu sunucuda kuruluma devam etmeden durur.

## Müzik, radyo ve seslendirme

Ses motoru, paketteki kaynaktan .NET 10 SDK ile derlenir. Kurucu FFmpeg, Opus ve Python medya araçlarını kurar. Git ile indirdiysen proje klasöründe aşağıdakileri çalıştır. Sürüm ZIP’inde son satır yerine `sudo bash muzik-kur.sh` çalıştırılır.

```bash
sudo apt-get update
sudo apt-get install -y dotnet-sdk-10.0
sudo bash install.sh tr audio
```

İlk derleme NuGet’e, Python bağımlılıkları PyPI’a erişir. Bazı YouTube yayınları için yt-dlp harici JavaScript çalışma ortamı ister. Bu durumda Deno’yu ses servisinin PATH’ine kur. Ubuntu paketlerinin bulunabilirliği etkin paket depolarına bağlıdır. [Microsoft Ubuntu rehberi](https://learn.microsoft.com/en-us/dotnet/core/install/linux-ubuntu-install) · [yt-dlp çalışma ortamı](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

**Bot bağlantısı** ekranına kendi TeamSpeak ses adresini, UDP portunu ve varsa parolayı yaz. **Müzik botları** bölümünde isim, oda ve kontrol edebilecek UID veya grupları seç. Kaydedip modülü aç. Her bot TS3’te bir slot kullanır. Panel bot grubunu otomatik veremezse sunucu yöneticisi doğrulanmış ses botuna özel ses grubunu TeamSpeak’ten verebilir. Botun hem panelde bağlı olduğunu hem odada göründüğünü kontrol edip radyoyu aç.

## Klan, oda ve banner yetkileri

Git kurulumunda bir kez `sudo bash install.sh tr permissions` çalıştır. Sürüm ZIP’inde karşılığı `sudo python3 -B ozellik-yetkileri.py`. [Ek izin listesi](../feature_permissions.json) oda izinlerini düzenleme, klan gruplarını yönetme ve sunucu bannerını değiştirme gibi güçlü yetkiler içerir. Bu yetkiler panelin özel Query hesabına verilir. Panel girişini yalnızca sunucunu yönetmesini istediğin kişiler kullanmalı.

## Bannerın herkeste görünmesi

Panel yerelde dinlerken önüne HTTPS kullanan bir ters vekil koyabilirsin. Örnek Caddy ayarında alan adını kendi DNS adınla, portu kendi panel portunla değiştir.

```caddyfile
panel.example.org {
    @private path /internal/* /health
    respond @private 404
    reverse_proxy 127.0.0.1:8098
}
```

Ana görseli yüklerken panele **herkese açık HTTPS alan adından** gir. TeamSpeak üyeleri bannerı kendi internet bağlantılarından açar. SSH tünelindeyken yüklenen görsel yerel adres alabilir. Alan adına geçtikten sonra **Sunucu bannerı** ekranında görseli yeniden yükle. Yönetim ekranları şifre ister, görsel yolları herkese açıktır. Yalnızca HTTPS kullanacaksan sunucudaki ayar dosyasında `secure_cookie` alanını `true` yapıp paneli yeniden başlat.

## Servisler ve sürüm yönetimi

```bash
systemctl status ts3-panel ts3-panel-updater --no-pager
systemctl status ts3-audio --no-pager
journalctl -u ts3-panel -n 60 --no-pager
journalctl -u ts3-audio -n 60 --no-pager
curl -fsS http://127.0.0.1:8098/health
```

Ses servisi, ses kurulumundan sonra oluşur. Sağlık yanıtında Query ve ses bağlantıları ayrı gösterilir. Git kurulumunu güncellemek için `git pull --ff-only` ardından `sudo bash install.sh tr update` çalıştır. Yetki onarımı `sudo bash install.sh tr repair`, önceki panel sürümüne dönüş `sudo bash install.sh tr rollback` ile yapılır. Güncellemelerde aynı dili seç. Kendi yazdığın mesajlar ve oluşturduğun odaların adları kurulumuna aittir.

| Konum | İçerik |
| --- | --- |
| `/opt/ts3-panel/current` | Etkin sürüm |
| `/etc/ts3-panel/config.json` | Kuruluma özel bağlantı ve giriş bilgileri |
| `/var/lib/ts3-panel/panel.db` | Ayarlar, kimlik önbelleği, sıra ve geçmiş |
| `/var/lib/ts3-audio` | Bot kimlikleri ve oynatma listeleri |
| `/var/backups/ts3-panel` | Güncelleme öncesi geri dönüş yedekleri |
| `/etc/ts3-panel/update-public.pem` | Web güncellemesine güvenilecek isteğe bağlı Ed25519 açık anahtarı |

Web üzerinden imzalı paket uygulamak isteyen sunucu sahibi kendi Ed25519 **açık** anahtarını bu konuma koyar. `python3 tools/build.py --lang tr --panel-only --directory bos-klasor` ile hazırlanan paketteki `manifest.json` baytları çevrimdışı imzalanır. 64 baytlık imza ZIP’in köküne `manifest.sig` adıyla eklenir. Özel imza anahtarı sunucunun dışında tutulur. Sürümler sayfasındaki normal ZIP’ler terminalden kurulum içindir.

Panel ayarlarını ve TS3 dosyalarını ayrı ayrı yedeklemek için [kullanım kılavuzuna](KILAVUZ.md) bak.
