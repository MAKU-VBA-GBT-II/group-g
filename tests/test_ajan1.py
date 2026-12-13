"""Ajan 1 (Web Veri Toplama, İşleme ve Teslim) birim testleri.

Depo kökünden çalıştırma:
    python -m unittest tests/test_ajan1.py
"""

import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

import ajan1_toplayici as a1  # noqa: E402


class _SahteSayfa:
    """Playwright Page nesnesini test etmek için hafif sahte sınıf."""

    def __init__(self, deneme_sonuclari: list[list[str] | Exception], govde: str = "Google Trends") -> None:
        self._deneme_sonuclari = list(deneme_sonuclari)
        self._govde = govde
        self.cagri_sayisi = 0

    def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: int = 45_000) -> None:
        self.cagri_sayisi += 1

    def wait_for_selector(self, selector: str, state: str = "attached", timeout: int = 20_000) -> None:
        return None

    def wait_for_timeout(self, ms: int) -> None:
        return None

    def inner_text(self, selector: str) -> str:
        return self._govde

    def evaluate(self, script: str) -> list[str]:
        indeks = min(self.cagri_sayisi - 1, len(self._deneme_sonuclari) - 1)
        sonuc = self._deneme_sonuclari[indeks]
        if isinstance(sonuc, Exception):
            raise sonuc
        return sonuc


