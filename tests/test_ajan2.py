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

SIMDI = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
YASAK_ALANLAR = {"kanal", "uretilmis_baslik", "uretilmis_metin", "benzerlik_skoru", "planlanan_harcama_tl",
                 "beklenen_donusum", "simule_cpa_tl", "hedef_cpa_max", "hedef_perakendeci", "reklam_baslik"}


def urun(tip, uretici, ad, fiyat, artis, tarih="2026-12-26"):
    return {
        "uretici": uretici, "urun_adi": ad, "urun_tipi": tip, "fiyat_tl": fiyat,
        "fiyat_notu": "katalog fiyatı" if fiyat is not None else "fiyat yok",
        "urun_url": f"https://ornek.test/{uretici}/{ad}".replace(" ", "-"),
        "toplama_zamani": "2026-12-26T11:00:00Z",
        "trend_artis_yuzdesi": artis,
        "trend_tarihi": tarih if artis is not None else None,
        "trend_notu": None if artis is not None else "trend verisi alınamadı",
    }


def mesaj(urunler, **ek):
    m = {"durum": "onay", "gonderen_ajan": "ajan1", "hedef_ajan": "ajan2", "zaman_damgasi": "2026-12-26T11:10:00Z",
         "kategori": "Moda", "katalog_urunleri": urunler, "aktuel_fiyat_min_tl": 150.0, "aktuel_fiyat_max_tl": 1500.0}
    m.update(ek)
    return m


def anahtarlar(nesne):
    if isinstance(nesne, dict):
        for k, v in nesne.items():
            yield k
            yield from anahtarlar(v)
    elif isinstance(nesne, list):
        for i in nesne:
            yield from anahtarlar(i)


def uc_urun():
    """#131'deki üç ürün: bot, polar, pijama takımı (sayılar #136'daki tablodan)."""
    return [
        urun("Kadın Bot", "Polaris", "Polaris Kışlık Bot", 1260.0, 51.9),
        urun("Polar", "Kinetix", "Kinetix Polar Üst", 900.0, 37.7),
        urun("Pijama Takımı", "Koton", "Koton Pijama Takımı", 880.0, 20.0),
    ]


