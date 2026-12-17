#!/usr/bin/env python3
"""PrimeBee Çekirdek — 4 Bileşenli Web Arayüzü (Zed ACP Orkestrasyon Paneli).

Duyuru 12 Bölüm 1 gereksinimlerini harici bağımlılık olmadan (Python stdlib) karşılar:
1. İş girişi ve Zed ACP araç seçimi (config.json üzerinden değiştirilebilir)
2. Canlı ilerleme (Ajan 1 -> Ajan 2 -> Ajan 3, tur/geri gönderme bilgisi, yanıt akışı)
3. İzin onay ekranı (ajan araç çağrısı yapmak istediğinde kullanıcı Onayla / Reddet verir)
4. Sonuç ve birleşik oturum kaydı (runs/<oturum-id>/session.jsonl + geçmiş koşular)

Kullanım:
    python src/arayuz.py --port 8765
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cekirdek import _guvenli_yazdir, utc_now  # noqa: E402
from orkestrator import GorevIstegi, ZincirOrkestrator  # noqa: E402


@dataclass
class BekleyenIzin:
    izin_id: str
    oturum_id: str
    istek: Dict[str, Any]
    olusturma_zamani: str = field(default_factory=utc_now)
    event: threading.Event = field(default_factory=threading.Event)
    karar: str = "deny"


class ArayuzYoneticisi:
    """Arka planda çalışan orkestratör koşularını, izin isteklerini ve canlı olayları yönetir."""

    def __init__(
        self,
        config_path: Path,
        runs_dizini: Optional[Path] = None,
        ek_env: Optional[Dict[str, str]] = None,
    ):
        self.config_path = Path(config_path).resolve()
        self.calisma_dizini = self.config_path.parent
        self.ek_env = dict(ek_env or {})
        cfg = self.config_oku()
        if runs_dizini is not None:
            self.runs_dizini = Path(runs_dizini)
        else:
            cfg_runs = Path(cfg.get("runs_dizini", "runs"))
            self.runs_dizini = cfg_runs if cfg_runs.is_absolute() else (self.calisma_dizini / cfg_runs)
        self.runs_dizini.mkdir(parents=True, exist_ok=True)

        self._lock = threading.Lock()
        self._kosular: Dict[str, Dict[str, Any]] = {}
        self._izinler: Dict[str, BekleyenIzin] = {}

    def config_oku(self) -> Dict[str, Any]:
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def aktif_arac_guncelle(self, yeni_arac: str, max_red_turu: Optional[int] = None) -> Dict[str, Any]:
        cfg = self.config_oku()
        if yeni_arac not in cfg.get("araclar", {}):
            raise ValueError(f"Tanımsız Zed ACP aracı: {yeni_arac}")
        cfg["aktif_arac"] = yeni_arac
        if max_red_turu is not None:
            cfg["max_red_turu"] = max(0, min(5, int(max_red_turu)))
        self.config_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return cfg

    def kosu_baslat(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.config_oku()
        arac = payload.get("arac_adi") or cfg.get("aktif_arac", "antigravity")
        if arac not in cfg.get("araclar", {}):
            raise ValueError(f"Tanımsız Zed ACP aracı: {arac}")

        max_red_ham = payload.get("max_red_turu")
        max_red = int(cfg.get("max_red_turu", 2)) if max_red_ham in (None, "") else max(0, min(5, int(max_red_ham)))
        otomatik_onay = bool(payload.get("otomatik_onay", False))

        istek = GorevIstegi(
            gorev_metni=str(payload.get("gorev_metni") or GorevIstegi.gorev_metni).strip(),
            kategori=str(payload.get("kategori") or "Moda").strip(),
            hedef_bolge=str(payload.get("hedef_bolge") or "TR-Marmara").strip(),
            toplam_butce=float(payload.get("toplam_butce") or 10000.0),
            hedef_cpa_max=float(payload.get("hedef_cpa_max") or 80.0),
            kampanya_sayisi=max(1, int(payload.get("kampanya_sayisi") or 3)),
            limit=max(1, int(payload.get("limit") or 4)),
            arac_adi=arac,
            max_red_turu=max_red,
            sorgu=(str(payload["sorgu"]).strip() if payload.get("sorgu") else None),
        )

        oturum_id = f"run-{uuid.uuid4().hex[:10]}"
        durum_kaydi: Dict[str, Any] = {
            "oturum_id": oturum_id,
            "durum": "calisiyor",
            "mesaj": "Zincir başlatıldı...",
            "arac": arac,
            "aktif_ajan": "ajan1",
            "tur": 0,
            "red_turu": 0,
            "max_red_turu": max_red,
            "baslangic_zamani": utc_now(),
            "olaylar": [],
            "yanit_metni": "",
            "ozet": None,
        }
        with self._lock:
            # Çift başlatma koruması (sunucu tarafı): aynı anda tek zincir çalışır.
            # Kontrol ve kayıt aynı kilit altında yapılır; eşzamanlı iki istekten biri reddedilir.
            calisan = next((k["oturum_id"] for k in self._kosular.values() if k.get("durum") == "calisiyor"), None)
            if calisan:
                raise ValueError(f"Zaten çalışan bir koşu var ({calisan}). Bitmesini bekleyin.")
            self._kosular[oturum_id] = durum_kaydi

        def _olay_al(kayit: Dict[str, Any]) -> None:
            with self._lock:
                hedef = self._kosular.get(oturum_id)
                if not hedef:
                    return
                hedef["olaylar"].append(kayit)
                if len(hedef["olaylar"]) > 400:
                    hedef["olaylar"] = hedef["olaylar"][-400:]
                baglam = kayit.get("baglam") or {}
                if baglam.get("aktif_ajan"):
                    hedef["aktif_ajan"] = baglam["aktif_ajan"]
                if "tur" in baglam:
                    hedef["tur"] = baglam["tur"]
                if "red_turu" in baglam:
                    hedef["red_turu"] = baglam["red_turu"]
                if kayit.get("event") == "session_update":
                    upd = kayit.get("data") or {}
                    if (upd.get("sessionUpdate") or upd.get("type")) == "agent_message_chunk":
                        icerik = upd.get("content") or {}
                        parca = icerik.get("text") if isinstance(icerik, dict) else upd.get("delta", "")
                        if parca:
                            hedef["yanit_metni"] += parca

        def _izin_al(istek_bilgisi: Dict[str, Any]) -> str:
            izin_id = f"perm-{uuid.uuid4().hex[:8]}"
            bekleyen = BekleyenIzin(izin_id=izin_id, oturum_id=oturum_id, istek=istek_bilgisi)
            with self._lock:
                self._izinler[izin_id] = bekleyen
            # Kullanıcı karar verene kadar (en fazla 10 dk) bekle
            karar_geldi = bekleyen.event.wait(timeout=600)
            with self._lock:
                self._izinler.pop(izin_id, None)
            return bekleyen.karar if karar_geldi else "deny"

        def _calistir_arka_plan() -> None:
            ork = ZincirOrkestrator(
                config_path=self.config_path,
                arac_adi=arac,
                otomatik_onay=otomatik_onay,
                max_red_turu=max_red,
                izin_callback=_izin_al,
                olay_callback=_olay_al,
                runs_dizini=self.runs_dizini,
                ek_env=self.ek_env,
            )
            try:
                ozet = ork.calistir(istek, oturum_id=oturum_id)
            except Exception as exc:  # Koşu "calisiyor"da takılı kalıp yeni koşuları kilitlemesin
                ozet = {"durum": "hata", "mesaj": f"Zincir beklenmedik hatayla durdu: {exc}"}
            with self._lock:
                hedef = self._kosular.get(oturum_id)
                if hedef:
                    hedef["durum"] = ozet.get("durum", "hata")
                    hedef["mesaj"] = ozet.get("mesaj", "")
                    hedef["red_turu"] = ozet.get("red_turu", hedef["red_turu"])
                    hedef["ozet"] = ozet

        t = threading.Thread(target=_calistir_arka_plan, daemon=True)
        t.start()
        return {"oturum_id": oturum_id, "durum": "calisiyor", "arac": arac}

    def izin_karari_isle(self, izin_id: str, karar: str) -> bool:
        if karar not in ("allow", "deny"):
            raise ValueError("karar 'allow' veya 'deny' olmalıdır.")
        with self._lock:
            bekleyen = self._izinler.get(izin_id)
            if not bekleyen:
                return False
            bekleyen.karar = karar
            bekleyen.event.set()
            return True

    def kosu_durumu(self, oturum_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            aktif = self._kosular.get(oturum_id)
            if aktif:
                bekleyen_izinler = [
                    {
                        "izin_id": b.izin_id,
                        "oturum_id": b.oturum_id,
                        "olusturma_zamani": b.olusturma_zamani,
                        "istek": b.istek,
                    }
                    for b in self._izinler.values()
                    if b.oturum_id == oturum_id
                ]
                return {**aktif, "bekleyen_izinler": bekleyen_izinler}

        run_dir = self.runs_dizini / oturum_id
        ozet_yol = run_dir / "ozet.json"
        if not ozet_yol.exists():
            return None
        ozet = json.loads(ozet_yol.read_text(encoding="utf-8"))
        log_yol = run_dir / "session.jsonl"
        olaylar = []
        if log_yol.exists():
            for satir in log_yol.read_text(encoding="utf-8").splitlines():
                if satir.strip():
                    try:
                        olaylar.append(json.loads(satir))
                    except json.JSONDecodeError:
                        continue
        return {
            "oturum_id": oturum_id,
            "durum": ozet.get("durum", "tamamlandi"),
            "mesaj": ozet.get("mesaj", ""),
            "arac": ozet.get("arac", ""),
            "aktif_ajan": "cekirdek",
            "tur": ozet.get("toplam_adim", 0),
            "red_turu": ozet.get("red_turu", 0),
            "max_red_turu": ozet.get("max_red_turu", 2),
            "olaylar": olaylar,
            "yanit_metni": "",
            "ozet": ozet,
            "bekleyen_izinler": [],
        }

    def gecmis_kosular(self) -> List[Dict[str, Any]]:
        sonuc: Dict[str, Dict[str, Any]] = {}
        if self.runs_dizini.exists():
            for alt in sorted(self.runs_dizini.iterdir(), reverse=True):
                if not alt.is_dir():
                    continue
                ozet_yol = alt / "ozet.json"
                if ozet_yol.exists():
                    try:
                        ozet = json.loads(ozet_yol.read_text(encoding="utf-8"))
                        sonuc[alt.name] = {
                            "oturum_id": alt.name,
                            "durum": ozet.get("durum"),
                            "arac": ozet.get("arac"),
                            "red_turu": ozet.get("red_turu", 0),
                            "baslangic_zamani": ozet.get("baslangic_zamani"),
                            "mesaj": ozet.get("mesaj", ""),
                        }
                    except json.JSONDecodeError:
                        continue
        with self._lock:
            for oid, veri in self._kosular.items():
                sonuc[oid] = {
                    "oturum_id": oid,
                    "durum": veri.get("durum"),
                    "arac": veri.get("arac"),
                    "red_turu": veri.get("red_turu", 0),
                    "baslangic_zamani": veri.get("baslangic_zamani"),
                    "mesaj": veri.get("mesaj", ""),
                }
        return sorted(sonuc.values(), key=lambda x: str(x.get("baslangic_zamani") or ""), reverse=True)[:30]


HTML_SAYFASI = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>PrimeBee — Çok Ajanlı Dijital Pazarlama Orkestrasyon Paneli</title>
  <style>
    :root {
      --bg: #0b1120;
      --surface: #111827;
      --surface-soft: #1e293b;
      --header-bg: #0f172a;
      --text: #f8fafc;
      --muted: #cbd5e1;
      --subtle: #94a3b8;
      --border: #263349;
      --border-strong: #334155;
      --accent: #f59e0b;
      --accent-bright: #f59e0b;
      --accent-soft: rgba(245, 158, 11, 0.16);
      --ok: #10b981;
      --ok-soft: rgba(16, 185, 129, 0.16);
      --err: #ef4444;
      --err-soft: rgba(239, 68, 68, 0.16);
      --info: #38bdf8;
      --info-soft: rgba(56, 189, 248, 0.14);
      --shadow: 0 4px 18px rgba(0, 0, 0, 0.35);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    header {
      background: linear-gradient(135deg, #090e1a 0%, #172033 100%);
      color: #f8fafc;
      padding: 18px 28px;
      border-bottom: 2px solid var(--accent-bright);
    }
    .header-inner {
      max-width: 1320px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      flex-wrap: wrap;
    }
    .brand { display: flex; align-items: center; gap: 12px; }
    .brand-icon {
      width: 40px; height: 40px; border-radius: 10px;
      background: var(--accent-bright); color: #0f172a;
      display: grid; place-items: center; font-weight: 800; font-size: 1.05rem;
      letter-spacing: -0.02em;
    }
    header h1 { margin: 0; font-size: 1.2rem; font-weight: 700; color: #ffffff; }
    header .subtitle { color: #94a3b8; font-size: 0.86rem; margin-top: 2px; }
    .header-pills { display: flex; gap: 8px; flex-wrap: wrap; }
    .pill {
      background: rgba(255, 255, 255, 0.06);
      border: 1px solid rgba(255, 255, 255, 0.14);
      color: #e2e8f0;
      padding: 5px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 500;
    }

    .intro-bar {
      background: #0f172a;
      border-bottom: 1px solid var(--border);
      padding: 12px 28px;
    }
    .intro-inner {
      max-width: 1320px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 14px;
      flex-wrap: wrap;
      font-size: 0.86rem;
      color: var(--subtle);
    }
    .intro-inner strong { color: var(--text); }

    main {
      max-width: 1320px;
      margin: 22px auto;
      padding: 0 24px 48px;
      display: grid;
      grid-template-columns: 390px 1fr;
      gap: 22px;
      align-items: start;
    }
    @media (max-width: 980px) { main { grid-template-columns: 1fr; } }

    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 20px;
      margin-bottom: 18px;
      box-shadow: var(--shadow);
    }
    .card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 14px;
      padding-bottom: 10px;
      border-bottom: 1px solid var(--border);
    }
    .card h2 {
      margin: 0;
      font-size: 1.02rem;
      font-weight: 700;
      color: var(--text);
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .num-badge {
      display: inline-grid; place-items: center;
      width: 24px; height: 24px; border-radius: 7px;
      background: var(--accent-bright); color: #0f172a;
      font-size: 0.78rem; font-weight: 800; flex-shrink: 0;
    }

    label {
      display: block;
      font-size: 0.8rem;
      font-weight: 600;
      color: var(--muted);
      margin: 10px 0 4px;
    }
    input, select, textarea {
      width: 100%;
      background: #0b1120;
      color: var(--text);
      border: 1px solid var(--border-strong);
      border-radius: 8px;
      padding: 8px 10px;
      font: inherit;
      font-size: 0.88rem;
      transition: border-color 0.15s, box-shadow 0.15s;
    }
    input:focus, select:focus, textarea:focus {
      outline: none;
      border-color: var(--accent-bright);
      box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.2);
      background: #0f172a;
    }
    textarea { min-height: 74px; resize: vertical; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }

    .tip-box {
      margin-top: 12px;
      padding: 10px 12px;
      border-radius: 10px;
      background: var(--info-soft);
      border: 1px solid rgba(56, 189, 248, 0.32);
      color: #bae6fd;
      font-size: 0.8rem;
      line-height: 1.45;
    }
    .tip-box code { color: #f8fafc; background: rgba(15, 23, 42, 0.65); padding: 1px 5px; border-radius: 4px; }
    .check-row {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-top: 12px;
      padding: 9px 10px;
      border-radius: 8px;
      background: var(--surface-soft);
      border: 1px solid var(--border);
    }
    .check-row input { width: auto; margin: 0; cursor: pointer; }
    .check-row label { margin: 0; font-weight: 500; color: var(--text); cursor: pointer; }

    button {
      background: var(--accent-bright);
      color: #0f172a;
      font-weight: 700;
      border: 0;
      border-radius: 9px;
      padding: 10px 16px;
      cursor: pointer;
      font-size: 0.9rem;
      transition: filter 0.15s, transform 0.05s, opacity 0.15s;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
    }
    button:hover:not(:disabled) { filter: brightness(1.08); }
    button:active:not(:disabled) { transform: translateY(1px); }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    button.sec {
      background: var(--surface-soft);
      color: var(--text);
      border: 1px solid var(--border-strong);
      font-weight: 600;
      padding: 8px 12px;
      font-size: 0.83rem;
    }
    button.ok { background: var(--ok); color: #052e16; }
    button.err { background: var(--err); color: #ffffff; }
    .btn-primary { width: 100%; padding: 12px 16px; font-size: 0.95rem; margin-top: 12px; }

    .spinner {
      width: 15px; height: 15px;
      border: 2px solid rgba(15, 23, 42, 0.25);
      border-top-color: #0f172a;
      border-radius: 50%;
      animation: spin 0.8s linear infinite;
      display: inline-block;
    }
    @keyframes spin { to { transform: rotate(360deg); } }

    .badge {
      display: inline-flex; align-items: center; gap: 5px;
      padding: 4px 10px; border-radius: 999px;
      font-size: 0.76rem; font-weight: 700;
      background: var(--surface-soft); color: var(--muted);
      border: 1px solid var(--border-strong);
      text-transform: uppercase; letter-spacing: 0.02em;
    }
    .badge.ok { background: var(--ok-soft); color: #6ee7b7; border-color: rgba(16, 185, 129, 0.35); }
    .badge.err { background: var(--err-soft); color: #fca5a5; border-color: rgba(239, 68, 68, 0.35); }
    .badge.warn { background: var(--accent-soft); color: #fcd34d; border-color: rgba(245, 158, 11, 0.4); }

    .pipeline {
      display: grid;
      grid-template-columns: 1fr auto 1fr auto 1fr;
      gap: 8px;
      align-items: center;
      margin-bottom: 14px;
    }
    @media (max-width: 700px) {
      .pipeline { grid-template-columns: 1fr; }
      .pipe-arrow { display: none; }
    }
    .pipe-arrow { color: var(--subtle); font-weight: 700; font-size: 1.15rem; text-align: center; }
    .step {
      border: 1.5px solid var(--border-strong);
      border-radius: 11px;
      padding: 12px;
      background: #0f172a;
      transition: all 0.2s;
    }
    .step-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 4px; }
    .step strong { font-size: 0.9rem; color: var(--text); }
    .step-desc { font-size: 0.77rem; color: var(--subtle); }
    .step-state { font-size: 0.72rem; font-weight: 700; padding: 2px 7px; border-radius: 999px; background: var(--surface-soft); color: var(--muted); }
    .step.active { border-color: var(--accent-bright); background: rgba(245, 158, 11, 0.1); box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.16); }
    .step.active .step-state { background: var(--accent-soft); color: #fcd34d; }
    .step.done { border-color: var(--ok); background: rgba(16, 185, 129, 0.1); }
    .step.done .step-state { background: var(--ok-soft); color: #6ee7b7; }
    .step.red { border-color: var(--err); background: rgba(239, 68, 68, 0.1); }
    .step.red .step-state { background: var(--err-soft); color: #fca5a5; }

    .meta-strip {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 8px;
      margin-bottom: 12px;
    }
    @media (max-width: 700px) { .meta-strip { grid-template-columns: 1fr 1fr; } }
    .meta-chip {
      background: #0f172a;
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 8px 10px;
    }
    .meta-chip span { display: block; font-size: 0.72rem; color: var(--subtle); }
    .meta-chip strong { font-size: 0.86rem; color: var(--text); word-break: break-all; }

    .status-banner {
      padding: 10px 13px;
      border-radius: 9px;
      background: #0f172a;
      border: 1px solid var(--border);
      font-size: 0.87rem;
      color: var(--muted);
    }
    .status-banner strong { color: var(--text); }
    .red-banner {
      margin-top: 10px;
      padding: 10px 13px;
      border-radius: 9px;
      background: rgba(239, 68, 68, 0.12);
      border: 1px solid rgba(239, 68, 68, 0.4);
      color: #fecaca;
      font-size: 0.83rem;
    }

    .card-perm { border-left: 4px solid var(--border-strong); }
    .card-perm.pending {
      border: 2px solid var(--accent-bright);
      background: rgba(245, 158, 11, 0.08);
      box-shadow: 0 0 0 4px rgba(245, 158, 11, 0.16);
    }
    .perm-empty { font-size: 0.85rem; color: var(--subtle); margin: 0; }
    .perm-item {
      background: #0f172a;
      border: 1px solid rgba(245, 158, 11, 0.45);
      border-radius: 10px;
      padding: 14px;
      margin-top: 8px;
    }
    .perm-item code { color: #fcd34d; }
    .perm-item pre {
      background: #020617;
      color: #e2e8f0;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px;
      overflow: auto;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 0.79rem;
      margin: 8px 0;
      max-height: 150px;
    }

    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 10px;
      margin-bottom: 14px;
    }
    @media (max-width: 700px) { .kpi-grid { grid-template-columns: 1fr 1fr; } }
    .kpi {
      background: #0f172a;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
    }
    .kpi span { display: block; font-size: 0.74rem; color: var(--subtle); }
    .kpi strong { font-size: 1.08rem; color: var(--text); }

    .table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 0.84rem; background: #0f172a; }
    th, td { border-bottom: 1px solid var(--border); padding: 9px 10px; text-align: left; }
    th { background: var(--surface-soft); color: var(--muted); font-weight: 700; font-size: 0.77rem; text-transform: uppercase; }
    tr:last-child td { border-bottom: 0; }

    .tabs { display: flex; gap: 6px; margin-top: 16px; border-bottom: 1px solid var(--border); padding-bottom: 8px; }
    .tab-btn {
      background: transparent;
      color: var(--subtle);
      border: 1px solid transparent;
      padding: 6px 12px;
      border-radius: 8px;
      font-size: 0.82rem;
      font-weight: 600;
    }
    .tab-btn:hover { color: var(--text); background: var(--surface-soft); }
    .tab-btn.active {
      background: var(--accent-bright);
      color: #0f172a;
    }
    .tab-panel { display: none; margin-top: 10px; }
    .tab-panel.active { display: block; }

    .log-box {
      background: #020617;
      color: #e2e8f0;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px;
      max-height: 270px;
      overflow: auto;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 0.79rem;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .event-list {
      max-height: 290px;
      overflow: auto;
      border: 1px solid var(--border);
      border-radius: 10px;
      background: #0b1120;
    }
    .ev-row {
      display: grid;
      grid-template-columns: 74px 118px 1fr;
      gap: 8px;
      padding: 7px 10px;
      border-bottom: 1px solid var(--border);
      font-size: 0.79rem;
      align-items: start;
    }
    .ev-row:last-child { border-bottom: 0; }
    .ev-time { color: var(--subtle); font-family: ui-monospace, Consolas, monospace; font-size: 0.74rem; }
    .ev-tag {
      font-weight: 700; font-size: 0.72rem;
      padding: 2px 6px; border-radius: 6px;
      background: var(--surface-soft); color: var(--muted);
      text-align: center;
    }
    .ev-tag.tool { background: var(--info-soft); color: #7dd3fc; }
    .ev-tag.perm { background: var(--accent-soft); color: #fcd34d; }
    .ev-tag.ok { background: var(--ok-soft); color: #6ee7b7; }
    .ev-tag.err { background: var(--err-soft); color: #fca5a5; }
    .ev-msg { color: var(--text); word-break: break-word; }

    .run-list { max-height: 320px; overflow: auto; }
    .run-item {
      padding: 10px 12px;
      border: 1px solid var(--border);
      border-radius: 10px;
      margin-bottom: 8px;
      cursor: pointer;
      background: #0f172a;
      transition: border-color 0.15s, background 0.15s;
    }
    .run-item:hover { border-color: var(--info); background: var(--surface-soft); }
    .run-item.selected { border-color: var(--accent-bright); background: rgba(245, 158, 11, 0.1); box-shadow: 0 0 0 2px rgba(245, 158, 11, 0.18); }
    .run-meta { font-size: 0.76rem; color: var(--subtle); margin-top: 4px; display: flex; justify-content: space-between; gap: 6px; }
    .toast {
      margin-top: 8px; padding: 8px 10px; border-radius: 8px;
      font-size: 0.8rem; font-weight: 600; display: none;
    }
    .toast.ok { display: block; background: var(--ok-soft); color: #6ee7b7; }
    .toast.err { display: block; background: var(--err-soft); color: #fca5a5; }
  </style>
</head>
<body>
  <header>
    <div class="header-inner">
      <div class="brand">
        <div class="brand-icon">PB</div>
        <div>
          <h1>PrimeBee — Çok Ajanlı Dijital Pazarlama Programı</h1>
          <div class="subtitle">Zed ACP v1 Orkestrasyon Paneli · Grup G</div>
        </div>
      </div>
      <div class="header-pills">
        <span class="pill">Ajan 1: Google Trends</span>
        <span class="pill">Ajan 2: NLP &amp; CPA Analiz</span>
        <span class="pill">Ajan 3: Denetim &amp; Onay</span>
      </div>
    </div>
  </header>

  <div class="intro-bar">
    <div class="intro-inner">
      <div>
        <strong>Nasıl çalışır?</strong> Soldan bir <strong>Zed ACP aracı</strong> seçip <strong>Zinciri Başlat</strong>'a <strong>1 kez</strong> basın. Ajanlar sırayla web verisi toplar, kampanya önerisi üretir ve CPA maliyet tavanını denetler; tavan aşılırsa iş otomatik geri gönderilir.
      </div>
      <div><em>İpucu: Önceki gerçek koşuları görmek için soldaki <strong>Geçmiş Koşular</strong> listesine tıklayın.</em></div>
    </div>
  </div>

  <main>
    <section>
      <div class="card">
        <div class="card-head">
          <h2><span class="num-badge">1</span> İş Girişi ve Zed ACP Araç Seçimi</h2>
        </div>

        <label for="arac">Zed ACP Aracı (config.json)</label>
        <div style="display:flex;gap:8px;">
          <select id="arac"></select>
          <button type="button" class="sec" onclick="ayariKaydet()">Kaydet</button>
        </div>
        <div id="ayar_mesaj" class="toast"></div>

        <label for="gorev">Görev Tanımı</label>
        <textarea id="gorev">Moda kategorisi için güncel rakip/trend verilerini topla, maksimum 80 TL CPA hedefiyle yeni kampanya önerileri oluştur ve denetle.</textarea>

        <div class="row">
          <div>
            <label for="kategori">Kategori</label>
            <select id="kategori">
              <option>Moda</option><option>Elektronik</option><option>Kozmetik</option><option>Ev-Yasam</option><option>Spor</option>
            </select>
          </div>
          <div>
            <label for="bolge">Hedef Bölge</label>
            <select id="bolge">
              <option>TR-Marmara</option><option>TR-Ege</option><option>TR-Ic-Anadolu</option><option>TR-Akdeniz</option><option>TR-Genel</option>
            </select>
          </div>
        </div>

        <div class="row">
          <div>
            <label for="butce">Toplam Bütçe (TL)</label>
            <input id="butce" type="number" value="10000" step="100" />
          </div>
          <div>
            <label for="cpa">Hedef CPA Tavanı (TL)</label>
            <input id="cpa" type="number" value="80" step="5" />
          </div>
        </div>

        <div class="row">
          <div>
            <label for="kampanya">Kampanya Sayısı</label>
            <input id="kampanya" type="number" value="3" min="1" max="5" />
          </div>
          <div>
            <label for="max_red">Üst Red Sınırı (Tur)</label>
            <input id="max_red" type="number" value="2" min="0" max="5" />
          </div>
        </div>

        <div class="tip-box">
          <strong>Demo ipucu:</strong> <code>Kampanya Sayısı = 3</code> ve <code>CPA = 80 TL</code> iken Ajan 3 Google Ads'i (123.46 TL) reddedip <strong>geri gönderme döngüsünü</strong> canlı gösterir. Doğrudan onay için <code>2</code> seçin; hızlı test için <code>mock</code> aracını kullanabilirsiniz.
        </div>

        <div class="check-row">
          <input id="oto_onay" type="checkbox" />
          <label for="oto_onay">İzinleri otomatik onayla (işaretsizse ekrandan sorar)</label>
        </div>

        <button id="baslat_btn" type="button" class="btn-primary" onclick="kosuBaslat()">Zinciri Başlat</button>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>Geçmiş Koşular (runs/)</h2>
          <button type="button" class="sec" onclick="gecmisiYukle()">Yenile</button>
        </div>
        <div id="gecmis_liste" class="run-list" style="color:var(--subtle);font-size:0.84rem;">Yükleniyor...</div>
      </div>
    </section>

    <section>
      <div class="card">
        <div class="card-head">
          <h2><span class="num-badge">2</span> Canlı İlerleme</h2>
          <span id="durum_rozet" class="badge">Hazır</span>
        </div>

        <div class="pipeline">
          <div id="st_ajan1" class="step">
            <div class="step-top"><strong>Ajan 1</strong><span id="st_lbl_ajan1" class="step-state">Bekliyor</span></div>
            <div class="step-desc">Playwright ile Google Trends verisi toplar</div>
          </div>
          <div class="pipe-arrow">→</div>
          <div id="st_ajan2" class="step">
            <div class="step-top"><strong>Ajan 2</strong><span id="st_lbl_ajan2" class="step-state">Bekliyor</span></div>
            <div class="step-desc">Sentetik veri + NLP metin &amp; CPA hesaplar</div>
          </div>
          <div class="pipe-arrow">→</div>
          <div id="st_ajan3" class="step">
            <div class="step-top"><strong>Ajan 3</strong><span id="st_lbl_ajan3" class="step-state">Bekliyor</span></div>
            <div class="step-desc">CPA tavanını denetler, onay/red verir</div>
          </div>
        </div>

        <div class="meta-strip">
          <div class="meta-chip"><span>Oturum</span><strong id="oid_lbl">-</strong></div>
          <div class="meta-chip"><span>ACP Aracı</span><strong id="arac_lbl">-</strong></div>
          <div class="meta-chip"><span>Adım / Tur</span><strong id="tur_lbl">0</strong></div>
          <div class="meta-chip"><span>Geri Gönderme</span><strong id="red_lbl">0/2</strong></div>
        </div>

        <div id="mesaj_lbl" class="status-banner">Hazır — sol taraftan araç seçip <strong>Zinciri Başlat</strong>'a basın veya geçmiş bir koşuyu inceleyin.</div>
        <div id="red_gecmis_alani"></div>
      </div>

      <div id="izin_karti" class="card card-perm">
        <div class="card-head">
          <h2><span class="num-badge">3</span> İzin Onay İsteği</h2>
          <span id="izin_rozet" class="badge">Bekleyen Yok</span>
        </div>
        <div id="izin_alani">
          <p class="perm-empty">Şu an bekleyen izin isteği yok. Bir ajan bilgisayar aracı (Python betiği / dosya yazma) çalıştırmak istediğinde burada <strong>Onayla / Reddet</strong> butonları otomatik açılır.</p>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2><span class="num-badge">4</span> Sonuç ve Birleşik Oturum Kaydı</h2>
        </div>
        <div id="sonuc_alani" style="font-size:0.88rem;color:var(--subtle);">Koşu tamamlandığında (veya geçmiş bir koşu seçildiğinde) onaylanan kampanya tablosu ve maliyet özeti burada görünür.</div>

        <div class="tabs">
          <button id="tab_btn_ozet" type="button" class="tab-btn active" onclick="sekmeAc('ozet')">Olay Özeti (session.jsonl)</button>
          <button id="tab_btn_yanit" type="button" class="tab-btn" onclick="sekmeAc('yanit')">Ajan Yanıt Akışı</button>
          <button id="tab_btn_ham" type="button" class="tab-btn" onclick="sekmeAc('ham')">Ham JSONL Kaydı</button>
        </div>

        <div id="tab_ozet" class="tab-panel active">
          <div id="olay_ozet_alani" class="event-list">
            <div class="ev-row"><span class="ev-time">--:--:--</span><span class="ev-tag">hazır</span><span class="ev-msg">Henüz olay kaydı yok.</span></div>
          </div>
        </div>
        <div id="tab_yanit" class="tab-panel">
          <div id="yanit_akisi" class="log-box">-</div>
        </div>
        <div id="tab_ham" class="tab-panel">
          <div id="log_alani" class="log-box">-</div>
        </div>
      </div>
    </section>
  </main>

  <script>
    let aktifOturumId = null;
    let pollTimer = null;
    let kosuAktif = false;

    function sekmeAc(ad) {
      ['ozet', 'yanit', 'ham'].forEach(k => {
        document.getElementById('tab_' + k).classList.toggle('active', k === ad);
        document.getElementById('tab_btn_' + k).classList.toggle('active', k === ad);
      });
    }

    function butonDurumu(calisiyor, metin) {
      kosuAktif = calisiyor;
      const btn = document.getElementById('baslat_btn');
      btn.disabled = calisiyor;
      btn.innerHTML = calisiyor
        ? `<span class="spinner"></span> ${escapeHtml(metin || 'Çalışıyor — lütfen bekleyin...')}`
        : 'Zinciri Başlat';
    }

    function ayarMesajGoster(metin, ok) {
      const el = document.getElementById('ayar_mesaj');
      el.textContent = metin;
      el.className = 'toast ' + (ok ? 'ok' : 'err');
      setTimeout(() => { el.className = 'toast'; }, 3500);
    }

    async function configYukle() {
      const r = await fetch('/api/config');
      const cfg = await r.json();
      const sel = document.getElementById('arac');
      sel.innerHTML = '';
      for (const [k, v] of Object.entries(cfg.araclar || {})) {
        const opt = document.createElement('option');
        opt.value = k;
        opt.textContent = `${k} — ${v.tanim || v.komut}`;
        if (k === cfg.aktif_arac) opt.selected = true;
        sel.appendChild(opt);
      }
      if (cfg.max_red_turu !== undefined) {
        document.getElementById('max_red').value = cfg.max_red_turu;
      }
    }

    async function ayariKaydet() {
      const arac = document.getElementById('arac').value;
      const maxRed = Number(document.getElementById('max_red').value);
      const r = await fetch('/api/config', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ aktif_arac: arac, max_red_turu: maxRed })
      });
      const res = await r.json();
      ayarMesajGoster(res.ok ? `Varsayılan araç kaydedildi: ${arac}` : (res.error || 'Kayıt hatası'), !!res.ok);
    }

    async function kosuBaslat() {
      if (kosuAktif) return;
      const arac = document.getElementById('arac').value;
      butonDurumu(true, arac === 'mock' ? 'Başlatılıyor...' : `${arac} başlatılıyor (15-20 sn sürebilir)...`);
      try {
        const payload = {
          arac_adi: arac,
          gorev_metni: document.getElementById('gorev').value,
          kategori: document.getElementById('kategori').value,
          hedef_bolge: document.getElementById('bolge').value,
          toplam_butce: Number(document.getElementById('butce').value),
          hedef_cpa_max: Number(document.getElementById('cpa').value),
          kampanya_sayisi: Number(document.getElementById('kampanya').value),
          max_red_turu: Number(document.getElementById('max_red').value),
          otomatik_onay: document.getElementById('oto_onay').checked
        };
        const r = await fetch('/api/run', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload)
        });
        const data = await r.json();
        if (!r.ok) {
          butonDurumu(false);
          ayarMesajGoster(data.error || 'Başlatılamadı', false);
          return;
        }
        aktifOturumId = data.oturum_id;
        if (pollTimer) clearInterval(pollTimer);
        await durumuGuncelle();
        pollTimer = setInterval(durumuGuncelle, 600);
        gecmisiYukle();
      } catch (err) {
        butonDurumu(false);
        ayarMesajGoster('Sunucuya bağlanılamadı: ' + err, false);
      }
    }

    async function izinYanitla(izinId, karar) {
      await fetch('/api/permission', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ izin_id: izinId, karar })
      });
      await durumuGuncelle();
    }

    function escapeHtml(s) {
      return String(s ?? '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
    }

    function olayEtiketi(ev) {
      if (ev.includes('permission')) return { cls: 'perm', ad: 'izin' };
      if (ev.includes('geri_gonderme') || ev.includes('hata') || ev.includes('sinir')) return { cls: 'err', ad: ev };
      if (ev.includes('tamamlandi') || ev === 'session_completed') return { cls: 'ok', ad: ev };
      if (ev === 'session_update' || ev === 'process_started') return { cls: 'tool', ad: ev };
      return { cls: '', ad: ev };
    }

    function olayOzeti(o) {
      const d = o.data || {};
      if (o.event === 'zincir_basladi') return `Görev başladı (${d.kategori || '-'} · CPA <= ${d.hedef_cpa_max ?? '-'} TL · ${d.kampanya_sayisi ?? '-'} kampanya)`;
      if (o.event === 'ajan_basladi') return `${d.ajan || 'ajan'} başlatıldı → ${d.hedef_dosya || ''}`;
      if (o.event === 'process_started') return `ACP alt süreci başlatıldı: ${(d.komut || []).join(' ')}`;
      if (o.event === 'initialize_response') return `ACP bağlantısı kuruldu (protokol v${d.protocolVersion ?? 1})`;
      if (o.event === 'permission_requested') return `İzin istendi: ${d.tool || d.title || '-'} (${d.kind || '-'})`;
      if (o.event === 'permission_decision') return `İzin kararı: ${d.decision === 'allow' ? 'ONAYLANDI' : 'REDDEDİLDİ'} (${d.tool || '-'})`;
      if (o.event === 'geri_gonderme') return `Geri gönderme: ${d.gonderen || '-'} → ${d.hedef || '-'} | ${d.gerekce || ''}`;
      if (o.event === 'zincir_tamamlandi') return `Zincir tamamlandı: durum=${d.durum || '-'} (red=${d.red_turu ?? 0})`;
      if (o.event === 'session_update') {
        const su = d.sessionUpdate || d.type || '';
        if (su === 'tool_call') return `Araç çağrısı: ${d.title || d.toolCallId || 'komut'}`;
        if (su === 'tool_call_update') return `Araç güncelleme: ${d.status || d.title || '-'}`;
        if (su === 'agent_message_chunk') return (d.content && d.content.text) ? d.content.text.slice(0, 140) : 'Ajan yanıtı';
      }
      return JSON.stringify(d).slice(0, 140);
    }

    async function durumuGuncelle() {
      if (!aktifOturumId) return;
      const r = await fetch(`/api/runs/${encodeURIComponent(aktifOturumId)}`);
      if (!r.ok) return;
      const d = await r.json();

      document.getElementById('oid_lbl').textContent = d.oturum_id;
      document.getElementById('arac_lbl').textContent = d.arac || '-';
      document.getElementById('tur_lbl').textContent = d.tur ?? 0;
      document.getElementById('red_lbl').textContent = `${d.red_turu ?? 0}/${d.max_red_turu ?? 2}`;
      document.getElementById('mesaj_lbl').textContent = d.mesaj || 'İşlem sürüyor...';

      const rozet = document.getElementById('durum_rozet');
      const durumMetni = { onay: 'Onaylandı', calisiyor: 'Çalışıyor', ust_sinir_asildi: 'Üst Sınır Aşıldı', izin_reddedildi: 'İzin Reddedildi', hata: 'Hata' }[d.durum] || d.durum;
      rozet.textContent = durumMetni;
      rozet.className = 'badge ' + (d.durum === 'onay' ? 'ok' : (d.durum === 'calisiyor' ? 'warn' : 'err'));

      ['ajan1', 'ajan2', 'ajan3'].forEach(a => {
        const el = document.getElementById('st_' + a);
        const lbl = document.getElementById('st_lbl_' + a);
        if (d.aktif_ajan === a && d.durum === 'calisiyor') {
          el.className = 'step active';
          lbl.textContent = 'Çalışıyor...';
        } else {
          el.className = 'step';
          lbl.textContent = 'Bekliyor';
        }
      });
      if (d.ozet && d.ozet.adimlar) {
        for (const ad of d.ozet.adimlar) {
          const el = document.getElementById('st_' + ad.ajan);
          const lbl = document.getElementById('st_lbl_' + ad.ajan);
          if (el) {
            el.className = 'step ' + (ad.durum === 'onay' ? 'done' : 'red');
            lbl.textContent = ad.durum === 'onay' ? 'Tamamlandı' : 'Reddedildi';
          }
        }
      }

      // Geri gönderme geçmişi
      const redDiv = document.getElementById('red_gecmis_alani');
      const redler = (d.ozet && d.ozet.red_gecmisi) || [];
      if (redler.length > 0) {
        redDiv.innerHTML = redler.map((rg, idx) => `
          <div class="red-banner">
            <strong>Geri Gönderme #${idx + 1} (${escapeHtml(rg.zarf?.gonderen_ajan)} → ${escapeHtml(rg.zarf?.hedef_ajan)}):</strong>
            ${escapeHtml(rg.zarf?.gerekce || '')}
            ${rg.haric_kanallar && rg.haric_kanallar.length ? `<br/><em>Hariç tutulan kanal: ${escapeHtml(rg.haric_kanallar.join(', '))}</em>` : ''}
          </div>
        `).join('');
      } else {
        redDiv.innerHTML = '';
      }

      // 3. İzin onay ekranı
      const izinKarti = document.getElementById('izin_karti');
      const izinRozet = document.getElementById('izin_rozet');
      const izinDiv = document.getElementById('izin_alani');
      const bekleyen = d.bekleyen_izinler || [];
      if (bekleyen.length > 0) {
        izinKarti.className = 'card card-perm pending';
        izinRozet.className = 'badge warn';
        izinRozet.textContent = `${bekleyen.length} İzin Bekliyor`;
        izinDiv.innerHTML = bekleyen.map(b => `
          <div class="perm-item">
            <div><strong>${escapeHtml((b.istek.baglam?.aktif_ajan || 'ajan').toUpperCase())}</strong> bir araç çalıştırmak istiyor: <code>${escapeHtml(b.istek.tool)}</code> (${escapeHtml(b.istek.kind || '-')})</div>
            <pre>${escapeHtml(JSON.stringify(b.istek.params || {}, null, 2))}</pre>
            <div style="display:flex;gap:10px;margin-top:8px;">
              <button type="button" class="ok" onclick="izinYanitla('${b.izin_id}', 'allow')">Onayla</button>
              <button type="button" class="err" onclick="izinYanitla('${b.izin_id}', 'deny')">Reddet</button>
            </div>
          </div>
        `).join('');
      } else {
        izinKarti.className = 'card card-perm';
        izinRozet.className = 'badge';
        izinRozet.textContent = 'Bekleyen Yok';
        izinDiv.innerHTML = '<p class="perm-empty">Şu an bekleyen izin isteği yok. Bir ajan bilgisayar aracı çalıştırmak istediğinde burada <strong>Onayla / Reddet</strong> butonları otomatik açılır.</p>';
      }

      // Yanıt akışı ve olay izleri
      document.getElementById('yanit_akisi').textContent = d.yanit_metni || 'Bu koşu için metin yanıtı kaydedilmedi (geçmiş koşu özetleri Olay Özeti sekmesinde görülebilir).';

      const onemliOlaylar = (d.olaylar || []).filter(o => {
        if (o.event === 'session_update') {
          const su = (o.data || {}).sessionUpdate || (o.data || {}).type || '';
          return su === 'tool_call' || su === 'tool_call_update';
        }
        return true;
      });
      const ozetDiv = document.getElementById('olay_ozet_alani');
      if (onemliOlaylar.length > 0) {
        ozetDiv.innerHTML = onemliOlaylar.map(o => {
          const saat = String(o.timestamp || '').slice(11, 19) || '--:--:--';
          const et = olayEtiketi(o.event || '');
          const aj = (o.baglam && o.baglam.aktif_ajan) ? `[${o.baglam.aktif_ajan}] ` : '';
          return `<div class="ev-row">
            <span class="ev-time">${escapeHtml(saat)}</span>
            <span class="ev-tag ${et.cls}">${escapeHtml(et.ad)}</span>
            <span class="ev-msg">${escapeHtml(aj + olayOzeti(o))}</span>
          </div>`;
        }).join('');
      } else {
        ozetDiv.innerHTML = '<div class="ev-row"><span class="ev-time">--:--:--</span><span class="ev-tag">bilgi</span><span class="ev-msg">Olay bekleniyor...</span></div>';
      }

      const logSatirlari = (d.olaylar || []).map(o => {
        const b = o.baglam || {};
        return `[${o.timestamp}] [${b.aktif_ajan || '-'} T${b.tur ?? 0} R${b.red_turu ?? 0}] ${o.event}: ${JSON.stringify(o.data)}`;
      });
      document.getElementById('log_alani').textContent = logSatirlari.join('\\n') || '-';

      // 4. Sonuç tablosu ve KPI özeti
      const sonucDiv = document.getElementById('sonuc_alani');
      if (d.ozet && d.ozet.son_cikti) {
        const sc = d.ozet.son_cikti;
        if (sc.durum === 'onay' && sc.nihai_rapor) {
          const kamp = sc.nihai_rapor.onaylanan_kampanyalar || [];
          const topButce = kamp.reduce((a, k) => a + Number(k.planlanan_harcama_tl || 0), 0);
          const ortCpa = kamp.length ? (kamp.reduce((a, k) => a + Number(k.simule_cpa_tl || 0), 0) / kamp.length) : 0;
          sonucDiv.innerHTML = `
            <div class="kpi-grid">
              <div class="kpi"><span>Nihai Durum</span><strong style="color:var(--ok);">ONAYLANDI</strong></div>
              <div class="kpi"><span>Onaylanan Kampanya</span><strong>${kamp.length} adet</strong></div>
              <div class="kpi"><span>Geri Gönderme Turu</span><strong>${d.ozet.red_turu ?? 0} / ${d.ozet.max_red_turu ?? 2}</strong></div>
              <div class="kpi"><span>Ortalama Simüle CPA</span><strong>${ortCpa.toFixed(2)} TL</strong></div>
            </div>
            <div class="table-wrap">
              <table>
                <thead><tr><th>Kod</th><th>Kanal</th><th>Üretilen Reklam Başlığı</th><th>Benzerlik</th><th>Planlanan Bütçe</th><th>Simüle CPA</th><th>Tavan</th></tr></thead>
                <tbody>
                  ${kamp.map(k => `<tr>
                    <td><strong>${escapeHtml(k.kampanya_kodu)}</strong></td>
                    <td>${escapeHtml(k.kanal)}</td>
                    <td>${escapeHtml(k.uretilmis_baslik)}</td>
                    <td>${escapeHtml(k.benzerlik_skoru)}</td>
                    <td>${Number(k.planlanan_harcama_tl || 0).toFixed(2)} TL</td>
                    <td><strong style="color:var(--ok);">${escapeHtml(k.simule_cpa_tl)} TL</strong></td>
                    <td>${escapeHtml(k.hedef_cpa_max)} TL</td>
                  </tr>`).join('')}
                </tbody>
              </table>
            </div>
            <div style="font-size:0.78rem;color:var(--subtle);margin-top:8px;">Toplam planlanan harcama: <strong>${topButce.toFixed(2)} TL</strong> · Tüm kampanyalar CPA tavanının altında onaylandı.</div>`;
        } else {
          sonucDiv.innerHTML = `
            <div class="badge err" style="margin-bottom:8px;">${escapeHtml(durumMetni)}</div>
            <p style="margin:6px 0 10px;">${escapeHtml(d.mesaj)}</p>
            <pre class="log-box">${escapeHtml(JSON.stringify(sc, null, 2))}</pre>`;
        }
      } else if (d.durum === 'calisiyor') {
        sonucDiv.innerHTML = '<div style="color:var(--muted);">Ajan zinciri çalışıyor; tamamlandığında kampanya raporu burada görüntülenecek...</div>';
      }

      if (d.durum !== 'calisiyor') {
        if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
        if (kosuAktif) butonDurumu(false);
        gecmisiYukle();
      }
    }

    async function gecmisiYukle() {
      const r = await fetch('/api/runs');
      const liste = await r.json();
      const div = document.getElementById('gecmis_liste');
      if (!liste.length) { div.textContent = 'Henüz kayıtlı koşu yok.'; return; }
      div.innerHTML = liste.map(item => `
        <div class="run-item ${item.oturum_id === aktifOturumId ? 'selected' : ''}" onclick="oturumSec('${item.oturum_id}')">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
            <strong style="font-size:0.83rem;">${escapeHtml(item.oturum_id)}</strong>
            <span class="badge ${item.durum === 'onay' ? 'ok' : (item.durum === 'calisiyor' ? 'warn' : 'err')}">${escapeHtml(item.durum || '-')}</span>
          </div>
          <div class="run-meta">
            <span>Araç: <strong>${escapeHtml(item.arac || '-')}</strong></span>
            <span>Red turu: <strong>${item.red_turu ?? 0}</strong></span>
          </div>
        </div>
      `).join('');
    }

    function oturumSec(oid) {
      // Koşu sürerken başka oturuma geçmek takibi durdurup butonu yeniden açıyordu (çift başlatma).
      if (kosuAktif) {
        ayarMesajGoster('Koşu sürerken geçmiş koşular açılamaz; zincirin bitmesini bekleyin.', false);
        return;
      }
      if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
      aktifOturumId = oid;
      gecmisiYukle();
      durumuGuncelle();
    }

    configYukle();
    gecmisiYukle();
  </script>
</body>
</html>
"""


