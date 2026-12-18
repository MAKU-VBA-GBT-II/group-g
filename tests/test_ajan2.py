import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import ajan2_dogrula as dogrulama
import ajan2_isle as isleme


class Ajan2Testleri(unittest.TestCase):
    def setUp(self):
        self.kok = ROOT
        self.df = isleme.sirket_verisi_oku(self.kok / "data" / "kampanya-simulasyon-g3.csv")
        self.kategoriler = set(self.df["kategori"])
        self.bolgeler = set(self.df["hedef_bolge"])

    def test_gercek_ajan1_ciktisi_dogrulanir_ve_onay_zarfi_uretilir(self):
        mesaj = json.loads((self.kok / "data" / "ajan1-cikti.json").read_text(encoding="utf-8"))
        simdi = dogrulama.zaman_oku(mesaj["zaman_damgasi"])
        sorunlar = dogrulama.dogrula(mesaj, simdi, self.kategoriler, self.bolgeler)
        self.assertEqual(sorunlar, [])

        cikti = isleme.uret(mesaj, self.df, simdi, toplam_butce=10000.0, hedef_cpa_max=80.0, kampanya_sayisi=3)
        self.assertEqual(cikti["durum"], "onay")
        self.assertEqual(cikti["gonderen_ajan"], "ajan2")
        self.assertEqual(cikti["hedef_ajan"], "ajan3")
        # #118: canlı trend eşleşmesi yoksa Ajan 1 kaynağı "Marka Sitesi" olur
        self.assertTrue(any(k in cikti["kaynak"] for k in ("Google Trends", "Marka Sitesi", "Meta Ad Library")))
        self.assertEqual(cikti["uretim_zamani"], dogrulama.zaman_yaz(simdi))
        self.assertEqual(len(cikti["onerilen_kampanyalar"]), 3)

    def test_bozuk_ve_bayat_girdi_standart_red_zarfi_uretir(self):
        bozuk = json.loads((self.kok / "data" / "ornek-ajan1-bozuk.json").read_text(encoding="utf-8"))
        simdi = datetime(2026, 11, 27, 10, 30, 0, tzinfo=timezone.utc)
        sorunlar = dogrulama.dogrula(bozuk, simdi, self.kategoriler, self.bolgeler)
        turler = {s["hata_turu"] for s in sorunlar}
        self.assertIn("eksik_alan", turler)
        self.assertIn("bayat_veri", turler)

        red = dogrulama.red_zarfi(sorunlar, simdi)
        self.assertEqual((red["durum"], red["gonderen_ajan"], red["hedef_ajan"]), ("red", "ajan2", "ajan1"))
        self.assertTrue(red["gerekce"])
        self.assertEqual(len(red["sorunlu_alanlar"]), len(sorunlar))

    def test_haric_kanallar_ile_yeniden_uretim_cpa_tavanini_saglar(self):
        mesaj = json.loads((self.kok / "data" / "ajan1-cikti.json").read_text(encoding="utf-8"))
        simdi = dogrulama.zaman_oku(mesaj["zaman_damgasi"])
        cikti = isleme.uret(
            mesaj,
            self.df,
            simdi,
            toplam_butce=10000.0,
            hedef_cpa_max=80.0,
            kampanya_sayisi=2,
            haric_kanallar=["Google Ads"],
        )
        kanallar = [k["kanal"] for k in cikti["onerilen_kampanyalar"]]
        self.assertNotIn("Google Ads", kanallar)
        for kampanya in cikti["onerilen_kampanyalar"]:
            self.assertLessEqual(kampanya["simule_cpa_tl"], 80.0)

    def test_cli_goreceli_yollari_depo_kokunden_cozer(self):
        mesaj = json.loads((self.kok / "data" / "ajan1-cikti.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as gecici_dizin:
            cikti_yolu = Path(gecici_dizin) / "nested" / "ajan2-onay.json"
            red_yolu = Path(gecici_dizin) / "nested" / "ajan2-red.json"
            sonuc = subprocess.run(
                [
                    sys.executable,
                    str(self.kok / "src" / "ajan2_calistir.py"),
                    "--girdi",
                    "data/ajan1-cikti.json",
                    "--sirket",
                    "data/kampanya-simulasyon-g3.csv",
                    "--cikti",
                    str(cikti_yolu),
                    "--red_cikti",
                    str(red_yolu),
                    "--simdi",
                    mesaj["zaman_damgasi"],
                ],
                cwd=gecici_dizin,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                check=True,
            )
            self.assertIn("ONAY:", sonuc.stdout)
            yuklenen = json.loads(cikti_yolu.read_text(encoding="utf-8"))
            self.assertEqual(yuklenen["durum"], "onay")
            self.assertFalse(red_yolu.exists())


if __name__ == "__main__":
    unittest.main()
