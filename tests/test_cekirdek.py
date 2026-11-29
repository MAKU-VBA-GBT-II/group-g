"""PrimeBee Çekirdek — Zed ACP İstemcisi ve İzin Yönetimi Birim Testleri.

Depo kökünden çalıştırma:
    python -m unittest tests/test_cekirdek.py
"""

import json
import sys
import unittest
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

from cekirdek import CekirdekACP  # noqa: E402


class TestCekirdekACP(unittest.TestCase):
    def setUp(self) -> None:
        self.config_path = KOK / "config.json"
        self.assertTrue(self.config_path.exists(), "config.json dosyası mevcut olmalıdır.")

    def test_config_yukleme_ve_alanlar(self) -> None:
        cekirdek = CekirdekACP(config_path=self.config_path, arac_adi="mock")
        self.assertIn("araclar", cekirdek.config)
        self.assertIn("vibe", cekirdek.config["araclar"])
        self.assertIn("claude", cekirdek.config["araclar"])
        self.assertIn("codex", cekirdek.config["araclar"])
        self.assertIn("mock", cekirdek.config["araclar"])
        self.assertIn("izin_politikasi", cekirdek.config)

    def test_gecersiz_arac_hata_verir(self) -> None:
        cekirdek = CekirdekACP(config_path=self.config_path, arac_adi="gecersiz_arac_xyz")
        with self.assertRaises(ValueError):
            cekirdek.ajani_baslat()

    def test_izin_karari_otomatik_onay(self) -> None:
        cekirdek = CekirdekACP(
            config_path=self.config_path,
            arac_adi="mock",
            otomatik_onay=True,
        )
        karar = cekirdek.izin_karari_ver("terminal/runCommand", {"command": "dir"}, "Test izni")
        self.assertEqual(karar, "allow")

    def test_izin_karari_politika_listesinde_ise_onayla(self) -> None:
        cekirdek = CekirdekACP(
            config_path=self.config_path,
            arac_adi="mock",
            otomatik_onay=False,
        )
        # config.json içinde "fs/readFile" otomatik onaylananlar listesinde
        karar = cekirdek.izin_karari_ver("fs/readFile", {"path": "README.md"}, "Dosya okuma")
        self.assertEqual(karar, "allow")

    def test_uctan_uca_acp_calismasi_ve_log(self) -> None:
        cekirdek = CekirdekACP(
            config_path=self.config_path,
            arac_adi="mock",
            otomatik_onay=True,
        )
        try:
            cekirdek.ajani_baslat()
            init_res = cekirdek.acp_el_sikisma()
            self.assertEqual(init_res.get("protocolVersion"), "2024-11-05")

            sess_id = cekirdek.oturum_olustur()
            self.assertTrue(sess_id.startswith("sess-"))

            sonuc = cekirdek.gorev_calistir(
                "Lütfen PrimeBee kampanya simülasyonunu (src/simulasyon.py) çalıştırıp çıktı durumunu özetle."
            )
            self.assertEqual(sonuc.get("status"), "completed")
            self.assertTrue(sonuc.get("success"))
        finally:
            cekirdek.kapat()

        # Log dosyasını doğrula
        self.assertTrue(cekirdek.log_dosyasi.exists())
        with open(cekirdek.log_dosyasi, "r", encoding="utf-8") as f:
            lines = [json.loads(line) for line in f if line.strip()]

        events = [kayit["event"] for kayit in lines]
        self.assertIn("process_started", events)
        self.assertIn("initialize_request", events)
        self.assertIn("initialize_response", events)
        self.assertIn("session_created", events)
        self.assertIn("permission_requested", events)
        self.assertIn("permission_decision", events)
        self.assertIn("session_completed", events)


if __name__ == "__main__":
    unittest.main()
