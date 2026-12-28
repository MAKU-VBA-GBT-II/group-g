"""Ajan 1 yerli üretici kataloğu (#135) ve trend süzme (#118) birim testleri.

Depo kökünden: python -m unittest tests/test_ajan1_perakende.py
Kart metinleri 26.12.2026'da üretici sitelerinde görülen düzeni taklit eder.
"""

import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

# Gerçek katalog sayfaları uzundur; 400 karakterden kısa gövde erişim engeli sayılır.
GOVDE = "\n".join(["Kargo ve iade koşulları hakkında bilgi alın"] * 12)
KIS = datetime(2026, 12, 26, tzinfo=timezone.utc)

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

import ajan1_katalog as kt  # noqa: E402
import ajan1_perakende as pr  # noqa: E402
import ajan1_toplayici as a1  # noqa: E402
import ajan1_trend as tr  # noqa: E402
import ajan3_bagimsiz as a3  # noqa: E402


def _kart(url, metin, alt="", baslik=""):
    return {"url": url, "metin": metin, "alt": alt, "baslik": baslik}


BROSS_SAYFA = "https://bross.com.tr/kadin-kadin-corap-soket-corap-2"
TWIGY_SAYFA = "https://www.twigy.com/kadin-ev-ayakkabisi/"
BROSS = [_kart("https://bross.com.tr/kadin-lastiksiz-soket-corap-4-adet",
               "Kadın Lastiksiz Soket Çorap 4 Adet\n349.89 ₺", alt="Kadın Lastiksiz Soket Çorap 4 Adet")]
TWIGY = [_kart("https://www.twigy.com/joya-kadin-ev-ayakkabisi-yesil/",
               "%30\nindirim\nTwigy\nJoya Tokalı Peluş Kadın Ev Ayakkabısı\n2299.90 TL 1609.93 TL")]


def _trend(baslik, iliskili=(), alt="Alisveris"):
    return {"trend_baslik": baslik, "iliskili_aramalar": list(iliskili), "alt_kaynak": alt,
            "trend_kelime": pr.ascii_slug(baslik), "arama_hacmi": "2 B+", "artis_orani": "%500", "trend_puani": 64}


def _urun(uretici, tip, fiyat):
    return {"uretici": uretici, "urun_adi": f"{uretici} {tip} Modeli", "urun_tipi": tip, "fiyat_tl": fiyat,
            "fiyat_notu": "katalog fiyatı" if fiyat else "fiyat yok", "urun_url": f"https://ornek.test/{uretici}",
            "toplama_zamani": "2026-12-26T09:00:00Z"}


class TestTrendFiltresi(unittest.TestCase):
    def test_luks_marka_spor_ve_kapsam_disi_elenir(self):
        trendler = [
            _trend("çanta", ["hermes çanta fiyatları"]),
            _trend("kocaelispor gençlerbirliği", ["puan durumu"], alt="Spor"),
            _trend("apple", alt="Genel"),
            _trend("kışlık bot modelleri", ["kadın bot"]),
        ]
        uygun, elenen = pr.trendleri_suz(trendler)
        self.assertEqual([t["urun_tipi"] for t in uygun], ["Bot"])
        nedenler = {e["trend"]: e["neden"] for e in elenen}
        self.assertEqual(nedenler["çanta"], "luks_marka")
        self.assertEqual(nedenler["kocaelispor gençlerbirliği"], "spor_gundem")
        self.assertEqual(nedenler["apple"], "kapsam_disi")

    def test_bot_kelimesi_robot_veya_botoksu_eslemez(self):
        self.assertIsNone(pr.urun_tipi_bul("robot süpürge"))
        self.assertIsNone(pr.urun_tipi_bul("botoks fiyatları"))
        self.assertIsNone(pr.urun_tipi_bul("atletico madrid"))
        self.assertEqual(pr.urun_tipi_bul("Kadın Sneaker Babet Çorap"), "Çorap")
        self.assertEqual(pr.urun_tipi_bul("Outdoor Bot Çorabı"), "Çorap")
        self.assertEqual(pr.urun_tipi_bul("Kadın Sneaker"), "Spor Ayakkabı")
        self.assertEqual(pr.urun_tipi_bul("Kadın Su Geçirmez Bot"), "Bot")


