#!/usr/bin/env python3
"""PrimeBee (Grup G) — Tek komutlu çapraz-OS başlatıcı (Windows · macOS · Linux).

Kullanım (depo kökünde):
    python baslat.py              # Windows
    python3 baslat.py             # macOS / Linux
    python baslat.py --sadece-kur # yalnız kurulum + ortam doğrulaması (CI / temiz kurulum testi)

Yalnızca Python standart kütüphanesini kullanır. İlk çalışmada:
  1. Depo içinde izole sanal ortam (.venv) oluşturur (sistem Python'una dokunmaz, PEP 668 güvenli),
  2. requirements.txt bağımlılıklarını ve Playwright Chromium tarayıcısını .venv içine kurar,
  3. config.json yoksa config.example.json'dan oluşturur.
Sonraki çalıştırmalarda kurulum atlanır ve doğrudan web arayüzü açılır.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

KOK = Path(__file__).resolve().parent
VENV = KOK / ".venv"
REQUIREMENTS = KOK / "requirements.txt"
PACKAGE_JSON = KOK / "package.json"
CONFIG = KOK / "config.json"
CONFIG_ORNEK = KOK / "config.example.json"
DAMGA = VENV / ".primebee-kurulum.json"
MIN_PYTHON = (3, 10)

# Duyuru 14: öğretim elemanının bilgisayarındaki 3 demo aracı (resmî Zed ACP komutları)
DEMO_ARACLARI = {
    "vibe": ("Mistral Vibe", ["vibe-acp"]),
    "claude": ("Claude Code", ["claude-agent-acp", "npx"]),
    "codex": ("Codex (ChatGPT)", ["codex-acp", "npx"]),
}


def yazdir(mesaj: str) -> None:
    """Windows konsolunda (cp1254/cp437) Türkçe karakterle çökmeden yazdırır."""
    try:
        print(mesaj, flush=True)
    except UnicodeEncodeError:
        kodlama = getattr(sys.stdout, "encoding", None) or "ascii"
        print(mesaj.encode(kodlama, errors="replace").decode(kodlama, errors="replace"), flush=True)


def venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def venv_bin() -> Path:
    return VENV / ("Scripts" if os.name == "nt" else "bin")


def alt_ortam() -> dict:
    """Alt süreçler için ortam: .venv PATH başında, UTF-8 zorunlu."""
    ortam = dict(os.environ)
    ortam["PATH"] = os.pathsep.join([str(venv_bin()), ortam.get("PATH", "")])
    ortam["VIRTUAL_ENV"] = str(VENV)
    ortam.pop("PYTHONHOME", None)
    ortam["PYTHONUTF8"] = "1"
    ortam["PYTHONIOENCODING"] = "utf-8"
    return ortam


def calistir(komut: list, adim: str) -> None:
    yazdir(f"[baslat] {adim} ...")
    sonuc = subprocess.run([str(p) for p in komut], cwd=str(KOK), env=alt_ortam())
    if sonuc.returncode != 0:
        raise SystemExit(f"[baslat] HATA: '{adim}' adımı başarısız oldu (çıkış kodu {sonuc.returncode}).")


def kurulum_imzasi() -> str:
    """requirements/package.json içeriği + Python sürümü değişirse kurulum yenilenir."""
    h = hashlib.sha256()
    for dosya in (REQUIREMENTS, PACKAGE_JSON):
        if dosya.exists():
            h.update(dosya.read_bytes())
    h.update(sys.version.encode("utf-8"))
    return h.hexdigest()


def kurulum_guncel_mi() -> bool:
    if not venv_python().exists() or not DAMGA.exists():
        return False
    try:
        return json.loads(DAMGA.read_text(encoding="utf-8")).get("imza") == kurulum_imzasi()
    except (OSError, ValueError):
        return False


def venv_olustur() -> None:
    if venv_python().exists():
        return
    yazdir(f"[baslat] İzole sanal ortam oluşturuluyor: {VENV.name}/")
    try:
        venv.EnvBuilder(with_pip=True, clear=False, upgrade_deps=False).create(str(VENV))
    except Exception as exc:  # ensurepip yoksa (ör. Debian/Ubuntu python3-venv eksik)
        shutil.rmtree(VENV, ignore_errors=True)
        raise SystemExit(
            f"[baslat] HATA: .venv oluşturulamadı ({exc}).\n"
            "  Ubuntu/Debian: 'sudo apt install python3-venv' kurup tekrar deneyin."
        )
    if not venv_python().exists():
        raise SystemExit("[baslat] HATA: .venv oluşturuldu ama Python yorumlayıcısı bulunamadı.")


def bagimliliklari_kur() -> None:
    py = venv_python()
    calistir([py, "-m", "pip", "install", "--upgrade", "pip", "--disable-pip-version-check", "-q"], "pip güncelleniyor")
    if REQUIREMENTS.exists():
        calistir([py, "-m", "pip", "install", "-r", REQUIREMENTS, "--disable-pip-version-check"],
                 "Python bağımlılıkları kuruluyor (requirements.txt)")
    if PACKAGE_JSON.exists():
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("[baslat] HATA: package.json var ama npm bulunamadı (Node.js kurun).")
        calistir([npm, "install"], "Node.js bağımlılıkları kuruluyor (npm install)")
    try:
        calistir([py, "-m", "playwright", "install", "chromium"], "Tarayıcı bileşeni kuruluyor (Playwright Chromium)")
    except SystemExit:
        if sys.platform.startswith("linux"):
            yazdir(
                f"  İpucu (Ubuntu/Debian): Eksik sistem kütüphaneleri için "
                f"'sudo {py} -m playwright install-deps chromium' çalıştırıp tekrar deneyin."
            )
        raise


def config_hazirla() -> None:
    if not CONFIG.exists() and CONFIG_ORNEK.exists():
        shutil.copyfile(CONFIG_ORNEK, CONFIG)
        yazdir("[baslat] config.json, config.example.json'dan oluşturuldu.")


def ortami_dogrula() -> None:
    """Kurulumun gerçekten çalıştığını .venv içinden doğrular."""
    kontrol = (
        "import sys, pandas, matplotlib, playwright; "
        "print('[baslat] .venv Python', sys.version.split()[0], '| pandas', pandas.__version__)"
    )
    calistir([venv_python(), "-c", kontrol], "Ortam doğrulanıyor")
    if not CONFIG.exists():
        raise SystemExit("[baslat] HATA: config.json bulunamadı.")
    try:
        ayar = json.loads(CONFIG.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SystemExit(f"[baslat] HATA: config.json geçerli JSON değil (BOM'suz UTF-8 olmalı): {exc}")
    eksik = [a for a in DEMO_ARACLARI if a not in ayar.get("araclar", {})]
    if eksik:
        yazdir(f"[baslat] UYARI: config.json içinde demo aracı tanımı eksik: {', '.join(eksik)}")


def acp_araclarini_raporla() -> None:
    yazdir("[baslat] Zed ACP araçları:")
    yol = alt_ortam()["PATH"]
    bulunan_var = False
    for anahtar, (ad, adaylar) in DEMO_ARACLARI.items():
        bulunan = next((a for a in adaylar if shutil.which(a, path=yol)), None)
        bulunan_var = bulunan_var or bool(bulunan)
        durum = f"hazır ({bulunan})" if bulunan else "bulunamadı"
        yazdir(f"  - {ad:<16} [{anahtar}]: {durum}")
    if not shutil.which("node", path=yol):
        yazdir("  ! Node.js bulunamadı: Claude Code / Codex adaptörleri (npx) için Node.js gerekir.")
    if not bulunan_var:
        yazdir("  ! Hiçbir demo aracı bulunamadı; arayüzde yalnızca 'mock' (yerel test ajanı) çalışır.")


def kur(zorla: bool = False) -> None:
    if sys.version_info < MIN_PYTHON:
        raise SystemExit(f"[baslat] HATA: Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ gerekli (mevcut: {sys.version.split()[0]}).")
    config_hazirla()
    if not zorla and kurulum_guncel_mi():
        yazdir("[baslat] Kurulum güncel, atlanıyor.")
        return
    venv_olustur()
    bagimliliklari_kur()
    DAMGA.write_text(json.dumps({"imza": kurulum_imzasi()}), encoding="utf-8")
    yazdir("[baslat] Kurulum tamamlandı.")


def tarayicida_ac(url: str) -> None:
    def _bekle_ve_ac() -> None:
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "/api/config", timeout=1).close()
                break
            except Exception:
                time.sleep(0.5)
        webbrowser.open(url)

    threading.Thread(target=_bekle_ve_ac, daemon=True).start()


def main() -> int:
    parser = argparse.ArgumentParser(description="PrimeBee — tek komutlu kurulum ve başlatıcı")
    parser.add_argument("--sadece-kur", "--setup-only", dest="sadece_kur", action="store_true",
                        help="Arayüzü açmadan yalnız kurulum ve ortam doğrulaması yap")
    parser.add_argument("--yeniden-kur", action="store_true", help="Kurulum güncel olsa bile yeniden kur")
    parser.add_argument("--host", default="127.0.0.1", help="Arayüz adresi (varsayılan 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Arayüz portu (varsayılan 8765)")
    parser.add_argument("--tarayici-acma", action="store_true", help="Tarayıcıyı otomatik açma")
    args = parser.parse_args()

    os.chdir(KOK)
    kur(zorla=args.yeniden_kur)
    ortami_dogrula()
    acp_araclarini_raporla()
    if args.sadece_kur:
        yazdir("[baslat] --sadece-kur: kurulum ve doğrulama başarılı.")
        return 0

    url = f"http://{args.host}:{args.port}"
    yazdir(f"[baslat] PrimeBee arayüzü açılıyor: {url}  (durdurmak için Ctrl+C)")
    if not args.tarayici_acma:
        tarayicida_ac(url)
    komut = [str(venv_python()), str(Path("src") / "arayuz.py"), "--config", "config.json",
             "--host", args.host, "--port", str(args.port)]
    try:
        return subprocess.call(komut, cwd=str(KOK), env=alt_ortam())
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
