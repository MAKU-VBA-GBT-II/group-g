"""Ajan 3 bağımsız denetim testleri: segment uyumu (#118) ve ham veriden yeniden hesaplama (#121)."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import ajan2_isle  # noqa: E402  (yalnızca entegrasyon testinde meşru Ajan 2 çıktısı üretmek için)
import ajan3_bagimsiz as bagimsiz  # noqa: E402
import ajan3_isle as isleme  # noqa: E402

SIMDI = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
CSV = ROOT / "data" / "kampanya-simulasyon-g3.csv"
KOCAELISPOR_KOSUSU = ROOT / "runs" / "run-20261213-122027-957d98"


def _json(yol):
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def perakende_zarfi(**kampanya_ek):
    """A101 · 150–750 TL bağlamında Koton Çorap öneren geçerli bir Ajan 2 zarfı."""
    kampanya = {
        "kampanya_kodu": "CMP-OPT-01", "kanal": "E-posta", "kategori": "Moda", "hedef_bolge": "TR-Marmara",
        "uretilmis_baslik": "A101 Aktüel: Koton Çorap Fırsatı",
        "uretilmis_metin": "Kış için Koton çorap çeşitleri A101 aktüel ürünlerinde uygun fiyatla.",
        "benzerlik_skoru": 0.10, "planlanan_harcama_tl": 5000.00, "beklenen_donusum": 454,
        "simule_cpa_tl": 11.01, "hedef_cpa_max": 80.00,
        "yerli_marka": "Koton", "urun_tipi": "Çorap", "aktuel_fiyat_bandi_tl": "200–580 TL",
        "trend_gerekcesi": "Kış sezonunda çorap aramaları mevsimsel olarak yüksek.",
    }
    kampanya.update(kampanya_ek)
    return {
        "durum": "onay", "gonderen_ajan": "ajan2", "hedef_ajan": "ajan3",
        "zaman_damgasi": "2026-12-18T11:00:00Z", "oneri_id": "PROP-202612-01",
        "kaynak": "PrimeBee Sentetik + Marka Sitesi NLP", "uretim_zamani": "2026-12-18T11:00:00Z",
        "hedef_perakendeci": "A101", "aktuel_fiyat_min_tl": 150.0, "aktuel_fiyat_max_tl": 750.0,
        "onerilen_kampanyalar": [kampanya],
    }


def perakende_ajan1(**kayit_ek):
    kayit = {
        "reklam_id": "RAD-1", "kaynak": "Marka Sitesi", "kategori": "Moda", "hedef_bolge": "TR-Marmara",
        "reklam_baslik": "Koton Çorap", "reklam_metni": "Koton kadın ve erkek çorap modelleri.",
        "yerli_marka": "Koton", "urun_tipi": "Çorap",
        "aktuel_fiyat_min_tl": 200.0, "aktuel_fiyat_max_tl": 580.0, "aktuel_fiyat_bandi_tl": "200–580 TL",
    }
    kayit.update(kayit_ek)
    return {"durum": "onay", "kategori": "Moda", "hedef_perakendeci": "A101", "veriler": [kayit]}


def hata_turleri(sorunlar):
    return [(s["kampanya_kodu"], s["alan"], s["hata_turu"]) for s in sorunlar]


class MetinYardimcilariTestleri(unittest.TestCase):
    def test_sade_turkce_ve_aksan_katlar(self):
        self.assertEqual(bagimsiz.sade("BİM"), "bim")
        self.assertEqual(bagimsiz.sade("Hermès"), "hermes")
        self.assertEqual(bagimsiz.sade("Elazığspor"), "elazigspor")

    def test_spor_gundemi_kulup_adini_yakalar_spor_ayakkabiyi_yakalamaz(self):
        self.assertEqual(bagimsiz.spor_gundem_bul("Size Özel Kocaelispor Kampanyası"), "kocaelispor")
        self.assertIsNotNone(bagimsiz.spor_gundem_bul("Kasimpasa Sk Goztepe Puan Durumlari"))
        self.assertEqual(bagimsiz.spor_gundem_bul("Kasimpasa Sk Goztepe"), "kasımpaşa")
        for temiz in ("Kinetix spor ayakkabı fırsatı", "Sneaker modelleri", "Sporcu çorabı", "Eşofman takımı"):
            with self.subTest(metin=temiz):
                self.assertIsNone(bagimsiz.spor_gundem_bul(temiz))

    def test_fiyat_bandi_turkce_sayi_bicimini_okur(self):
        self.assertEqual(bagimsiz.fiyat_bandi({"aktuel_fiyat_bandi_tl": "1.800–2.400 TL"}), (1800.0, 2400.0))
        self.assertEqual(bagimsiz.fiyat_bandi({"aktuel_fiyat_bandi_tl": "399,90 - 549 TL"}), (399.9, 549.0))
        self.assertEqual(bagimsiz.fiyat_bandi({"aktuel_fiyat_min_tl": 580, "aktuel_fiyat_max_tl": 200}), (200.0, 580.0))
        self.assertIsNone(bagimsiz.fiyat_bandi({"aktuel_fiyat_bandi_tl": "uygun fiyat"}))

    def test_tfidf_turkce_ve_aksanli_yazimi_ayni_kelime_sayar(self):
        # Elazığspor == Elazigspor, Hermès == Hermes: ASCII katlama olmasa benzerlik 0.00 çıkardı.
        self.assertEqual(bagimsiz._kelimeler("Elazığspor İÇİN Çok Şık Hermès"), ["elazigspor", "sik", "hermes"])
        self.assertEqual(bagimsiz.tfidf_benzerlik("Elazığspor Hermès", ["Elazigspor Hermes"]), 1.0)

    def test_tfidf_ajan2_ile_ayni_skoru_verir(self):
        # PR #126 ile hizalama: iki bağımsız kopya aynı skoru (tolerans içinde) üretmeli.
        uretilen = "Koton Çorap: Kışa Sıcak Adım, A101'de Şık ve Uygun"
        rakipler = ["Kışın sıcak çoraplar Koton'da", "Elazığspor maç bileti", "Hermès çanta fiyatları"]
        self.assertEqual(bagimsiz._kelimeler(uretilen), ajan2_isle.kelimeler(uretilen))
        ajan2_skor = max(
            sum(a * b.get(t, 0.0) for t, a in ajan2_isle.tfidf_vektorleri([uretilen] + rakipler)[0].items())
            for b in ajan2_isle.tfidf_vektorleri([uretilen] + rakipler)[1:]
        )
        self.assertAlmostEqual(bagimsiz.tfidf_benzerlik(uretilen, rakipler), ajan2_skor, delta=0.01)


class SegmentDenetimiTestleri(unittest.TestCase):
    def test_uyumlu_perakende_onerisi_gecer(self):
        self.assertEqual(bagimsiz.segment_denetle(perakende_zarfi()), [])

    def test_13_aralik_kocaelispor_onayi_artik_reddedilir(self):
        mesaj = _json(KOCAELISPOR_KOSUSU / "tur4-ajan2-cikti.json")
        sonuc = isleme.denetle(mesaj, SIMDI)
        self.assertEqual(sonuc["durum"], "red")
        self.assertEqual(sonuc["hedef_ajan"], "ajan2")
        self.assertEqual({s["kampanya_kodu"] for s in sonuc["sorunlu_alanlar"]}, {"CMP-OPT-01", "CMP-OPT-02"})
        self.assertTrue(all(s["hata_turu"] == "segment_uyumsuzlugu" for s in sonuc["sorunlu_alanlar"]))

    def test_luks_marka_reddedilir(self):
        for alan, deger in (("yerli_marka", "Hermès"), ("uretilmis_baslik", "A101'de Hermes Çanta Fırsatı")):
            with self.subTest(alan=alan):
                sorunlar = bagimsiz.segment_denetle(perakende_zarfi(**{alan: deger}))
                self.assertIn(("CMP-OPT-01", alan, "segment_uyumsuzlugu"), hata_turleri(sorunlar))

    def test_yerli_listede_olmayan_marka_reddedilir(self):
        sorunlar = bagimsiz.segment_denetle(perakende_zarfi(yerli_marka="Zara"))
        self.assertEqual(hata_turleri(sorunlar), [("CMP-OPT-01", "yerli_marka", "segment_uyumsuzlugu")])

    def test_bant_disi_fiyat_reddedilir(self):
        sorunlar = bagimsiz.segment_denetle(perakende_zarfi(aktuel_fiyat_bandi_tl="1.800–2.400 TL"))
        self.assertEqual(hata_turleri(sorunlar), [("CMP-OPT-01", "aktuel_fiyat_bandi_tl", "segment_uyumsuzlugu")])

    def test_desteklenmeyen_perakendeci_reddedilir(self):
        mesaj = perakende_zarfi()
        mesaj["hedef_perakendeci"] = "Carrefour"
        self.assertIn(("CMP-OPT-01", "hedef_perakendeci", "segment_uyumsuzlugu"), hata_turleri(bagimsiz.segment_denetle(mesaj)))

    def test_perakendeci_buyuk_kucuk_harf_duyarsiz(self):
        mesaj = perakende_zarfi()
        mesaj["hedef_perakendeci"] = "bim"
        self.assertEqual(bagimsiz.segment_denetle(mesaj), [])

    def test_perakende_alani_eksikse_eksik_alan(self):
        sorunlar = bagimsiz.segment_denetle(perakende_zarfi(trend_gerekcesi=""))
        self.assertEqual(hata_turleri(sorunlar), [("CMP-OPT-01", "trend_gerekcesi", "eksik_alan")])

    def test_eski_bicim_kampanya_perakende_alani_istemez(self):
        mesaj = _json(ROOT / "data" / "ornek-ajan2.json")
        self.assertFalse(bagimsiz.perakende_modu(mesaj))
        self.assertEqual(bagimsiz.segment_denetle(mesaj), [])


class HamVeriDenetimiTestleri(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sirket = bagimsiz.sirket_csv_oku(CSV)
        cls.ajan1 = _json(ROOT / "data" / "ornek-ajan1.json")
        df = ajan2_isle.sirket_verisi_oku(CSV)
        # Ajan 2'nin kendi koduyla üretilmiş meşru çıktı: Ajan 3 bağımsız hesapla aynı sonuca varmalı.
        # 2 kampanya: E-posta + SEO (ikisi de CPA tavanı altında; 3. kanal Meta Ads 151 TL ile tavanı aşar)
        cls.ajan2 = ajan2_isle.uret(cls.ajan1, df, SIMDI, 10000.0, 80.0, 2, ["Google Ads"])
        for k in cls.ajan2["onerilen_kampanyalar"]:
            k.pop("_gecmis", None)

    def test_mesru_ajan2_ciktisi_bagimsiz_hesapla_uyusur(self):
        self.assertEqual(bagimsiz.ham_veri_denetle(self.ajan2, self.ajan1, self.sirket), [])
        sonuc = isleme.denetle(self.ajan2, SIMDI, ajan1=self.ajan1, sirket=self.sirket)
        self.assertEqual(sonuc["durum"], "onay")
        self.assertEqual(sonuc["nihai_rapor"]["denetimler"]["ham_veri_sirket_csv"], "gecti")
        self.assertEqual(sonuc["nihai_rapor"]["denetimler"]["ham_veri_ajan1"], "gecti")

    def test_sisirilmis_donusum_reddedilir(self):
        mesaj = copy.deepcopy(self.ajan2)
        k = mesaj["onerilen_kampanyalar"][0]
        k["beklenen_donusum"] *= 3
        k["simule_cpa_tl"] = round(k["planlanan_harcama_tl"] / k["beklenen_donusum"], 2)  # iç tutarlılık korunur
        sorunlar = bagimsiz.ham_veri_denetle(mesaj, None, self.sirket)
        self.assertEqual(hata_turleri(sorunlar), [(k["kampanya_kodu"], "beklenen_donusum", "ham_veri_uyumsuzlugu")])
        self.assertEqual(sorunlar[0]["mevcut_donusum"], k["beklenen_donusum"])

    def test_uydurma_benzerlik_skoru_reddedilir(self):
        mesaj = copy.deepcopy(self.ajan2)
        k = mesaj["onerilen_kampanyalar"][0]
        k["benzerlik_skoru"] = round(min(1.0, k["benzerlik_skoru"] + 0.40), 2)
        sorunlar = bagimsiz.ham_veri_denetle(mesaj, self.ajan1, None)
        self.assertIn((k["kampanya_kodu"], "benzerlik_skoru", "ham_veri_uyumsuzlugu"), hata_turleri(sorunlar))

    def test_sirket_verisinde_olmayan_kanal_reddedilir(self):
        mesaj = copy.deepcopy(self.ajan2)
        mesaj["onerilen_kampanyalar"][0]["kanal"] = "Radyo"
        sorunlar = bagimsiz.ham_veri_denetle(mesaj, None, self.sirket)
        self.assertIn("kanal", [s["alan"] for s in sorunlar])

    def test_ajan1_verisinde_olmayan_bolge_ve_kategori_reddedilir(self):
        mesaj = copy.deepcopy(self.ajan2)
        mesaj["onerilen_kampanyalar"][0].update(kategori="Elektronik", hedef_bolge="TR-Ege")
        alanlar = [s["alan"] for s in bagimsiz.ham_veri_denetle(mesaj, self.ajan1, None)]
        self.assertIn("kategori", alanlar)
        self.assertIn("hedef_bolge", alanlar)

    def test_kaynaksiz_marka_urun_onerisi_reddedilir(self):
        mesaj = perakende_zarfi(yerli_marka="Kinetix", urun_tipi="Polar Üst")
        sorunlar = bagimsiz.ham_veri_denetle(mesaj, perakende_ajan1(), None)
        self.assertIn(("CMP-OPT-01", "yerli_marka", "ham_veri_uyumsuzlugu"), hata_turleri(sorunlar))

    def test_gozlenen_fiyatla_ortusmeyen_bant_reddedilir(self):
        mesaj = perakende_zarfi(aktuel_fiyat_bandi_tl="600–700 TL")
        sorunlar = bagimsiz.ham_veri_denetle(mesaj, perakende_ajan1(), None)
        self.assertIn(("CMP-OPT-01", "aktuel_fiyat_bandi_tl", "ham_veri_uyumsuzlugu"), hata_turleri(sorunlar))

    def test_kaynakli_perakende_onerisi_gecer(self):
        sorunlar = bagimsiz.ham_veri_denetle(perakende_zarfi(), perakende_ajan1(), None)
        self.assertNotIn("yerli_marka", [s["alan"] for s in sorunlar])
        self.assertNotIn("aktuel_fiyat_bandi_tl", [s["alan"] for s in sorunlar])


class GerekceVeCliTestleri(unittest.TestCase):
    def test_yalnizca_cpa_ihlalinde_sozlesme_gerekcesi_degismez(self):
        sorun = [{"hata_turu": "esik_asimi"}]
        self.assertEqual(isleme.gerekce_yaz(sorun), "Kampanya simülasyonu kabul edilebilir maliyet eşiğini (CPA Tavanı) aşıyor.")

    def test_karma_ihlalde_gerekce_tum_turleri_sayar(self):
        gerekce = isleme.gerekce_yaz([{"hata_turu": "esik_asimi"}, {"hata_turu": "segment_uyumsuzlugu"}])
        self.assertIn("CPA tavanını aşıyor", gerekce)
        self.assertIn("segment", gerekce)

    def test_cli_ham_veri_girdileriyle_kocaelispor_kosusunu_reddeder(self):
        with tempfile.TemporaryDirectory() as d:
            onay, red = Path(d) / "onay.json", Path(d) / "red.json"
            cikti = subprocess.run(
                [sys.executable, str(ROOT / "src" / "ajan3_calistir.py"),
                 "--girdi", "runs/run-20261213-122027-957d98/tur4-ajan2-cikti.json",
                 "--ajan1", "runs/run-20261213-122027-957d98/tur1-ajan1-cikti.json",
                 "--sirket", "data/kampanya-simulasyon-g3.csv",
                 "--cikti", str(onay), "--red-cikti", str(red), "--simdi", "2026-12-13T12:30:00Z"],
                cwd=d, capture_output=True, text=True, encoding="utf-8", check=True,
            )
            self.assertIn("RED:", cikti.stdout)
            self.assertFalse(onay.exists())
            zarf = _json(red)
            self.assertEqual((zarf["gonderen_ajan"], zarf["hedef_ajan"]), ("ajan3", "ajan2"))
            # 13 Aralık skorları PR #126 öncesi (ASCII katlamasız) belirteçleyiciyle üretildi: Elazığspor/Elazigspor
            # ayrı kelime sayılıp benzerlik yapay düşük çıktı (0.16 / 0.00). Yeniden hesap 0.22 / 0.06 bulur.
            self.assertEqual({s["hata_turu"] for s in zarf["sorunlu_alanlar"]}, {"segment_uyumsuzlugu", "ham_veri_uyumsuzlugu"})
            benzerlik = {s["kampanya_kodu"]: s["yeniden_hesaplanan"] for s in zarf["sorunlu_alanlar"] if s["alan"] == "benzerlik_skoru"}
            self.assertEqual(benzerlik, {"CMP-OPT-01": 0.22, "CMP-OPT-02": 0.06})

    def test_cli_okunamayan_ajan1_dosyasinda_acik_hata_verir(self):
        with tempfile.TemporaryDirectory() as d:
            cikti = subprocess.run(
                [sys.executable, str(ROOT / "src" / "ajan3_calistir.py"), "--girdi", "data/ornek-ajan2.json",
                 "--ajan1", str(Path(d) / "yok.json"), "--cikti", str(Path(d) / "o.json"), "--red-cikti", str(Path(d) / "r.json")],
                cwd=d, capture_output=True, text=True, encoding="utf-8",
            )
            self.assertNotEqual(cikti.returncode, 0)
            self.assertIn("Ajan 1 çıktısı okunamadı", cikti.stderr)


if __name__ == "__main__":
    unittest.main()
