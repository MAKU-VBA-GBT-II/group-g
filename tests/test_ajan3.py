import json
import math
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import ajan3_dogrula as alma
import ajan3_isle as isleme


class Ajan3Testleri(unittest.TestCase):
    def setUp(self):
        self.kok = ROOT
        self.simdi = datetime(2026, 11, 30, 20, 0, 0, tzinfo=timezone.utc)

    def test_uygun_ornek_gecerlidir(self):
        mesaj = json.loads((self.kok / "data" / "ornek-ajan2.json").read_text(encoding="utf-8"))
        self.assertEqual(alma.dogrula(mesaj, datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)), [])

    def test_kirmizi_senaryo_esik_asimini_uretir(self):
        mesaj = json.loads((self.kok / "data" / "ajan2-uretilen.json").read_text(encoding="utf-8"))
        sonuc = isleme.denetle(mesaj, self.simdi)
        self.assertEqual(sonuc["durum"], "red")
        sorun = sonuc["sorunlu_alanlar"][0]
        self.assertEqual(sorun["kampanya_kodu"], "CMP-OPT-03")
        self.assertEqual(sorun["hata_turu"], "esik_asimi")
        self.assertEqual(sorun["mevcut_deger"], 123.46)
        self.assertEqual(sorun["beklenen_ust_sinir"], 80.00)
        self.assertEqual(
            set(sonuc),
            {"durum", "gonderen_ajan", "hedef_ajan", "zaman_damgasi", "gerekce", "sorunlu_alanlar"},
        )
        self.assertEqual(sonuc["hedef_ajan"], "ajan2")

    def test_onay_senaryosu_tum_kampanyalari_onaylar(self):
        mesaj = json.loads((self.kok / "data" / "ornek-ajan2.json").read_text(encoding="utf-8"))
        # Ornek dosyasindaki tum kampanyalar esik altindadir.
        sonuc = isleme.denetle(mesaj, self.simdi)
        self.assertEqual(sonuc["durum"], "onay")
        self.assertEqual(sonuc["gonderen_ajan"], "ajan3")
        self.assertEqual(sonuc["hedef_ajan"], "kullanici")
        self.assertEqual(sonuc["nihai_rapor"]["toplam_kampanya"], len(mesaj["onerilen_kampanyalar"]))
        self.assertEqual(len(sonuc["nihai_rapor"]["onaylanan_kampanyalar"]), 3)

    def test_sonlu_olmayan_sayisal_degerler_standart_red_zarfi_uretir(self):
        mesaj = json.loads((self.kok / "data" / "ornek-ajan2.json").read_text(encoding="utf-8"))
        for deger in (math.nan, math.inf, -math.inf):
            with self.subTest(deger=deger):
                mesaj["onerilen_kampanyalar"][0]["simule_cpa_tl"] = deger
                sorunlar = alma.dogrula(mesaj, datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc))
                self.assertIn("gecersiz_deger", [sorun["hata_turu"] for sorun in sorunlar])
                red = alma.red_zarfi(sorunlar, self.simdi)
                self.assertEqual(
                    (red["durum"], red["gonderen_ajan"], red["hedef_ajan"]),
                    ("red", "ajan3", "ajan2"),
                )
                self.assertTrue(red["gerekce"])
                self.assertTrue(red["sorunlu_alanlar"])

    def test_gecersiz_kampanya_kodu_hata_vermeden_red_uretir(self):
        mesaj = json.loads((self.kok / "data" / "ornek-ajan2.json").read_text(encoding="utf-8"))
        mesaj["onerilen_kampanyalar"][0]["kampanya_kodu"] = []

        sorunlar = alma.dogrula(mesaj, datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc))

        self.assertIn("kampanya_kodu", [sorun["alan"] for sorun in sorunlar])
        self.assertEqual(alma.red_zarfi(sorunlar, self.simdi)["hedef_ajan"], "ajan2")

    def test_cli_cozumler_goreli_yollari_depo_kokunden(self):
        with tempfile.TemporaryDirectory() as gecici_dizin:
            onay_yolu = Path(gecici_dizin) / "nested" / "ajan3-onay.json"
            red_yolu = Path(gecici_dizin) / "nested" / "ajan3-red.json"
            calistir = subprocess.run(
                [
                    sys.executable,
                    str(self.kok / "src" / "ajan3_calistir.py"),
                    "--girdi",
                    "data/ornek-ajan2.json",
                    "--cikti",
                    str(onay_yolu),
                    "--red_cikti",
                    str(red_yolu),
                    "--simdi",
                    "2026-11-27T12:00:00Z",
                ],
                cwd=gecici_dizin,
                capture_output=True,
                text=True,
                check=True,
            )

            self.assertIn("ONAY:", calistir.stdout)
            self.assertEqual(json.loads(onay_yolu.read_text(encoding="utf-8"))["durum"], "onay")
            self.assertFalse(red_yolu.exists())

    def test_utf8_red_zarfi_yazilir(self):
        with tempfile.TemporaryDirectory() as gecici_dizin:
            girdi = Path(gecici_dizin) / "bozuk.json"
            girdi.write_text("{gecersiz", encoding="utf-8")
            red = Path(gecici_dizin) / "nested" / "red.json"

            calistir = subprocess.run(
                [
                    sys.executable,
                    str(self.kok / "src" / "ajan3_calistir.py"),
                    "--girdi",
                    str(girdi),
                    "--red-cikti",
                    str(red),
                ],
                cwd=gecici_dizin,
                capture_output=True,
                text=True,
                check=True,
            )

            icerik = red.read_text(encoding="utf-8")
            self.assertIn("Geçerli JSON değil", icerik)
            self.assertIn('"gonderen_ajan": "ajan3"', icerik)
            self.assertIn("RED:", calistir.stdout)


if __name__ == "__main__":
    unittest.main()