class TestAjan1(unittest.TestCase):
    def test_pii_temizle_maskeler(self) -> None:
        ham = "İletişim: ornek@test.com Tel: 0532 123 45 67 @kullanici123 TCKN 12345678901"
        temiz = a1.pii_temizle(ham)
        self.assertNotIn("ornek@test.com", temiz)
        self.assertNotIn("0532 123 45 67", temiz)
        self.assertNotIn("@kullanici123", temiz)
        self.assertNotIn("12345678901", temiz)

    def test_hacim_puana_cevir_aralikta(self) -> None:
        self.assertEqual(a1.hacim_puana_cevir("500 B+", 0), 95)
        self.assertEqual(a1.hacim_puana_cevir("100 B+", 1), 87)
        self.assertEqual(a1.hacim_puana_cevir("500+", 0), 58)

    def test_kayitlari_isle_ve_zarf_onay(self) -> None:
        trendler = [
            {
                "kaynak": "Google Trends",
                "alt_kaynak": "Alisveris",
                "uretim_zamani": "2026-11-29T12:00:00Z",
                "trend_baslik": "samsung galaxy s25",
                "trend_kelime": "samsung-galaxy-s25",
                "arama_hacmi": "500+",
                "artis_orani": "%800",
                "iliskili_aramalar": ["galaxy s25"],
                "trend_puani": 58,
            }
        ]
        islenmis = a1.kayitlari_isle(
            kategori="Moda",
            hedef_bolge="TR-Marmara",
            trendler=trendler,
            reklamlar=[],
            referans_cpa=68.50,
        )
        zarf = a1.zarf_olustur_ve_dogrula("Moda", islenmis)
        self.assertEqual(zarf["durum"], "onay")
        self.assertEqual(zarf["gonderen_ajan"], "ajan1")
        self.assertEqual(zarf["hedef_ajan"], "ajan2")
        self.assertEqual(zarf["toplam_kayit"], 1)
        self.assertEqual(zarf["veriler"][0]["kaynak"], "Google Trends")
        self.assertEqual(zarf["veriler"][0]["tahmini_rakip_cpa_tl"], 68.50)

    def test_bos_veri_red_zarfi_uretiyor(self) -> None:
        zarf = a1.zarf_olustur_ve_dogrula("Moda", [])
        self.assertEqual(zarf["durum"], "red")
        self.assertEqual(zarf["gonderen_ajan"], "ajan1")
        self.assertTrue(len(zarf["sorunlu_alanlar"]) >= 1)
        self.assertEqual(zarf["sorunlu_alanlar"][0]["hata_turu"], "bos_veri")

    def test_eksik_alan_red_zarfi_uretiyor(self) -> None:
        bozuk = [
            {
                "reklam_id": "RAD-202611-001",
                "kaynak": "Google Trends",
                "uretim_zamani": "2026-11-29T12:00:00Z",
                "kategori": "Moda",
                "hedef_bolge": "TR-Marmara",
                "reklam_baslik": "Test",
                "reklam_metni": "Deneme",
                "reklam_formati": "Metin",
                "trend_kelime": "test",
                "trend_puani": 150,  # aralık dışı!
                "tahmini_rakip_cpa_tl": 50.0,
            }
        ]
        zarf = a1.zarf_olustur_ve_dogrula("Moda", bozuk)
        self.assertEqual(zarf["durum"], "red")
        alanlar = {s["alan"] for s in zarf["sorunlu_alanlar"]}
        self.assertIn("trend_puani", alanlar)

    def test_yol_coz_goreceli_yolu_koke_baglar(self) -> None:
        goreceli = Path("runs/test-oturum/ajan1.json")
        self.assertEqual(a1._yol_coz(goreceli), a1.KOK / goreceli)
        mutlak = Path(tempfile.gettempdir()) / "ajan1.json"
        self.assertEqual(a1._yol_coz(mutlak), mutlak)

    def test_google_trends_cek_bos_sonuc_sonrasi_yeniden_dener(self) -> None:
        sayfa = _SahteSayfa(
            deneme_sonuclari=[
                [],  # 1. deneme boş tablo
                ["kis mont\n10 B+\n%300\nkis kaban"],  # 2. deneme başarılı
            ]
        )
        with patch("ajan1_toplayici.time.sleep"):
            sonuc = a1.google_trends_cek(sayfa, max_kayit=3, deneme_sayisi=2, bekleme_sn=0.1)
        self.assertEqual(sayfa.cagri_sayisi, 2)
        self.assertEqual(len(sonuc), 1)
        self.assertEqual(sonuc[0]["trend_kelime"], "kis-mont")

    def test_red_plani_cikar_bayat_eksik_ve_bilinmeyen_alanlari_duzeltir(self) -> None:
        red_zarfi = {
            "durum": "red",
            "gonderen_ajan": "ajan2",
            "hedef_ajan": "ajan1",
            "gerekce": "Veri bayat ve kategori geçersiz.",
            "sorunlu_alanlar": [
                {"kayit_id": "RAD-1", "alan": "uretim_zamani", "hata_turu": "bayat_veri", "mesaj": "48 saat eski"},
                {"kayit_id": "RAD-1", "alan": "trend_puani", "hata_turu": "eksik_alan", "mesaj": "boş"},
                {"kayit_id": "RAD-1", "alan": "kategori", "hata_turu": "bilinmeyen_kategori", "mesaj": "yok"},
                {"kayit_id": "RAD-1", "alan": "hedef_bolge", "hata_turu": "bilinmeyen_bolge", "mesaj": "yok"},
            ],
        }
        plan = a1.red_plani_cikar(
            red_zarfi=red_zarfi,
            gerekce_metni=None,
            kategori="OlmayanKat",
            hedef_bolge="Mars",
            limit=2,
            bekleme_sn=1.0,
            bilinen_kategoriler={"Moda", "Elektronik"},
            bilinen_bolgeler={"TR-Marmara", "TR-Genel"},
        )
        self.assertTrue(plan["red_var"])
        self.assertEqual(plan["kategori"], "Moda")
        self.assertEqual(plan["hedef_bolge"], "TR-Marmara")
        self.assertGreaterEqual(plan["limit"], 5)
        self.assertGreaterEqual(plan["deneme_sayisi"], 3)

    def test_calistir_robots_engeli_durumunda_red_zarfi_yazar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cikti = Path(tmp) / "ajan1-cikti.json"
            with patch("ajan1_toplayici.robots_kontrol_et", return_value=(False, "Disallow: /")):
                sonuc = a1.calistir(cikti_yolu=cikti)
            self.assertEqual(sonuc["durum"], "red")
            self.assertEqual(sonuc["sorunlu_alanlar"][0]["hata_turu"], "robots_engeli")
            kayitli = json.loads(cikti.read_text(encoding="utf-8"))
            self.assertEqual(kayitli["durum"], "red")

    def test_kategori_eslesmesi_alakasiz_terimi_moda_etiketlemez(self) -> None:
        birincil = [
            {
                "trend_baslik": "samsung galaxy s25",
                "trend_kelime": "samsung-galaxy-s25",
                "alt_kaynak": "Alisveris",
                "iliskili_aramalar": [],
            },
            {
                "trend_baslik": "bekir bozdağ",
                "trend_kelime": "bekir-bozdag",
                "alt_kaynak": "Genel",
                "iliskili_aramalar": [],
            },
        ]
        yedek = {
            "Spor": [
                {
                    "trend_baslik": "fenerbahçe - başakşehir",
                    "trend_kelime": "fenerbahce-basaksehir",
                    "alt_kaynak": "Spor",
                    "iliskili_aramalar": [],
                },
                {
                    "trend_baslik": "adana demirspor",
                    "trend_kelime": "adana-demirspor",
                    "alt_kaynak": "Spor",
                    "iliskili_aramalar": [],
                },
            ]
        }
        kat, secilen = a1.kategori_icin_trendleri_sec("Moda", birincil, yedek, limit=4)
        self.assertEqual(kat, "Spor")
        self.assertEqual(len(secilen), 2)
        self.assertNotIn("bekir-bozdag", [x["trend_kelime"] for x in secilen])

    def test_satir_ayristir_sure_bilgisini_iliskili_aramaya_eklemez(self) -> None:
        ham = "kaban modelleri\n1 B+\n%500\n5 sa. sürdü\nkışlık kaban"
        kayit = a1._google_trends_satir_ayristir(ham, 0, "Alisveris")
        self.assertIsNotNone(kayit)
        self.assertEqual(kayit["iliskili_aramalar"], ["kışlık kaban"])

    def test_calistir_playwright_eksik_olsa_da_standart_red_zarfi_yazar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cikti = Path(tmp) / "ajan1-cikti.json"
            with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
                with patch("ajan1_toplayici.robots_kontrol_et", return_value=(False, "Disallow: /")):
                    sonuc = a1.calistir(cikti_yolu=cikti)
                self.assertEqual(sonuc["durum"], "red")
                self.assertEqual(sonuc["sorunlu_alanlar"][0]["hata_turu"], "robots_engeli")

                with patch("ajan1_toplayici.robots_kontrol_et", return_value=(True, "OK")):
                    sonuc2 = a1.calistir(cikti_yolu=cikti)
                self.assertEqual(sonuc2["durum"], "red")
                self.assertEqual(sonuc2["gonderen_ajan"], "ajan1")
                self.assertTrue(cikti.exists())


