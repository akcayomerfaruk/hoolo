"""User-visible backend texts in every interface language.

Tool results are written for the language model, which answers in the user's own
language. Only texts that reach the interface directly belong in this catalog.
"""

from __future__ import annotations

from typing import Literal, get_args

Language = Literal["tr", "en"]
LANGUAGES: tuple[str, ...] = get_args(Language)
DEFAULT_LANGUAGE: Language = "tr"

_CATALOG: dict[str, tuple[str, str]] = {
    # key: (Turkish, English)
    "request.invalid": ("İstek geçersiz.", "The request is not valid."),
    "request.failed": (
        "İşlem beklenmeyen bir nedenle tamamlanamadı. Ayrıntılar teknik günlükte.",
        "Something unexpected went wrong. The technical log has the details.",
    ),
    "memory.not_found": ("Hafıza kaydı bulunamadı.", "That memory was not found."),
    "automation.not_found": ("Otomasyon bulunamadı.", "That automation was not found."),
    "note.not_found": ("Not bulunamadı.", "That note was not found."),
    "screen.denied": (
        "Ekranı okuma kapalı. Ayarlar › Gizlilik bölümünden açabilirsin.",
        "Reading the screen is off. You can turn it on in Settings › Privacy.",
    ),
    "word.not_found": ("Kelime bulunamadı.", "That word was not found."),
    "word.nothing_to_export": ("Dışa aktarılacak kelime yok.", "There are no words to export."),
    "job.not_found": ("Planlanmış iş bulunamadı.", "That scheduled item was not found."),
    "job.not_cancellable": ("İptal edilebilir iş bulunamadı.", "There is nothing to cancel."),
    "clock.timeout": ("Alarmlar zamanında okunamadı.", "The alarms could not be read in time."),
    "clock.failed": ("Alarmlar okunamadı.", "The alarms could not be read."),
    "long_task.not_found": ("Uzun görev bulunamadı.", "That task was not found."),
    "long_task.not_cancellable": (
        "İptal edilebilir uzun görev bulunamadı.",
        "There is no running task to cancel.",
    ),
    "long_task.question_gone": (
        "Bu soru artık yanıt beklemiyor.",
        "This question is no longer waiting for an answer.",
    ),
    "live.unknown_tool": ("Bilinmeyen araç.", "Unknown tool."),
    "live.tool_failed": (
        "Hata: Araç beklenmeyen bir nedenle çalıştırılamadı.",
        "Error: The tool could not run for an unexpected reason.",
    ),
    "conversation.not_found": ("Sohbet bulunamadı.", "That conversation was not found."),
    "conversation.active": (
        "Açık olan sohbet silinemez. Önce yeni bir sohbet başlat.",
        "The open conversation cannot be deleted. Start a new one first.",
    ),
    "conversation.resume_failed": (
        "Bu sohbete devam edilemedi. Şu anki sohbetin korunuyor.",
        "This conversation could not be continued. Your current one is safe.",
    ),
    "conversation.start_failed": (
        "Yeni sohbet başlatılamadı. Şu anki sohbetin korunuyor.",
        "A new conversation could not be started. Your current one is safe.",
    ),
    "agent.not_ready": (
        "Hoolo henüz hazır değil. Birkaç saniye sonra yeniden dene.",
        "Hoolo is not ready yet. Try again in a few seconds.",
    ),
    "agent.stopped": (
        "Asistan beklenmedik biçimde durdu. Hoolo'yu yeniden başlat.",
        "The assistant stopped unexpectedly. Restart Hoolo.",
    ),
    "agent.voice_reply_not_saved": (
        "Sesli yanıt tercihi kaydedilemedi.",
        "The spoken answers setting could not be saved.",
    ),
    "agent.error": (
        "Mesajın işlenirken beklenmeyen bir hata oluştu. Ayrıntılar teknik günlükte.",
        "Something unexpected happened with your message. The technical log has the details.",
    ),
    "agent.model_changed": ("Kullanılan model: {model}", "Model in use: {model}"),
    "agent.models_saved": ("Gemini model sırası kaydedildi.", "The Gemini model order was saved."),
    "alarm.snooze_no_wake": (
        "Alarm ertelendi, ancak Hoolo kapalıyken çalmayabilir.",
        "The alarm is snoozed, but it may not ring while Hoolo is closed.",
    ),
    "google.failed": (
        "Google hesabı bağlanamadı. İnternet bağlantını kontrol edip yeniden dene.",
        "Could not connect the Google account. Check your internet connection and try again.",
    ),
    "spotify.start_failed": (
        "Spotify bağlantısı başlatılamadı. Ayarları ve internet bağlantını kontrol et.",
        "Could not start the Spotify connection. Check the settings and your internet connection.",
    ),
    "spotify.incomplete": (
        "Spotify bağlantısı tamamlanamadı. Hoolo ayarlarından yeniden deneyebilirsin.",
        "The Spotify connection was not completed. You can try again in Hoolo's settings.",
    ),
    "spotify.denied": (
        "Spotify erişim izni verilmedi. Bu pencereyi kapatabilirsin.",
        "Spotify access was not granted. You can close this window.",
    ),
    "spotify.connected": (
        "Spotify hesabın Hoolo'ya bağlandı. Bu pencereyi kapatabilirsin.",
        "Your Spotify account is connected to Hoolo. You can close this window.",
    ),
    "provider.not_ready": (
        "{provider} şu anda seçime hazır değil.",
        "{provider} is not ready to be selected.",
    ),
    "model.unknown": ("Bilinmeyen Gemini modeli.", "Unknown Gemini model."),
    "approval.expired": (
        "Onay isteği artık beklemede değil.",
        "This approval request is no longer pending.",
    ),
    "tool.not_running": ("Araç artık çalışmıyor.", "The tool is no longer running."),
    # Artificial intelligence
    "ai.not_configured": (
        "Yapay zekâ henüz ayarlanmadı. Ayarlar'dan ücretsiz bir Gemini anahtarı ekle veya Ollama'yı seç.",
        "No AI is set up yet. In Settings you can add a free Gemini key or choose Ollama.",
    ),
    "ai.quota": (
        "Yapay zekâ kullanım kotan doldu. Bir süre sonra yeniden dene ya da yerel modele geç.",
        "Your AI quota is used up. Try again later or switch to a local model.",
    ),
    "ai.unauthorized": (
        "Gemini anahtarı geçersiz ya da bu model için yetkili değil. Ayarlar'dan kontrol et.",
        "The Gemini key is invalid or may not use this model. Check it in Settings.",
    ),
    "ai.model_missing": (
        "Seçili Gemini modeli bulunamadı. Ayarlar'dan başka bir model seç.",
        "The selected Gemini model was not found. Choose another one in Settings.",
    ),
    "ai.unavailable": (
        "Gemini'ye şu anda ulaşılamıyor. Bir süre sonra yeniden dene.",
        "Gemini cannot be reached right now. Try again in a while.",
    ),
    # Speech
    "speech.microphone": (
        "Mikrofona erişilemiyor. Cihazı ve Windows mikrofon iznini kontrol et.",
        "The microphone is not available. Check the device and the Windows microphone permission.",
    ),
    "speech.model_missing": (
        "Çevrimdışı ses tanıma modeli indirilmemiş. Ayarlar'dan indirebilirsin.",
        "The offline speech model is not downloaded. You can download it in Settings.",
    ),
    "speech.model_broken": (
        "Çevrimdışı ses modeli açılamadı. Ayarlar'dan silip yeniden indir.",
        "The offline speech model could not be opened. Delete it in Settings and download it again.",
    ),
    "speech.no_voice": (
        "Bu dil için Windows sesi yüklü değil. Windows dil ayarlarından konuşma paketini ekleyebilirsin.",
        "Windows has no voice for this language. You can add the speech pack in Windows language settings.",
    ),
    "speech.playback": (
        "Yanıt seslendirilemedi. Ses çıkışını kontrol et.",
        "The answer could not be spoken. Check the audio output.",
    ),
    "speech.download_failed": (
        "Model indirilemedi. İnternet bağlantını kontrol edip yeniden dene.",
        "The model could not be downloaded. Check your internet connection and try again.",
    ),
    "speech.download_corrupt": (
        "İndirilen model doğrulanamadı, bu yüzden silindi. Yeniden dene.",
        "The downloaded model could not be verified and was deleted. Try again.",
    ),
    "speech.download_running": ("Bu model zaten indiriliyor.", "This model is already downloading."),
    "ai.local_timeout": (
        "Yerel model zamanında yanıt vermedi. Daha küçük bir model deneyebilirsin.",
        "The local model did not answer in time. You could try a smaller model.",
    ),
    # Provider catalog
    "provider.gemini": ("Gemini", "Gemini"),
    "provider.gemini.about": (
        "Google'ın yapay zekâsı. Kendi ücretsiz anahtarınla çalışır; mesajların Google'a gönderilir.",
        "Google's AI. Works with your own free key; your messages are sent to Google.",
    ),
    "provider.gemini.ready": ("Hazır: {model}", "Ready: {model}"),
    "provider.gemini.no_key": ("Gemini anahtarı eklenmemiş.", "No Gemini key has been added."),
    "provider.ollama": ("Ollama", "Ollama"),
    "provider.ollama.about": (
        "Yapay zekâ bu bilgisayarda çalışır. İnternet gerekmez, hiçbir şey dışarı gönderilmez.",
        "The AI runs on this computer. No internet needed and nothing leaves it.",
    ),
    "provider.ollama.ready": ("Hazır: {model}", "Ready: {model}"),
    "provider.ollama.offline": (
        "Ollama çalışmıyor. Ollama'yı kurup açtığında kullanılabilir.",
        "Ollama is not running. It becomes available once you install and open it.",
    ),
    "provider.ollama.no_model": (
        "Ollama çalışıyor ama '{model}' modeli yüklü değil.",
        "Ollama is running, but the model '{model}' is not installed.",
    ),
    "provider.stt_gemini": ("Gemini ile yazıya çevirme", "Transcription with Gemini"),
    "provider.stt_gemini.about": (
        "En doğru sonuç. Ses kaydın yazıya çevrilmek için Google'a gönderilir.",
        "The most accurate choice. Your recording is sent to Google to be transcribed.",
    ),
    "provider.vosk": ("Çevrimdışı tanıma", "Offline recognition"),
    "provider.vosk.about": (
        "Sesin bilgisayarından çıkmaz. Küçük bir model indirmek gerekir, doğruluğu daha düşüktür.",
        "Your voice never leaves the computer. Needs a small download and is less accurate.",
    ),
    "provider.vosk.ready": ("Model indirildi, hazır.", "The model is downloaded and ready."),
    "provider.vosk.no_model": ("Önce modeli indirmen gerekiyor.", "You need to download the model first."),
    "provider.windows": ("Windows sesi", "Windows voice"),
    "provider.windows.about": (
        "Windows'un kendi sesleri. Ücretsizdir ve internet gerektirmez.",
        "The voices built into Windows. Free and works without internet.",
    ),
    "provider.windows.ready": ("Hazır: {voice}", "Ready: {voice}"),
    "provider.edge_tts": ("Edge sesi", "Edge voice"),
    "provider.edge_tts.about": (
        "Daha doğal bir ses. Resmî olmayan bir bağlantı kullanır, habersiz çalışmayı bırakabilir.",
        "A more natural voice. Uses an unofficial connection that may stop working without notice.",
    ),
    "provider.edge_tts.ready": ("Hazır: {voice}", "Ready: {voice}"),
    "provider.not_installed": ("Bu sürümde bulunmuyor.", "Not included in this version."),
    # Settings
    "settings.key_valid": ("Anahtar çalışıyor.", "The key works."),
    "settings.key_test_failed": (
        "Anahtar denenirken Hoolo'da bir sorun oluştu. Anahtarın kaydedilmedi.",
        "Something went wrong in Hoolo while testing the key. Your key was not saved.",
    ),
    "settings.key_empty": ("Önce bir anahtar yapıştır.", "Paste a key first."),
}

_language: Language = DEFAULT_LANGUAGE


def set_language(language: str) -> Language:
    """Choose the interface language; unknown values fall back to Turkish."""
    global _language
    _language = "en" if language == "en" else "tr"
    return _language


def current_language() -> Language:
    return _language


def register(entries: dict[str, tuple[str, str]]) -> None:
    """Let a feature module keep its texts next to its code."""
    duplicates = entries.keys() & _CATALOG.keys()
    if duplicates:
        raise ValueError(f"Message keys are already registered: {sorted(duplicates)}")
    _CATALOG.update(entries)


def msg(key: str, /, **values: object) -> str:
    turkish, english = _CATALOG[key]
    template = english if _language == "en" else turkish
    return template.format(**values) if values else template


def catalog_keys() -> frozenset[str]:
    return frozenset(_CATALOG)


def text(turkish: str, english: str) -> str:
    """For sentences built from parts, where a catalog key would only get in the way."""
    return english if _language == "en" else turkish
