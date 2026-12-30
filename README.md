# PrimeBee - Grup G

VBA II (Veri Bilimi ve Analitik) dersi kapsamındaki **veri şirketi simülasyonu** çalışma deposu.

[![capraz-os-test](https://github.com/MAKU-VBA-GBT-II/group-g/actions/workflows/capraz-os-test.yml/badge.svg)](https://github.com/MAKU-VBA-GBT-II/group-g/actions/workflows/capraz-os-test.yml)

## Çok Ajanlı Şirket Programı — Hızlı Başlangıç

**Senaryo:** PrimeBee, yerli perakendeciler (**A101, BİM, Şok, Migros**) için aranması artan giyim–ayakkabı ürünlerini **yerli üreticilerin kataloglarından öneren** çok ajanlı bir karar destek sistemidir. Kullanıcı aktüel fiyat bandı (TL) ve bölge girer; öneri listesi bütün perakendeciler için ortaktır; Çekirdek, seçilen **Zed ACP** aracını (Claude Code, Codex, Mistral Vibe …) alt süreç olarak başlatıp üç ajanı sırayla çalıştırır:

| Ajan | Görev | Skill'ler |
|---|---|---|
| **Ajan 1 — Web Veri Toplama** | Ürün tiplerinin arama artışını (Google Trends, SerpApi üzerinden) ve yerli üreticilerin kendi kataloglarındaki ([`data/yerli-ureticiler.csv`](data/yerli-ureticiler.csv)) ürün adı, fiyat ve bağlantıları toplar; spor ve lüks marka gürültüsünü eler, PII temizler | `skills/ajan1-alma`, `ajan1-isleme`, `ajan1-teslim` |
| **Ajan 2 — Eşleştirme ve Öneri** | Katalog ürünlerini arama artışıyla eşleştirir, fiyat bandına uyanları artışa göre sıralar ve her öneriye gerçek yüzde ile tarihi içeren gerekçe yazar | `skills/ajan2-alma`, `ajan2-isleme`, `ajan2-teslim` |
| **Ajan 3 — Denetim ve Son Çıktı** | Ürünü, üreticiyi, fiyatı ve trend sayısını Ajan 1 ham verisi ve saklanan günlük sayılarla karşılaştırır; onayda nihai rapor, ihlalde gerekçeli red zarfı üretir | `skills/ajan3-alma`, `ajan3-isleme`, `ajan3-teslim` |

Red zarfı gelirse Çekirdek işi ilgili ajana **geri gönderir** (en fazla 2 tur; sınır aşılınca çökmeden `ust_sinir_asildi` ile durur). Tüm araç izleri `runs/<oturum-id>/session.jsonl` birleşik oturum kaydına yazılır. Ortak mesaj biçimi: [`docs/mesaj-bicimi.md`](docs/mesaj-bicimi.md) · Ajan/skill listesi: [`AGENTS.md`](AGENTS.md).

### Ön koşullar

- **Python 3.10+** (Windows, macOS veya Linux)
- **Node.js 18+** (Claude Code / Codex ACP adaptörleri `npx` ile çalışır)
- Yerel oturumu açık **en az 1 Zed ACP aracı**: Mistral Vibe (`vibe-acp`), Claude Code veya Codex
- Güncel trend sayıları için `SERPAPI_API_KEY` ortam değişkeni ([serpapi.com](https://serpapi.com) ücretsiz planı). Tanımlı değilse program `data/trend-gunluk.csv` içindeki tarihi belli son kaydı kullanır. Anahtar depoya, `config.json`'a ya da komut satırına yazılmaz.
- Başka hiçbir paketin sistemde kurulu olması gerekmez; her şey depo içindeki `.venv`'e kurulur.

### İndir ve tek komutla çalıştır

```bash
git clone https://github.com/MAKU-VBA-GBT-II/group-g.git   # veya Releases → final → ZIP indir
cd group-g
python baslat.py        # Windows
python3 baslat.py       # macOS / Linux
```

Çift tıklama kısayolları: `baslat.bat` (Windows), `baslat.command` (macOS), `baslat.sh` (Linux).

`baslat.py` yalnızca Python standart kütüphanesini kullanır. İlk çalıştırmada depo içinde izole **`.venv`** oluşturur (sistem Python'una dokunmaz, PEP 668 hatasına takılmaz), `requirements.txt` bağımlılıklarını ve Playwright Chromium'u kurar, sonra arayüzü tarayıcıda açar (`http://127.0.0.1:8765`). Sonraki çalıştırmalarda kurulumu atlar.

| Bayrak | Açıklama |
|---|---|
| `--sadece-kur` (`--setup-only`) | Arayüzü açmadan yalnız kurulum + ortam doğrulaması (CI ve temiz kurulum testi) |
| `--yeniden-kur` | Kurulum güncel olsa bile `.venv` bağımlılıklarını yeniden kurar |
| `--port 8765` / `--tarayici-acma` | Arayüz portu / tarayıcıyı otomatik açmama |

Arayüzde: (1) iş tanımı + aktüel fiyat bandı + ACP aracı seçimi ve durdurma kontrolü, (2) canlı ilerleme (Ajan 1 → 2 → 3, tur/red), (3) izin onay/red ekranı, (4) son sonuç tablosu ve birleşik oturum kaydı.

![PrimeBee Web GUI — 4 Bileşenli Orkestrasyon Paneli](visuals/web-arayuz.png)

Komut satırından aynı zincir: `.venv` içindeki Python ile `src/orkestrator.py --arac claude` (yerel test için `--arac mock --otomatik-onay`).

### Ayar dosyası (`config.example.json`)

Anahtarsızdır; `config.json` `.gitignore` ile takip dışı bırakılır ve ilk çalıştırmada `baslat.py` onu bu şablondan otomatik oluşturur (`src/orkestrator.py` doğrudan çalıştırılacaksa önce `config.example.json` dosyası `config.json` olarak kopyalanır: Windows `copy config.example.json config.json`, macOS/Linux `cp config.example.json config.json`). Üç demo aracı resmî Zed ACP komutlarıyla hazır tanımlıdır, kod/JSON düzenlemeden arayüzden seçilir:

| Anahtar | Araç | Komut |
|---|---|---|
| `claude` (varsayılan) | Claude Code | `npx -y @agentclientprotocol/claude-agent-acp` (kuruluysa doğrudan `claude-agent-acp`) |
| `codex` | Codex (ChatGPT) | `npx -y @agentclientprotocol/codex-acp` (kuruluysa doğrudan `codex-acp`) |
| `vibe` | Mistral Vibe | `vibe-acp` |
| `mock` | Yerel test ajanı | API anahtarı gerektirmez (CI ve prova) |

Çekirdek, ACP aracını başlatırken `.venv/bin` (`.venv\Scripts`) yolunu alt sürecin `PATH` başına ekler ve `PYTHONUTF8=1` tanımlar; ajanların çalıştırdığı Python betikleri her OS'te `.venv` paketlerini kullanır. ACP komutları (`npx.cmd`/`.exe` dâhil) `shutil.which` ile çözülür. Bu nedenle ajan skill'lerindeki ve promptlarındaki `python src/...` komutları tek bir OS'e bağlı değildir: `python` adı her işletim sisteminde `.venv` içindeki yorumlayıcıya çözülür (`.venv\Scripts\python.exe` / `.venv/bin/python`); sistemde `python` ya da `python3` olup olmaması fark etmez. Çekirdek de `python`/`python3` komutlarını `sys.executable` ile çözer.

Ayrıntılı kurulum ve kullanım: [`docs/user-manual.md`](docs/user-manual.md).

### Örnek çıktı (2 farklı Zed ACP aracıyla gerçek uçtan uca koşular)

Yeni yerli üretici kataloğu ve SerpApi trend akışı **Claude Code (`npx -y @agentclientprotocol/claude-agent-acp`)** ile canlı olarak doğrulanmıştır; önceki akışta **Google Antigravity (`agy acp`)** ile iki araçlı karşılaştırma da yapılmıştır ([`docs/coklu-arac-testi.md`](docs/coklu-arac-testi.md)).

- **Claude Code (`claude-agent-acp`) — güncel katalog + SerpApi trend akışı + %10 ortak alt eşiği + 3/3 bağımsız denetim (`150–1500 TL`):** [`runs/run-20261230-221756-431e46/`](runs/run-20261230-221756-431e46/) (31 Aralık, `%10` eşiği) · [`runs/run-20261229-201449-a65be1/`](runs/run-20261229-201449-a65be1/) (29 Aralık) · [`runs/run-20261228-171000-8ec93f/`](runs/run-20261228-171000-8ec93f/) (28 Aralık)
- **Claude Code (`claude-agent-acp`) — önceki geri gönderme döngüleri (arşiv):** [`runs/run-20261222-211533-362c7e/`](runs/run-20261222-211533-362c7e/) · [`runs/run-20261213-122027-957d98/`](runs/run-20261213-122027-957d98/) · doğrudan onay: [`runs/run-20261213-121908-c7bdd9/`](runs/run-20261213-121908-c7bdd9/)
- **Antigravity (`agy acp`) — geri gönderme döngüsü (arşiv):** [`runs/run-20261208-091234-7f19e1/`](runs/run-20261208-091234-7f19e1/) · doğrudan onay: [`runs/run-20261208-090956-8e4201/`](runs/run-20261208-090956-8e4201/)

```text
Ajan 1 [150–1500 TL: yerli üretici katalogları + Google Trends (SerpApi üzerinden, çekim: 2026-12-28)]
  → Ajan 2 [trend_min_artis_yuzdesi >= %10; yalnızca eşiği geçen Pijama (+%14,1) ürünleri]
  → Ajan 3 [ONAY: segment_uyumu / katalog_eslesmesi / trend_kaniti = gecti]
durum: onay | red_turu: 0/2 | toplam_urun: 3 | trend_min_artis_yuzdesi: 10.0
  1. Cottonhill  Gül Kurusu Ayıcık Desenli Kadın Pijama Takımı     725,00 TL  +%14,1 (2026-12-27)
  2. Anıl        Kadın Pamuklu Kışlık Uzun Kollu Pijama Takımı   1.354,90 TL  +%14,1 (2026-12-27)
  3. Anıl        Kadın Uzun Kol V Yaka Pijama Takımı (11221)     1.372,90 TL  +%14,1 (2026-12-27)
```

Özet: `runs/<oturum-id>/ozet.json` · Birleşik kayıt: `runs/<oturum-id>/session.jsonl`

### Test ve 3-OS CI

- Birim testleri: `python -m unittest discover -s tests -p "test_*.py"` (`.venv` Python'u ile)
- Sahte ACP uçtan uca zincir + geri gönderme: `python tests/uctan_uca_sahte_acp.py`
- [`.github/workflows/capraz-os-test.yml`](.github/workflows/capraz-os-test.yml): her PR'da ve `main`'de `ubuntu-latest`, `macos-latest`, `windows-latest` üzerinde temiz kurulum (`baslat.py --sadece-kur`) + birim testleri + sahte ACP zinciri.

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
