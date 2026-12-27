# Hoolo

Windows için konuşarak ya da yazarak kullandığın kişisel yapay zekâ asistanı. Hoolo soruları yanıtlar,
bilgisayarı yönetir, not ve hatırlatıcı tutar, seçtiğin zamanlarda işleri kendiliğinden yapar.
Sohbetlerin ve notların bilgisayarında kalır.

[English](README.md)

![Ana ekran](docs/screenshots/01-home.png)

## Özellikler

- **Sohbet:** Yaz, dikte et ya da canlı konuş. PDF, Word, metin veya resim bırakıp hakkında soru sor. Geçmiş sohbetlerde ara, dışa aktar ya da hiç kaydedilmeyen geçici bir sohbet aç.
- **Ana ekran:** Hava, yapılacaklar, alarmlar, takvim ve çalan şarkı tek sayfada. Odak süresi başlatınca Hoolo'nun bildirimleri molayı bekler.
- **Hızlı pencere:** `Ctrl+Shift+Space` her programın üstünde küçük bir soru kutusu açar.
- **Köşe simgesi:** Başka programdayken Hoolo ekranda logo, kedi, baykuş, robot ya da kendi resmin olarak kalır. Tıklayıp sor, üstüne dosya bırak ya da `Alt+Shift+Space` ile farenin altındaki kelimeyi sor. İstersen parmak şıklatınca, alkışlayınca veya "Hey Hoolo" deyince konuşma başlar.
- **Seçili yazı:** Herhangi bir programda yazıyı seçip `Ctrl+Shift+Y`'ye bas: çevir, düzelt, kısalt ya da yanıt yazdır.
- **Kelimelerim:** Okurken kelimeleri anlamı, cümlesi ve kaynağıyla kaydet, Excel'e veya Lingua'ya aktar. Tekrar zamanı gelenleri köşedeki karakter kısaca sorar.
- **Toplantı ve ders notu:** Hoolo dinler, konuşulanları nota yazar, sonunda özeti ve yapılacakları çıkarır.
- **Canlı ekran:** Konuşurken Hoolo'ya ekranını göster. Sen başlatana kadar kapalıdır, gizli listendeki pencereler siyah görünür.
- **Otomasyonlar:** Belirli saatte, aralıklarla, bir uygulama açılınca, klasöre dosya gelince, pil azalınca ya da alarm kapatılınca çalışan işler. 14 tür adımdan kendi rutinini kurarsın.
- **Bilgisayar kontrolü:** Ses, parlaklık, medya tuşları, pencereler ve kayıtlı pencere düzenleri, uygulamalar, kilitleme, uyku ve kapatma.
- **Programları senin yerine kullanma:** İzin verirsen bir programda tıklayıp yazarak iş yapar. Başta kapalıdır, her iş için sorar, fareyi oynatınca durur.
- **Dosyalar:** Arama, taşıma, yeniden adlandırma ve klasör düzenleme. Değişiklikler geri alınabilir, silinenler geri dönüşüm kutusuna gider.
- **Ekran ve pano:** Ekrandaki yazıyı görüntüyü hiçbir yere göndermeden kopyalar. İsteğe bağlı pano geçmişi yalnızca bellekte durur.
- **Notlar, yapılacaklar, alarmlar ve hatırlatıcılar.**
- **İnternetsiz kullanım:** Ollama ile bilgisayarında çalışan yapay zekâ, yerel ses tanıma ve Windows sesleri.
- **İsteğe bağlı hesaplar:** Spotify, Google Takvim ve yalnızca okuma izniyle Gmail.
- **Altı tema, Türkçe ve İngilizce arayüz.**

Hoolo bir şeyi değiştirmeden, silmeden ya da göndermeden önce sorar. Parola yazmaz ve ödeme yapmaz.

## Kurulum

Windows 10 veya 11 (64 bit) gerekir.

1. [Sürümler sayfasından](https://github.com/akcayomerfaruk/hoolo/releases) `Hoolo-Setup` dosyasını indirip çalıştır.
2. Kısa kurulumu izle. Yapay zekâ için [Google AI Studio](https://aistudio.google.com/apikey) üzerinden aldığın ücretsiz anahtarı yapıştır ya da [Ollama](https://ollama.com) modeli seç.

`Hoolo-Portable` kurulum gerektirmez. Dosyalar imzalanana kadar Windows "bilinmeyen yayıncı" uyarısı gösterir.

## Gizlilik

Hoolo'nun bir sunucusu yoktur ve kullanımını izlemez. Bilgisayarından neyin ne zaman çıktığını
[PRIVACY.md](PRIVACY.md) anlatır.

## Kaynak koddan çalıştırma

[Python](https://www.python.org/downloads/) 3.12 veya sonrası ile [Node.js](https://nodejs.org) 22.12 veya sonrası gerekir.

```powershell
git clone https://github.com/akcayomerfaruk/hoolo.git
cd hoolo
.\start-hoolo.bat
```

İlk açılış hazırlık yaptığı için birkaç dakika sürer. Bu sürüm verilerini (`.hoolo-dev`) ve
anahtarlarını kurulu Hoolo'dan ayrı tutar. Ayrıntılar (İngilizce):
[mimari](docs/architecture.md), [geliştirme](docs/development.md) ve [testler](docs/testing.md).

## Lisans

[MIT lisansı](LICENSE) ile yayımlanır. Şehir listesi [GeoNames](https://www.geonames.org) kaynaklıdır (CC BY 4.0).
