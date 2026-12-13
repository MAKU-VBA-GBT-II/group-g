"""PrimeBee Çekirdek — Zed ACP v1 İstemcisi ve İzin Yönetimi Birim Testleri.

Depo kökünden çalıştırma:
    python -m unittest tests/test_cekirdek.py -v
"""

import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

from cekirdek import ACP_PROTOCOL_VERSION, CekirdekACP, _secenek_sec  # noqa: E402


class TestCekirdekACP(unittest.TestCase):
    def setUp(self) -> None:
        self.config_path = KOK / "config.json"
        self.assertTrue(self.config_path.exists(), "config.json dosyası mevcut olmalıdır.")

    def test_config_yukleme_ve_alanlar(self) -> None:
        cekirdek = CekirdekACP(config_path=self.config_path, arac_adi="mock")
        self.assertIn("araclar", cekirdek.config)
        self.assertIn("antigravity", cekirdek.config["araclar"])
        self.assertIn("gemini", cekirdek.config["araclar"])
        self.assertIn("copilot", cekirdek.config["araclar"])
        self.assertIn("vibe", cekirdek.config["araclar"])
        self.assertIn("claude", cekirdek.config["araclar"])
        self.assertIn("codex", cekirdek.config["araclar"])
        self.assertIn("mock", cekirdek.config["araclar"])
        self.assertIn("izin_politikasi", cekirdek.config)

    def test_gecersiz_arac_hata_verir(self) -> None:
        cekirdek = CekirdekACP(config_path=self.config_path, arac_adi="gecersiz_arac_xyz")
        with self.assertRaises(ValueError):
            cekirdek.ajani_baslat()

    def test_acp_el_sikismasi_desteklenmeyen_protokolu_reddeder(self) -> None:
        with tempfile.TemporaryDirectory() as gecici_dizin:
            cekirdek = CekirdekACP(
                config_path=self.config_path,
                arac_adi="mock",
                log_dosyasi=Path(gecici_dizin) / "proto-mismatch.jsonl",
            )
            cekirdek.proc = mock.MagicMock()
            cekirdek.proc.stdin = mock.MagicMock()
            cekirdek.proc.stderr = mock.MagicMock()
            cekirdek.proc.stdout = mock.MagicMock()
            cekirdek.proc.stdout.readline.side_effect = [
                '{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":2}}\n',
            ]

            with self.assertRaisesRegex(RuntimeError, "sürüm uyumsuzluğu"):
                cekirdek.acp_el_sikisma()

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
        karar = cekirdek.izin_karari_ver("fs/read_text_file", {"path": "README.md"}, "Dosya okuma", tool_kind="read")
        self.assertEqual(karar, "allow")

    def test_secenek_sec_zed_acp_v1_formati(self) -> None:
        secenekler = [
            {"optionId": "allow_once", "name": "İzin ver", "kind": "allow_once"},
            {"optionId": "reject_once", "name": "Reddet", "kind": "reject_once"},
        ]
        self.assertEqual(
            _secenek_sec(secenekler, "allow"),
            {"outcome": "selected", "optionId": "allow_once"},
        )
        self.assertEqual(
            _secenek_sec(secenekler, "deny"),
            {"outcome": "selected", "optionId": "reject_once"},
        )

    def test_guvenli_yol_coz_dis_erisimi_engeller(self) -> None:
        cekirdek = CekirdekACP(config_path=self.config_path, arac_adi="mock")
        with self.assertRaises(PermissionError):
            cekirdek._guvenli_yol_coz("../../dis_dosya.txt")

    def test_oturum_logu_mutlak_calisma_dizinini_anonimlestirir(self) -> None:
        with tempfile.TemporaryDirectory() as gecici_dizin:
            log_yolu = Path(gecici_dizin) / "privacy-session.jsonl"
            cekirdek = CekirdekACP(
                config_path=self.config_path,
                arac_adi="mock",
                log_dosyasi=log_yolu,
            )
            cekirdek.log_yaz(
                "privacy_check",
                {
                    "windows_path": str(KOK / "data" / "kampanya.csv"),
                    "posix_path": (KOK / "src" / "cekirdek.py").as_posix(),
                },
            )

            log_metni = log_yolu.read_text(encoding="utf-8")
            self.assertNotIn(str(KOK), log_metni)
            self.assertIn("<REPO>", log_metni)

    def test_oturum_logu_repo_disi_kullanici_dizinlerini_ve_file_url_baglantilarini_maskeler(self) -> None:
        """PR #96 incelemesi: Ajan metnine gömülü repo dışı mutlak kullanıcı dizinleri maskelenmelidir."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            log_yolu = Path(gecici_dizin) / "privacy-external-paths.jsonl"
            cekirdek = CekirdekACP(
                config_path=self.config_path,
                arac_adi="mock",
                log_dosyasi=log_yolu,
            )
            repo_uri = (KOK / "src" / "cekirdek.py").as_uri()
            metin = (
                f"Repo: [cekirdek.py]({repo_uri}) | "
                "WinURI: [rapor.md](file:///C:/Users/baska_kullanici/Documents/proje/rapor.md) | "
                r"WinPath: C:\Users\diger_hesap\Desktop\gizli.txt | "
                "WinSlash: D:/Users/ornek_kisi/work/veri.json | "
                "MacURI: [a.py](file:///Users/alice/proje/a.py) | "
                "MacPath: /Users/alice/proje/b.py | "
                "LinuxURI: [c.py](file:///home/bob/work/c.py) | "
                "LinuxPath: /home/bob/work/d.py | "
                "Web: https://github.com/users/octocat ve https://trends.google.com/trending?geo=TR"
            )
            cekirdek.log_yaz(
                "session_update",
                {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": metin}},
            )

            log_metni = log_yolu.read_text(encoding="utf-8")
            for yasak in (
                str(KOK),
                "file:///",
                "C:/Users",
                "C:\\\\Users",
                "D:/Users",
                "baska_kullanici",
                "diger_hesap",
                "ornek_kisi",
                "/Users/alice",
                "/home/bob",
            ):
                self.assertNotIn(yasak, log_metni, f"Hassas yol sızdı: {yasak}")

            self.assertIn("<REPO>/src/cekirdek.py", log_metni)
            self.assertIn("<USER_HOME>/Documents/proje/rapor.md", log_metni)
            self.assertIn("<USER_HOME>/work/veri.json", log_metni)
            self.assertIn("<USER_HOME>/proje/a.py", log_metni)
            self.assertIn("<USER_HOME>/work/d.py", log_metni)
            self.assertIn("https://github.com/users/octocat", log_metni)
            self.assertIn("https://trends.google.com/trending?geo=TR", log_metni)

    def test_parcali_agent_message_chunk_akisi_bolunmus_yollari_tamamen_maskeler(self) -> None:
        """PR #96 incelemesi: Birden çok agent_message_chunk'a bölünen file:/// yolları sızmamalıdır."""
        with tempfile.TemporaryDirectory() as gecici_dizin:
            log_yolu = Path(gecici_dizin) / "privacy-chunked.jsonl"
            cekirdek = CekirdekACP(
                config_path=self.config_path,
                arac_adi="mock",
                log_dosyasi=log_yolu,
            )
            repo_uri = KOK.as_uri()
            bolme_noktasi = min(15, len(repo_uri) - 1)
            parcalar = [
                "Harici link: [tur1.json](file:///C:/Users/",
                "baska_hesap/Documents/gizli/tur1.json)\n",
                f"Repo link: [cekirdek.py]({repo_uri[:bolme_noktasi]}",
                f"{repo_uri[bolme_noktasi:]}/src/cekirdek.py)",
            ]
            for parca in parcalar:
                cekirdek._gelen_bildirim_veya_istek_isle(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "update": {
                                "sessionUpdate": "agent_message_chunk",
                                "content": {"type": "text", "text": parca},
                            }
                        },
                    }
                )
            cekirdek.log_yaz("session_completed", {"stopReason": "end_turn", "status": "completed"})

            log_metni = log_yolu.read_text(encoding="utf-8")
            for yasak in ("file:///", "C:/Users", "baska_hesap", str(KOK)):
                self.assertNotIn(yasak, log_metni, f"Bölünmüş parçadan yol sızdı: {yasak}")
            self.assertIn("[tur1.json](<USER_HOME>/Documents/gizli/tur1.json)", log_metni)
            self.assertIn("[cekirdek.py](<REPO>/src/cekirdek.py)", log_metni)

    def test_uctan_uca_acp_calismasi_ve_log(self) -> None:
        with tempfile.TemporaryDirectory() as gecici_dizin:
            log_yolu = Path(gecici_dizin) / "test-session.jsonl"
            cekirdek = CekirdekACP(
                config_path=self.config_path,
                arac_adi="mock",
                otomatik_onay=True,
                log_dosyasi=log_yolu,
            )
            try:
                cekirdek.ajani_baslat()
                init_res = cekirdek.acp_el_sikisma()
                self.assertEqual(init_res.get("protocolVersion"), ACP_PROTOCOL_VERSION)

                sess_id = cekirdek.oturum_olustur()
                self.assertTrue(sess_id.startswith("sess-"))

                sonuc = cekirdek.gorev_calistir(
                    "Lütfen PrimeBee kampanya simülasyonunu (src/simulasyon.py) çalıştırıp çıktı durumunu özetle."
                )
                self.assertEqual(sonuc.get("status"), "completed")
                self.assertEqual(sonuc.get("stopReason"), "end_turn")
                self.assertTrue(sonuc.get("success"))
                self.assertIn("PrimeBee kampanya simülasyonu", sonuc.get("summary", ""))
            finally:
                cekirdek.kapat()

            self.assertTrue(log_yolu.exists())
            with open(log_yolu, "r", encoding="utf-8") as f:
                lines = [json.loads(line) for line in f if line.strip()]

            events = [kayit["event"] for kayit in lines]
            self.assertIn("process_started", events)
            self.assertIn("initialize_request", events)
            self.assertIn("initialize_response", events)
            self.assertIn("session_created", events)
            self.assertIn("permission_requested", events)
            self.assertIn("permission_decision", events)
            self.assertIn("session_update", events)
            self.assertIn("session_completed", events)

    def test_msys2_ve_wsl_surucu_yollari_anonimize_edilir(self):
        from cekirdek import yollari_anonimize_et

        metin = (
            "cd /c/Users/ornek_hesap/projeler/group-g && ls && "
            "cat /mnt/c/Users/baska_hesap/gizli.txt"
        )
        temiz = yollari_anonimize_et(metin, KOK)
        self.assertNotIn("ornek_hesap", temiz)
        self.assertNotIn("baska_hesap", temiz)
        self.assertIn("<USER_HOME>", temiz)
        # Repo kökünün MSYS2 biçimi de (Windows'ta) <REPO> olarak maskelenmeli
        kok_posix = KOK.resolve().as_posix()
        if len(kok_posix) >= 3 and kok_posix[1:3] == ":/" and kok_posix[0].isalpha():
            msys_kok = f"/{kok_posix[0].lower()}{kok_posix[2:]}"
            self.assertEqual(yollari_anonimize_et(f"cd {msys_kok} && pwd", KOK), "cd <REPO> && pwd")


if __name__ == "__main__":
    unittest.main()