class _SahteChromium:
    """Tüm kanallarda başlatma hatası veren sahte Playwright chromium nesnesi."""

    def __init__(self) -> None:
        self.denenen_kanallar: list = []

    def launch(self, **kwargs):  # noqa: ANN001, ANN201
        self.denenen_kanallar.append(kwargs.get("channel"))
        raise RuntimeError("Executable doesn't exist at /yok/chrome\nuzun ayrinti")


class _SahtePlaywright:
    def __init__(self) -> None:
        self.chromium = _SahteChromium()


class TestAjan1CaprazOS(unittest.TestCase):
    """#100 — Ajan 1'in Windows/macOS/Linux'ta aynı davranması için testler."""

    AJAN1_DOSYALARI = [
        KOK / "src" / "ajan1_toplayici.py",
        KOK / "skills" / "ajan1-alma" / "SKILL.md",
        KOK / "skills" / "ajan1-isleme" / "SKILL.md",
        KOK / "skills" / "ajan1-teslim" / "SKILL.md",
    ]

    def test_ajan1_dosyalarinda_makineye_ozel_mutlak_yol_yok(self) -> None:
        desen = re.compile(r"[A-Za-z]:\\\\?Users|/Users/[A-Za-z]|/home/[A-Za-z]")
        for dosya in self.AJAN1_DOSYALARI:
            icerik = dosya.read_text(encoding="utf-8")
            self.assertIsNone(desen.search(icerik), f"{dosya.name} içinde sabit kullanıcı yolu var")

    def test_skill_komutlari_sabit_python_varsaymiyor(self) -> None:
        for dosya in self.AJAN1_DOSYALARI[1:]:
            icerik = dosya.read_text(encoding="utf-8")
            self.assertNotRegex(icerik, r"`python3? src/", f"{dosya.name} sabit python komutu içeriyor")
            self.assertIn("<PY> src/ajan1_toplayici.py", icerik)

    def test_orkestrator_ajan1_promptu_calisan_yorumlayiciyi_kullanir(self) -> None:
        import orkestrator  # noqa: PLC0415

        istek = orkestrator.GorevIstegi(gorev_metni="Moda trendleri", kategori="Moda", hedef_bolge="TR-Marmara")
        ork = orkestrator.ZincirOrkestrator.__new__(orkestrator.ZincirOrkestrator)
        prompt = ork._ajan1_prompt_hazirla(istek, "runs/x/ajan1-cikti.json", None)
        komut = next(s for s in prompt.splitlines() if s.startswith("KOMUT:"))
        self.assertIn(sys.executable, komut)
        self.assertIn(str(Path("src") / "ajan1_toplayici.py"), komut)

    def test_varsayilan_yollar_depo_kokune_bagli_ve_pathlib(self) -> None:
        self.assertIsInstance(a1.VARSAYILAN_CIKTI, Path)
        self.assertTrue(a1.VARSAYILAN_CIKTI.is_absolute())
        self.assertEqual(a1.VARSAYILAN_CIKTI.relative_to(a1.KOK).parts, ("data", "ajan1-cikti.json"))
        self.assertEqual(a1._yol_coz(Path("data") / "x.json"), a1.KOK / "data" / "x.json")

    def test_zarf_yaz_ic_ice_klasor_olusturur_ve_turkce_karakter_korur(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hedef = Path(tmp) / "runs" / "tur 1" / "ajan1-çıktı.json"
            zarf = {"durum": "red", "gerekce": "Ağ hatası: şğüöçıİ"}
            yazilan = a1._zarf_yaz(zarf, hedef)
            self.assertTrue(yazilan.exists())
            self.assertEqual(json.loads(yazilan.read_text(encoding="utf-8"))["gerekce"], "Ağ hatası: şğüöçıİ")

    def test_tarayici_once_venv_chromiumu_dener_sonra_kurulum_ipucu_verir(self) -> None:
        pw = _SahtePlaywright()
        with self.assertRaises(a1.TarayiciKurulumHatasi) as ctx:
            a1._tarayici_baslat(pw)
        self.assertEqual(pw.chromium.denenen_kanallar, [None, "chrome", "msedge"])
        mesaj = str(ctx.exception)
        self.assertIn("playwright install chromium", mesaj)
        self.assertIn(sys.executable, mesaj)
        self.assertNotIn("uzun ayrinti", mesaj)

    def test_playwright_paketi_yoksa_kurulum_eksik_red_zarfi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cikti = Path(tmp) / "ajan1-cikti.json"
            with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}), \
                    patch("ajan1_toplayici.robots_kontrol_et", return_value=(True, "OK")):
                sonuc = a1.calistir(cikti_yolu=cikti)
            self.assertEqual(sonuc["durum"], "red")
            self.assertEqual(sonuc["sorunlu_alanlar"][0]["hata_turu"], "kurulum_eksik")
            self.assertIn("baslat.py", sonuc["gerekce"])

    def test_chromium_baslatilamazsa_kurulum_eksik_red_zarfi(self) -> None:
        sahte_modul = types.ModuleType("playwright.sync_api")

        class _Baglam:
            def __enter__(self):  # noqa: ANN204
                return _SahtePlaywright()

            def __exit__(self, *a):  # noqa: ANN002, ANN204
                return False

        sahte_modul.sync_playwright = lambda: _Baglam()
        with tempfile.TemporaryDirectory() as tmp:
            cikti = Path(tmp) / "ajan1-cikti.json"
            with patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"), "playwright.sync_api": sahte_modul}), \
                    patch("ajan1_toplayici.robots_kontrol_et", return_value=(True, "OK")):
                sonuc = a1.calistir(cikti_yolu=cikti)
            self.assertEqual(sonuc["sorunlu_alanlar"][0]["hata_turu"], "kurulum_eksik")
            self.assertEqual(json.loads(cikti.read_text(encoding="utf-8"))["durum"], "red")

    def test_ag_yoksa_robots_engeli_yerine_ag_hatasi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cikti = Path(tmp) / "ajan1-cikti.json"
            with patch(
                "ajan1_toplayici.urllib.request.urlopen",
                side_effect=OSError("<urlopen error [Errno 11001] getaddrinfo failed>"),
            ), patch("ajan1_toplayici.time.sleep"):
                sonuc = a1.calistir(cikti_yolu=cikti, deneme_sayisi=1)
            self.assertEqual(sonuc["durum"], "red")
            self.assertEqual(sonuc["sorunlu_alanlar"][0]["hata_turu"], "ag_hatasi")
            self.assertIn("internet", sonuc["gerekce"])

    def test_ag_hatasi_mi_tarayici_hatalarini_tanir(self) -> None:
        self.assertTrue(a1.ag_hatasi_mi("Page.goto: net::ERR_INTERNET_DISCONNECTED at https://trends"))
        self.assertTrue(a1.ag_hatasi_mi("net::ERR_NAME_NOT_RESOLVED"))
        self.assertFalse(a1.ag_hatasi_mi("Timeout 45000ms exceeded"))

    def test_requirements_playwright_iceriyor(self) -> None:
        req = KOK / "requirements.txt"
        if not req.exists():
            self.skipTest("requirements.txt henüz yok (Çekirdek PR #103 ile gelir)")
        satirlar = [s.strip().lower() for s in req.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(s.startswith("playwright") for s in satirlar))


class TestAjan1GercekTarayici(unittest.TestCase):
    """`.venv` Chromium'u 3 OS'te headless açılabiliyor mu? (Kurulu değilse atlanır.)"""

    def test_headless_chromium_acilir_ve_yerel_sayfayi_okur(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright kurulu değil")
        with sync_playwright() as p:
            try:
                tarayici = p.chromium.launch(headless=True)
            except Exception as exc:  # noqa: BLE001
                # CI'da baslat.py Chromium'u kurar; orada başlatılamaması gerçek bir OS hatasıdır.
                if "Executable doesn't exist" in str(exc) and not os.environ.get("CI"):
                    self.skipTest("Playwright Chromium indirilmemiş (yerel makine)")
                raise
            try:
                sayfa = tarayici.new_page()
                sayfa.set_content("<html><body><h1>PrimeBee Ajan 1 — Çapraz OS</h1></body></html>")
                self.assertEqual(sayfa.inner_text("h1"), "PrimeBee Ajan 1 — Çapraz OS")
            finally:
                tarayici.close()


if __name__ == "__main__":
    unittest.main()
