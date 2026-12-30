"""PrimeBee Çekirdek — 3 Ajanlı Orkestratör, Geri Gönderme Döngüsü ve Web Arayüzü Testleri.

Depo kökünden çalıştırma:
    python -m unittest tests/test_orkestrator.py -v
"""

import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

from arayuz import sunucu_olustur  # noqa: E402
from orkestrator import (  # noqa: E402
    GorevIstegi,
    ZincirOrkestrator,
    _anonimize_et,
    red_urunlerini_cikar,
    zarf_dogrula,
)


def _ayar_yolu() -> Path:
    aday = KOK / "config.json"
    return aday if aday.exists() else (KOK / "config.example.json")


class TestZincirOrkestrator(unittest.TestCase):
    def setUp(self) -> None:
        self.config_path = _ayar_yolu()

    def test_basarili_uctan_uca_uc_ajan_zinciri(self) -> None:
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                max_red_turu=2,
                runs_dizini=Path(gecici_dizin),
            )
            istek = GorevIstegi(
                kategori="Moda",
                hedef_bolge="TR-Marmara",
                kampanya_sayisi=2,
                arac_adi="mock",
            )
            ozet = ork.calistir(istek)

            self.assertEqual(ozet["durum"], "onay")
            self.assertEqual(ozet["red_turu"], 0)
            self.assertEqual([a["ajan"] for a in ozet["adimlar"]], ["ajan1", "ajan2", "ajan3"])
            self.assertEqual(ozet["son_cikti"]["durum"], "onay")
            self.assertIn("Google Trends (SerpApi üzerinden)", ozet["son_cikti"]["kaynak"])
            rapor = ozet["son_cikti"]["nihai_rapor"]
            self.assertEqual(rapor["toplam_urun"], 2)
            self.assertEqual(rapor.get("trend_kaynagi"), "Google Trends (SerpApi üzerinden)")
            self.assertEqual(rapor.get("trend_min_artis_yuzdesi"), 10.0)
            self.assertRegex(str(rapor.get("trend_cekim_tarihi") or ""), r"^\d{4}-\d{2}-\d{2}$")
            self.assertEqual(
                rapor.get("denetimler"),
                {
                    "segment_uyumu": "gecti",
                    "katalog_eslesmesi": "gecti",
                    "trend_kaniti": "gecti",
                },
            )
            for urun in rapor["onaylanan_urunler"]:
                self.assertGreater(urun["trend_artis_yuzdesi"], 0)
                self.assertTrue(urun["trend_tarihi"])
                self.assertTrue(urun["urun_url"].startswith("https://"))

            log_yol = Path(gecici_dizin) / ozet["oturum_id"] / "session.jsonl"
            self.assertTrue(log_yol.exists())
            log_metni = log_yol.read_text(encoding="utf-8")
            self.assertNotIn(str(KOK), log_metni)
            kayitlar = [json.loads(s) for s in log_metni.splitlines() if s.strip()]
            olaylar = [k["event"] for k in kayitlar]
            self.assertIn("zincir_basladi", olaylar)
            self.assertIn("permission_requested", olaylar)
            self.assertIn("permission_decision", olaylar)
            self.assertIn("zincir_tamamlandi", olaylar)
            ajanlar = {k.get("baglam", {}).get("aktif_ajan") for k in kayitlar}
            self.assertTrue({"ajan1", "ajan2", "ajan3"}.issubset(ajanlar))

    def test_ajan3_red_sonrasi_ajan2_yeniden_calisma_ve_onay(self) -> None:
        """Fiyat bandı dışındaki ürün reddedilir (#131), Ajan 2 yeniden çalışır ve uygun ürünlerle onay alır."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                max_red_turu=2,
                runs_dizini=Path(gecici_dizin),
                ek_env={"PRIMEBEE_MOCK_MODE": "ajan3_bant_disi_sonra_onay"},
            )
            istek = GorevIstegi(
                kategori="Moda",
                hedef_bolge="TR-Marmara",
                kampanya_sayisi=3,
                arac_adi="mock",
            )
            ozet = ork.calistir(istek)

            self.assertEqual(ozet["durum"], "onay")
            self.assertEqual(ozet["red_turu"], 1)
            self.assertNotIn("haric_kanallar", ozet)
            sorun = ozet["red_gecmisi"][0]["zarf"]["sorunlu_alanlar"][0]
            self.assertEqual((sorun["alan"], sorun["hata_turu"]), ("fiyat_tl", "segment_uyumsuzlugu"))
            self.assertEqual(ozet["haric_urunler"], [sorun["urun_url"]])
            onaylanan = [u["urun_url"] for u in ozet["son_cikti"]["nihai_rapor"]["onaylanan_urunler"]]
            self.assertNotIn(sorun["urun_url"], onaylanan)  # reddedilen ürün geri gelmez
            self.assertEqual(len(ozet["red_gecmisi"]), 1)
            self.assertEqual(ozet["red_gecmisi"][0]["zarf"]["gonderen_ajan"], "ajan3")
            self.assertEqual(ozet["red_gecmisi"][0]["zarf"]["hedef_ajan"], "ajan2")
            self.assertEqual(
                [a["ajan"] for a in ozet["adimlar"]],
                ["ajan1", "ajan2", "ajan3", "ajan2", "ajan3"],
            )

    def test_ajan2_red_sonrasi_ajan1_yeniden_calisma_ve_onay(self) -> None:
        """Ajan 1 ilk turda bayat/eksik veri döner; Ajan 2 reddeder; Ajan 1 yeniler ve zincir onaylanır."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                max_red_turu=2,
                runs_dizini=Path(gecici_dizin),
                ek_env={"PRIMEBEE_MOCK_MODE": "ajan2_red_sonra_onay"},
            )
            istek = GorevIstegi(
                kategori="Moda",
                hedef_bolge="TR-Marmara",
                kampanya_sayisi=2,
                arac_adi="mock",
            )
            ozet = ork.calistir(istek)

            self.assertEqual(ozet["durum"], "onay")
            self.assertEqual(ozet["red_turu"], 1)
            self.assertEqual(ozet["red_gecmisi"][0]["zarf"]["gonderen_ajan"], "ajan2")
            self.assertEqual(ozet["red_gecmisi"][0]["zarf"]["hedef_ajan"], "ajan1")
            self.assertEqual(
                [a["ajan"] for a in ozet["adimlar"]],
                ["ajan1", "ajan2", "ajan1", "ajan2", "ajan3"],
            )

    def test_geri_gonderme_ust_siniri_asilinca_cokmeden_durur(self) -> None:
        """max_red_turu=2 aşıldığında program çökmeden 'ust_sinir_asildi' ile durmalıdır."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                max_red_turu=2,
                runs_dizini=Path(gecici_dizin),
                ek_env={"PRIMEBEE_MOCK_MODE": "ajan2_ust_sinir"},
            )
            istek = GorevIstegi(
                kategori="Moda",
                hedef_bolge="TR-Marmara",
                kampanya_sayisi=2,
                arac_adi="mock",
                max_red_turu=2,
            )
            ozet = ork.calistir(istek)

            self.assertEqual(ozet["durum"], "ust_sinir_asildi")
            self.assertEqual(ozet["red_turu"], 3)
            self.assertIn("üst sınırı", ozet["mesaj"].lower())
            log_yol = Path(gecici_dizin) / ozet["oturum_id"] / "session.jsonl"
            olaylar = [json.loads(s)["event"] for s in log_yol.read_text(encoding="utf-8").splitlines() if s.strip()]
            self.assertIn("ust_sinir_asildi", olaylar)

    def test_izin_reddedilince_kontrollu_durur(self) -> None:
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=False,
                izin_callback=lambda _istek: "deny",
                runs_dizini=Path(gecici_dizin),
            )
            ozet = ork.calistir(GorevIstegi(arac_adi="mock"))
            self.assertEqual(ozet["durum"], "izin_reddedildi")

    def test_red_urunlerini_cikar_urun_url_ve_koddan_cikarir(self) -> None:
        """#131 / #138: Ajan 3 reddi reklam kanalı değil, reddedilen ürünün urun_url değerini hariç tutar."""
        red = {
            "sorunlu_alanlar": [
                {"kayit_id": "https://ornek.com.tr/urun-1", "alan": "fiyat_tl", "hata_turu": "segment_uyumsuzlugu"},
                {"kampanya_kodu": "CMP-OPT-02", "alan": "fiyat_tl", "hata_turu": "segment_uyumsuzlugu"},
                {"urun_url": "https://ornek.com.tr/urun-3", "alan": "trend_kaniti", "hata_turu": "trend_kaniti_yok"},
            ]
        }
        ajan2 = {
            "onerilen_urunler": [
                {"sira": 1, "urun_url": "https://ornek.com.tr/urun-1"},
                {"sira": 2, "kampanya_kodu": "CMP-OPT-02", "urun_url": "https://ornek.com.tr/urun-2"},
            ]
        }
        self.assertEqual(
            red_urunlerini_cikar(red, ajan2),
            [
                "https://ornek.com.tr/urun-1",
                "https://ornek.com.tr/urun-2",
                "https://ornek.com.tr/urun-3",
            ],
        )

    def test_zarf_dogrula_yeni_urun_listelerini_kabul_eder(self) -> None:
        """#138: Ajan 2 onerilen_urunler ve Ajan 3 onaylanan_urunler alanları geçerli sayılmalıdır."""
        ajan2_zarf = {
            "durum": "onay",
            "gonderen_ajan": "ajan2",
            "hedef_ajan": "ajan3",
            "zaman_damgasi": "2026-12-27T10:00:00Z",
            "oneri_id": "ONR-1",
            "kaynak": "Ajan 1 Katalog",
            "uretim_zamani": "2026-12-27T10:00:00Z",
            "onerilen_urunler": [
                {"sira": 1, "uretici": "Emay", "urun_adi": "Korse", "fiyat_tl": 450.0, "urun_url": "https://emaykorse.com/u1"}
            ],
        }
        ok2, not2 = zarf_dogrula("ajan2", ajan2_zarf)
        self.assertTrue(ok2, not2)

        ajan3_zarf = {
            "durum": "onay",
            "gonderen_ajan": "ajan3",
            "hedef_ajan": "kullanici",
            "zaman_damgasi": "2026-12-27T10:01:00Z",
            "nihai_rapor": {
                "onaylanan_urunler": ajan2_zarf["onerilen_urunler"],
                "denetimler": {"segment_uyumu": "gecti", "katalog_eslesmesi": "gecti", "trend_kaniti": "gecti"},
            },
        }
        ok3, not3 = zarf_dogrula("ajan3", ajan3_zarf)
        self.assertTrue(ok3, not3)

    def test_ajan1_promptu_yalnizca_katalog_bayraklarini_esler(self) -> None:
        """#135/#138/#145: Çekirdek Ajan 1'i her zaman yerli üretici katalog akışıyla çağırır (--mod genel yok)."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                runs_dizini=Path(gecici_dizin),
            )
            moda_prompt = ork._ajan1_prompt_hazirla(
                GorevIstegi(
                    kategori="Moda",
                    aktuel_fiyat_min_tl=150.0,
                    aktuel_fiyat_max_tl=1500.0,
                    kampanya_sayisi=3,
                ),
                "runs/test/tur1-ajan1-cikti.json",
                None,
            )
            self.assertIn("--mod perakende", moda_prompt)
            self.assertNotIn("--mod genel", moda_prompt)
            self.assertNotIn("--hedef-perakendeci", moda_prompt)
            self.assertIn("--fiyat-min 150", moda_prompt)
            self.assertIn("--fiyat-max 1500", moda_prompt)
            self.assertIn("--urun-sayisi 3", moda_prompt)

    def test_ajan2_ve_ajan3_promptlari_sirket_verisi_ve_kanal_icermez(self) -> None:
        """#138 entegrasyonu: Ajan 2 ve Ajan 3 promptlarında kampanya CSV'si ve kanal eleme yer almamalıdır."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                runs_dizini=Path(gecici_dizin),
            )
            prompt2 = ork._ajan2_prompt_hazirla(
                GorevIstegi(kategori="Moda"),
                "runs/test/tur1-ajan1-cikti.json",
                "runs/test/tur2-ajan2-cikti.json",
                "runs/test/tur2-ajan2-red.json",
                ["https://emaykorse.com/u1"],
                {"gonderen_ajan": "ajan3", "gerekce": "Fiyat bandı dışı", "sorunlu_alanlar": []},
            )
            self.assertNotIn("--sirket", prompt2)
            self.assertNotIn("kampanya-simulasyon-g3.csv", prompt2)
            self.assertNotIn("--haric_kanallar", prompt2)
            self.assertIn("--haric_urunler https://emaykorse.com/u1", prompt2)
            self.assertIn("--min_artis 10", prompt2)

            prompt3 = ork._ajan3_prompt_hazirla(
                GorevIstegi(kategori="Moda"),
                "runs/test/tur2-ajan2-cikti.json",
                "runs/test/tur3-ajan3-onay.json",
                "runs/test/tur3-ajan3-red.json",
                ajan1_yol="runs/test/tur1-ajan1-cikti.json",
            )
            self.assertIn("--ajan1 runs/test/tur1-ajan1-cikti.json", prompt3)
            self.assertIn("--min-artis 10", prompt3)
            self.assertNotIn("--sirket", prompt3)
            self.assertNotIn("kampanya-simulasyon-g3.csv", prompt3)

    def test_program_kampanya_dosyasi_olmadan_calisir(self) -> None:
        """#138 / #136: Program data/kampanya-simulasyon-g3.csv hiç olmadan uçtan uca çalışır ve SerpApi kaynağını raporlar."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            kopya = Path(gecici_dizin) / "primebee-kopya"
            shutil.copytree(KOK / "src", kopya / "src", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy2(KOK / "config.example.json", kopya / "config.example.json")
            (kopya / "data").mkdir(parents=True, exist_ok=True)
            for dosya in ("yerli-ureticiler.csv", "trend-gunluk.csv"):
                shutil.copy2(KOK / "data" / dosya, kopya / "data" / dosya)

            self.assertFalse((kopya / "data" / "kampanya-simulasyon-g3.csv").exists())

            sonuc = subprocess.run(
                [
                    sys.executable,
                    str(kopya / "src" / "orkestrator.py"),
                    "--config",
                    str(kopya / "config.example.json"),
                    "--arac",
                    "mock",
                    "--otomatik-onay",
                    "--oneri-sayisi",
                    "2",
                ],
                cwd=str(kopya),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            self.assertEqual(sonuc.returncode, 0, msg=f"STDOUT:\n{sonuc.stdout}\nSTDERR:\n{sonuc.stderr}")
            ozet_dosyalari = list((kopya / "runs").glob("run-*/ozet.json"))
            self.assertEqual(len(ozet_dosyalari), 1)
            ozet = json.loads(ozet_dosyalari[0].read_text(encoding="utf-8"))
            self.assertEqual(ozet["durum"], "onay")
            son_cikti = ozet["son_cikti"]
            self.assertIn("Google Trends (SerpApi üzerinden)", son_cikti["kaynak"])
            rapor = son_cikti["nihai_rapor"]
            self.assertEqual(rapor.get("trend_kaynagi"), "Google Trends (SerpApi üzerinden)")
            self.assertEqual(rapor.get("trend_min_artis_yuzdesi"), 10.0)
            self.assertRegex(str(rapor.get("trend_cekim_tarihi") or ""), r"^\d{4}-\d{2}-\d{2}$")
            self.assertEqual(
                rapor.get("denetimler"),
                {
                    "segment_uyumu": "gecti",
                    "katalog_eslesmesi": "gecti",
                    "trend_kaniti": "gecti",
                },
            )

    def test_zarf_dogrula_bozuk_yon_kimlik_ve_zaman_reddeder(self) -> None:
        """PR #89 incelemesi: gonderen_ajan, hedef_ajan ve zaman_damgasi sözleşmeye aykırıysa reddedilmeli."""
        bozuk_red = {
            "durum": "red",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "bogus",
            "zaman_damgasi": "not-a-date",
            "gerekce": "Bozuk zarf testi",
            "sorunlu_alanlar": [{"kayit_id": "RAD-1", "alan": "trend_puani", "hata_turu": "eksik_alan", "mesaj": "eksik"}],
        }
        gecerli, mesaj = zarf_dogrula("ajan2", bozuk_red)
        self.assertFalse(gecerli)
        self.assertIn("gonderen_ajan", mesaj)

        # Doğru gönderen ama geçersiz zaman damgası
        for kotu_zaman in ("not-a-date", "2026-12-08", "2026-02-31T10:00:00Z"):
            zarf = {**bozuk_red, "gonderen_ajan": "ajan2", "hedef_ajan": "ajan1", "zaman_damgasi": kotu_zaman}
            ok, note = zarf_dogrula("ajan2", zarf)
            self.assertFalse(ok, f"Geçersiz zaman kabul edilmemeli: {kotu_zaman}")
            self.assertIn("zaman_damgasi", note)

        # Doğru gönderen ve zaman ama geçersiz red hedefleri
        for ajan, kotu_hedefler in (
            ("ajan1", ("ajan2", "ajan3", "bogus")),
            ("ajan2", ("bogus", "ajan2", "ajan3", "kullanici")),
            ("ajan3", ("bogus", "ajan3", "kullanici")),
        ):
            for hedef in kotu_hedefler:
                zarf = {
                    **bozuk_red,
                    "gonderen_ajan": ajan,
                    "hedef_ajan": hedef,
                    "zaman_damgasi": "2026-12-08T10:00:00Z",
                }
                ok, note = zarf_dogrula(ajan, zarf)
                self.assertFalse(ok, f"{ajan} red için {hedef} kabul edilmemeli")
                self.assertIn("hedef_ajan", note)

        # Boş sorunlu_alanlar red zarfında reddedilmeli
        bos_sorun = {
            **bozuk_red,
            "gonderen_ajan": "ajan2",
            "hedef_ajan": "ajan1",
            "zaman_damgasi": "2026-12-08T10:00:00Z",
            "sorunlu_alanlar": [],
        }
        ok, _ = zarf_dogrula("ajan2", bos_sorun)
        self.assertFalse(ok)

        # Onay zarfında yanlış hedef_ajan reddedilmeli
        ajan1_onay_yanlis_hedef = {
            "durum": "onay",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan3",
            "zaman_damgasi": "2026-12-08T10:00:00Z",
            "veriler": [{"kaynak": "Google Trends", "uretim_zamani": "2026-12-08T10:00:00Z"}],
        }
        ok, note = zarf_dogrula("ajan1", ajan1_onay_yanlis_hedef)
        self.assertFalse(ok)
        self.assertIn("hedef_ajan", note)

        # Sıfır dolgusu eksik zaman damgası reddedilmeli (katı YYYY-MM-DDTHH:MM:SSZ)
        sifirsiz_zaman = {
            **bozuk_red,
            "gonderen_ajan": "ajan2",
            "hedef_ajan": "ajan1",
            "zaman_damgasi": "2026-1-2T10:00:00Z",
        }
        ok, note = zarf_dogrula("ajan2", sifirsiz_zaman)
        self.assertFalse(ok)
        self.assertIn("zaman_damgasi", note)

        # Geçerli red zarfları kabul edilmeli (ajan2 -> ajan1, ajan3 -> ajan2/ajan1)
        for ajan, hedef in (("ajan1", "ajan1"), ("ajan2", "ajan1"), ("ajan3", "ajan2"), ("ajan3", "ajan1")):
            gecerli_red = {
                **bozuk_red,
                "gonderen_ajan": ajan,
                "hedef_ajan": hedef,
                "zaman_damgasi": "2026-12-08T10:00:00Z",
            }
            ok, note = zarf_dogrula(ajan, gecerli_red)
            self.assertTrue(ok, f"Geçerli red kabul edilmeli ({ajan} -> {hedef}): {note}")

    def test_orkestrator_bozuk_red_zarfinda_sessiz_yonlendirme_yapmaz(self) -> None:
        """Ajan 2 geçersiz hedef_ajan içeren red zarfı döndürürse zincir hata ile durmalı, ajan1'e dönmemelidir."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                max_red_turu=2,
                runs_dizini=Path(gecici_dizin),
            )
            gercek_adim = ork._acp_adimi_calistir

            def sahte_adim(oid, log_dosyasi, aktif_ajan, tur, red_turu, prompt, secilen_arac):
                if aktif_ajan == "ajan2":
                    red_yol = Path(gecici_dizin) / oid / f"tur{tur}-ajan2-red.json"
                    red_yol.write_text(
                        json.dumps(
                            {
                                "durum": "red",
                                "gonderen_ajan": "ajan2",
                                "hedef_ajan": "bogus",
                                "zaman_damgasi": "2026-12-08T10:00:00Z",
                                "gerekce": "Geçersiz hedef testi",
                                "sorunlu_alanlar": [
                                    {"kayit_id": "RAD-1", "alan": "trend_puani", "hata_turu": "eksik_alan", "mesaj": "eksik"}
                                ],
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    return {"stopReason": "end_turn", "summary": "bozuk red yazıldı"}
                return gercek_adim(oid, log_dosyasi, aktif_ajan, tur, red_turu, prompt, secilen_arac)

            ork._acp_adimi_calistir = sahte_adim  # type: ignore[method-assign]
            ozet = ork.calistir(GorevIstegi(arac_adi="mock", kampanya_sayisi=2))

            self.assertEqual(ozet["durum"], "hata")
            self.assertEqual(ozet["red_turu"], 0)
            self.assertEqual([a["ajan"] for a in ozet["adimlar"]], ["ajan1"])
            self.assertIn("hedef_ajan", ozet["mesaj"])

            log_yol = Path(gecici_dizin) / ozet["oturum_id"] / "session.jsonl"
            olaylar = [json.loads(s)["event"] for s in log_yol.read_text(encoding="utf-8").splitlines() if s.strip()]
            self.assertIn("zarf_hatasi", olaylar)
            self.assertNotIn("geri_gonderme", olaylar)

    def test_anonimize_et_repo_disi_kullanici_dizinlerini_maskeler(self) -> None:
        """PR #96 incelemesi: Orkestratör özeti de repo dışı mutlak kullanıcı yollarını gizlemelidir."""
        ham = {
            "acp_ozet": (
                f"İç dosya: {(KOK / 'runs' / 'r1' / 'son.json').as_uri()} | "
                "Dış dosya: [not.md](file:///C:/Users/harici_kisi/Documents/gizli/not.md) | "
                "Linux: /home/harici_linux/proje/veri.json"
            )
        }
        temiz = _anonimize_et(ham, KOK)
        metin = temiz["acp_ozet"]
        self.assertNotIn("file:///", metin)
        self.assertNotIn("harici_kisi", metin)
        self.assertNotIn("harici_linux", metin)
        self.assertIn("<REPO>/runs/r1/son.json", metin)
        self.assertIn("<USER_HOME>/Documents/gizli/not.md", metin)
        self.assertIn("<USER_HOME>/proje/veri.json", metin)


