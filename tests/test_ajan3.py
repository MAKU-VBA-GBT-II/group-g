import json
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
        self.simdi = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)

    def _zarf(self):
        return json.loads((self.kok / "tests" / "veri" / "ajan2-katalog.json").read_text(encoding="utf-8"))

    def test_uygun_zarf_gecerlidir(self):
        self.assertEqual(alma.dogrula(self._zarf(), self.simdi), [])

    def test_onay_senaryosu_tum_urunleri_onaylar(self):
        mesaj = self._zarf()
        sonuc = isleme.denetle(mesaj, self.simdi, trend=[])
        self.assertEqual((sonuc["durum"], sonuc["gonderen_ajan"], sonuc["hedef_ajan"]), ("onay", "ajan3", "kullanici"))
        self.assertEqual(sonuc["nihai_rapor"]["onaylanan_kampanyalar"], mesaj["onerilen_kampanyalar"])

    def test_red_zarfi_sozlesme_alanlarini_tasir(self):
        mesaj = self._zarf()
        mesaj["onerilen_kampanyalar"][0]["fiyat_tl"] = 9999.0
        sonuc = isleme.denetle(mesaj, self.simdi, trend=[])
        self.assertEqual(
            set(sonuc),
            {"durum", "gonderen_ajan", "hedef_ajan", "zaman_damgasi", "gerekce", "sorunlu_alanlar"},
        )
        self.assertEqual((sonuc["durum"], sonuc["hedef_ajan"]), ("red", "ajan2"))

    def test_bayat_ve_yinelenen_kod_reddedilir(self):
        mesaj = self._zarf()
        mesaj["uretim_zamani"] = "2026-12-20T10:00:00Z"
        mesaj["onerilen_kampanyalar"][1]["kampanya_kodu"] = mesaj["onerilen_kampanyalar"][0]["kampanya_kodu"]
        turler = [s["hata_turu"] for s in alma.dogrula(mesaj, self.simdi)]
        self.assertEqual(turler, ["bayat_veri", "yinelenen_kayit"])

    def test_gecersiz_kampanya_kodu_hata_vermeden_red_uretir(self):
        for kod in ([], None, " ", 7):
            with self.subTest(kod=kod):
                mesaj = self._zarf()
                mesaj["onerilen_kampanyalar"][0]["kampanya_kodu"] = kod
                sorunlar = alma.dogrula(mesaj, self.simdi)
                self.assertIn("kampanya_kodu", [sorun["alan"] for sorun in sorunlar])
                self.assertEqual(alma.red_zarfi(sorunlar, self.simdi)["hedef_ajan"], "ajan2")

    def test_cli_goreli_yolla_ve_kampanya_dosyasi_olmadan_calisir(self):
        with tempfile.TemporaryDirectory() as gecici_dizin:
            onay_yolu = Path(gecici_dizin) / "nested" / "ajan3-onay.json"
            red_yolu = Path(gecici_dizin) / "nested" / "ajan3-red.json"
            calistir = subprocess.run(
                [
                    sys.executable, str(self.kok / "src" / "ajan3_calistir.py"),
                    "--girdi", "tests/veri/ajan2-katalog.json",
                    "--sirket", "data/olmayan-kampanya-dosyasi.csv",  # #138: bayrak geçer, dosya okunmaz
                    "--trend", str(Path(gecici_dizin) / "yok.csv"),
                    "--cikti", str(onay_yolu), "--red_cikti", str(red_yolu),
                    "--simdi", "2026-12-26T12:00:00Z",
                ],
                cwd=gecici_dizin, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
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
