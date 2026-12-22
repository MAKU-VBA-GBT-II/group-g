"""PrimeBee — Çapraz-OS paketleme testleri (Duyuru 14).

config.json / config.example.json demo araçları, ACP alt sürecine .venv PATH + PYTHONUTF8 aktarımı,
ACP komut çözümü ve baslat.py'nin yalnızca standart kütüphane kullanması.

Depo kökünden çalıştırma:
    python -m unittest tests/test_capraz_os.py -v
"""

import ast
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "src"))

from cekirdek import CekirdekACP  # noqa: E402

RESMI_KOMUTLAR = {
    "vibe": ["vibe-acp"],
    "claude": ["npx", "-y", "@agentclientprotocol/claude-agent-acp"],
    "codex": ["npx", "-y", "@agentclientprotocol/codex-acp"],
}


def _mevcut_ayar_dosyalari() -> list[str]:
    dosyalar = ["config.example.json"]
    if (KOK / "config.json").exists():
        dosyalar.insert(0, "config.json")
    return dosyalar


def _ayar_yolu() -> Path:
    aday = KOK / "config.json"
    return aday if aday.exists() else (KOK / "config.example.json")


class TestAyarDosyalari(unittest.TestCase):
    def test_demo_araclari_resmi_komutlarla_tanimli_ve_bomsuz(self) -> None:
        for ad in _mevcut_ayar_dosyalari():
            with self.subTest(dosya=ad):
                ham = (KOK / ad).read_bytes()
                self.assertFalse(ham.startswith(b"\xef\xbb\xbf"), f"{ad} UTF-8 BOM içermemeli")
                ayar = json.loads(ham.decode("utf-8"))
                for arac, beklenen in RESMI_KOMUTLAR.items():
                    tanim = ayar["araclar"][arac]
                    self.assertEqual([tanim["komut"], *tanim.get("args", [])], beklenen)
                self.assertIn(ayar["aktif_arac"], ayar["araclar"])

    def test_ayar_dosyalarinda_anahtar_yok(self) -> None:
        for ad in _mevcut_ayar_dosyalari():
            metin = (KOK / ad).read_text(encoding="utf-8").lower()
            for yasak in ("api_key", "apikey", "sk-", "token", "secret"):
                self.assertNotIn(yasak, metin, f"{ad} içinde '{yasak}' bulunmamalı")

    def test_gitignore_venv_ve_env_iceriyor(self) -> None:
        satirlar = (KOK / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".venv/", satirlar)
        self.assertIn(".env", satirlar)
        self.assertIn("config.json", satirlar)