def sunucu_olustur(
    config_path: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    runs_dizini: Optional[Path] = None,
    ek_env: Optional[Dict[str, str]] = None,
) -> ThreadingHTTPServer:
    yonetici = ArayuzYoneticisi(config_path=config_path, runs_dizini=runs_dizini, ek_env=ek_env)

    class PrimeBeeHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _json_gonder(self, kod: int, veri: Any) -> None:
            govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)

        def _govde_oku(self) -> Dict[str, Any]:
            uzunluk = int(self.headers.get("Content-Length", "0"))
            if uzunluk <= 0:
                return {}
            ham = self.rfile.read(uzunluk).decode("utf-8")
            return json.loads(ham) if ham.strip() else {}

        def do_GET(self) -> None:
            yol = urlparse(self.path).path
            if yol in ("/", "/index.html"):
                govde = HTML_SAYFASI.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(govde)))
                self.end_headers()
                self.wfile.write(govde)
                return
            if yol == "/api/config":
                self._json_gonder(HTTPStatus.OK, yonetici.config_oku())
                return
            if yol == "/api/runs":
                self._json_gonder(HTTPStatus.OK, yonetici.gecmis_kosular())
                return
            if yol.startswith("/api/runs/"):
                oid = yol.split("/api/runs/", 1)[1].strip("/")
                veri = yonetici.kosu_durumu(oid)
                if veri is None:
                    self._json_gonder(HTTPStatus.NOT_FOUND, {"error": "Oturum bulunamadı."})
                else:
                    self._json_gonder(HTTPStatus.OK, veri)
                return
            self._json_gonder(HTTPStatus.NOT_FOUND, {"error": "Bilinmeyen uç nokta."})

        def do_POST(self) -> None:
            yol = urlparse(self.path).path
            try:
                veri = self._govde_oku()
            except json.JSONDecodeError as exc:
                self._json_gonder(HTTPStatus.BAD_REQUEST, {"error": f"Geçersiz JSON: {exc}"})
                return

            try:
                if yol == "/api/config":
                    yeni_arac = str(veri.get("aktif_arac", "")).strip()
                    cfg = yonetici.aktif_arac_guncelle(yeni_arac, veri.get("max_red_turu"))
                    self._json_gonder(HTTPStatus.OK, {"ok": True, "config": cfg})
                    return
                if yol == "/api/run":
                    sonuc = yonetici.kosu_baslat(veri)
                    self._json_gonder(HTTPStatus.ACCEPTED, sonuc)
                    return
                if yol == "/api/permission":
                    izin_id = str(veri.get("izin_id", "")).strip()
                    karar = str(veri.get("karar", "")).strip()
                    bulundu = yonetici.izin_karari_isle(izin_id, karar)
                    if not bulundu:
                        self._json_gonder(HTTPStatus.NOT_FOUND, {"error": "Bekleyen izin isteği bulunamadı."})
                    else:
                        self._json_gonder(HTTPStatus.OK, {"ok": True, "izin_id": izin_id, "karar": karar})
                    return
            except ValueError as exc:
                self._json_gonder(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except Exception as exc:
                self._json_gonder(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return

            self._json_gonder(HTTPStatus.NOT_FOUND, {"error": "Bilinmeyen uç nokta."})

    sunucu = ThreadingHTTPServer((host, port), PrimeBeeHandler)
    sunucu.yonetici = yonetici  # type: ignore[attr-defined]
    return sunucu


def main() -> int:
    parser = argparse.ArgumentParser(description="PrimeBee Çekirdek — 4 Bileşenli Web Arayüzü")
    parser.add_argument("--config", type=Path, default=Path("config.json"), help="Ayar dosyası yolu")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Dinlenecek adres")
    parser.add_argument("--port", type=int, default=8765, help="Dinlenecek port")
    args = parser.parse_args()

    sunucu = sunucu_olustur(config_path=args.config, host=args.host, port=args.port)
    _guvenli_yazdir(f"[PrimeBee Arayüz] Sunucu çalışıyor: http://{args.host}:{args.port}")
    _guvenli_yazdir("[PrimeBee Arayüz] Durdurmak için Ctrl+C basın.")
    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        _guvenli_yazdir("\n[PrimeBee Arayüz] Sunucu kapatıldı.")
    finally:
        sunucu.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
