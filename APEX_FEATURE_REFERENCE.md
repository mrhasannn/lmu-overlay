# Apex Overlays özellik referansı

Yüklenen `ShamzOut2/Apex_Overlays` arşivi özellik ve etkileşim referansı olarak incelendi. `Cargo.toml` workspace manifest'i MIT lisansı beyan ediyor; ancak yüklenen arşivde kök dizinde LICENSE metni bulunmuyordu. Bu nedenle bu ilk uyarlama Apex kaynak dosyalarını, fontlarını, logolarını, pist haritası/topluluk veri dosyalarını veya diğer sanat varlıklarını dağıtmaz.

Bu projede mevcut Python/PySide6 mimarisinde bağımsız olarak uygulanan ve uyarlanan fikirler:

- Viraj giriş/minimum hız tespiti; pist mesafesine bağlı kişisel hız profili ve canlı tur zamanı farkı.
- LMU dünya konumları ve tur mesafesinden kalıcı pist haritası oluşturma; öğrendiğimiz virajları harita üzerinde numaralandırma.
- Çok sınıflı Standings görünümü.
- In-Car Settings görünümü (TC, TC Cut, ABS, arka fren dağılımı, motor map) ve ayar değişikliğini vurgulama.
- Gaz/fren/direksiyon kaydırmalı geçmiş grafiği, ABS aktivitesi.
- Overlay başına ön plan ve arka plan opaklığı.

Apex Overlays bu özellik davranışlarının kaynağı/karşılaştırma referansıdır. Bu proje Apex Labs, Studio 397 veya Le Mans Ultimate ile bağlantılı değildir.