class TestArayuzSunucusu(unittest.TestCase):
    def test_web_arayuzu_dort_bilesen_ve_canli_izin_onayi(self) -> None:
        with tempfile.TemporaryDirectory() as gecici_dizin:
            sunucu = sunucu_olustur(
                config_path=_ayar_yolu(),
                host="127.0.0.1",
                port=0,
                runs_dizini=Path(gecici_dizin),
            )
            port = sunucu.server_address[1]
            t = threading.Thread(target=sunucu.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                # 1. Ana sayfa, 4 bileşen, yeni perakendeci/fiyat bandı ve CSRF belirteci
                with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                    html = resp.read().decode("utf-8")
                    csrf_token = resp.headers.get("X-CSRF-Token", "")
                    self.assertEqual(resp.status, 200)
                    self.assertTrue(csrf_token)
                    self.assertIn(csrf_token, html)
                    self.assertIn("İş Girişi ve Yapay Zekâ Aracı Seçimi", html)
                    self.assertIn("Canlı İlerleme", html)
                    self.assertIn("İzin Onay İsteği", html)
                    self.assertIn("Teknik ayrıntılar", html)
                    self.assertIn('id="sonuc_karti"', html)
                    self.assertNotIn("Hedef Perakendeci", html)
                    self.assertNotIn("NLP metin", html)
                    self.assertNotIn("Hedef CPA", html)
                    self.assertNotIn("Toplam Bütçe", html)
                    for eski_kat in ("Elektronik", "Kozmetik", "Ev-Yasam", "<option>Spor</option>"):
                        self.assertNotIn(eski_kat, html)
                    self.assertIn("Aktüel Fiyat", html)
                    self.assertIn("Durdur", html)

                # 2. Config uç noktası
                with urllib.request.urlopen(f"{base}/api/config", timeout=5) as resp:
                    cfg = json.loads(resp.read().decode("utf-8"))
                    self.assertIn("araclar", cfg)
                    self.assertIn("max_red_turu", cfg)

                # 3. Manuel izin onaylı koşu başlat ve tüm izinleri UI API üzerinden onayla
                req = urllib.request.Request(
                    f"{base}/api/run",
                    data=json.dumps({
                        "arac_adi": "mock",
                        "aktuel_fiyat_min_tl": 150,
                        "aktuel_fiyat_max_tl": 750,
                        "kategori": "Moda",
                        "hedef_bolge": "TR-Marmara",
                        "kampanya_sayisi": 2,
                        "otomatik_onay": False,
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_token},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    baslat = json.loads(resp.read().decode("utf-8"))
                    oid = baslat["oturum_id"]

                onaylanan_izin = 0
                son_durum = None
                for _ in range(400):
                    with urllib.request.urlopen(f"{base}/api/runs/{oid}", timeout=5) as resp:
                        son_durum = json.loads(resp.read().decode("utf-8"))
                    for bekleyen in son_durum.get("bekleyen_izinler", []):
                        izin_req = urllib.request.Request(
                            f"{base}/api/permission",
                            data=json.dumps({"izin_id": bekleyen["izin_id"], "karar": "allow"}).encode("utf-8"),
                            headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_token},
                            method="POST",
                        )
                        with urllib.request.urlopen(izin_req, timeout=5) as iresp:
                            self.assertEqual(iresp.status, 200)
                            onaylanan_izin += 1
                    if son_durum["durum"] != "calisiyor":
                        break
                    time.sleep(0.1)

                self.assertIsNotNone(son_durum)
                self.assertEqual(son_durum["durum"], "onay")
                self.assertGreaterEqual(onaylanan_izin, 3)

                with urllib.request.urlopen(f"{base}/api/runs", timeout=5) as resp:
                    gecmis = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(any(x["oturum_id"] == oid for x in gecmis))
            finally:
                sunucu.shutdown()
                sunucu.server_close()

    def test_arayuz_guvenlik_csrf_host_ve_path_traversal_korumasi(self) -> None:
        """Issue #120: Eksik CSRF, yabancı Host/Origin ve path traversal istekleri reddedilmelidir."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            sunucu = sunucu_olustur(
                config_path=_ayar_yolu(),
                host="127.0.0.1",
                port=0,
                runs_dizini=Path(gecici_dizin),
            )
            port = sunucu.server_address[1]
            t = threading.Thread(target=sunucu.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                    csrf_token = resp.headers.get("X-CSRF-Token", "")

                # 1. CSRF olmadan POST /api/run, /api/permission, /api/config -> 403
                for uc, veri in (
                    ("/api/run", {"arac_adi": "mock"}),
                    ("/api/permission", {"izin_id": "x", "karar": "allow"}),
                    ("/api/config", {"aktif_arac": "mock"}),
                ):
                    req = urllib.request.Request(
                        f"{base}{uc}",
                        data=json.dumps(veri).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req, timeout=5)
                    self.assertEqual(ctx.exception.code, 403, f"{uc} CSRF olmadan reddedilmeli")

                # 2. Yabancı Origin başlığı -> 403
                bad_origin = urllib.request.Request(
                    f"{base}/api/run",
                    data=json.dumps({"arac_adi": "mock"}).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-CSRF-Token": csrf_token,
                        "Origin": "https://evil.example.com",
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_origin, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # 3. Yabancı Host başlığı -> 403
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.putrequest("GET", "/api/config", skip_host=True)
                conn.putheader("Host", "evil.example.com")
                conn.endheaders()
                host_resp = conn.getresponse()
                self.assertEqual(host_resp.status, 403)
                conn.close()

                # 4. Path traversal -> 400 (HTTP) ve None (yönetici)
                self.assertIsNone(sunucu.yonetici.kosu_durumu("../config.example.json"))
                self.assertIsNone(sunucu.yonetici.kosu_durumu("..\\config.example.json"))
                for kotu_yol in ("/api/runs/..%2F..%2Fconfig.example.json", "/api/runs/..%5Cconfig.example.json"):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(f"{base}{kotu_yol}", timeout=5)
                    self.assertEqual(ctx.exception.code, 400)
            finally:
                sunucu.shutdown()
                sunucu.server_close()

    def test_arayuz_kosu_iptal_butonu_calisan_kosuyu_durdurur(self) -> None:
        """Issue #120: POST /api/runs/<oid>/cancel çalışan koşuyu güvenle durdurmalıdır."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            sunucu = sunucu_olustur(
                config_path=_ayar_yolu(),
                host="127.0.0.1",
                port=0,
                runs_dizini=Path(gecici_dizin),
            )
            port = sunucu.server_address[1]
            t = threading.Thread(target=sunucu.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
                    csrf_token = resp.headers.get("X-CSRF-Token", "")

                # İzin beklerken koşuyu iptal et
                req = urllib.request.Request(
                    f"{base}/api/run",
                    data=json.dumps({"arac_adi": "mock", "otomatik_onay": False}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_token},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    oid = json.loads(resp.read().decode("utf-8"))["oturum_id"]

                # İlk izin isteğinin oluşmasını bekle
                for _ in range(100):
                    with urllib.request.urlopen(f"{base}/api/runs/{oid}", timeout=5) as resp:
                        durum = json.loads(resp.read().decode("utf-8"))
                    if durum.get("bekleyen_izinler") or durum["durum"] != "calisiyor":
                        break
                    time.sleep(0.05)

                cancel_req = urllib.request.Request(
                    f"{base}/api/runs/{oid}/cancel",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "X-CSRF-Token": csrf_token},
                    method="POST",
                )
                with urllib.request.urlopen(cancel_req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)

                son_durum = None
                for _ in range(150):
                    with urllib.request.urlopen(f"{base}/api/runs/{oid}", timeout=5) as resp:
                        son_durum = json.loads(resp.read().decode("utf-8"))
                    if son_durum["durum"] != "calisiyor":
                        break
                    time.sleep(0.05)

                self.assertIsNotNone(son_durum)
                self.assertIn(son_durum["durum"], ("iptal_edildi", "izin_reddedildi"))
            finally:
                sunucu.shutdown()
                sunucu.server_close()


if __name__ == "__main__":
    unittest.main()