class TestUreticiListesi(unittest.TestCase):
    def setUp(self):
        self.ureticiler = kt.ureticileri_oku()

    def test_en_az_sekiz_aktif_uretici_kanitiyla_listede(self):
        self.assertGreaterEqual(len([u for u in self.ureticiler if u["aktif"]]), 8)
        for u in self.ureticiler:
            self.assertTrue(u["kanit_url"].startswith("https://"), u["uretici"])
            self.assertTrue(u["kanit_notu"] and u["robots_durumu"] and u["kontrol_tarihi"], u["uretici"])
            self.assertEqual(bool(u["katalog_sayfalari"]), u["aktif"], u["uretici"])
            for sayfa in u["katalog_sayfalari"]:
                self.assertIn(u["site"], sayfa)
                self.assertNotIn("?", sayfa)  # filtreli / sayfa numaralı adresler robots.txt ile yasak

    def test_ajan3_ayni_listeyi_tanir(self):
        for u in self.ureticiler:
            self.assertIn(a3.sade(u["uretici"]), a3.ureticileri_oku())


class TestKartCozme(unittest.TestCase):
    def test_fiyat_bicimleri_ve_kampanya_satirlari(self):
        self.assertEqual(kt.fiyat_bul("730,00₺\n970,00₺"), 730.0)
        self.assertEqual(kt.fiyat_bul("349.89 ₺"), 349.89)
        self.assertEqual(kt.fiyat_bul("2299.90 TL 1609.93 TL"), 1609.93)
        self.assertEqual(kt.fiyat_bul("₺1.299,90"), 1299.9)
        self.assertEqual(kt.fiyat_bul("1.500 TL"), 1500.0)
        self.assertIsNone(kt.fiyat_bul("3500 TL ve Üzeri Alışverişlerde Ücretsiz Kargo!"))
        self.assertIsNone(kt.fiyat_bul("Beden 36\n(20)"))

    def test_kart_urune_cevrilir(self):
        u = kt.karti_coz(BROSS[0], "Bross")
        self.assertEqual((u["urun_tipi"], u["fiyat_tl"], u["urun_url"]), ("Çorap", 349.89, BROSS[0]["url"]))

    def test_tip_adda_yoksa_baglantidan_okunur_site_eki_silinir(self):
        u = kt.karti_coz(_kart("https://ceyo.com.tr/ceyo-erkek-terlik-9932", "1.850,00 TL", alt="CEYO 9932-40 - CEYO"), "Ceyo")
        self.assertEqual((u["urun_adi"], u["urun_tipi"]), ("CEYO 9932-40", "Terlik"))

    def test_menu_baglantisi_urun_sayilmaz(self):
        self.assertIsNone(kt.karti_coz(_kart("https://x.test/iletisim/", "Mağaza Bul\n3500 TL ve Üzeri\nYardım"), "X"))

    def test_fiyat_yoksa_uydurulmaz(self):
        u = kt.karti_coz(_kart("https://x.test/a", "", alt="Kadın Dantelli Saten Gecelik"), "X")
        self.assertIsNone(u["fiyat_tl"])
        self.assertEqual(u["fiyat_notu"], "fiyat yok")

    def test_renk_kopyalari_tek_urune_iner(self):
        metin = "Pudra 2'li Hipster Külot\n349,95 TL"
        urunler = kt.kartlari_coz([_kart("https://x.test/kategori", metin),
                                   _kart("https://x.test/pudra-2li-hipster-kulot", metin, baslik="Pudra")], "X")
        self.assertEqual([u["urun_url"] for u in urunler], ["https://x.test/pudra-2li-hipster-kulot"])


