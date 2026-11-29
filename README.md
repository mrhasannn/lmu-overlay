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
