"""Ajan 1 (Web Veri Toplama, İşleme ve Teslim) birim testleri.

Depo kökünden çalıştırma:
    python -m unittest tests/test_ajan1.py
"""

import json
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
