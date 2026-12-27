# Privacy

[Türkçe](#gizlilik)

Hoolo has no server of its own and does not track how you use it. Conversations, notes, memory, alarms
and settings are kept in one folder on your computer (`%APPDATA%\hoolo`). Keys and account
permissions are kept in Windows Credential Manager.

## What leaves your computer

| When | To | What |
|---|---|---|
| You use Gemini for chat, live conversations or dictation | Google | Your messages, the files you add, your voice while the microphone is on, saved facts that fit the question and the results of tools |
| Hoolo looks at the screen for you (asks every time) | Google | One picture of the screen |
| You show your screen during a live conversation | Google | A picture whenever the screen changes, at most one a second, until you stop it or the conversation ends |
| Hoolo uses a program for you (off at first, asks for every task) | Google | A picture of that program's window at every step, and the task |
| You record a meeting or lecture | Google, unless you use offline speech recognition | The sound in parts of about two minutes; afterwards the text for the summary, to the AI you chose |
| You ask about a word or selected text in another program | Google, if you use Gemini | The word or selection, its sentence, and the name of the program and window; no picture |
| You ask for the weather, or open the home page after choosing a city | wttr.in | The city or its coordinates |
| You ask for news | Hacker News RSS, OpenAI and Google blogs | The topic |
| You connect Spotify, Google Calendar or Gmail | Spotify, Google | What the request needs; Gmail is read-only |
| You download offline speech recognition | alphacephei.com | Nothing but the download itself |
| Hoolo looks for a new version (only if you turn it on, or ask for it) | GitHub | Nothing but the request itself |

With Ollama, offline speech recognition and Windows voices, conversations never leave the computer.
Google's own terms apply to Gemini; with a free key, Google may use what you send to improve its products.

## What you control

- Hoolo asks before it changes, deletes or sends something, and before it takes a picture of the screen or reads the clipboard or your mail.
- Under **Settings > Privacy and memory** you list programs and pages Hoolo must not look at. Their text is not read, and they are black in the live screen. Common password managers are on the list from the start; add your bank yourself.
- Listening for a finger snap or your call is off at first. While it is on, the microphone is open all the time. The sound is only checked on your computer, and never saved or sent. Your call is remembered as numbers, not as a recording.
- A recording only starts after you confirm that everyone agrees. A red sign is visible until it ends, and the sound is never saved.
- When Hoolo uses a program for you, it never types passwords or card details and never pays. It asks again before it sends, deletes or saves. Press Esc or move the mouse to stop it.
- Temporary conversations are never saved.
- The clipboard history is off at first, lives only in memory, and skips what password managers mark as private.
- Text recognition from the screen happens on your computer.
- In **Settings > My data** you can back up, restore or delete everything. Keys are not part of a backup.
- Removing Hoolo leaves your data in place, so delete it there first if you want it gone.

---

# Gizlilik

Hoolo'nun kendi sunucusu yoktur ve kullanımını izlemez. Sohbetler, notlar, hafıza, alarmlar ve ayarlar
bilgisayarında tek bir klasörde durur (`%APPDATA%\hoolo`). Anahtarlar ve hesap izinleri
Windows Kimlik Bilgisi Yöneticisi'nde saklanır.

## Bilgisayarından neler çıkar

| Ne zaman | Nereye | Ne |
|---|---|---|
| Sohbet, canlı konuşma veya dikte için Gemini kullandığında | Google | Mesajların, eklediğin dosyalar, mikrofon açıkken sesin, soruyla ilgili hafıza kayıtları ve araç sonuçları |
| Hoolo senin için ekrana baktığında (her seferinde sorar) | Google | Ekranın tek bir görüntüsü |
| Canlı konuşmada ekranını gösterdiğinde | Google | Ekran değiştikçe, saniyede en fazla bir görüntü; sen durdurana veya konuşma bitene kadar |
| Hoolo bir programı senin yerine kullandığında (başta kapalı, her iş için sorar) | Google | Her adımda o programın penceresinin görüntüsü ve yapılacak iş |
| Toplantı veya ders kaydettiğinde | İnternetsiz ses tanıma kullanmıyorsan Google | Yaklaşık iki dakikalık parçalar halinde ses; sonra özet için metin, seçtiğin yapay zekâya |
| Başka bir programdaki kelimeyi veya seçili yazıyı sorduğunda | Gemini kullanıyorsan Google | Kelime veya seçili yazı, geçtiği cümle, programın ve pencerenin adı; resim gitmez |
| Hava durumunu sorduğunda veya şehir seçtikten sonra ana ekranı açtığında | wttr.in | Şehir veya şehrin koordinatları |
| Haber istediğinde | Hacker News RSS, OpenAI ve Google blogları | Konu |
| Spotify, Google Takvim veya Gmail bağladığında | Spotify, Google | İsteğin gerektirdiği kadarı; Gmail yalnızca okunur |
| İnternetsiz ses tanımayı indirdiğinde | alphacephei.com | Yalnızca indirme isteği |
| Hoolo yeni sürüme baktığında (yalnızca sen açarsan ya da istersen) | GitHub | Yalnızca istek |

Ollama, internetsiz ses tanıma ve Windows sesleriyle sohbetler bilgisayarından hiç çıkmaz. Gemini için
Google'ın kendi koşulları geçerlidir; ücretsiz anahtarda Google gönderdiklerini ürünlerini geliştirmek
için kullanabilir.

## Kontrol sende

- Hoolo bir şeyi değiştirmeden, silmeden, göndermeden, ekranın resmini çekmeden ve panoyu ya da postanı okumadan önce sorar.
- **Ayarlar > Gizlilik ve hafıza** bölümünde Hoolo'nun bakmayacağı programları ve sayfaları yazarsın. Yazıları okunmaz, canlı ekranda siyah görünürler. Yaygın parola yöneticileri baştan listededir; bankanı sen ekle.
- Parmak şıklatmayı ve seslenmeni dinleme başta kapalıdır. Açıkken mikrofon sürekli açık kalır. Ses yalnızca bilgisayarında incelenir, kaydedilmez ve gönderilmez. Öğrettiğin söz ses olarak değil, sayılar olarak saklanır.
- Kayıt, ancak herkesin izni olduğunu onaylayınca başlar. Bitene kadar kırmızı bir işaret görünür, ses hiç saklanmaz.
- Hoolo bir programı senin yerine kullanırken parola ve kart bilgisi yazmaz, ödeme yapmaz. Göndermeden, silmeden ve kaydetmeden önce yeniden sorar. Durdurmak için Esc'e bas ya da fareyi oynat.
- Geçici sohbetler hiç kaydedilmez.
- Pano geçmişi başta kapalıdır, yalnızca bellekte durur ve parola yöneticilerinin gizli işaretlediklerini almaz.
- Ekrandaki yazı bilgisayarında tanınır.
- **Ayarlar > Verilerim** bölümünde her şeyi yedekleyebilir, geri yükleyebilir veya silebilirsin. Anahtarlar yedeğe girmez.
- Hoolo'yu kaldırmak verilerini silmez; silmek istersen önce bu bölümü kullan.
