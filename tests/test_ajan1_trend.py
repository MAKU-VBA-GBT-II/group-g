"""Ajan 1 arama artışı hesabı (#136) birim testleri.

Depo kökünden: python -m unittest tests/test_ajan1_trend.py
"""

import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import ajan1_perakende as pr  # noqa: E402
import ajan1_trend as tr  # noqa: E402

SON = date(2026, 11, 11)
CEKIM = date(2026, 11, 12)


def _seri(onceki, son):
    """5–11 Kasım `son`, ondan önceki 28 gün `onceki` ortalamalı günlük seri."""
    return {SON - timedelta(days=i): (son if i < 7 else onceki) for i in range(35)}


def _kayit(tip, seri, cekim=CEKIM):
    return [{"cekim_tarihi": cekim, "urun_tipi": tip, "arama": tr.ARAMALAR[tip], "tarih": g, "ilgi": v}
            for g, v in seri.items()]


class TestArtis(unittest.TestCase):
    def test_issue_136_tablosu(self):
        for arama, onceki, son, beklenen in (("kadın bot", 33.5, 50.9, 52), ("polar", 44.8, 61.7, 38),
                                             ("terlik", 56.8, 58.7, 3)):
            with self.subTest(arama):
                artis, tarih = tr.artis_hesapla(_seri(onceki, son))
                self.assertEqual((round(artis), tarih), (beklenen, SON))

    def test_35_gunden_eskisi_hesabi_degistirmez(self):
        seri = _seri(40, 60)
        seri[SON - timedelta(days=35)] = 100
        self.assertEqual(tr.artis_hesapla(seri)[0], 50.0)

    def test_eksik_gun_sifir_taban_ve_bos_seri_hesaplanmaz(self):
        eksik = _seri(40, 60)
        del eksik[SON - timedelta(days=10)]
        for seri in ({}, eksik, _seri(0, 60)):
            self.assertIsNone(tr.artis_hesapla(seri))


class TestTrendBilgisi(unittest.TestCase):
    def test_veri_yoksa_sayi_uydurulmaz(self):
        self.assertEqual(tr.trend_bilgisi("Bot", [], CEKIM), {
            "trend_artis_yuzdesi": None, "trend_tarihi": None, "trend_notu": "trend verisi alınamadı"})

    def test_bugun_bos_gelirse_tarihli_son_kayit_kullanilir(self):
        bilgi = tr.trend_bilgisi("Bot", _kayit("Bot", _seri(40, 60)), CEKIM + timedelta(days=3))
        self.assertEqual((bilgi["trend_artis_yuzdesi"], bilgi["trend_tarihi"]), (50.0, "2026-11-11"))
        self.assertIn("2026-11-12", bilgi["trend_notu"])

    def test_guncel_kayit(self):
        self.assertEqual(tr.trend_bilgisi("Bot", _kayit("Bot", _seri(40, 60)), CEKIM)["trend_notu"], "güncel")


class TestSaklama(unittest.TestCase):
    def test_kesfet_csv_okunur_cekim_gunu_alinmaz(self):
        metin = ("Kategori: Tüm kategoriler\n\nGün,kadın bot: (Türkiye),polar: (Türkiye)\n"
                 "2026-11-10,50,<1\n2026-11-11,51,3\n2026-11-12,9,1\n")
        kayitlar = tr.kesfet_csv_coz(metin, CEKIM)
        self.assertEqual([(k["urun_tipi"], k["ilgi"]) for k in kayitlar],
                         [("Bot", 50.0), ("Polar", 0.5), ("Bot", 51.0), ("Polar", 3.0)])

    def test_bos_grafik_ve_haftalik_veri(self):
        self.assertEqual(tr.kesfet_csv_coz("Kategori: Tüm kategoriler\n\n", CEKIM), [])
        with self.assertRaises(ValueError):
            tr.kesfet_csv_coz("Hafta,polar: (Türkiye)\n2026-11-01 - 2026-11-07,5\n", CEKIM)
        with self.assertRaises(ValueError):
            tr.kesfet_csv_coz("Gün,asgari ücret: (Türkiye)\n2026-11-01,5\n", CEKIM)

    def test_ayni_gun_yeniden_eklenmez_ve_istenmez(self):
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "alt" / "trend.csv"
            self.assertEqual(tr.kayitlari_ekle(_kayit("Bot", _seri(40, 60)), yol), 35)
            self.assertEqual(tr.kayitlari_ekle(_kayit("Bot", _seri(1, 2)), yol), 0)
            kayitlar = tr.kayitlari_oku(yol)
            self.assertEqual(tr.trend_bilgisi("Bot", kayitlar, CEKIM)["trend_artis_yuzdesi"], 50.0)
            self.assertEqual(tr.eksik_gruplar({"Bot", "Polar"}, kayitlar, CEKIM), [["polar"]])
            self.assertEqual(tr.kayitlari_oku(Path(d) / "yok.csv"), [])

    def test_her_urun_tipinin_aramasi_var_ve_gruplar_en_cok_bes(self):
        self.assertEqual(set(tr.ARAMALAR), set(pr.URUN_TIPLERI))
        gruplar = tr.eksik_gruplar(set(tr.ARAMALAR), [], CEKIM)
        self.assertTrue(all(len(g) <= 5 for g in gruplar))
        self.assertEqual(sum(map(len, gruplar)), len(tr.ARAMALAR))


if __name__ == "__main__":
    unittest.main()