class TestSecim(unittest.TestCase):
    def test_ureticilere_dagilir_bant_ve_fiyatsiz_elenir(self):
        katalog = [_urun("A", "Çorap", 200.0), _urun("A", "Pijama", 700.0), _urun("B", "Terlik", 500.0),
                   _urun("C", "Bot", 9000.0), _urun("D", "Korse", None)]
        secim = kt.urunleri_sec(katalog, [], 5, 150, 750, KIS)
        self.assertEqual([s["urun"]["uretici"] for s in secim], ["A", "B", "A"])
        self.assertTrue(all(s["trend_kanit"] == "mevsimsel" for s in secim))

    def test_canli_trende_uyan_urun_once_gelir(self):
        uygun, _ = pr.trendleri_suz([_trend("terlik modelleri")])
        secim = kt.urunleri_sec([_urun("A", "Çorap", 200.0), _urun("B", "Terlik", 500.0)], uygun, 2, 150, 750, KIS)
        self.assertEqual((secim[0]["urun"]["urun_tipi"], secim[0]["trend_kanit"]), ("Terlik", "canli_trend"))

    def test_erisim_engeli_tespit_edilir(self):
        self.assertTrue(pr.erisim_engeli_mi("Attention Required! | Cloudflare", "x" * 900))
        self.assertFalse(pr.erisim_engeli_mi("Kadın Çorap | Bross", "x" * 900))


class _SahteSayfa:
    """Trends tabloları boş; katalog sayfası verilen kartları döndürür, tanımsız sayfa açılmaz."""

    def __init__(self, sayfalar):
        self.sayfalar = sayfalar
        self.url = ""

    def goto(self, url, **_):
        self.url = url
        if "trends.google" not in url and url not in self.sayfalar:
            raise TimeoutError("Timeout 45000ms exceeded")

    def wait_for_timeout(self, _):
        return None

    def wait_for_selector(self, *_a, **_k):
        raise TimeoutError("Timeout 10000ms exceeded")

    def inner_text(self, _):
        return GOVDE

    def title(self):
        return "Sayfa"

    def evaluate(self, _):
        return self.sayfalar.get(self.url, [])


