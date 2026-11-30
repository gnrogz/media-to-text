# media-to-text (Türkçe)

*[English README](README.md). Local, browser-based audio/video to text. Drop in a recording or video, get a transcript, plus an optional timeline of scene frames and on-screen text (OCR). Everything runs on your own machine using [OpenAI Whisper](https://github.com/openai/whisper); no files are uploaded anywhere. Set up and run with `start.command` (macOS). The interface is in Turkish. MIT licensed.*

---

# Medyadan metne

Ses veya video dosyasını (WhatsApp ses kaydı, mp4, mov, m4a, mp3, wav...) Türkçe yazıya çeviren, tarayıcıda açılan basit bir program. Video için sahne değişimlerinden kare çıkarıp ekrandaki yazıları da okuyabilir.
Her şey bu bilgisayarda çalışır; dosyalar internete gönderilmez.

## İlk kurulum (bir kez)

1. Klasörü Masaüstüne koy (örnek: `~/Desktop/media-to-text`).
2. Terminal'i aç ve şunu yapıştırıp Enter'a bas:
   ```
   cd ~/Desktop/media-to-text && chmod +x start.command && xattr -dr com.apple.quarantine .
   ```
3. `start.command` dosyasına çift tıkla. Tarayıcıda program açılır.
   (Mac "doğrulanamadı" derse: dosyaya sağ tık > Aç.)
4. Sayfada **1. Gereklilikler** bölümü eksikleri gösterir. **Eksikleri yükle** düğmesine bas ve bekle.
   - Homebrew yoksa sayfa, Terminal'e yapıştırılacak tek bir komut verir.
   - Whisper için yaklaşık 1-2 GB indirilir; birkaç dakika sürer.
   - Ekrandaki yazıyı okumak için Tesseract (isteğe bağlı) de kurulur; yalnızca video analizi içindir.

## Kullanım

1. `start.command` dosyasına çift tıkla.
2. Kayıt dosyasını kutuya sürükle ya da tıklayıp seç. Dosya yüklenince ses grafiği görünür.
3. Kaliteyi seç, **Metne çevir** düğmesine bas.
4. Bitince metni sayfadan kopyala ya da `.txt` / `.srt` olarak indir.
   **Özet istemini kopyala** düğmesi, özet ve görev listesi için hazır bir istemi metinle birlikte panoya alır; Claude'a yapıştırman yeter.
   Çıktılar program klasöründeki `outputs` dizininde de durur.
   Video eklediysen **Görüntüyü de analiz et** seçeneği çıkar. Açıksa `<ad>.visual.md` dosyası üretilir: her sahne için kare, ekrandaki yazı ve o sırada konuşulanlar.
5. İşin bitince sayfanın altındaki **Programı kapat** düğmesine bas.

İlk çeviride seçilen model bir kez indirilir (small ~0,5 GB, medium ~1,5 GB, turbo ~1,6 GB, large ~3 GB).

## Notlar

- **Süre:** Mac'te işlem işlemciyle yapılır. 1 saatlik kayıt medium ile kabaca 20-60 dakika, large ile birkaç saat sürebilir.
  Çeviri sürerken Mac'i uyutma ve Terminal penceresini kapatma (program uykuyu kendisi engellemeye çalışır).
- **Bozuk satırlar:** Kayıtta sessiz ya da net olmayan yerler varsa Whisper "Altyazı M.K." gibi satırlar uydurabilir ya da aynı kelimeyi tekrarlayabilir.
  "Tekrarlayan satırları temizle" seçeneği bunları siler; temizlenmemiş metin `.raw.txt` olarak ayrıca saklanır.
  Ses grafiğinde kaydın büyük kısmı sessizse sayfa seni uyarır.
- **Sorun olursa:** Terminal penceresindeki yazılara ve sayfadaki "Teknik ayrıntı" bölümüne bak.

## Klasör yapısı

- `app.py`: program (yalnızca Python'un kendi kütüphaneleri)
- `web/index.html`: arayüz
- `.venv/`: kurulumdan sonra oluşan Whisper ortamı
- `outputs/`: metinler

## Yol haritası

- **Faz 1 (bu sürüm):** Gereklilik kontrolü ve tek tıkla kurulum, dosya yükleme, Whisper ile Türkçe çeviri, ses grafiği, tekrar temizleme, `.txt` / `.srt` çıktı, geçmiş.
- **Faz 2a (bu sürüm):** "Özet istemini kopyala" düğmesi.
- **Faz 3a (bu sürüm):** Video desteği: sahne kareleri, ekran yazısı (OCR) ve konuşma zaman çizelgesi.
- **Faz 3b (planlı, isteğe bağlı):** Karelerin görüntü modeliyle betimlenmesi (yerel model ya da API).
- **Faz 2b (planlı):** Uygulama içinde özet ve görev çıkarma; model seçeneği (Claude API ya da yerel model) henüz belirlenmedi.

## Gizlilik

`outputs/` ve `uploads/` klasörlerinin içeriği `.gitignore` ile repo dışında tutulur; çıkan metinler ve yüklediğin kayıtlar GitHub'a yüklenmez.

## Lisans

MIT. Ayrıntılar için `LICENSE` dosyasına bak.
