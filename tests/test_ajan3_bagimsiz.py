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
import ajan3_bagimsiz as bagimsiz  # noqa: E402
import ajan3_isle as isleme  # noqa: E402

SIMDI = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
KOCAELISPOR_KOSUSU = ROOT / "runs" / "run-20261213-122027-957d98"
A101_KOSUSU = ROOT / "runs" / "run-20261222-211533-362c7e"
SON = date(2026, 11, 11)


def _json(yol):
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def zarf(**ek):
    """Tek ürünlü geçerli katalog önerisi (Twigy ev ayakkabısı); ek alanlar ürünü değiştirir."""
    mesaj = _json(ROOT / "tests" / "veri" / "ajan2-katalog.json")
    mesaj["onerilen_kampanyalar"] = mesaj["onerilen_kampanyalar"][1:]
    mesaj["onerilen_kampanyalar"][0].update(ek)
    return mesaj


def ajan1(**ek):
    urun = zarf()["onerilen_kampanyalar"][0]
    kayit = {a: urun[a] for a in ("uretici", "urun_adi", "urun_tipi", "fiyat_tl", "fiyat_notu", "urun_url")}
    kayit.update(ek)
    return {"veriler": [], "katalog_urunleri": [kayit]}


def onceki_zarf(**ek):
    """Ajan 2'nin katalog biçimine geçmeden önceki çıktısı."""
    urun = {"kampanya_kodu": "CMP-OPT-01", "yerli_marka": "Koton", "urun_tipi": "Çorap",
            "aktuel_fiyat_bandi_tl": "200–580 TL", "trend_gerekcesi": "Mevsimsel seçim."}
    urun.update(ek)
    return {"aktuel_fiyat_min_tl": 150.0, "aktuel_fiyat_max_tl": 750.0, "onerilen_kampanyalar": [urun]}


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

    def test_fiyat_bandi_turkce_sayi_bicimini_okur(self):
        for metin, beklenen in (("1.800–2.400 TL", (1800.0, 2400.0)), ("399,90 - 549 TL", (399.9, 549.0)), ("uygun fiyat", None)):
            with self.subTest(metin=metin):
                self.assertEqual(bagimsiz.fiyat_bandi({"aktuel_fiyat_bandi_tl": metin}), beklenen)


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
        # Koton önceki biçimde geçerliydi; katalog ürününde yalnızca CSV'deki üreticiler geçer.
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
        for alan in bagimsiz.KATALOG_ALANLARI:
            with self.subTest(alan=alan):
                self.assertIn((alan, "eksik_alan"), hatalar(bagimsiz.segment_denetle(zarf(**{alan: ""}))))
        mesaj = zarf()
        del mesaj["onerilen_kampanyalar"][0]["fiyat_tl"]
        self.assertEqual(hatalar(bagimsiz.segment_denetle(mesaj)), [("fiyat_tl", "eksik_alan")])

    def test_ayni_urun_iki_kez_onerilemez(self):
        mesaj = zarf()
        mesaj["onerilen_kampanyalar"].append({**mesaj["onerilen_kampanyalar"][0], "kampanya_kodu": "CMP-OPT-09"})
        self.assertEqual(hatalar(bagimsiz.segment_denetle(mesaj)), [("urun_url", "yinelenen_kayit")])

    def test_urunsuz_reklam_onerisi_reddedilir(self):
        mesaj = _json(ROOT / "data" / "ornek-ajan2.json")
        self.assertIn(("urun_tipi", "eksik_alan"), hatalar(bagimsiz.segment_denetle(mesaj)))


class KatalogDenetimiTestleri(unittest.TestCase):
    def test_canli_katalogdaki_urunler_gecer(self):
        """26 Aralık canlı Ajan 1 koşusundan alınan iki gerçek ürün."""
        mesaj = _json(ROOT / "tests" / "veri" / "ajan2-katalog.json")
        sonuc = isleme.denetle(mesaj, SIMDI, ajan1=_json(ROOT / "tests" / "veri" / "ajan1-katalog.json"), trend=[])
        self.assertEqual(sonuc["durum"], "onay", sonuc.get("sorunlu_alanlar"))
        self.assertEqual(sonuc["nihai_rapor"]["denetimler"],
                         {"segment_uyumu": "gecti", "katalog_eslesmesi": "gecti", "trend_kaniti": "gecti"})
        self.assertEqual(sonuc["nihai_rapor"]["mevsimsel_urun_kodlari"], ["CMP-OPT-01", "CMP-OPT-02"])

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


class OncekiBicimTestleri(unittest.TestCase):
    def test_22_aralik_pijama_takimi_reklam_kanali_yuzunden_elenmez(self):
        """#131: aynı üç ürün, 123,46 TL CPA'lı Koton Pijama dahil, onaylanır."""
        mesaj = _json(A101_KOSUSU / "tur2-ajan2-cikti.json")
        sonuc = isleme.denetle(mesaj, SIMDI, ajan1=_json(A101_KOSUSU / "tur1-ajan1-cikti.json"))
        self.assertEqual(sonuc["durum"], "onay", sonuc.get("sorunlu_alanlar"))
        self.assertIn("Pijama Takımı", [k["urun_tipi"] for k in sonuc["nihai_rapor"]["onaylanan_kampanyalar"]])
        self.assertEqual(sonuc["nihai_rapor"]["denetimler"]["trend_kaniti"], "calistirilmadi")

    def test_13_aralik_kocaelispor_onayi_reddedilir(self):
        sonuc = isleme.denetle(_json(KOCAELISPOR_KOSUSU / "tur4-ajan2-cikti.json"), SIMDI)
        segment = {s["kampanya_kodu"] for s in sonuc["sorunlu_alanlar"] if s["hata_turu"] == "segment_uyumsuzlugu"}
        self.assertEqual((sonuc["durum"], segment), ("red", {"CMP-OPT-01", "CMP-OPT-02"}))

    def test_bant_disi_ve_kaynaksiz_urun_reddedilir(self):
        self.assertEqual(hatalar(bagimsiz.segment_denetle(onceki_zarf(aktuel_fiyat_bandi_tl="1.800–2.400 TL"))),
                         [("aktuel_fiyat_bandi_tl", "segment_uyumsuzlugu")])
        self.assertEqual(hatalar(bagimsiz.katalog_denetle(onceki_zarf(), {"veriler": []})), [("yerli_marka", "ham_veri_uyumsuzlugu")])

    def test_bir_urun_katalog_bicimindeyse_hepsi_katalog_kurallarina_uyar(self):
        mesaj = zarf()
        mesaj["onerilen_kampanyalar"] += onceki_zarf()["onerilen_kampanyalar"]
        self.assertIn(("urun_url", "eksik_alan"), hatalar(bagimsiz.segment_denetle(mesaj)))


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
