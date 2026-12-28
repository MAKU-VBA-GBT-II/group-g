"""Ajan 1 arama artışı hesabı (#136) birim testleri.

Depo kökünden: python -m unittest tests/test_ajan1_trend.py
"""

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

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
            "trend_artis_yuzdesi": None, "trend_tarihi": None, "trend_notu": "trend verisi alınamadı",
            "trend_kaynagi": None, "trend_cekim_tarihi": None})

    def test_bugun_bos_gelirse_tarihli_son_kayit_kullanilir(self):
        bilgi = tr.trend_bilgisi("Bot", _kayit("Bot", _seri(40, 60)), CEKIM + timedelta(days=3))
        self.assertEqual((bilgi["trend_artis_yuzdesi"], bilgi["trend_tarihi"]), (50.0, "2026-11-11"))
        self.assertIn("2026-11-12", bilgi["trend_notu"])

    def test_yuvarlanmis_dusuk_sayilardan_artis_cikarilmaz(self):
        # 28.12.2026: "ev ayakkabısı" çok aranan kelimelerle sorulunca 0–1 geldi ve +%357 çıktı
        bilgi = tr.trend_bilgisi("Ev Ayakkabısı", _kayit("Ev Ayakkabısı", _seri(0.25, 1.14)), CEKIM)
        self.assertIsNone(bilgi["trend_artis_yuzdesi"])
        self.assertIn("yetersiz", bilgi["trend_notu"])

    def test_guncel_kayit(self):
        bilgi = tr.trend_bilgisi("Bot", _kayit("Bot", _seri(40, 60)), CEKIM)
        self.assertEqual((bilgi["trend_notu"], bilgi["trend_kaynagi"], bilgi["trend_cekim_tarihi"]),
                         ("güncel", "Google Trends (SerpApi üzerinden)", "2026-11-12"))


class TestSaklama(unittest.TestCase):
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
        self.assertEqual(sorted(a for g in gruplar for a in g), sorted(tr.ARAMALAR.values()))


ORNEK = json.loads((Path(__file__).parent / "veri" / "serpapi-ornek.json").read_text(encoding="utf-8"))
ANAHTAR = "sahte-anahtar-123"


class TestSerpApi(unittest.TestCase):
    """Ağa çıkılmaz: urlopen, belgedeki yanıt biçimine göre hazırlanmış örnekle değiştirilir."""

    def _topla(self, tipler, yanitlar, anahtar=ANAHTAR, onceki=()):
        adresler = []

        def sahte(adres, timeout):
            adresler.append(adres)
            y = yanitlar[min(len(adresler), len(yanitlar)) - 1]
            if isinstance(y, Exception):
                raise y
            return io.BytesIO(json.dumps(y).encode("utf-8"))

        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ", {"SERPAPI_API_KEY": anahtar}), \
                patch("ajan1_trend.urllib.request.urlopen", sahte):
            yol = Path(d) / "trend.csv"
            tr.kayitlari_ekle(list(onceki), yol)
            sorunlar = tr.serpapi_topla(tipler, CEKIM, yol)
            ikinci = len(adresler)
            if not sorunlar:
                tr.serpapi_topla(tipler, CEKIM, yol)
                self.assertEqual(len(adresler), ikinci, "aynı gün yeniden istenmemeli")
            self.assertNotIn(ANAHTAR, " ".join(sorunlar))
            return sorunlar, tr.kayitlari_oku(yol), adresler

    def test_ornek_yanit_kaydedilir_ve_artis_hesaplanir(self):
        sorunlar, kayitlar, adresler = self._topla({"Bot", "Polar"}, [ORNEK])
        self.assertEqual((sorunlar, len(adresler)), ([], 1))
        sorgu = {k: v[0] for k, v in parse_qs(urlparse(adresler[0]).query).items()}
        self.assertEqual(sorgu, {"engine": "google_trends", "data_type": "TIMESERIES", "geo": "TR",
                                 "date": "today 3-m", "tz": "-180", "q": "kadın bot,polar", "api_key": ANAHTAR})
        self.assertEqual(max(k["tarih"] for k in kayitlar), SON, "bitmemiş gün alınmamalı")
        self.assertEqual(tr.trend_bilgisi("Bot", kayitlar, CEKIM)["trend_artis_yuzdesi"], 50.0)
        self.assertEqual(tr.trend_bilgisi("Polar", kayitlar, CEKIM)["trend_artis_yuzdesi"], -50.0)

    def test_tek_kelimelik_yanitta_query_alani_yoktur(self):
        yanit = {"interest_over_time": {"timeline_data": [
            {"timestamp": "1794268800", "values": [{"value": "<1", "extracted_value": 0}]}]}}
        self.assertEqual(tr.serpapi_yaniti_coz(yanit, ["terlik"], CEKIM),
                         [{"cekim_tarihi": CEKIM, "urun_tipi": "Terlik", "arama": "terlik",
                           "tarih": date(2026, 11, 10), "ilgi": 0.5}])

    def test_anahtar_yoksa_istek_yapilmaz_son_kayit_kullanilir(self):
        eski = _kayit("Bot", _seri(40, 60))
        for k in eski:
            k["cekim_tarihi"] = CEKIM - timedelta(days=1)
        sorunlar, kayitlar, adresler = self._topla({"Bot"}, [ORNEK], anahtar="", onceki=eski)
        self.assertEqual(adresler, [])
        self.assertIn("SERPAPI_API_KEY", sorunlar[0])
        bilgi = tr.trend_bilgisi("Bot", kayitlar, CEKIM)
        self.assertEqual((bilgi["trend_artis_yuzdesi"], bilgi["trend_cekim_tarihi"]), (50.0, "2026-11-11"))

    def test_kota_bitince_kalan_gruplar_istenmez(self):
        kota = urllib.error.HTTPError(f"https://serpapi.com/?api_key={ANAHTAR}", 429, "Too Many", None, None)
        sorunlar, kayitlar, adresler = self._topla(set(tr.ARAMALAR), [kota])
        self.assertEqual((len(adresler), len(sorunlar), kayitlar), (1, 1, []))
        self.assertIn("429", sorunlar[0])

    def test_bos_yanit_ve_ag_hatasi_programi_durdurmaz(self):
        for yanit in ({"error": "Google Trends hasn't returned any results for this query."},
                      urllib.error.URLError("yok"), TimeoutError()):
            sorunlar, kayitlar, adresler = self._topla(set(tr.ARAMALAR), [yanit])
            self.assertEqual((len(adresler), len(sorunlar), kayitlar), (len(tr.ARAMA_GRUPLARI),) * 2 + ([],))


if __name__ == "__main__":
    unittest.main()
