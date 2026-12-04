# AKA TeamSpeak 3 Sunucu Paneli

[Türkçe](README.tr.md) · [English — Advanced TeamSpeak 3 Server Panel](README.md)

Kendi sunucuna kurabileceğin bir TS3 yönetim paneli. Klan üyelerini girişte odalarına yönlendir, müzik ve radyo botlarını yönet, misafirlere kişisel oda aç ve seçtiğin kişileri banner veya sesli anonsla karşıla. Web paneli, ServerQuery botu ve isteğe bağlı ses motoru birlikte çalışır. Ses motorunu kurmadan oda, saat ve destek özelliklerini kullanabilirsin.

[Ubuntu kurulum rehberi](docs/KURULUM.md) · [Panel kullanım kılavuzu](docs/KILAVUZ.md) · [İstatistiklerin işleyişi](docs/ISTATISTIK.md) · [Sürümler ve indirmeler](https://github.com/KemalATAY/teamspeak3-server-panel/releases) · [Kurulumsuz indirme sayacı](https://github.com/KemalATAY/teamspeak3-server-panel/raw/refs/heads/main/docs/downloads.html)

[![Örnek sunucuda Türkçe panel, klan yönlendirmeleri ve destek sırası](docs/screenshots/dashboard-tr.png)](docs/screenshots/dashboard-tr.png)

## Neler yapabilirsin?

| Özellik | Panelde ne işe yarar? |
| --- | --- |
| Müzik ve radyo botları | Farklı odalara ayrı botlar koy. Şarkı adı, YouTube bağlantısı veya doğrudan radyo yayını oynat. Sıraya ekle, duraklat, geç, tekrarla ve sesi ayarla. Türkiye radyo dizini ve özel mesajdan 12 istasyonluk hızlı seçim bulunur. Kopan radyo yayını yeniden denenir. |
| Bot bağlantısı ve yeniden giriş | Botların bağlanacağı gerçek TS3 ses adresini, UDP portunu ve gerekiyorsa sunucu parolasını gir. Botun kendi kimliğiyle sunucuda görünüp görünmediğini, son hatayı ve tekrar deneme zamanını izle. İstersen hemen yeniden dene. |
| TTS ve metin seslendirme | Dinleyiciyi isimle bul veya UID gir. Bot o kişinin odasına gelir, metni seçtiğin hız ve sesle okur, sonra önceki odasına döner. İngilizce ve Türkçe ses seçenekleri bulunur. |
| Karşılama botu | Yeni giriş yapan üyeye önceki girişini, ziyaret sayısını, gruplarını ve klan odasını özel mesajla anlat. Ayrı sesli karşılama kuralıyla seçilen UID’leri odalarında karşıla. |
| Ana banner ve kişiye özel giriş | PNG, JPG, WebP veya hareketli GIF yükle. Seçilen kişi sunucuya bağlanınca bannerı herkese göster. Süreyi kendin belirle (varsayılan 20 saniye). Bağlı AKA botlarına anons okutabilir, seçtiğin çevrimiçi kişilere poke gönderebilirsin. Süre bitince ana banner geri gelir. |
| Saat botu ve sayaç | Dört satırlı saat, tarih ve çevrimiçi sayısı altı bilgi odasında gösterilir. Müzik botlarını UID ile sayımdan çıkar. Panelden çevrimiçi rekorunu gör. Zamanlamalar Türkiye saatine göredir. |
| Klan ve misafir yönlendirme | Grup, öncelik ve hedef odayı eşleştir. Üye girdiğinde kendi odasına gider. Dolu oda için alternatif tanımla. Misafir odasında süresi dolanı aynı klanın uygun oyun odasına taşı. |
| Klan tagları ve oda şablonları | Tanımlanan klanlardan ikinci bir tag verilirse geri al. Denetim kaydından veren kişi bulunursa bildir. Kendi örnek odalarını seçerek klan başlığı, Misafir, Özel, Game Room, Game Room 2 ve Müzik düzenini, tagı ve yönlendirmeyi birlikte oluştur. Silmeden önce etkilenen odaları gör. |
| Kişisel ve geçici kullanım amaçlı odalar | Oluşturma lobisine giren veya yardım botuna yazan üyeye oda aç. Oda sahibi adını, şifresini ve kişi sınırını değiştirebilir. Son kişi çıkınca belirlediğin süre sonunda panel odayı temizler. |
| AFK ve geri dönüş | Away veya hoparlör kapalı durumunu izle. İstisna grupları, bekleme süresi ve dönüş odası seç. Üyeye taşıma nedenini mesaj veya poke ile bildir. |
| Destek sırası ve yardım botu | Bekleme odasını sıraya çevir, mesai saatleri içinde yetkililere bildir ve sıradakini görüşmeye al. Görünür yardım botu özel mesajla komut alır, görüşmeye katılıp geri dönebilir. |
| Bot çağırma | İzin verilen kişi botu kendi odasına çağırabilir veya geri gönderebilir. Çağrıldığı oda boşalınca bot evine döner. Müzik kontrol izinleri her bot için ayrı seçilebilir. |
| Duyurular ve toplu işlemler | Belirlenen aralıkta veya her gün belirli saatte sunucuya ya da gruba mesaj gönder. Toplu dürtme ve klan taşımasında önce alıcıları gör. Sonucu işlem geçmişinden izle. |
| Sunucu sahibi ekranı | İşlemci, RAM, disk, yük, bağlı botlar ve son işlemler aynı panelde. Açık, koyu veya sistem teması seç. Panel şifresini değiştirince eski oturumlar kapanır. |
| Yedekleme ve güncelleme | Modül ayarlarını JSON olarak dışa aktar. TS3 SQLite verisini ve dosyalarını yedekle, doğrulanmış arşivden geri yükle. Panel güncellemeleri için geri dönüş ve isteğe bağlı olarak kendi imza anahtarını kullanma desteği bulunur. |
| Topluluk istatistikleri | GitHub sürüm ZIP’lerinin indirme sayısını gör. Kurulum sahibi ayrı kayıt hizmetine katılmayı ve isterse herkese açık ses adresini paylaşmayı seçer. Yetkili okuyucu son yedi günde görülen kurulumları görüntüler. |

## İlk kurulum

Ubuntu 24.04 üzerinde çalışan bir TS3 sunucusu, yerel RAW ServerQuery erişimi ve yönetici Query hesabı gerekir. Yönetici şifresini kurulum sırasında kendi terminaline girersin. Panel çalışma sırasında kendine ait bir Query hesabı kullanır.

```bash
git clone https://github.com/KemalATAY/teamspeak3-server-panel.git
cd teamspeak3-server-panel
sudo bash install.sh tr
```

Kendi bilgisayarında ikinci bir terminal aç. Aşağıdaki örnekteki kullanıcı ve adresi **kendi Ubuntu sunucunun** SSH bilgileriyle değiştir. Paneli kullanırken bu terminal açık kalsın.

```bash
ssh -N -L 8098:127.0.0.1:8098 kendi-kullanicin@kendi-sunucun
```

Tarayıcıda `http://127.0.0.1:8098` adresini aç. Ses botlarını açmadan önce **Bot bağlantısı** ekranına TS3’ün ses adresini yaz. Bannerın üyelerde görünmesi için görsel adresinin onların bilgisayarından HTTPS üzerinden açılabilmesi gerekir. Ses motoru, izinler, servis yönetimi ve HTTPS örneği [kurulum rehberinde](docs/KURULUM.md).

## Panelden görüntüler

[12 ekran görüntüsünün tamamını aç](docs/GALLERY.md) · [Türkçe çevrimdışı demoyu indir](https://github.com/KemalATAY/teamspeak3-server-panel/releases/latest/download/demo-tr.html). Her küçük görsele tıklayıp tam boy açabilirsin.

| | |
| --- | --- |
| [![Türkçe bot bağlantı ekranı](docs/screenshots/thumb-connection-tr.png)](docs/screenshots/connection-tr.png) | [![İngilizce müzik botları ekranı](docs/screenshots/thumb-music-en.png)](docs/screenshots/music-en.png) |
| **Bot bağlantısı** · Ses adresi, UDP portu ve bot durumları. | **Music bots** · Oda, grup izinleri ve çalma sırası. |
| [![Kişiye özel giriş bannerı yönetimi](docs/screenshots/thumb-banner-en.png)](docs/screenshots/banner-en.png) | [![İngilizce genel bakış](docs/screenshots/thumb-dashboard-en.png)](docs/screenshots/dashboard-en.png) |
| **Server banner** · Ana görsel ve kişiye özel karşılamalar. | **Overview** · Panelin İngilizce görünümü. |

Görüntülerdeki kişiler, gruplar ve odalar örnek veridir. [Çevrimdışı demoyu](docs/KILAVUZ.md#çevrimdışı-demo) kendi bilgisayarında da açabilirsin.

## Nasıl çalışır?

Web paneli oturum açan sunucu sahibinden istek alır. Arka plandaki bot, TeamSpeak olayları ve oda işlemleri için yerel ServerQuery kullanır. İsteğe bağlı ses motoru sunucuya ayrı TeamSpeak istemcileriyle katılır. Ayarlar ve işlem geçmişi sürüm klasörünün dışındaki SQLite veritabanında saklanır.

Ses motoru [TS3AudioBot](https://github.com/Splamy/TS3AudioBot) uyarlamasıdır. Kaynak, sürüm bilgisi, yapılan değişiklikler ve lisans [audio klasöründedir](audio/CHANGES.txt).

## Destek

Kurulum soruları veya hata bildirimleri için [GitHub’da konu aç](https://github.com/KemalATAY/teamspeak3-server-panel/issues) veya [kemalatay1@gmail.com](mailto:kemalatay1@gmail.com) adresine yaz. Sürümü, dili, hangi menüde olduğunu ve gördüğün hatayı eklersen sorunu takip etmek kolaylaşır. Güvenlik bildirimleri için [özel iletişim yolunu](SECURITY.md) kullan.