class TestAltSurecOrtami(unittest.TestCase):
    def _gecici_repo(self, gecici: Path) -> Path:
        shutil.copyfile(_ayar_yolu(), gecici / "config.json")
        return gecici / "config.json"

    def test_venv_path_basinda_ve_pythonutf8(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            gecici = Path(d)
            config = self._gecici_repo(gecici)
            venv_bin = gecici / ".venv" / ("Scripts" if os.name == "nt" else "bin")
            venv_bin.mkdir(parents=True)
            cekirdek = CekirdekACP(config_path=config, arac_adi="mock", log_dosyasi=gecici / "s.jsonl")
            ortam = cekirdek.alt_surec_ortami()
            self.assertEqual(ortam["PYTHONUTF8"], "1")
            ilk = ortam["PATH"].split(os.pathsep)[0]
            self.assertEqual(Path(ilk).resolve(), venv_bin.resolve())

    def test_ek_env_ortama_aktarilir(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            gecici = Path(d)
            cekirdek = CekirdekACP(
                config_path=self._gecici_repo(gecici), arac_adi="mock",
                log_dosyasi=gecici / "s.jsonl", ek_env={"PRIMEBEE_TUR": "3"},
            )
            self.assertEqual(cekirdek.alt_surec_ortami()["PRIMEBEE_TUR"], "3")


class TestKomutCozumu(unittest.TestCase):
    def setUp(self) -> None:
        self.cekirdek = CekirdekACP(config_path=_ayar_yolu(), arac_adi="mock")

    def test_python_sys_executable_ile_cozulur(self) -> None:
        self.assertEqual(self.cekirdek._komut_listesi_coz("python", ["a.py"])[0], sys.executable)
        self.assertEqual(self.cekirdek._komut_listesi_coz("python3", ["a.py"])[0], sys.executable)

    def test_kurulu_adaptor_npx_yerine_dogrudan_kullanilir(self) -> None:
        def sahte_which(ad, path=None):
            return {"claude-agent-acp": "/opt/bin/claude-agent-acp", "npx": "/opt/bin/npx"}.get(ad)

        with mock.patch("cekirdek.shutil.which", side_effect=sahte_which):
            komut = self.cekirdek._komut_listesi_coz("npx", ["-y", "@agentclientprotocol/claude-agent-acp"])
        self.assertEqual(komut, ["/opt/bin/claude-agent-acp"])

    def test_adaptor_kurulu_degilse_npx_kullanilir(self) -> None:
        def sahte_which(ad, path=None):
            return "/opt/bin/npx" if ad == "npx" else None

        with mock.patch("cekirdek.shutil.which", side_effect=sahte_which):
            komut = self.cekirdek._komut_listesi_coz("npx", ["-y", "@agentclientprotocol/codex-acp"])
        self.assertEqual(komut, ["/opt/bin/npx", "-y", "@agentclientprotocol/codex-acp"])

    @unittest.skipUnless(os.name == "nt", "Yalnız Windows: npx.cmd çözümü")
    def test_windows_cmd_uzantisi_cozulur(self) -> None:
        def sahte_which(ad, path=None):
            return "C:/node/npx.cmd" if ad == "npx.cmd" else None

        with mock.patch("cekirdek.shutil.which", side_effect=sahte_which):
            self.assertEqual(self.cekirdek._komut_coz("npx"), "C:/node/npx.cmd")


class TestBaslatici(unittest.TestCase):
    def test_baslat_yalnizca_standart_kutuphane_kullanir(self) -> None:
        agac = ast.parse((KOK / "baslat.py").read_text(encoding="utf-8"))
        moduller = set()
        for dugum in ast.walk(agac):
            if isinstance(dugum, ast.Import):
                moduller.update(a.name.split(".")[0] for a in dugum.names)
            elif isinstance(dugum, ast.ImportFrom) and dugum.module:
                moduller.add(dugum.module.split(".")[0])
        standart = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}
        if standart:
            self.assertEqual(moduller - standart, set())

    def test_sadece_kur_bayragi_tanimli(self) -> None:
        metin = (KOK / "baslat.py").read_text(encoding="utf-8")
        self.assertIn("--sadece-kur", metin)
        self.assertIn("--setup-only", metin)

    def test_requirements_kullanilan_paketleri_icerir(self) -> None:
        req = (KOK / "requirements.txt").read_text(encoding="utf-8").lower()
        for paket in ("pandas", "matplotlib", "playwright"):
            self.assertIn(paket, req)

    def test_tum_ajan_promptlari_sys_executable_kullanir(self) -> None:
        from orkestrator import GorevIstegi, ZincirOrkestrator  # noqa: PLC0415

        ork = ZincirOrkestrator.__new__(ZincirOrkestrator)
        istek = GorevIstegi()
        p1 = ork._ajan1_prompt_hazirla(istek, "runs/x/t1.json", None)
        p2 = ork._ajan2_prompt_hazirla(istek, "runs/x/t1.json", "runs/x/t2.json", "runs/x/t2-red.json", [], None)
        p3 = ork._ajan3_prompt_hazirla(istek, "runs/x/t2.json", "runs/x/t3.json", "runs/x/t3-red.json")
        for etiket, prompt in (("ajan1", p1), ("ajan2", p2), ("ajan3", p3)):
            with self.subTest(ajan=etiket):
                komut = next(s for s in prompt.splitlines() if s.startswith("KOMUT:"))
                self.assertIn(sys.executable, komut)


if __name__ == "__main__":
    unittest.main()
