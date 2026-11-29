# LMU Hybrid Overlay

Le Mans Ultimate için Python + PySide6 ile yazılmış küçük overlay.
Widget'lar: **Relative**, **Fuel/Energy**, **Tyres**, **Inputs**.

## Çalıştırma (Windows)
1. LMU: Settings > Gameplay > **Enable Plugins** açık olsun (açtıysan oyunu yeniden başlat). Oyun **borderless/windowed** modda olmalı.
2. `pip install -r requirements.txt`
3. `python lmu_hybrid.py` (oyun açıkken) veya `python lmu_hybrid.py --demo` (sahte veriyle yerleşim denemek için)

Overlay'ler yalnızca oyun pistteyken görünür. Sistem tepsisindeki sarı ikona sağ tık:
- **Edit mode**: sürükle = taşı, fare tekerleği = boyutlandır. Kapatınca konumlar `~/.lmu_hybrid.json` dosyasına kaydedilir.
- "Show ..." ile widget'ları aç/kapat.

## Notlar
- Veri, oyunun kendi `LMU_Data` shared memory'sinden okunur (`lmu_reader/`, MIT, pyLMUSharedMemory; lisansı klasörde).
- Overlay'ler oyuna enjekte edilmez, ayrı şeffaf pencerelerdir.
- Relative'teki gap, pist üzerindeki mesafe ve senin tur temposundan hesaplanan **tahmindir**.
- Yakıt ortalaması son 5 temiz turdan (pit'siz) hesaplanır. Virtual energy sadece oyun değer veriyorsa görünür.
- Lastik sıcaklık renkleri genel eşiklerdir (<70 mavi, <110 yeşil, üstü turuncu), lastik bileşimine göre ayarlanmadı.
- Bu kod gerçek oyunla **test edilmedi**: yapı alanları ve çizimler sahte veriyle doğrulandı. İlk denemede sorun çıkarsa hata mesajını yapıştır.
- Kendi kodum MIT lisanslıdır; Mulsanne, Apex ve NeoPedal'den kod kopyalanmadı, sadece özellik fikirleri alındı.

## Python'suz (exe) kullanım
- **Kendi PC'nde:** `build.bat` dosyasına çift tıkla (Python sadece bu adım için bir kez gerekir). Sonuç: `dist\LMUHybrid.exe`, Python istemez.
- **Hiç Python kurmadan:** klasörü bir GitHub reposuna yükle, *Actions → Build exe → Run workflow* de, bitince `LMUHybrid-windows` dosyasını indir.
- exe imzasız olduğu için Windows SmartScreen uyarı verebilir (More info → Run anyway). Tek dosya olduğu için ilk açılış birkaç saniye sürebilir.

> **Onemli:** exe'yi uretirken `lmu_reader` klasoru `lmu_hybrid.py` ile ayni yerde olmali (zip'in tamamini cikar). Yalniz `lmu_hybrid.py`'yi kopyalarsan exe "No module named 'lmu_reader'" hatasi verir.


## Corner Coach ve Apex esintili geliştirmeler

Mevcut Python/PySide6 mimarisi korunarak aşağıdaki özellikler eklendi:

- **Corner Coach:** Temiz turlarda hız, fren, gaz ve direksiyon verisini pist mesafesine göre kaydeder. Aynı araç/pist kombinasyonunda en hızlı temiz turu referans alır. Sonraki turlarda yaklaşan virajı, frenleme veya turn-in noktasına mesafeyi, o noktadaki hedef hızı, apex hızını, anlık hız farkını ve referans tura göre canlı tur zamanı farkını gösterir. Fren kullanmadan dönülen lift/coast virajlarını da direksiyon hareketinden öğrenebilir.
- **Track Map:** LMU scoring verisindeki araç dünya koordinatlarından pist haritasını öğrenir, yerel diske kaydeder ve araçları harita üzerinde gösterir. Öğrenilmiş viraj numaraları haritaya işaretlenir.
- **Standings:** LMU sıralamasını çok sınıflı renk işaretleriyle ve oyuncunun etrafındaki pozisyonları gösterecek şekilde sunar.
- **In-Car Settings:** TC, TC Cut, ABS, arka fren dağılımı ve motor haritasını gösterir; değişen değerleri kısa süre vurgular.
- **Inputs:** Gaz/fren/direksiyon geçmişi, ABS aktivitesi ve basit yüksek devir vites uyarısı içerir.
- **Görünüm ayarları:** Sistem tepsisinden her overlay'in ön plan ve arka plan opaklığı ayrı ayrı ayarlanabilir. Tüm overlay'ler taşınabilir, boyutlandırılabilir ve kapatılabilir.

Viraj profilleri `~/.lmu_hybrid/corners/`, pist haritaları `~/.lmu_hybrid/maps/` altında saklanır. Profil, LMU'nun bildirdiği araç adı ile pist adı/uzunluğuna göre ayrılır. Virajlar öğrenildikleri sıraya göre T1, T2 şeklinde numaralanır; bunlar resmi pist isimleri değildir. Frenleme/turn-in noktası, öğrenilmiş referans turdan gelen kişisel bir referanstır ve garanti edilen optimum değildir. Lastik durumu, yağmur, yakıt yükü, ayar değişikliği ve trafik gerçek fren mesafesini değiştirebilir; önerileri pistte doğrulayın.

İlk temiz turdan önce Corner Coach tahmini hız veya fren noktası üretmez. Profil oluşturulduktan sonra aynı araç/pist kombinasyonunda referans kullanılabilir. `python lmu_hybrid.py --demo` komutuyla yeni arayüzler sentetik veriyle denenebilir; demo gerçek frenleme verisi veya gerçek pist referansı değildir.

Bu sürüm Apex Overlays'in özellik davranışlarından esinlenerek mevcut uygulamanın mimarisinde yeniden uygulanmıştır; Apex'in Rust/Tauri arayüzü, fontları, logoları veya topluluk pist/veri dosyaları kopyalanmamıştır. OBS browser-source sunucusu, canlı hava durumu/forecast, resmi viraj adları ve çoklu overlay kopyaları bu sürümde bulunmaz.

## Testler

Telemetri öğrenme motorlarının PySide6 gerektirmeyen birim testleri:

```sh
python -m unittest discover -s tests -v
```

Arayüzü gerçek LMU ile doğrulamak için Windows'ta PySide6 ve çalışan oyun gerekir. Bu paket ortamında GUI/oyun entegrasyonu çalıştırılmadı.
