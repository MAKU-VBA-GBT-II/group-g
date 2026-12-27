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
    def test_turkce_karakter_ve_aksan_ayni_kelime_sayilir(self):
        self.assertEqual(isleme.kelimeler("Elazığspor"), isleme.kelimeler("Elazigspor"))
        self.assertEqual(isleme.kelimeler("Real Madrid Alavés"), isleme.kelimeler("real madrid alaves"))
        self.assertGreater(isleme.benzerlik_skoru("Elazığspor kampanya", ["Elazigspor kampanya"]), 0.9)

    def test_kanal_gecmisi_kategoriye_gore_cpa_hesaplar(self):
        import pandas as pd

        df = pd.DataFrame({
            "kanal": ["A", "A", "B"],
            "kategori": ["Moda", "Spor", "Spor"],
            "harcama_tl": [100.0, 1000.0, 200.0],
            "donusum": [10, 10, 10],
        })
        sonuc = isleme.kanal_gecmisi(df, "Moda")
        a = sonuc[sonuc["kanal"] == "A"].iloc[0]
        b = sonuc[sonuc["kanal"] == "B"].iloc[0]
        self.assertEqual((a["cpa"], a["gecmis"]), (10.0, "kategori"))
        self.assertEqual((b["cpa"], b["gecmis"]), (20.0, "kanal_geneli"))
        self.assertEqual(list(sonuc["kanal"]), ["A", "B"])
        yok = isleme.kanal_gecmisi(df, "Olmayan Kategori")
        self.assertEqual(set(yok["gecmis"]), {"kanal_geneli"})

    def test_perakende_kaydinda_marka_urun_ve_bant_metinde_gecer(self):
        mesaj = json.loads((self.kok / "data" / "ajan1-cikti.json").read_text(encoding="utf-8"))
        # Kampanyalar, trend puanına göre sıralı kayıtları sırayla kullanır (örnekte birden çok üretici var, #135)
        kayitlar = sorted(mesaj["veriler"], key=lambda k: -k["trend_puani"])
        simdi = dogrulama.zaman_oku(mesaj["zaman_damgasi"])
        cikti = isleme.uret(mesaj, self.df, simdi, toplam_butce=10000.0, hedef_cpa_max=80.0, kampanya_sayisi=3)
        beklenen_sira = [
            "kampanya_kodu", "kanal", "kategori", "hedef_bolge",
            "uretilmis_baslik", "uretilmis_metin", "benzerlik_skoru",
            "planlanan_harcama_tl", "beklenen_donusum", "simule_cpa_tl", "hedef_cpa_max",
            "yerli_marka", "urun_tipi", "aktuel_fiyat_bandi_tl", "trend_gerekcesi",
        ]
        for i, k in enumerate(cikti["onerilen_kampanyalar"]):
            kayit = kayitlar[i % len(kayitlar)]
            ilk_ornek = kayit["ornek_urunler"][0]
            self.assertEqual([a for a in k if not a.startswith("_")], beklenen_sira)
            self.assertEqual(k["yerli_marka"], kayit["yerli_marka"])
            self.assertEqual(k["urun_tipi"], kayit["urun_tipi"])
            self.assertEqual(k["aktuel_fiyat_bandi_tl"], kayit["aktuel_fiyat_bandi_tl"])
            self.assertEqual(k["trend_gerekcesi"], kayit["trend_gerekcesi"])
            for parca in (
                kayit["yerli_marka"],
                kayit["urun_tipi"],
                kayit["aktuel_fiyat_bandi_tl"],
                kayit["hedef_perakendeci"],
                ilk_ornek["ad"],
                f"{ilk_ornek['fiyat_tl']:.2f} TL",
            ):
                self.assertIn(parca, k["uretilmis_metin"])

    def test_mevsimsel_kayitta_yukseliste_gecmez(self):
        mesaj = json.loads((self.kok / "data" / "ajan1-cikti.json").read_text(encoding="utf-8"))
        self.assertEqual(mesaj["veriler"][0]["trend_kanit"], "mevsimsel")
        simdi = dogrulama.zaman_oku(mesaj["zaman_damgasi"])
        cikti = isleme.uret(mesaj, self.df, simdi, kampanya_sayisi=3)
        for k in cikti["onerilen_kampanyalar"]:
            birlesik = isleme.tr_kucuk(f"{k['uretilmis_baslik']} {k['uretilmis_metin']}")
            self.assertNotIn("yükselişte", birlesik)
            self.assertNotIn("yükseliş", birlesik)
            self.assertNotIn("trend", birlesik)
            self.assertIn("Mevsime uygun bir seçim.", k["uretilmis_metin"])

        canli = json.loads(json.dumps(mesaj))
        canli["veriler"][0]["trend_kanit"] = "canli_trend"
        cikti_canli = isleme.uret(canli, self.df, simdi, kampanya_sayisi=1)
        self.assertIn("Arama ilgisi şu an yükselişte.", cikti_canli["onerilen_kampanyalar"][0]["uretilmis_metin"])

    def test_perakende_olmayan_eski_cikti_degismez(self):
        simdi = datetime(2026, 12, 18, 16, 0, 0, tzinfo=timezone.utc)
        mesaj = {
            "durum": "onay",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan2",
            "zaman_damgasi": dogrulama.zaman_yaz(simdi),
            "kategori": "Moda",
            "toplam_kayit": 1,
            "veriler": [{
                "reklam_id": "RAD-202612-099",
                "kaynak": "Google Trends",
                "uretim_zamani": "2026-12-18T15:30:00Z",
                "kategori": "Moda",
                "hedef_bolge": "TR-Marmara",
                "reklam_baslik": "Kışlık Bot Kampanyası",
                "reklam_metni": "Sıcak tutan kışlık botlarda indirim fırsatı.",
                "reklam_formati": "Gorsel",
                "trend_kelime": "kislik-bot",
                "trend_puani": 80,
            }],
        }
        self.assertEqual(dogrulama.dogrula(mesaj, simdi, self.kategoriler, self.bolgeler), [])
        cikti = isleme.uret(mesaj, self.df, simdi, toplam_butce=10000.0, hedef_cpa_max=80.0, kampanya_sayisi=3)
        firsat = isleme.baslik_yap(isleme.en_iyi_firsat_kelimesi(self.df, "Moda"), isleme.FIRSAT_SOZLUGU)
        eski_sira = [
            "kampanya_kodu", "kanal", "kategori", "hedef_bolge",
            "uretilmis_baslik", "uretilmis_metin", "benzerlik_skoru",
            "planlanan_harcama_tl", "beklenen_donusum", "simule_cpa_tl", "hedef_cpa_max",
        ]
        for k in cikti["onerilen_kampanyalar"]:
            self.assertEqual([a for a in k if not a.startswith("_")], eski_sira)
            beklenen_b, beklenen_m = isleme.metin_uret(k["kanal"], "Kışlık Bot", firsat)
            self.assertEqual(k["uretilmis_baslik"], beklenen_b)
            self.assertEqual(k["uretilmis_metin"], beklenen_m)

    def test_perakende_ust_zarfinda_hedef_perakendeci_bulunur(self):
        mesaj = json.loads((self.kok / "data" / "ajan1-cikti.json").read_text(encoding="utf-8"))
        simdi = dogrulama.zaman_oku(mesaj["zaman_damgasi"])
        cikti = isleme.uret(mesaj, self.df, simdi, kampanya_sayisi=3)
        self.assertEqual(cikti["hedef_perakendeci"], mesaj["veriler"][0]["hedef_perakendeci"])
        for alan in ("aktuel_fiyat_min_tl", "aktuel_fiyat_max_tl"):
            if alan in mesaj:
                self.assertEqual(cikti[alan], mesaj[alan])
            else:
                self.assertNotIn(alan, cikti)

    def test_perakende_olmayan_ust_zarfta_perakende_alani_yoktur(self):
        simdi = datetime(2026, 12, 18, 16, 0, 0, tzinfo=timezone.utc)
        mesaj = {
            "durum": "onay",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan2",
            "zaman_damgasi": dogrulama.zaman_yaz(simdi),
            "kategori": "Moda",
            "toplam_kayit": 1,
            "veriler": [{
                "reklam_id": "RAD-202612-099",
                "kaynak": "Google Trends",
                "uretim_zamani": "2026-12-18T15:30:00Z",
                "kategori": "Moda",
                "hedef_bolge": "TR-Marmara",
                "reklam_baslik": "Kışlık Bot Kampanyası",
                "reklam_metni": "Sıcak tutan kışlık botlarda indirim fırsatı.",
                "reklam_formati": "Gorsel",
                "trend_kelime": "kislik-bot",
                "trend_puani": 80,
            }],
        }
        cikti = isleme.uret(mesaj, self.df, simdi, kampanya_sayisi=3)
        for alan in ("hedef_perakendeci", "aktuel_fiyat_min_tl", "aktuel_fiyat_max_tl"):
            self.assertNotIn(alan, cikti)
        self.assertEqual(
            list(cikti),
            ["durum", "gonderen_ajan", "hedef_ajan", "zaman_damgasi", "oneri_id", "kaynak",
             "uretim_zamani", "onerilen_kampanyalar"],
        )
if __name__ == "__main__":
    unittest.main()