class Ajan2Testleri(unittest.TestCase):
    def test_urunler_trend_artisina_gore_siralanir(self):
        cikti = isleme.uret(mesaj(uc_urun() + [urun("Terlik", "Ceyo", "Ceyo Terlik", 650.0, 3.3)]), SIMDI, min_artis=0.0)
        self.assertEqual(cikti["durum"], "onay")
        self.assertEqual([o["urun_tipi"] for o in cikti["onerilen_urunler"]],
                         ["Kadın Bot", "Polar", "Pijama Takımı", "Terlik"])
        self.assertEqual([o["sira"] for o in cikti["onerilen_urunler"]], [1, 2, 3, 4])

    def test_gerekcede_gercek_artis_yuzdesi_yazar(self):
        urunler = uc_urun() + [urun("Terlik", "Ceyo", "Ceyo Terlik", 650.0, 3.3)]
        cikti = isleme.uret(mesaj(urunler), SIMDI, min_artis=0.0)
        nedenler = {o["urun_tipi"]: o["trend_gerekcesi"] for o in cikti["onerilen_urunler"]}
        self.assertIn("Kadın bot aramaları son 7 günde %52 arttı", nedenler["Kadın Bot"])
        self.assertIn("Polar aramaları son 7 günde %38 arttı", nedenler["Polar"])
        self.assertIn("Terlik aramaları son 7 günde %3 arttı", nedenler["Terlik"])
        self.assertIn("2026-12-26", nedenler["Kadın Bot"])

    def test_pijama_takimi_reklam_kanali_yuzunden_elenmez(self):
        cikti = isleme.uret(mesaj(uc_urun()), SIMDI, oneri_sayisi=3)
        self.assertEqual({o["urun_adi"] for o in cikti["onerilen_urunler"]},
                         {"Polaris Kışlık Bot", "Kinetix Polar Üst", "Koton Pijama Takımı"})

    def test_ciktida_cpa_butce_kanal_ve_reklam_alani_yoktur(self):
        cikti = isleme.uret(mesaj(uc_urun()), SIMDI)
        self.assertFalse(YASAK_ALANLAR & set(anahtarlar(cikti)))
        for o in cikti["onerilen_urunler"]:
            for alan in ("uretici", "urun_adi", "fiyat_tl", "urun_url", "trend_kanit", "trend_artis_yuzdesi", "trend_tarihi", "trend_gerekcesi"):
                self.assertIn(alan, o)

    def test_fiyat_bandi_disindaki_urun_onerilmez(self):
        urunler = uc_urun() + [urun("Mont", "Dagi", "Dagi Mont", 4999.0, 99.0)]
        cikti = isleme.uret(mesaj(urunler), SIMDI)
        self.assertNotIn("Mont", [o["urun_tipi"] for o in cikti["onerilen_urunler"]])

    def test_trendi_olmayan_ya_da_dusen_ya_da_fiyatsiz_urun_onerilmez(self):
        urunler = uc_urun() + [
            urun("Çorap", "Bross", "Bross Çorap", 200.0, None),
            urun("Terlik", "Ceyo", "Ceyo Terlik", 650.0, -8.3),
            urun("Atlet", "Anıl", "Anıl Atlet", None, 40.0),
        ]
        cikti = isleme.uret(mesaj(urunler), SIMDI)
        tipler = [o["urun_tipi"] for o in cikti["onerilen_urunler"]]
        for yok in ("Çorap", "Terlik", "Atlet"):
            self.assertNotIn(yok, tipler)

    def test_reddedilen_urunun_yerine_uygun_urun_gelir(self):
        yedek = urun("Kadın Bot", "Vicco", "Vicco Kışlık Bot", 1300.0, 51.9)
        ilk = urun("Kadın Bot", "Polaris", "Polaris Kışlık Bot", 1260.0, 51.9)
        urunler = [ilk, yedek, urun("Polar", "Kinetix", "Kinetix Polar Üst", 900.0, 37.7)]
        once = isleme.uret(mesaj(urunler), SIMDI, oneri_sayisi=2)
        self.assertEqual(once["onerilen_urunler"][0]["urun_adi"], "Polaris Kışlık Bot")
        sonra = isleme.uret(mesaj(urunler), SIMDI, oneri_sayisi=2, haric_urunler=[ilk["urun_url"]])
        adlar = [o["urun_adi"] for o in sonra["onerilen_urunler"]]
        self.assertNotIn("Polaris Kışlık Bot", adlar)
        self.assertIn("Vicco Kışlık Bot", adlar)
        self.assertEqual(len(adlar), 2)

    def test_fiyat_bandi_disi_urun_reddedilince_bantta_olan_gelir(self):
        pahali = urun("Kadın Bot", "Dagi", "Dagi Bot", 2500.0, 60.0)
        uygun = urun("Kadın Bot", "Vicco", "Vicco Bot", 1200.0, 60.0)
        cikti = isleme.uret(mesaj([pahali, uygun]), SIMDI, oneri_sayisi=1)
        self.assertEqual([o["urun_adi"] for o in cikti["onerilen_urunler"]], ["Vicco Bot"])

    def test_farkli_ureticiler_tercih_edilir(self):
        urunler = [
            urun("Kadın Bot", "Polaris", "Polaris Bot", 1000.0, 51.9),
            urun("Kadın Bot", "Vicco", "Vicco Bot", 1100.0, 51.9),
            urun("Polar", "Polaris", "Polaris Polar", 900.0, 37.7),
            urun("Polar", "Dagi", "Dagi Polar", 950.0, 37.7),
        ]
        cikti = isleme.uret(mesaj(urunler), SIMDI, oneri_sayisi=2)
        self.assertEqual([o["uretici"] for o in cikti["onerilen_urunler"]], ["Polaris", "Dagi"])

    def test_trend_verisi_bos_gelince_red_doner(self):
        urunler = [urun("Kadın Bot", "Polaris", "Polaris Bot", 1000.0, None), urun("Polar", "Dagi", "Dagi Polar", 950.0, None)]
        cikti = isleme.uret(mesaj(urunler), SIMDI)
        self.assertEqual((cikti["durum"], cikti["gonderen_ajan"], cikti["hedef_ajan"]), ("red", "ajan2", "ajan1"))
        self.assertEqual(cikti["sorunlu_alanlar"][0]["hata_turu"], "trend_verisi_alinamadi")
        self.assertIn("trend verisi alınamadı", cikti["gerekce"])

    def test_uygun_urun_kalmazsa_bos_liste_onaylanmaz(self):
        yalniz = urun("Kadın Bot", "Polaris", "Polaris Bot", 1000.0, 51.9)
        cikti = isleme.uret(mesaj([yalniz]), SIMDI, haric_urunler=[yalniz["urun_url"]])
        self.assertEqual(cikti["durum"], "red")
        self.assertEqual(cikti["sorunlu_alanlar"][0]["hata_turu"], "uygun_urun_yok")

    def test_en_az_artis_esigi_zayif_trendi_eler(self):
        urunler = uc_urun() + [urun("Terlik", "Ceyo", "Ceyo Terlik", 650.0, 3.3)]
        cikti = isleme.uret(mesaj(urunler), SIMDI, min_artis=10.0)
        self.assertNotIn("Terlik", [o["urun_tipi"] for o in cikti["onerilen_urunler"]])
        self.assertEqual({o["trend_kanit"] for o in cikti["onerilen_urunler"]}, {"canli_trend"})

    def test_varsayilan_esik_ayar_dosyasindan_10_okunur_ve_liste_doldurulmaz(self):
        """#136: Varsayılan %10 eşiği ayar dosyasından okunur; eşik altı ürünler listeyi doldurmak için eklenmez."""
        self.assertEqual(isleme.varsayilan_min_artis(ROOT / "config.example.json"), 10.0)
        urunler = [
            urun("Pijama", "Cottonhill", "Cottonhill Pijama", 725.0, 14.1),
            urun("Gecelik", "Yeni İnci", "Viskon Gecelik", 1260.0, 3.7),
            urun("Korse", "Emay", "Emay Korse", 355.0, 3.6),
        ]
        cikti = isleme.uret(mesaj(urunler), SIMDI, oneri_sayisi=3)
        self.assertEqual(cikti["durum"], "onay")
        self.assertEqual(cikti["trend_min_artis_yuzdesi"], 10.0)
        self.assertEqual([o["urun_tipi"] for o in cikti["onerilen_urunler"]], ["Pijama"])

    def test_esigi_gecen_urun_yoksa_acikca_yazar(self):
        """#136: %10 eşiğini geçen hiç ürün yoksa gerekçe ve sorun mesajında açıkça belirtilir."""
        urunler = [
            urun("Gecelik", "Yeni İnci", "Viskon Gecelik", 1260.0, 3.7),
            urun("Korse", "Emay", "Emay Korse", 355.0, 3.6),
        ]
        cikti = isleme.uret(mesaj(urunler), SIMDI, oneri_sayisi=3)
        self.assertEqual(cikti["durum"], "red")
        self.assertIn("%10", cikti["gerekce"])
        self.assertIn("eşiğini geçen", cikti["gerekce"])
        self.assertIn("%10", cikti["sorunlu_alanlar"][0]["mesaj"])

    def test_fiyat_bandi_zarfa_tasinir(self):
        cikti = isleme.uret(mesaj(uc_urun()), SIMDI)
        self.assertEqual((cikti["aktuel_fiyat_min_tl"], cikti["aktuel_fiyat_max_tl"]), (150.0, 1500.0))

    def test_dogrulayici_gecerli_girdiyi_kabul_eder(self):
        self.assertEqual(dogrulama.dogrula(mesaj(uc_urun()), SIMDI), [])

    def test_dogrulayici_eksik_baglanti_ve_bayat_veriyi_yakalar(self):
        eksik = urun("Polar", "Dagi", "Dagi Polar", 950.0, 37.7)
        eksik["urun_url"] = None
        bayat = urun("Terlik", "Ceyo", "Ceyo Terlik", 650.0, 3.3)
        bayat["toplama_zamani"] = "2026-12-20T11:00:00Z"
        turler = {s["hata_turu"] for s in dogrulama.dogrula(mesaj([eksik, bayat]), SIMDI)}
        self.assertIn("eksik_alan", turler)
        self.assertIn("bayat_veri", turler)

    def test_dogrulayici_fiyat_yoksa_fiyat_notu_ister(self):
        u = urun("Polar", "Dagi", "Dagi Polar", None, 37.7)
        u["fiyat_notu"] = None
        sorunlar = dogrulama.dogrula(mesaj([u]), SIMDI)
        self.assertEqual([s["alan"] for s in sorunlar], ["fiyat_notu"])

    def test_turkce_buyuk_harf(self):
        self.assertEqual(isleme.bas_harf_buyuk(isleme.tr_kucuk("İç Giyim")), "İç giyim")
        self.assertEqual(isleme.bas_harf_buyuk("ısıtıcı"), "Isıtıcı")

    def test_cli_onay_ve_red_dosyalarini_yazar(self):
        with tempfile.TemporaryDirectory() as gecici:
            girdi = Path(gecici) / "girdi.json"
            cikti_yolu = Path(gecici) / "nested" / "onay.json"
            red_yolu = Path(gecici) / "nested" / "red.json"
            girdi.write_text(json.dumps(mesaj(uc_urun()), ensure_ascii=False), encoding="utf-8")

            def calistir(*ek):
                return subprocess.run(
                    [sys.executable, str(ROOT / "src" / "ajan2_calistir.py"), "--girdi", str(girdi),
                     "--cikti", str(cikti_yolu), "--red_cikti", str(red_yolu), "--simdi", "2026-12-26T12:00:00Z", *ek],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    env={**os.environ, "PYTHONIOENCODING": "utf-8"}, check=True)

            self.assertIn("ONAY:", calistir().stdout)
            self.assertEqual(json.loads(cikti_yolu.read_text(encoding="utf-8"))["durum"], "onay")
            self.assertFalse(red_yolu.exists())

            calistir("--kampanya_sayisi", "2")
            self.assertEqual(len(json.loads(cikti_yolu.read_text(encoding="utf-8"))["onerilen_urunler"]), 2)

            bos_trend = [urun("Polar", "Dagi", "Dagi Polar", 950.0, None)]
            girdi.write_text(json.dumps(mesaj(bos_trend), ensure_ascii=False), encoding="utf-8")
            self.assertIn("RED:", calistir().stdout)
            self.assertEqual(json.loads(red_yolu.read_text(encoding="utf-8"))["durum"], "red")


if __name__ == "__main__":
    unittest.main()
