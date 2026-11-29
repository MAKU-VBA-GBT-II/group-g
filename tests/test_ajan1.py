"""Ajan 1 (Web Veri Toplama, İşleme ve Teslim) birim testleri.

Depo kökünden çalıştırma:
    python -m unittest tests/test_ajan1.py
"""

import sys
import unittest
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

import ajan1_toplayici as a1  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
