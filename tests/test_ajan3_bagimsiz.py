"""Ajan 3 bağımsız denetim testleri: ürün, üretici, fiyat ve trend (#131, #135, #136, #137, #138)."""
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import ajan1_trend  # noqa: E402  (yalnızca uyum testinde)
import ajan2_isle  # noqa: E402  (yalnızca uyum testinde)
import ajan3_bagimsiz as bagimsiz  # noqa: E402
import ajan3_isle as isleme  # noqa: E402

SIMDI = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
SON = date(2026, 11, 11)


def _json(yol):
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def zarf(**ek):
    """Tek ürünlü geçerli katalog önerisi (Twigy ev ayakkabısı); ek alanlar ürünü değiştirir."""
    mesaj = _json(ROOT / "tests" / "veri" / "ajan2-katalog.json")
    mesaj["onerilen_urunler"] = mesaj["onerilen_urunler"][1:]
    mesaj["onerilen_urunler"][0].update(ek)
    return mesaj


def ajan1(**ek):
    urun = zarf()["onerilen_urunler"][0]
    kayit = {a: urun[a] for a in ("uretici", "urun_adi", "urun_tipi", "fiyat_tl", "fiyat_notu", "urun_url")}
    kayit.update(ek)
    return {"veriler": [], "katalog_urunleri": [kayit]}


def trend(tip, onceki, son, cekim=SON + timedelta(days=1), gun=35):
    bitis = cekim - timedelta(days=1)
    return [{"cekim_tarihi": cekim, "urun_tipi": tip, "tarih": bitis - timedelta(days=i), "ilgi": son if i < 7 else onceki}
            for i in range(gun)]


def hatalar(sorunlar):
    return [(s["alan"], s["hata_turu"]) for s in sorunlar]


class MetinYardimcilariTestleri(unittest.TestCase):
    def test_sade_turkce_ve_aksan_katlar(self):
        self.assertEqual([bagimsiz.sade(m) for m in ("BİM", "Hermès", "Elazığspor")], ["bim", "hermes", "elazigspor"])

    def test_spor_gundemi_kulup_adini_yakalar_spor_ayakkabiyi_yakalamaz(self):
        self.assertEqual(bagimsiz.spor_gundem_bul("Size Özel Kocaelispor Kampanyası"), "kocaelispor")
        self.assertEqual(bagimsiz.spor_gundem_bul("Kasimpasa Sk Goztepe"), "kasımpaşa")
        for temiz in ("Lescon spor ayakkabı", "Sneaker modelleri", "Sporcu çorabı", "Eşofman takımı"):
            with self.subTest(metin=temiz):
                self.assertIsNone(bagimsiz.spor_gundem_bul(temiz))


