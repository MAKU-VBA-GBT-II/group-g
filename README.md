# PrimeBee - Grup G

VBA II (Veri Bilimi ve Analitik) dersi kapsamındaki **veri şirketi simülasyonu** çalışma deposu.

## PrimeBee

| Alan | Değer |
|---|---|
| Şirket adı | PrimeBee |
| Sektör | Dijital Pazarlama |
| Teknoloji kararı | Dil:Python,SQL Kütüphaneler:Pandas,Numpy,Sicikit-learn,Statsmodels Görselleştirme:Matplotlib,Seaborn,Plotly,Streamlit|


## Üyeler

Kendi satırınızı başlangıç rolünüzle ekleyin. Lider `PM`'dir; diğer üç üye PM'nin işe alımıyla başlangıç rollerine yerleştirilir. Roller Görev 1–3 boyunca dönem planı §1.3'e göre döner:

- Dilara BAŞER — PM (lider)
- Özge Nur DOĞU — BE (başlangıç rolü)
- Tuana GÜRKAN — FE (başlangıç rolü)
- Nuri Enes SEYHAN — DQ (başlangıç rolü, veri analisti ve kalite)
- Ceren DOĞRUL — Junior

## Klasör Yapısı

| Yol | Amaç |
|---|---|
| `src/` | Kod: simülasyon, analiz ve görselleştirme betikleri |
| `data/` | Üretilen veri dosyaları (`.csv`, `.json`) |
| `visuals/` | Dışa aktarılmış grafikler (`.png`) |
| `docs/` | `veri-sozlugu.md`, `requirements.md`, `user-manual.md` |
| `tests/` | `test-cases.md`, `test-log.md` |
| `reports/` | Haftalık sprint raporları (`report-wXX.md`) |
| `exchange/` | Görev 3 veri değişimi (`output.csv`) |

## Kurulum ve test

Deponun kökünde işletim sisteminden bağımsız olarak sanal ortam oluşturun:

```bash
python -m venv .venv
```

Windows'ta `.venv\Scripts\python -m pip install -r requirements.txt`; macOS/Linux'ta
`.venv/bin/python -m pip install -r requirements.txt`.

Testleri platformdaki `.venv` yorumlayıcısıyla çalıştırın:

```bash
.venv\Scripts\python -m unittest discover -s tests -t .  # Windows
.venv/bin/python -m unittest discover -s tests -t .       # macOS/Linux
```
