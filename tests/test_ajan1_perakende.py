"""#118 — Ajan 1 yerli perakendeci aktüel giyim–ayakkabı modu birim testleri.

Depo kökünden: python -m unittest tests/test_ajan1_perakende.py
Sayfa metinleri 18.12.2026'da koton.com / flo.com.tr kategori sayfalarından görülen kart düzenini taklit eder.
"""

import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

# Gerçek kategori sayfaları uzundur; 400 karakterden kısa gövde erişim engeli sayılır.
ALTBILGI = "\n".join(["Kargo ve iade koşulları hakkında bilgi alın"] * 12)

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

import ajan1_perakende as pr  # noqa: E402
import ajan1_toplayici as a1  # noqa: E402

KOTON_CORAP = """Kadın Çorap Modelleri
Filtrele
Kadın Mat Görünümlü 40 Den Külotlu Çorap
249,99 TL
199,99 TL
2.500'E 500 TL | 3.500'E 1000 TL + KTN21 KODU İLE EK %21 İNDİRİM
Kadın 15 Den Parlak Külotlu Çorap
249,99 TL
Kadın Yün Karışımlı Uzun Soket Çorap Seti
899,99 TL
""" + ALTBILGI

FLO_BOT = """Bot Modelleri
36
LumberjackCASTO HI Siyah Erkek Outdoor Bot
5.0
3 günde 15788 kişi inceledi!
4.299,99 TL
Kupon Fırsatı
KinetixKAYLA Siyah Kadın Kısa Bot
1.500 TL Üzeri %25 İndirim
699,99 TL
Yeni Sezon
NikeAIR Siyah Erkek Bot
3.999,99 TL
""" + ALTBILGI


def _trend(baslik, iliskili=(), alt="Alisveris"):
    return {"trend_baslik": baslik, "iliskili_aramalar": list(iliskili), "alt_kaynak": alt,
            "trend_kelime": pr.ascii_slug(baslik), "arama_hacmi": "2 B+", "artis_orani": "%500", "trend_puani": 64}


class TestTrendFiltresi(unittest.TestCase):
    def test_luks_marka_spor_ve_kapsam_disi_elenir(self):
        trendler = [
            _trend("çanta", ["hermes çanta fiyatları"]),
            _trend("kocaelispor gençlerbirliği", ["puan durumu"], alt="Spor"),
            _trend("apple", alt="Genel"),
            _trend("kışlık bot modelleri", ["kadın bot"]),
        ]
        uygun, elenen = pr.trendleri_suz(trendler)
        self.assertEqual([t["urun_tipi"] for t in uygun], ["Kışlık Bot"])
        nedenler = {e["trend"]: e["neden"] for e in elenen}
        self.assertEqual(nedenler["çanta"], "luks_marka")
        self.assertEqual(nedenler["kocaelispor gençlerbirliği"], "spor_gundem")
        self.assertEqual(nedenler["apple"], "kapsam_disi")

    def test_bot_kelimesi_robot_veya_botoksu_eslemez(self):
        self.assertIsNone(pr.urun_tipi_bul("robot süpürge"))
        self.assertIsNone(pr.urun_tipi_bul("botoks fiyatları"))
        self.assertEqual(pr.urun_tipi_bul("Kadın Su Geçirmez Bot"), "Kışlık Bot")

    def test_spor_trendine_sessizce_dusulmez_mevsimsel_isaretlenir(self):
        secim = pr.urun_tiplerini_sec([], adet=3, tarih=datetime(2026, 12, 18, tzinfo=timezone.utc))
        self.assertEqual(len(secim), 3)
        self.assertTrue(all(s["trend_kanit"] == "mevsimsel" for s in secim))
        self.assertNotIn("Sneaker", [s["urun_tipi"] for s in secim])  # kışın sneaker mevsimsel aday değil

    def test_canli_trend_mevsimselden_once_gelir(self):
        uygun, _ = pr.trendleri_suz([_trend("pijama takımı")])
        secim = pr.urun_tiplerini_sec(uygun, adet=2, tarih=datetime(2026, 12, 18, tzinfo=timezone.utc))
        self.assertEqual(secim[0]["urun_tipi"], "Pijama Takımı")
        self.assertEqual(secim[0]["trend_kanit"], "canli_trend")