class SegmentDenetimiTestleri(unittest.TestCase):
    def test_uygun_urun_gecer_ve_perakendeci_adi_aranmaz(self):
        mesaj = zarf()
        self.assertNotIn("hedef_perakendeci", mesaj)
        self.assertEqual(bagimsiz.segment_denetle(mesaj), [])

    def test_perakendeci_adi_yazilsa_da_karari_etkilemez(self):
        mesaj = zarf()
        mesaj["hedef_perakendeci"] = "Carrefour"
        self.assertEqual(bagimsiz.segment_denetle(mesaj), [])

    def test_csvdeki_her_uretici_kabul_edilir(self):
        ureticiler = bagimsiz.ureticileri_oku()
        self.assertGreaterEqual(len(ureticiler), 8)
        for ad in ureticiler:
            with self.subTest(uretici=ad):
                self.assertEqual(bagimsiz.segment_denetle(zarf(uretici=ad)), [])

    def test_listede_olmayan_uretici_reddedilir(self):
        for ad in ("Zara", "Koton"):
            with self.subTest(uretici=ad):
                self.assertEqual(hatalar(bagimsiz.segment_denetle(zarf(uretici=ad))), [("uretici", "segment_uyumsuzlugu")])

    def test_luks_marka_ve_mac_gundemi_reddedilir(self):
        for ad in ("Hermes Çanta", "Kocaelispor Atkısı"):
            with self.subTest(ad=ad):
                self.assertEqual(hatalar(bagimsiz.segment_denetle(zarf(urun_adi=ad))), [("urun_adi", "segment_uyumsuzlugu")])

    def test_bant_disi_fiyat_reddedilir(self):
        for fiyat in (149.0, 1501.0):
            with self.subTest(fiyat=fiyat):
                self.assertEqual(hatalar(bagimsiz.segment_denetle(zarf(fiyat_tl=fiyat))), [("fiyat_tl", "segment_uyumsuzlugu")])

    def test_gecersiz_fiyat_reddedilir(self):
        for fiyat in (0, -5, True, "ucuz", float("nan"), float("inf")):
            with self.subTest(fiyat=fiyat):
                self.assertEqual(hatalar(bagimsiz.segment_denetle(zarf(fiyat_tl=fiyat))), [("fiyat_tl", "gecersiz_deger")])

    def test_eksik_alanlar_reddedilir(self):
        for alan in bagimsiz.ZORUNLU_ALANLAR:
            with self.subTest(alan=alan):
                self.assertIn((alan, "eksik_alan"), hatalar(bagimsiz.segment_denetle(zarf(**{alan: ""}))))
        mesaj = zarf()
        del mesaj["onerilen_urunler"][0]["fiyat_tl"]
        self.assertEqual(hatalar(bagimsiz.segment_denetle(mesaj)), [("fiyat_tl", "eksik_alan")])

    def test_ayni_urun_iki_kez_onerilemez(self):
        mesaj = zarf()
        mesaj["onerilen_urunler"].append({**mesaj["onerilen_urunler"][0], "sira": 9})
        self.assertEqual(hatalar(bagimsiz.segment_denetle(mesaj)), [("urun_url", "yinelenen_kayit")])

    def test_red_kaydi_urunun_baglantisini_tasir(self):
        """Çekirdek reddedilen ürünü bu bağlantıyla dışarıda bırakıp yerine başkasını ister (#131)."""
        mesaj = zarf(fiyat_tl=90000.0)
        sorun = isleme.denetle(mesaj, SIMDI, trend=[])["sorunlu_alanlar"][0]
        self.assertEqual((sorun["urun_url"], sorun["sira"]), (mesaj["onerilen_urunler"][0]["urun_url"], 2))


class KatalogDenetimiTestleri(unittest.TestCase):
    def test_canli_katalogdaki_urunler_gecer(self):
        """26 Aralık canlı Ajan 1 koşusundan alınan iki gerçek ürün."""
        mesaj = _json(ROOT / "tests" / "veri" / "ajan2-katalog.json")
        sonuc = isleme.denetle(mesaj, SIMDI, ajan1=_json(ROOT / "tests" / "veri" / "ajan1-katalog.json"), trend=[])
        self.assertEqual(sonuc["durum"], "onay", sonuc.get("sorunlu_alanlar"))
        self.assertEqual(sonuc["nihai_rapor"]["denetimler"],
                         {"segment_uyumu": "gecti", "katalog_eslesmesi": "gecti", "trend_kaniti": "gecti"})
        self.assertEqual(sonuc["nihai_rapor"]["mevsimsel_urunler"], [u["urun_url"] for u in mesaj["onerilen_urunler"]])

    def test_katalogda_olmayan_urun_reddedilir(self):
        mesaj = zarf(urun_url="https://www.twigy.com/uydurma-urun/")
        self.assertEqual(hatalar(bagimsiz.katalog_denetle(mesaj, ajan1())), [("urun_url", "ham_veri_uyumsuzlugu")])

    def test_degistirilen_ad_tip_ve_fiyat_reddedilir(self):
        for alan, deger in (("urun_adi", "Başka Terlik"), ("urun_tipi", "Bot"), ("fiyat_tl", 999.0)):
            with self.subTest(alan=alan):
                self.assertEqual(hatalar(bagimsiz.katalog_denetle(zarf(**{alan: deger}), ajan1())), [(alan, "ham_veri_uyumsuzlugu")])

    def test_baglanti_ureticinin_sitesine_gitmeli(self):
        url = "https://twigy.com.sahte.net/urun"
        self.assertEqual(hatalar(bagimsiz.katalog_denetle(zarf(urun_url=url), ajan1(urun_url=url))), [("urun_url", "ham_veri_uyumsuzlugu")])
        self.assertEqual(hatalar(bagimsiz.katalog_denetle(zarf(urun_url="javascript:x"), ajan1())), [("urun_url", "gecersiz_deger")])

    def test_fiyat_yoksa_uydurulamaz(self):
        self.assertEqual(hatalar(bagimsiz.katalog_denetle(zarf(), ajan1(fiyat_tl=None))), [("fiyat_tl", "ham_veri_uyumsuzlugu")])
        self.assertEqual(hatalar(bagimsiz.katalog_denetle(zarf(fiyat_tl=None), ajan1())), [("fiyat_tl", "ham_veri_uyumsuzlugu")])
        fiyatsiz = zarf(fiyat_tl=None, fiyat_notu="fiyat yok")
        self.assertEqual(isleme.denetle(fiyatsiz, SIMDI, ajan1=ajan1(fiyat_tl=None), trend=[])["durum"], "onay")


