import json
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

    def test_onay_senaryosu_ilk_iki_kampanyayi_onaylar(self):
        mesaj = json.loads((self.kok / "data" / "ornek-ajan2.json").read_text(encoding="utf-8"))
        # Ornek dosyasindaki tum kampanyalar esik altindadir.
        sonuc = isleme.denetle(mesaj, self.simdi)
        self.assertEqual(sonuc["durum"], "onay")
        self.assertEqual(sonuc["nihai_rapor"]["toplam_kampanya"], 3)


if __name__ == "__main__":
    unittest.main()