class TestUrunAyristirma(unittest.TestCase):
    def test_fiyat_satiri_para_birimi_ister(self):
        self.assertIsNone(pr.fiyat_cozumle("34"))  # beden numarası
        self.assertEqual(pr.fiyat_cozumle("1.299,99 TL"), 1299.99)
        self.assertEqual(pr.fiyat_cozumle("₺85"), 85.0)
        self.assertIsNone(pr.fiyat_cozumle("1.500 TL Üzeri %25 İndirim"))

    def test_koton_kartlari_en_dusuk_guncel_fiyatla_okunur(self):
        urunler = pr.urunleri_ayristir(KOTON_CORAP, "Çorap", "https://www.koton.com/kadin-corap/")
        adlar = {u["ad"]: u for u in urunler}
        self.assertEqual(adlar["Kadın Mat Görünümlü 40 Den Külotlu Çorap"]["fiyat_tl"], 199.99)
        self.assertTrue(all(u["marka"] == "Koton" for u in urunler))
        self.assertNotIn("Kadın Çorap Modelleri", adlar)  # fiyatsız başlık ürün sayılmaz

    def test_flo_yerli_marka_on_eki_tespit_edilir_yabanci_marka_bos_kalir(self):
        urunler = pr.urunleri_ayristir(FLO_BOT, "Kışlık Bot", "https://www.flo.com.tr/bot")
        markalar = {u["ad"][:8]: u["marka"] for u in urunler}
        self.assertEqual(markalar["Lumberja"], "Lumberjack")
        self.assertEqual(markalar["KinetixK"], "Kinetix")
        self.assertIsNone(markalar["NikeAIR "])
        kinetix = next(u for u in urunler if u["marka"] == "Kinetix")
        self.assertEqual(kinetix["fiyat_tl"], 699.99)  # "1.500 TL Üzeri" kampanya satırı fiyat değildir

    def test_bant_secimi_yerli_ve_bant_ici_urunlerle_yapilir(self):
        urunler = pr.urunleri_ayristir(FLO_BOT, "Kışlık Bot", "https://www.flo.com.tr/bot")
        sonuc = pr.bant_icin_degerlendir(urunler, 150, 750)
        self.assertEqual(sonuc["secim"]["yerli_marka"], "Kinetix")
        self.assertEqual(sonuc["secim"]["aktuel_fiyat_bandi_tl"], "700–700 TL")
        self.assertEqual(sonuc["ozet"]["yerli"], 2)
        self.assertIsNone(pr.bant_icin_degerlendir(urunler, 150, 300)["secim"])

    def test_luks_marka_urunu_banta_girse_de_secilmez(self):
        urunler = [{"ad": "Koton Hermes Esintili Kazak Modeli", "fiyat_tl": 400.0, "marka": "Koton"}]
        self.assertIsNone(pr.bant_icin_degerlendir(urunler, 150, 750)["secim"])

    def test_erisim_engeli_tespit_edilir(self):
        self.assertTrue(pr.erisim_engeli_mi("Attention Required! | Cloudflare", "x" * 900))
        self.assertTrue(pr.erisim_engeli_mi("Bir dakika lütfen...", "kısa"))
        self.assertFalse(pr.erisim_engeli_mi("Kadın Çorap | Koton", "x" * 900))


class _SahteSayfa:
    """Trends tabloları boş; marka sayfası verilen metni döndürür."""

    def __init__(self, govdeler):
        self.govdeler = govdeler
        self.url = ""

    def goto(self, url, **_):
        self.url = url

    def wait_for_timeout(self, _):
        return None

    def wait_for_selector(self, *_a, **_k):
        raise TimeoutError("Timeout 10000ms exceeded")

    def inner_text(self, _):
        return self.govdeler.get(self.url, "x" * 500)

    def title(self):
        return "Sayfa"

    def evaluate(self, _):
        return []


class TestPerakendeAkisi(unittest.TestCase):
    def _calistir(self, govdeler, **kw):
        sayfa = _SahteSayfa(govdeler)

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
                    patch("ajan1_toplayici.time.sleep"):
                zarf = a1.calistir(cikti_yolu=cikti, **kw)
            self.assertEqual(json.loads(cikti.read_text(encoding="utf-8"))["durum"], zarf["durum"])
            return zarf

    def test_bant_ici_yerli_urun_sozlesmeye_uygun_onay_zarfi_uretir(self):
        zarf = self._calistir({"https://www.koton.com/kadin-corap/": KOTON_CORAP}, urun_sayisi=1)
        self.assertEqual(zarf["durum"], "onay")
        self.assertEqual(zarf["hedef_perakendeci"], "A101")
        kayit = zarf["veriler"][0]
        self.assertEqual((kayit["yerli_marka"], kayit["urun_tipi"]), ("Koton", "Çorap"))
        self.assertEqual(kayit["kaynak"], "Marka Sitesi")
        self.assertEqual(kayit["trend_kanit"], "mevsimsel")
        self.assertEqual(kayit["kategori"], "Moda")
        for alan in ("aktuel_fiyat_bandi_tl", "trend_gerekcesi", "ornek_urunler"):
            self.assertIn(alan, kayit)
        self.assertFalse([alan for alan in kayit if "cpa" in alan], "#131: Ajan 1 çıktısında CPA alanı olmamalı")

    def test_hicbir_urun_bantta_degilse_segment_uyumsuzlugu_reddi(self):
        zarf = self._calistir({"https://www.flo.com.tr/bot": FLO_BOT}, urun_sayisi=1, fiyat_min_tl=150, fiyat_max_tl=300)
        self.assertEqual(zarf["durum"], "red")
        self.assertEqual(zarf["sorunlu_alanlar"][0]["hata_turu"], "segment_uyumsuzlugu")
        self.assertIn("150–300 TL", zarf["gerekce"])

    def test_cli_perakende_bayraklarini_kabul_eder(self):
        with patch.object(sys, "argv", ["x", "--hedef-perakendeci", "BİM", "--fiyat-min", "100", "--fiyat-max", "500",
                                         "--urun-sayisi", "2"]), \
                patch("ajan1_toplayici.calistir", return_value={"durum": "onay", "toplam_kayit": 0}) as c:
            a1.main()
        kw = c.call_args.kwargs
        self.assertEqual((kw["mod"], kw["hedef_perakendeci"], kw["fiyat_min_tl"], kw["fiyat_max_tl"], kw["urun_sayisi"]),
                         ("perakende", "BİM", 100.0, 500.0, 2))

    def test_trends_kategori_numaralari_dogru(self):
        self.assertEqual(pr.TRENDS_KATEGORILERI["GuzellikModa"][0], 2)
        self.assertEqual(pr.TRENDS_KATEGORILERI["Alisveris"][0], 16)
        self.assertIn("category=2", a1.KATEGORI_TRENDS_URL["Moda"][0])


if __name__ == "__main__":
    unittest.main()