class TrendDenetimiTestleri(unittest.TestCase):
    def _denetle(self, kayitlar, **ek):
        alanlar = {"trend_kanit": "canli_trend", "trend_tarihi": SON.isoformat(), **ek}
        return hatalar(bagimsiz.trend_denetle(zarf(**alanlar), kayitlar))

    def test_issue_136_tablosu(self):
        for arama, onceki, son, beklenen in (("kadın bot", 33.5, 50.9, 52), ("polar", 44.8, 61.7, 38), ("terlik", 56.8, 58.7, 3)):
            with self.subTest(arama=arama):
                artis, tarih = bagimsiz.trend_artisi(arama, trend(arama, onceki, son))
                self.assertEqual((round(artis), tarih), (beklenen, "2026-11-11"))

    def test_dogru_artis_gecer_yuvarlama_kabul_edilir(self):
        kayitlar = trend("Ev Ayakkabısı", 33.5, 50.9)
        for artis in (51.9, 52):
            self.assertEqual(self._denetle(kayitlar, trend_artis_yuzdesi=artis), [])

    def test_sisirilmis_artis_ve_yanlis_tarih_reddedilir(self):
        kayitlar = trend("Ev Ayakkabısı", 33.5, 50.9)
        self.assertEqual(self._denetle(kayitlar, trend_artis_yuzdesi=80), [("trend_artis_yuzdesi", "ham_veri_uyumsuzlugu")])
        self.assertEqual(self._denetle(kayitlar, trend_artis_yuzdesi=52, trend_tarihi="2026-12-25"), [("trend_tarihi", "ham_veri_uyumsuzlugu")])

    def test_veri_bos_veya_eksikse_trend_iddiasi_reddedilir(self):
        delik = trend("Ev Ayakkabısı", 33.5, 50.9)
        del delik[10]
        for ad, kayitlar in (("bos", []), ("baska_urun", trend("Bot", 30, 60)), ("34_gun", trend("Ev Ayakkabısı", 30, 60, gun=34)),
                             ("eksik_gun", delik), ("sifir_taban", trend("Ev Ayakkabısı", 0, 60))):
            with self.subTest(ad):
                self.assertEqual(self._denetle(kayitlar, trend_artis_yuzdesi=52), [("trend_artis_yuzdesi", "trend_kaniti_yok")])

    def test_sayisiz_veya_artmayan_trend_iddiasi_reddedilir(self):
        self.assertEqual(self._denetle(trend("Ev Ayakkabısı", 30, 60)), [("trend_artis_yuzdesi", "trend_kaniti_yok")])
        self.assertEqual(self._denetle(trend("Ev Ayakkabısı", 60, 30), trend_artis_yuzdesi=-50), [("trend_artis_yuzdesi", "trend_kaniti_yok")])

    def test_esik_alti_trend_reddedilir_ve_ayar_dosyasiyla_uyumlu(self):
        """#136: Ajan 2 ve Ajan 3 aynı %10 eşiğini ayar dosyasından okur; eşik altı (+%3,7) reddedilir."""
        esik = bagimsiz.varsayilan_min_artis(ROOT / "config.example.json")
        self.assertEqual(esik, 10.0)
        self.assertEqual(esik, ajan2_isle.varsayilan_min_artis(ROOT / "config.example.json"))
        kayitlar = trend("Ev Ayakkabısı", 56.8, 58.7)  # ~+%3.3 (< %10)
        self.assertEqual(self._denetle(kayitlar, trend_artis_yuzdesi=3.3), [("trend_artis_yuzdesi", "trend_kaniti_yok")])

    def test_esik_siniri_ajan1_yuvarlamasiyla_ayni_karari_verir(self):
        """#136: Ajan 1 artışı 1 ondalığa yuvarlar; Ajan 2'nin %10,0 görüp önerdiği %9,96'yı Ajan 3 reddetmemeli."""
        for son, yazilan, gecer in ((109.94, 9.9, False), (109.96, 10.0, True), (110.0, 10.0, True), (110.04, 10.0, True)):
            with self.subTest(son=son):
                kayitlar = trend("Ev Ayakkabısı", 100, son)
                gunluk = {k["tarih"]: k["ilgi"] for k in kayitlar}
                self.assertEqual(ajan1_trend.artis_hesapla(gunluk)[0], yazilan)
                mesaj = zarf(trend_kanit="canli_trend", trend_tarihi=SON.isoformat(), trend_artis_yuzdesi=yazilan)
                adaylar, _ = ajan2_isle.aday_ayikla(mesaj["onerilen_urunler"], 0, 10**6, set(), 10.0)
                self.assertEqual(bool(adaylar), gecer)
                beklenen = [] if gecer else [("trend_artis_yuzdesi", "trend_kaniti_yok")]
                self.assertEqual(hatalar(bagimsiz.trend_denetle(mesaj, kayitlar, min_artis=10.0)), beklenen)

    def test_mevsimsel_urun_trend_verisi_istemez_ama_yanlis_sayi_tasiyamaz(self):
        self.assertEqual(bagimsiz.trend_denetle(zarf(), []), [])
        kayitlar = trend("Ev Ayakkabısı", 60, 30)
        self.assertEqual(self._denetle(kayitlar, trend_kanit="mevsimsel", trend_artis_yuzdesi=-50), [])
        self.assertEqual(self._denetle(kayitlar, trend_kanit="mevsimsel", trend_artis_yuzdesi=90), [("trend_artis_yuzdesi", "ham_veri_uyumsuzlugu")])

    def test_son_cekim_eksikse_tarihli_onceki_cekim_kullanilir(self):
        yeni = trend("Bot", 10, 90, cekim=date(2026, 11, 20), gun=5)
        artis, tarih = bagimsiz.trend_artisi("Bot", trend("Bot", 40, 60) + yeni)
        self.assertEqual((round(artis), tarih), (50, "2026-11-11"))

    def test_csv_okunur_dosya_yoksa_bos_doner(self):
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "trend.csv"
            self.assertEqual(bagimsiz.trend_oku(yol), [])
            satirlar = [f"{k['cekim_tarihi']},Bot,kadın bot,{k['tarih']},{k['ilgi']}" for k in trend("Bot", 40, 60)]
            yol.write_text("\n".join(["cekim_tarihi,urun_tipi,arama,tarih,ilgi", *satirlar]) + "\n", encoding="utf-8")
            self.assertEqual(round(bagimsiz.trend_artisi("Bot", bagimsiz.trend_oku(yol))[0]), 50)