class TestPerakendeAkisi(unittest.TestCase):
    def _calistir(self, sayfalar, **kw):
        sayfa = _SahteSayfa(sayfalar)

        class _Tarayici:
            def new_context(self, **_):
                return types.SimpleNamespace(new_page=lambda: sayfa)

            def close(self):
                return None

        class _Baglam:
            def __enter__(self):
                return types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **_: _Tarayici()))

            def __exit__(self, *a):
                return False

        modul = types.ModuleType("playwright.sync_api")
        modul.sync_playwright = lambda: _Baglam()
        with tempfile.TemporaryDirectory() as tmp:
            cikti = Path(tmp) / "ajan1-cikti.json"
            with patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"), "playwright.sync_api": modul}), \
                    patch("ajan1_toplayici.robots_kontrol_et", return_value=(True, "OK")), \
                    patch.dict("os.environ", {"SERPAPI_API_KEY": ""}), \
                    patch("ajan1_toplayici.time.sleep"):
                zarf = a1.calistir(cikti_yolu=cikti, **kw)
            self.assertEqual(json.loads(cikti.read_text(encoding="utf-8"))["durum"], zarf["durum"])
            return zarf

    def test_katalog_urunleri_sozlesmeye_uygun_onay_zarfi_uretir(self):
        zarf = self._calistir({BROSS_SAYFA: BROSS, TWIGY_SAYFA: TWIGY}, fiyat_max_tl=2000)
        self.assertEqual(zarf["durum"], "onay")
        self.assertEqual({k["uretici"] for k in zarf["veriler"]}, {"Bross", "Twigy"})
        kayit = next(k for k in zarf["veriler"] if k["uretici"] == "Bross")
        self.assertEqual((kayit["urun_tipi"], kayit["fiyat_tl"]), ("Çorap", 349.89))
        self.assertEqual(kayit["urun_url"], BROSS[0]["url"])
        self.assertEqual((kayit["kaynak"], kayit["trend_kanit"]), ("Marka Sitesi", "mevsimsel"))
        yasak = ("cpa", "reklam", "perakendeci", "trend_puani")  # #131, #136, #137, #138
        self.assertFalse([alan for alan in [*zarf, *kayit] if any(y in alan for y in yasak)])
        self.assertEqual(len(zarf["katalog_urunleri"]), 2)

    def test_trend_alanlari_her_katalog_urununde_ve_kayitta(self):
        bugun = tr.turkiye_bugun()
        gunluk = [{"cekim_tarihi": bugun, "urun_tipi": "Çorap", "arama": "çorap",
                   "tarih": bugun - timedelta(days=i), "ilgi": 60 if i <= 7 else 40} for i in range(1, 36)]
        with tempfile.TemporaryDirectory() as d, patch.object(tr, "TREND_CSV", Path(d) / "trend.csv"):
            tr.kayitlari_ekle(gunluk, tr.TREND_CSV)
            zarf = self._calistir({BROSS_SAYFA: BROSS, TWIGY_SAYFA: TWIGY}, fiyat_max_tl=2000)
        for liste in (zarf["katalog_urunleri"], zarf["veriler"]):
            artis = {u["uretici"]: (u["trend_artis_yuzdesi"], u["trend_notu"]) for u in liste}
            self.assertEqual(artis, {"Bross": (50.0, "güncel"), "Twigy": (None, "trend verisi alınamadı")})
        kanit = {u["uretici"]: (u["trend_kanit"], u["trend_gerekcesi"]) for u in zarf["veriler"]}
        self.assertEqual(kanit["Bross"][0], "canli_trend")
        self.assertIn("%50,0 arttı", kanit["Bross"][1])
        self.assertEqual(kanit["Twigy"][0], "mevsimsel")

    def test_acilmayan_site_programi_durdurmaz_eksik_yazilir(self):
        zarf = self._calistir({BROSS_SAYFA: BROSS})
        self.assertEqual(zarf["durum"], "onay")
        eksik = {e["uretici"]: e["neden"] for e in zarf["eksik_kaynaklar"]}
        self.assertNotIn("Bross", eksik)
        self.assertIn("Timeout", eksik["Twigy"])
        self.assertIn("Jump", eksik)

    def test_hicbir_urun_bantta_degilse_segment_uyumsuzlugu_reddi(self):
        zarf = self._calistir({TWIGY_SAYFA: TWIGY}, fiyat_min_tl=150, fiyat_max_tl=300)
        self.assertEqual(zarf["durum"], "red")
        self.assertEqual(zarf["sorunlu_alanlar"][0]["hata_turu"], "segment_uyumsuzlugu")
        self.assertIn("150–300 TL", zarf["gerekce"])

    def test_hicbir_site_acilmazsa_red_doner(self):
        zarf = self._calistir({})
        self.assertEqual((zarf["durum"], zarf["katalog_urunleri"]), ("red", []))

    def test_cli_perakende_bayraklarini_kabul_eder(self):
        with patch.object(sys, "argv", ["x", "--fiyat-min", "100", "--fiyat-max", "500",
                                         "--urun-sayisi", "2"]), \
                patch("ajan1_toplayici.calistir", return_value={"durum": "onay", "toplam_kayit": 0}) as c:
            a1.main()
        kw = c.call_args.kwargs
        self.assertEqual((kw["fiyat_min_tl"], kw["fiyat_max_tl"], kw["urun_sayisi"]),
                         (100.0, 500.0, 2))

    def test_trends_kategori_numaralari_dogru(self):
        self.assertEqual(pr.TRENDS_KATEGORILERI["GuzellikModa"][0], 2)
        self.assertEqual(pr.TRENDS_KATEGORILERI["Alisveris"][0], 16)

    def test_cekirdek_komutu_kabul_edilir_eski_mod_reddedilir(self):
        """Çekirdeğin gönderdiği bayraklar çalışır; eski reklam akışı ve Moda dışı kategori yok (#138)."""
        import orkestrator  # noqa: PLC0415

        ork = orkestrator.ZincirOrkestrator.__new__(orkestrator.ZincirOrkestrator)
        with patch.object(orkestrator, "_komut_bicimle", side_effect=lambda p: "\x1f".join(p)):
            istek = orkestrator.GorevIstegi(kategori="Moda", sorgu="bot")
            komut = ork._ajan1_prompt_hazirla(istek, "runs/x/ajan1-cikti.json", None)
        bayraklar = komut.split("KOMUT: ")[1].split("\n")[0].split("\x1f")[2:]
        with patch.object(sys, "argv", ["x", *bayraklar]), \
                patch("ajan1_toplayici.calistir", return_value={"durum": "onay"}) as c:
            a1.main()
        self.assertEqual(c.call_args.kwargs["fiyat_max_tl"], istek.aktuel_fiyat_max_tl)
        for eski in (["--mod", "genel"], ["--kategori", "Elektronik"]):
            with patch.object(sys, "argv", ["x", *eski]), patch("sys.stderr"), self.assertRaises(SystemExit):
                a1.main()


if __name__ == "__main__":
    unittest.main()
