# Panel kullanım kılavuzu

[English](GUIDE.md) · [Kurulum](KURULUM.md) · [Özelliklerin tümü](../README.tr.md)

## İlk giriş

1. **Genel bakış** ekranında TeamSpeak yönetim bağlantısını kontrol et. Saat ve sayaç için kullanılan altı oda kuruluma aittir. Sahiplik işareti değişmiş bir odanın adı güvenlik için güncellenmez.
2. **Bot bağlantısı** bölümüne üyelerinin bağlandığı gerçek TS3 ses adresini ve UDP portunu gir. Varsa parolayı ekle. Kaydet ve botun TeamSpeak kimliğinin doğrulandığını gör.
3. İstediğin modülün odalarını, UID’lerini ve yetkili gruplarını seçip aç. Görünür ses botu için ses motoru, boş TS3 slotu ve girilebilir bir oda gerekir.
4. Klanlar ve modüller hazır olduğunda **Ayarlar ve yedekler** ekranından bir ayar yedeği indir. Başarısız işlemlerin nedenini **İşlem geçmişi** bölümünde bulabilirsin.

## Menülerin kullanımı

| Menü | Ne seçiyorsun? | Ne oluyor? |
| --- | --- | --- |
| Büyük saat ve sayaçlar | Dört saat satırı, tarih, çevrimiçi sayacı ve hariç bot UID’leri | Türkiye saati ve güncel sayı oda ağacına yazılır |
| Klan yönlendirmeleri | Grup, oda, dolu oda alternatifi ve öncelik | Girişte eşleşme yapılır. Öncelik sayısı küçük olan kazanır |
| AFK ve geri dönüş | Away veya hoparlör durumu, bekleme süresi, oda ve istisnalar | Üye aktif olduğunda önceki odasına döner |
| Kişisel odalar | Oluşturma lobisi, üst kanal, sınır, yetkili gruplar ve boş kalma süresi | Üyeye kendi odası açılır ve sahibi özelden ayar yapabilir |
| Misafir odası süresi | Takip edilecek misafir odaları, süre, hariç oda/gruplar, poke veya mesaj | Süre dolunca aynı klanın uygun oyun odası aranır |
| Tek klan tagı | Klan tanımlarındaki taglar ve ikinci tagı verene bildirim | İkinci tag geri alınır. TS3 kaydında varsa veren kişi bulunur |
| Destek sırası | Bekleme ve görüşme odaları, mesai saatleri, yetkililer ve bildirim aralığı | Yetkili Genel bakış ekranından sıradakini alır |
| Görünür yardım botu ve bot çağırma | İsim, varsayılan oda, erişim ve destek görüşmesine eşlik | Bot TS3’te görünür. Çağrıldığında gelir, gerekince geri döner |
| Duyurular | Belirli aralık veya günlük saat, mesaj ve hedef | Duyuru gönderimi geçmişe işlenir |
| Karşılama mesajı | Giriş geçmişi, gruplar ve kayıtlı oda gibi şablon alanları | Mesaj yalnızca yeni bağlanan kişiye gider |
| Müzik botları | Bot profilleri, oda, kontrol UID/grupları ve ses sınırı | Oynatma, sıra, radyo ve bağlantı durumu yönetilir |
| Türkçe seslendirme | Dinleyici UID’si, bot, ses, hız ve erişim | Bot odaya gelir, metni okur ve geri döner |
| UID ile sesli karşılama | Karşılanacak kişi, bot, mesaj ve tekrar bekleme süresi | Kişi yeniden bağlantı kurduğunda karşılanır |
| Oda yönetimi | Yerel oda şablonları, klan tagı, üst kanal ve sıralama | Tek oda açabilir veya klan bölümünü topluca kurabilirsin |
| Sunucu bannerı | Ana görsel, kişi, karşılama görseli, süre, anons ve poke | Girişte kişiye özel banner gösterilir, sonra ana görsel döner |
| TeamSpeak yedekleri ve Güncellemeler | Otomatik veya anlık yedek, geri yükleme, imzalı paket | İşlemin durumu, sürüm ve geri dönüş seçenekleri izlenir |
| Topluluk istatistikleri | GitHub indirmeleri ve isteğe bağlı kurulum kaydı | Özel okuyucu anahtarı tanımlı panel, son yedi gündeki kayıtları görür |

## TeamSpeak özel mesaj komutları

Komutu ilgili botun **özel mesajına** yaz. İki sürümde de İngilizce `!help`, `!room`, `!support`, `!radio`, `!queue`, `!come`, `!home` ve `!say` karşılıkları çalışır. Müzik ve çağırma izni, kişisel oda oluşturma izninden ayrı ayarlanır.