class Ajan2UyumTestleri(unittest.TestCase):
    """Gerçek Ajan 2 kodu -> Ajan 3: iki ajan aynı günlük sayılardan aynı sonuca varmalı."""

    def _ajan1(self):
        def urun(uretici, ad, tip, fiyat, url, artis):
            return {"uretici": uretici, "urun_adi": ad, "urun_tipi": tip, "fiyat_tl": fiyat, "urun_url": url,
                    "trend_artis_yuzdesi": artis, "trend_tarihi": SON.isoformat()}
        return {"aktuel_fiyat_min_tl": 150.0, "aktuel_fiyat_max_tl": 1500.0, "veriler": [], "katalog_urunleri": [
            urun("Vicco", "Kız Çocuk Bot", "Bot", 1250.0, "https://www.vicco.com.tr/bot", 51.9),
            urun("Cottonhill", "Kadın Pijama Takımı", "Pijama", 659.0, "https://www.cottonhill.com.tr/pijama", 37.7),
            urun("Dagi", "Kadın Pijama Takımı", "Pijama", 899.0, "https://www.dagi.com.tr/pijama", 37.7),
        ]}

    KAYITLAR = trend("Bot", 33.5, 50.9) + trend("Pijama", 44.8, 61.7)

    def test_ajan2_onerisi_onaylanir_pijama_elenmez(self):
        kaynak = self._ajan1()
        sonuc = isleme.denetle(ajan2_isle.uret(kaynak, SIMDI, 2), SIMDI, ajan1=kaynak, trend=self.KAYITLAR)
        self.assertEqual(sonuc["durum"], "onay", sonuc.get("sorunlu_alanlar"))
        self.assertEqual([u["urun_tipi"] for u in sonuc["nihai_rapor"]["onaylanan_urunler"]], ["Bot", "Pijama"])
        self.assertEqual(sonuc["nihai_rapor"]["mevsimsel_urunler"], [])

    def test_reddedilen_urunun_yerine_baskasi_gelir_ve_onaylanir(self):
        kaynak = self._ajan1()
        ilk = ajan2_isle.uret(kaynak, SIMDI, 2)
        ilk["onerilen_urunler"][1]["fiyat_tl"] = 90000.0
        red = isleme.denetle(ilk, SIMDI, ajan1=kaynak, trend=self.KAYITLAR)
        haric = {s["urun_url"] for s in red["sorunlu_alanlar"]}
        self.assertEqual(haric, {"https://www.cottonhill.com.tr/pijama"})
        ikinci = isleme.denetle(ajan2_isle.uret(kaynak, SIMDI, 2, haric), SIMDI, ajan1=kaynak, trend=self.KAYITLAR)
        self.assertEqual(ikinci["durum"], "onay", ikinci.get("sorunlu_alanlar"))
        self.assertEqual([u["uretici"] for u in ikinci["nihai_rapor"]["onaylanan_urunler"]], ["Vicco", "Dagi"])


