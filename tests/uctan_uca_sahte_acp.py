#!/usr/bin/env python3
"""3-OS CI için uçtan uca duman testi: sahte (yerel) Zed ACP ajanıyla Ajan 1 -> Ajan 2 -> Ajan 3.

API anahtarı veya dış abonelik gerektirmez. Orkestratörü gerçek komut satırı (alt süreç) üzerinden
çalıştırır ve her senaryonun ozet.json dosyasını doğrular:
  1. Başarılı zincir (red yok)
  2. Ajan 3 reddi -> Ajan 2 yeniden üretim -> onay (geri gönderme)
  3. Ajan 2 reddi -> Ajan 1 yeniden toplama -> onay (geri gönderme)
  4. Üst sınır aşımı -> çökmeden 'ust_sinir_asildi' ile kontrollü duruş

Kullanım (depo kökünde, .venv içinden):  python tests/uctan_uca_sahte_acp.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent

SENARYOLAR = [
    {
        "ad": "basarili_zincir",
        "args": ["--toplam-butce", "6000", "--kampanya-sayisi", "2"],
        "env": {},
        "durum": "onay",
        "red_turu": 0,
    },
    {
        "ad": "ajan3_red_ajan2_yeniden",
        "args": ["--toplam-butce", "10000", "--kampanya-sayisi", "3"],
        "env": {"PRIMEBEE_MOCK_MODE": "ajan3_bant_disi_sonra_onay"},
        "durum": "onay",
        "red_turu": 1,
    },
    {
        "ad": "ajan2_red_ajan1_yeniden",
        "args": ["--toplam-butce", "6000", "--kampanya-sayisi", "2"],
        "env": {"PRIMEBEE_MOCK_MODE": "ajan2_red_sonra_onay"},
        "durum": "onay",
        "red_turu": 1,
    },
    {
        "ad": "ust_sinir_kontrollu_durus",
        "args": ["--toplam-butce", "6000", "--kampanya-sayisi", "2"],
        "env": {"PRIMEBEE_MOCK_MODE": "ajan2_ust_sinir"},
        "durum": "ust_sinir_asildi",
        "red_turu": None,
    },
]


def senaryo_calistir(senaryo: dict, gecici: Path) -> list:
    hatalar = []
    ayar_dosyasi = KOK / "config.json"
    if not ayar_dosyasi.exists():
        ayar_dosyasi = KOK / "config.example.json"
    config = json.loads(ayar_dosyasi.read_text(encoding="utf-8"))
    runs = gecici / senaryo["ad"]
    config["runs_dizini"] = str(runs)
    config["log_dizini"] = str(gecici / "logs")
    config["oturum_log_dosyasi"] = str(gecici / "logs" / "session.jsonl")
    config_yol = KOK / f".ci-config-{senaryo['ad']}.json"
    config_yol.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    try:
        ortam = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", **senaryo["env"])
        komut = [sys.executable, str(Path("src") / "orkestrator.py"), "--config", config_yol.name,
                 "--arac", "mock", "--otomatik-onay", "--max-red-turu", "2", *senaryo["args"]]
        sonuc = subprocess.run(komut, cwd=str(KOK), env=ortam, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=600)
        ozetler = sorted(runs.glob("*/ozet.json")) if runs.exists() else []
        if not ozetler:
            return [f"ozet.json üretilmedi (çıkış kodu {sonuc.returncode})\n{sonuc.stdout[-2000:]}\n{sonuc.stderr[-2000:]}"]
        ozet = json.loads(ozetler[-1].read_text(encoding="utf-8"))
        if ozet.get("durum") != senaryo["durum"]:
            hatalar.append(f"durum={ozet.get('durum')!r}, beklenen {senaryo['durum']!r}")
        if senaryo["red_turu"] is not None and ozet.get("red_turu") != senaryo["red_turu"]:
            hatalar.append(f"red_turu={ozet.get('red_turu')!r}, beklenen {senaryo['red_turu']!r}")
        adimlar = [a.get("ajan") for a in ozet.get("adimlar", [])]
        if not {"ajan1", "ajan2"}.issubset(adimlar):
            hatalar.append(f"zincir adımları eksik: {adimlar}")
        log_metni = (ozetler[-1].parent / "session.jsonl").read_text(encoding="utf-8")
        if str(KOK) in log_metni or str(KOK).replace("\\", "/") in log_metni:
            hatalar.append("oturum kaydında anonimleştirilmemiş depo yolu var")
        print(f"  {senaryo['ad']}: durum={ozet.get('durum')} red_turu={ozet.get('red_turu')} adimlar={adimlar}")
    finally:
        config_yol.unlink(missing_ok=True)
    return hatalar


def main() -> int:
    print(f"Sahte ACP uçtan uca test | Python {sys.version.split()[0]} | {sys.platform}")
    basarisiz = 0
    with tempfile.TemporaryDirectory() as gecici_dizin:
        for senaryo in SENARYOLAR:
            hatalar = senaryo_calistir(senaryo, Path(gecici_dizin))
            if hatalar:
                basarisiz += 1
                print(f"[BAŞARISIZ] {senaryo['ad']}:\n    " + "\n    ".join(hatalar))
            else:
                print(f"[OK] {senaryo['ad']}")
    print(f"Sonuç: {len(SENARYOLAR) - basarisiz}/{len(SENARYOLAR)} senaryo geçti")
    return 1 if basarisiz else 0


if __name__ == "__main__":
    sys.exit(main())