| Komut | Sonucu |
| --- | --- |
| `!yardim` veya `!yardım` | Yardım komutlarını gösterir |
| `!oda` | Kişisel oda açar veya mevcut odana götürür |
| `!oda ad Toplantı`, `!oda sifre parola`, `!oda sifre -`, `!oda limit 8` | Oda adını, parolayı veya kapasiteyi değiştirir. Tire parolayı kaldırır |
| `!destek` | Destek sırasına katılır |
| `!play şarkı adı` veya `!play https://stream.example.org/live.mp3` | YouTube’da arar veya doğrudan ses yayınını açar |
| `!add şarkı adı`, `!sira`, `!next`, `!pause`, `!stop` | Sıraya ekler, sırayı gösterir, geçer, duraklatıp devam eder veya durdurur |
| `!radyo`, ardından 1–12 arasında bir sayı | Botun güncel hızlı seçim listesinden istasyon açar |
| `!ses 6` | Sohbetteki 1–10 ölçeğinde ses ayarı yapar |
| `!gel` / `!git` | Botu bulunduğun odaya çağırır veya kendi odasına gönderir |
| `!seslendir Merhaba` | İzinli kişinin odasında metni okur |

## Kişiye özel giriş karşılaması

Önce ana bannerı, panele herkese açık HTTPS adresinden girerek kaydet. **Sunucu bannerı → Kişiye özel giriş bannerları → Kişi ekle** yoluyla isim arat veya UID yaz. Görseli ve süreyi seç. İstersen anons metnini gir, ses seç ve poke alacak kişileri ekle. Kaydettikten sonra seçilen TS3 kimliğiyle bağlantıyı kesip tekrar girerek dene. Oda değişimi bu kuralı tetiklemez.

921 × 236 alana yerleştirilen görselin oranı korunur. Üyenin TS3 istemcisinde banner gösterimi açık olmalıdır. Anons, bağlanmış AKA botlarının bulundukları odalarda yapılır. Genel metin seslendirme ayarı ayrıdır. Anons sonrası canlı yayın güncel konumdan devam eder. Kaynağın özelliklerine bağlı olarak çalan parça baştan başlayabilir.

## Yedekler ve sık karşılaşılan sorunlar

**Ayar yedeği** modül tercihlerini, klan yönlendirmelerini ve şablonları içerir. **TeamSpeak yedeği** TS3 SQLite verisini ve dosya deposunu korur. Otomatik yedek yedi günde bir çalışır, tamamlanmış son iki arşivi saklar. Standart kurulumda TeamSpeak servisi çalışma klasöründen algılanır. Farklı yol kullanıyorsan sunucu ayar dosyasında `ts3_data_root` seç ve izin verilen yolu güncellemek için onarım komutunu çalıştır. Geri yükleme sırasında `ts3server.service` kısa süre durur. Sunucu kimliği doğrulanır ve geri alınabilir kopya hazırlanır. Bot kimlikleri ile oynatma listeleri ayrıca `/var/lib/ts3-audio` altında bulunur.

| Belirti | İlk kontrol |
| --- | --- |
| Query bağlı, ses botları görünmüyor | Bot bağlantısındaki ses adresi, UDP portu, parola, slot, güvenlik seviyesi ve hedef oda. Son ses motoru bildirimini oku. |
| Bot odada, ses yok | Oynatma durumu, yayın adresi, ses seviyesi ve odanın konuşma gücü. İstasyonun web sayfası yerine doğrudan ses yayını gerekebilir. |
| Seslendirme odama gelmiyor | Seçilen UID’nin bu TS3 sunucusunda çevrimiçi olduğunu, botun bağlı olduğunu ve UID/grup iznini kontrol et. |
| Bannerı yalnız ben görüyorum | Görsel adresini başka bir üyenin bilgisayarından dene. Herkese açık alan adı ve istemcide açık banner ayarı gereklidir. |
| Taşıma veya klan işlemi reddediliyor | İşlem kaydı, hedef oda ve korunan grup eşiklerini incele. Şablon olarak doğru yerel odaların seçildiğini doğrula. |
| Web güncellemesi paketi kabul etmiyor | Güvenilen açık anahtar, sürüm numarası, imza ve manifesti kontrol et. Normal sürüm ZIP’i terminalden kurulur. |

## Çevrimdışı demo

[Sürümler](https://github.com/KemalATAY/teamspeak3-server-panel/releases) sayfasından `demo-tr.html` veya `demo-en.html` indirip tarayıcıda aç. Örnek panelde kurgu veriler kullanılır. TeamSpeak bağlantısı ve yönetici parolası gerekmez. Kendin üretmek istersen:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/demo.py --lang tr --out demo-tr.html
```