class GerekceVeCliTestleri(unittest.TestCase):
    def test_gerekce_tum_turleri_bir_kez_sayar(self):
        gerekce = isleme.gerekce_yaz([{"hata_turu": t} for t in ("trend_kaniti_yok", "ham_veri_uyumsuzlugu", "trend_kaniti_yok")])
        self.assertEqual(gerekce, "Ürün önerileri: trend kanıtı taşımıyor, ham veriyle uyuşmuyor.")

    def _cli(self, dizin, *ek):
        return subprocess.run(
            [sys.executable, str(ROOT / "src" / "ajan3_calistir.py"), "--girdi", "tests/veri/ajan2-katalog.json",
             "--cikti", str(Path(dizin) / "o.json"), "--red-cikti", str(Path(dizin) / "r.json"),
             "--simdi", "2026-12-26T12:00:00Z", *ek],
            cwd=dizin, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )

    def test_cli_uydurma_fiyati_reddeder(self):
        with tempfile.TemporaryDirectory() as d:
            kaynak = _json(ROOT / "tests" / "veri" / "ajan1-katalog.json")
            for k in kaynak["katalog_urunleri"]:
                k["fiyat_tl"] = 200.0
            yol = Path(d) / "a1.json"
            yol.write_text(json.dumps(kaynak), encoding="utf-8")
            cikti = self._cli(d, "--ajan1", str(yol))
            self.assertIn("RED:", cikti.stdout, cikti.stderr)
            self.assertFalse((Path(d) / "o.json").exists())
            self.assertEqual({s["hata_turu"] for s in _json(Path(d) / "r.json")["sorunlu_alanlar"]}, {"ham_veri_uyumsuzlugu"})

    def test_cli_okunamayan_dosyada_acik_hata_verir(self):
        with tempfile.TemporaryDirectory() as d:
            bozuk = Path(d) / "bozuk.csv"
            bozuk.write_text("a,b\n1,2\n", encoding="utf-8")
            for ek in (("--ajan1", str(Path(d) / "yok.json")), ("--trend", str(bozuk))):
                with self.subTest(ek=ek[0]):
                    cikti = self._cli(d, *ek)
                    self.assertNotEqual(cikti.returncode, 0)
                    self.assertIn("HATA:", cikti.stderr)


if __name__ == "__main__":
    unittest.main()
