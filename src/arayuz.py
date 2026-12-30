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
import re
import secrets
import sys
import threading
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cekirdek import _guvenli_yazdir, utc_now  # noqa: E402
from orkestrator import GorevIstegi, ZincirOrkestrator  # noqa: E402

GECERLI_OTURUM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def gecerli_oturum_id_mi(oturum_id: str) -> bool:
    """Path traversal engeli: oturum kimliği yalnızca güvenli tek klasör adı olabilir (#120)."""
    if not oturum_id or ".." in oturum_id or "/" in oturum_id or "\\" in oturum_id:
        return False
    return bool(GECERLI_OTURUM_ID_RE.fullmatch(oturum_id))


def _host_ayristir(host_basligi: str) -> tuple[str, Optional[int]]:
    """HTTP Host başlığından (hostname, port) çiftini güvenli biçimde ayırır."""
    temiz = host_basligi.strip().lower()
    if not temiz:
        return "", None
    if temiz.startswith("["):
        kapanis = temiz.find("]")
        if kapanis == -1:
            return "", None
        ad = temiz[1:kapanis]
        kalan = temiz[kapanis + 1 :]
        if not kalan:
            return ad, None
        if kalan.startswith(":") and kalan[1:].isdigit():
            return ad, int(kalan[1:])
        return "", None
    if ":" in temiz:
        ad, port_str = temiz.rsplit(":", 1)
        if not port_str.isdigit():
            return "", None
        return ad, int(port_str)
    return temiz, None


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
        self._iptal_olaylari: Dict[str, threading.Event] = {}
        self.csrf_token: str = secrets.token_urlsafe(32)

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

        aktuel_fiyat_min = float(payload.get("aktuel_fiyat_min_tl") or 150.0)
        aktuel_fiyat_max = float(payload.get("aktuel_fiyat_max_tl") or 750.0)
        if aktuel_fiyat_min < 0 or aktuel_fiyat_max <= 0 or aktuel_fiyat_min > aktuel_fiyat_max:
            raise ValueError("Aktüel fiyat bandı geçersiz (alt sınır <= üst sınır ve pozitif olmalıdır).")

        istek = GorevIstegi(
            gorev_metni=str(payload.get("gorev_metni") or GorevIstegi.gorev_metni).strip(),
            kategori=str(payload.get("kategori") or "Moda").strip(),
            hedef_bolge=str(payload.get("hedef_bolge") or "TR-Marmara").strip(),
            aktuel_fiyat_min_tl=aktuel_fiyat_min,
            aktuel_fiyat_max_tl=aktuel_fiyat_max,
            kampanya_sayisi=max(1, int(payload.get("kampanya_sayisi") or 3)),
            limit=max(1, int(payload.get("limit") or 4)),
            arac_adi=arac,
            max_red_turu=max_red,
            sorgu=(str(payload["sorgu"]).strip() if payload.get("sorgu") else None),
        )

        oturum_id = f"run-{uuid.uuid4().hex[:10]}"
        iptal_event = threading.Event()
        durum_kaydi: Dict[str, Any] = {
            "oturum_id": oturum_id,
            "durum": "calisiyor",
            "mesaj": "Zincir başlatıldı...",
            "arac": arac,
            "aktuel_fiyat_min_tl": aktuel_fiyat_min,
            "aktuel_fiyat_max_tl": aktuel_fiyat_max,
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
            self._iptal_olaylari[oturum_id] = iptal_event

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
            if iptal_event.is_set():
                return "deny"
            izin_id = f"perm-{uuid.uuid4().hex[:8]}"
            bekleyen = BekleyenIzin(izin_id=izin_id, oturum_id=oturum_id, istek=istek_bilgisi)
            with self._lock:
                if iptal_event.is_set():
                    return "deny"
                self._izinler[izin_id] = bekleyen
            # Kullanıcı karar verene kadar (en fazla 10 dk) bekle
            karar_geldi = bekleyen.event.wait(timeout=600)
            with self._lock:
                self._izinler.pop(izin_id, None)
            if iptal_event.is_set():
                return "deny"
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
                iptal_event=iptal_event,
            )
            try:
                ozet = ork.calistir(istek, oturum_id=oturum_id)
            except Exception as exc:  # Koşu "calisiyor"da takılı kalıp yeni koşuları kilitlemesin
                ozet = {"durum": "hata", "mesaj": f"Zincir beklenmedik hatayla durdu: {exc}"}
            finally:
                with self._lock:
                    self._iptal_olaylari.pop(oturum_id, None)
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

    def kosu_iptal_et(self, oturum_id: str) -> bool:
        """Çalışan bir koşuya güvenli durdurma sinyali gönderir ve bekleyen izinleri çözer (#120)."""
        if not gecerli_oturum_id_mi(oturum_id):
            return False
        with self._lock:
            aktif = self._kosular.get(oturum_id)
            iptal_event = self._iptal_olaylari.get(oturum_id)
            if not aktif or aktif.get("durum") != "calisiyor" or iptal_event is None:
                return False
            iptal_event.set()
            aktif["mesaj"] = "İptal isteği gönderildi; alt süreç güvenli biçimde durduruluyor..."
            for bekleyen in self._izinler.values():
                if bekleyen.oturum_id == oturum_id:
                    bekleyen.karar = "deny"
                    bekleyen.event.set()
            return True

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
        if not gecerli_oturum_id_mi(oturum_id):
            return None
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

        runs_kok = self.runs_dizini.resolve()
        run_dir = (self.runs_dizini / oturum_id).resolve()
        try:
            run_dir.relative_to(runs_kok)
        except ValueError:
            return None
        if run_dir == runs_kok:
            return None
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
  <meta name="csrf-token" content="__CSRF_TOKEN__" />
  <title>PrimeBee — Yerli Perakendeciler İçin Aktüel Moda Öneri Paneli</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #f5f5f7;
      --surface: rgba(255, 255, 255, 0.82);
      --surface-solid: #ffffff;
      --surface-soft: #f2f2f7;
      --field: #ffffff;
      --header-bg: rgba(251, 251, 253, 0.72);
      --text: #1d1d1f;
      --muted: #424245;
      --subtle: #5f5f64;
      --border: rgba(0, 0, 0, 0.08);
      --border-strong: rgba(0, 0, 0, 0.14);
      --accent: #0066cc;
      --accent-bright: #0066cc;
      --accent-hover: #0058b8;
      --accent-fill: #0066cc;
      --accent-soft: rgba(0, 102, 204, 0.10);
      --on-accent: #ffffff;
      --ok: #1f9d55;
      --ok-text: #157a3e;
      --ok-soft: rgba(52, 199, 89, 0.14);
      --err: #ff3b30;
      --err-text: #d70015;
      --err-soft: rgba(255, 59, 48, 0.12);
      --warn-text: #b25000;
      --warn-soft: rgba(255, 149, 0, 0.14);
      --info: #0066cc;
      --info-soft: rgba(0, 102, 204, 0.08);
      --code-bg: #1d1d1f;
      --code-text: #f5f5f7;
      --shadow: 0 1px 2px rgba(0, 0, 0, 0.04), 0 8px 28px rgba(0, 0, 0, 0.06);
      --radius-lg: 20px;
      --radius-md: 12px;
      --radius-sm: 9px;
      --ease: cubic-bezier(0.25, 0.1, 0.25, 1);
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #000000;
        --surface: rgba(28, 28, 30, 0.82);
        --surface-solid: #1c1c1e;
        --surface-soft: #2c2c2e;
        --field: #1c1c1e;
        --header-bg: rgba(22, 22, 23, 0.72);
        --text: #f5f5f7;
        --muted: #d1d1d6;
        --subtle: #98989d;
        --border: rgba(255, 255, 255, 0.09);
        --border-strong: rgba(255, 255, 255, 0.16);
        --accent: #4da3ff;
        --accent-bright: #4da3ff;
        --accent-hover: #0058b8;
        --accent-fill: #0062cc;
        --accent-soft: rgba(77, 163, 255, 0.18);
        --ok: #30d158;
        --ok-text: #30d158;
        --ok-soft: rgba(48, 209, 88, 0.16);
        --err: #ff453a;
        --err-text: #ff6961;
        --err-soft: rgba(255, 69, 58, 0.16);
        --warn-text: #ffb340;
        --warn-soft: rgba(255, 159, 10, 0.16);
        --info: #0a84ff;
        --info-soft: rgba(10, 132, 255, 0.12);
        --code-bg: #0c0c0d;
        --shadow: 0 1px 2px rgba(0, 0, 0, 0.4), 0 8px 28px rgba(0, 0, 0, 0.35);
      }
    }
    * { box-sizing: border-box; }
    html { -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", "Helvetica Neue", "Segoe UI Variable", "Segoe UI", Inter, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.47;
      letter-spacing: -0.012em;
      font-size: 15px;
    }
    ::selection { background: var(--accent-soft); }

    header {
      position: sticky;
      top: 0;
      z-index: 50;
      background: var(--header-bg);
      -webkit-backdrop-filter: saturate(180%) blur(20px);
      backdrop-filter: saturate(180%) blur(20px);
      border-bottom: 1px solid var(--border);
      padding: 12px 28px;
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
      width: 38px; height: 38px; border-radius: 10px;
      background: var(--accent-fill);
      color: #ffffff;
      display: grid; place-items: center; font-weight: 700; font-size: 0.95rem;
      letter-spacing: -0.02em;
      box-shadow: 0 4px 12px rgba(0, 102, 204, 0.25), inset 0 1px 0 rgba(255, 255, 255, 0.35);
    }
    header h1 { margin: 0; font-size: 1.06rem; font-weight: 600; color: var(--text); letter-spacing: -0.022em; }
    header .subtitle { color: var(--subtle); font-size: 0.8rem; margin-top: 1px; }
    .header-pills { display: flex; gap: 6px; flex-wrap: wrap; }
    .pill {
      background: var(--surface-soft);
      color: var(--muted);
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 500;
    }

    .intro-bar { padding: 44px 24px 6px; }
    .intro-bar .intro-inner { max-width: 1272px; }
    .intro-inner {
      max-width: 1320px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 8px;
      font-size: 1.02rem;
      color: var(--subtle);
    }
    .intro-inner > div:first-child { max-width: 880px; }
    .intro-inner > div:first-child strong:first-child {
      display: block;
      font-size: 2.2rem;
      line-height: 1.1;
      font-weight: 700;
      letter-spacing: -0.035em;
      color: var(--text);
      margin-bottom: 8px;
    }
    .intro-inner strong { color: var(--text); font-weight: 600; }
    .intro-inner em { font-style: normal; font-size: 0.88rem; }

    main {
      max-width: 1320px;
      margin: 22px auto;
      padding: 0 24px 64px;
      display: grid;
      grid-template-columns: 400px 1fr;
      gap: 22px;
      align-items: start;
    }
    @media (max-width: 980px) { main { grid-template-columns: 1fr; } }
    main > section { min-width: 0; }
    select { min-width: 0; text-overflow: ellipsis; }

    .card {
      background: var(--surface);
      -webkit-backdrop-filter: blur(12px);
      backdrop-filter: blur(12px);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 22px;
      margin-bottom: 20px;
      box-shadow: var(--shadow);
      transition: box-shadow 0.3s var(--ease), border-color 0.3s var(--ease);
    }
    .card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 16px;
    }
    .card h2 {
      margin: 0;
      font-size: 1.12rem;
      font-weight: 600;
      letter-spacing: -0.022em;
      color: var(--text);
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .num-badge {
      display: inline-grid; place-items: center;
      width: 24px; height: 24px; border-radius: 50%;
      background: var(--accent-soft); color: var(--accent);
      font-size: 0.78rem; font-weight: 700; flex-shrink: 0;
    }

    label {
      display: block;
      font-size: 0.78rem;
      font-weight: 500;
      color: var(--subtle);
      margin: 14px 0 6px 2px;
    }
    input, select, textarea {
      width: 100%;
      background: var(--field);
      color: var(--text);
      border: 1px solid var(--border-strong);
      border-radius: var(--radius-md);
      padding: 10px 12px;
      font: inherit;
      font-size: 0.92rem;
      transition: border-color 0.2s var(--ease), box-shadow 0.2s var(--ease);
      -webkit-appearance: none;
      appearance: none;
    }
    select {
      padding-right: 34px;
      background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8' viewBox='0 0 12 8'%3E%3Cpath d='M1 1.5l5 5 5-5' fill='none' stroke='%235f5f64' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
      background-repeat: no-repeat;
      background-position: right 12px center;
    }
    input:focus, select:focus, textarea:focus {
      outline: none;
      border-color: var(--accent);
      box-shadow: 0 0 0 4px var(--accent-soft);
    }
    textarea { min-height: 84px; resize: vertical; line-height: 1.45; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }

    .tip-box {
      margin-top: 16px;
      padding: 12px 14px;
      border-radius: var(--radius-md);
      background: var(--info-soft);
      color: var(--muted);
      font-size: 0.82rem;
      line-height: 1.5;
    }
    .tip-box strong { color: var(--text); }
    .tip-box code { color: var(--accent); background: var(--accent-soft); padding: 1px 6px; border-radius: 6px; font-size: 0.78rem; }
    .check-row {
      display: flex;
      align-items: center;
      gap: 10px;
      margin-top: 14px;
      padding: 11px 14px;
      border-radius: var(--radius-md);
      background: var(--surface-soft);
    }
    .check-row input[type="checkbox"] {
      position: relative;
      width: 40px; height: 24px; flex-shrink: 0;
      margin: 0; padding: 0;
      border: 0; border-radius: 999px;
      background: var(--border-strong);
      cursor: pointer;
      transition: background 0.25s var(--ease);
    }
    .check-row input[type="checkbox"]::after {
      content: "";
      position: absolute; top: 2px; left: 2px;
      width: 20px; height: 20px; border-radius: 50%;
      background: #ffffff;
      box-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
      transition: transform 0.25s var(--ease);
    }
    .check-row input[type="checkbox"]:checked { background: var(--accent); }
    .check-row input[type="checkbox"]:checked::after { transform: translateX(16px); }
    .check-row input[type="checkbox"]:focus { box-shadow: 0 0 0 4px var(--accent-soft); }
    .check-row label { margin: 0; font-weight: 400; font-size: 0.86rem; color: var(--text); cursor: pointer; }

    button {
      background: var(--accent-fill);
      color: var(--on-accent);
      font-weight: 500;
      border: 0;
      border-radius: 999px;
      padding: 10px 18px;
      cursor: pointer;
      font: inherit;
      font-size: 0.9rem;
      letter-spacing: -0.01em;
      transition: background 0.2s var(--ease), transform 0.15s var(--ease), opacity 0.2s var(--ease);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      white-space: nowrap;
    }
    button:hover:not(:disabled) { background: var(--accent-hover); }
    button:active:not(:disabled) { transform: scale(0.97); }
    button:focus-visible { outline: none; box-shadow: 0 0 0 4px var(--accent-soft); }
    button:disabled { opacity: 0.4; cursor: not-allowed; }
    button.sec {
      background: var(--surface-soft);
      color: var(--accent);
      font-weight: 500;
      padding: 8px 14px;
      font-size: 0.84rem;
    }
    button.sec:hover:not(:disabled) { background: var(--accent-soft); }
    button.ok { background: var(--ok-soft); color: var(--ok-text); }
    button.ok:hover:not(:disabled) { background: var(--ok-soft); filter: brightness(0.96); }
    button.err { background: var(--err-soft); color: var(--err-text); }
    button.err:hover:not(:disabled) { background: var(--err-soft); filter: brightness(0.94); }
    .btn-primary { width: 100%; padding: 13px 18px; font-size: 0.98rem; font-weight: 600; margin-top: 14px; }
    .action-row { display: grid; grid-template-columns: minmax(0, 1fr) 10.5rem; gap: 10px; margin-top: 18px; }
    .action-row .btn-primary { margin-top: 0; }
    .btn-cancel { width: 100%; padding: 13px 10px; font-size: 0.9rem; font-weight: 600; }
    .action-row button { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
    #baslat_btn { min-height: 48px; }
    #baslat_btn .spinner { flex-shrink: 0; }
    .btn-metin { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    #baslat_btn:disabled { opacity: 0.9; cursor: progress; }

    .spinner {
      width: 15px; height: 15px;
      border: 2px solid rgba(255, 255, 255, 0.35);
      border-top-color: #ffffff;
      border-radius: 50%;
      animation: spin 0.8s linear infinite;
      display: inline-block;
    }
    @keyframes spin { to { transform: rotate(360deg); } }

    .badge {
      display: inline-flex; align-items: center; gap: 6px;
      padding: 4px 11px; border-radius: 999px;
      font-size: 0.75rem; font-weight: 600;
      background: var(--surface-soft); color: var(--subtle);
    }
    .badge::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: currentColor; opacity: 0.85; }
    .badge.ok { background: var(--ok-soft); color: var(--ok-text); }
    .badge.err { background: var(--err-soft); color: var(--err-text); }
    .badge.warn { background: var(--warn-soft); color: var(--warn-text); }

    .pipeline {
      display: grid;
      grid-template-columns: 1fr auto 1fr auto 1fr;
      gap: 8px;
      align-items: stretch;
      margin-bottom: 16px;
    }
    @media (max-width: 700px) {
      .pipeline { grid-template-columns: 1fr; }
      .pipe-arrow { display: none; }
    }
    .pipe-arrow { color: var(--border-strong); font-weight: 300; font-size: 1.4rem; display: grid; place-items: center; }
    .step {
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      padding: 14px;
      background: var(--surface-soft);
      transition: all 0.35s var(--ease);
    }
    .step-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 6px; }
    .step strong { font-size: 0.92rem; font-weight: 600; color: var(--text); }
    .step-desc { font-size: 0.78rem; color: var(--subtle); line-height: 1.4; }
    .step-state { font-size: 0.7rem; font-weight: 600; padding: 3px 8px; border-radius: 999px; background: var(--surface-solid); color: var(--subtle); }
    .step.active { border-color: var(--accent); background: var(--accent-soft); box-shadow: 0 0 0 4px var(--accent-soft); }
    .step.active .step-state { background: var(--accent-fill); color: #ffffff; animation: nabiz 1.6s var(--ease) infinite; }
    .step.done { border-color: transparent; background: var(--ok-soft); }
    .step.done .step-state { background: var(--surface-solid); color: var(--ok-text); }
    .step.red { border-color: transparent; background: var(--err-soft); }
    .step.red .step-state { background: var(--surface-solid); color: var(--err-text); }
    @keyframes nabiz { 0%, 100% { opacity: 1; } 50% { opacity: 0.55; } }

    .meta-strip {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 1px;
      margin-bottom: 14px;
      background: var(--border);
      border-radius: var(--radius-md);
      overflow: hidden;
    }
    @media (max-width: 700px) { .meta-strip { grid-template-columns: 1fr 1fr; } }
    .meta-chip { background: var(--surface-soft); padding: 10px 12px; }
    .meta-chip span { display: block; font-size: 0.7rem; color: var(--subtle); text-transform: uppercase; letter-spacing: 0.04em; font-weight: 500; }
    .meta-chip strong { font-size: 0.9rem; font-weight: 600; color: var(--text); word-break: break-all; }

    .status-banner {
      padding: 12px 14px;
      border-radius: var(--radius-md);
      background: var(--surface-soft);
      font-size: 0.88rem;
      color: var(--muted);
    }
    .status-banner strong { color: var(--text); }
    .red-banner {
      margin-top: 10px;
      padding: 12px 14px;
      border-radius: var(--radius-md);
      background: var(--err-soft);
      color: var(--err-text);
      font-size: 0.84rem;
    }

    .card-perm.pending {
      border: 1px solid rgba(255, 149, 0, 0.55);
      box-shadow: 0 0 0 4px var(--warn-soft), var(--shadow);
    }
    .perm-empty { font-size: 0.86rem; color: var(--subtle); margin: 0; }
    .perm-item {
      background: var(--surface-soft);
      border-radius: var(--radius-md);
      padding: 16px;
      margin-top: 8px;
    }
    .perm-item code { color: var(--warn-text); }
    .perm-item pre {
      background: var(--code-bg);
      color: var(--code-text);
      border-radius: var(--radius-sm);
      padding: 12px;
      overflow: auto;
      font-family: "SF Mono", ui-monospace, Menlo, Consolas, monospace;
      font-size: 0.78rem;
      margin: 10px 0;
      max-height: 160px;
    }

    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 10px;
      margin-bottom: 16px;
    }
    @media (max-width: 700px) { .kpi-grid { grid-template-columns: 1fr 1fr; } }
    .kpi { background: var(--surface-soft); border-radius: var(--radius-md); padding: 14px; }
    .kpi span { display: block; font-size: 0.74rem; color: var(--subtle); font-weight: 500; margin-bottom: 4px; }
    .kpi strong { font-size: 1.2rem; font-weight: 600; letter-spacing: -0.025em; color: var(--text); }

    .table-wrap { overflow-x: auto; border-radius: var(--radius-md); border: 1px solid var(--border); }
    table { width: 100%; border-collapse: collapse; font-size: 1rem; background: var(--surface-solid); color: var(--text); }
    th, td { border-bottom: 1px solid var(--border); padding: 12px 14px; text-align: left; vertical-align: top; }
    th { background: var(--surface-soft); color: var(--text); font-weight: 600; font-size: 0.9rem; }
    .sonuc-tablosu .sayi { text-align: right; white-space: nowrap; }
    .sonuc-tablosu .tek-satir { white-space: nowrap; }
    .sonuc-tablosu .alt-bilgi { font-size: 0.85rem; color: var(--muted); margin-top: 2px; }
    tbody tr { transition: background 0.15s var(--ease); }
    tbody tr:hover { background: var(--surface-soft); }
    tr:last-child td { border-bottom: 0; }

    .tabs {
      display: inline-flex;
      gap: 2px;
      margin-top: 20px;
      padding: 3px;
      border-radius: 10px;
      background: var(--surface-soft);
      max-width: 100%;
      overflow-x: auto;
    }
    .tab-btn {
      background: transparent;
      color: var(--muted);
      padding: 6px 14px;
      border-radius: 8px;
      font-size: 0.82rem;
      font-weight: 500;
    }
    .tab-btn:hover:not(:disabled) { background: transparent; color: var(--text); }
    .tab-btn.active, .tab-btn.active:hover:not(:disabled) {
      background: var(--surface-solid);
      color: var(--text);
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.12), 0 1px 1px rgba(0, 0, 0, 0.04);
    }
    .tab-panel { display: none; margin-top: 12px; }
    .tab-panel.active { display: block; animation: belir 0.25s var(--ease); }
    @keyframes belir { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }

    .log-box {
      background: var(--code-bg);
      color: var(--code-text);
      border-radius: var(--radius-md);
      padding: 14px;
      max-height: 290px;
      overflow: auto;
      font-family: "SF Mono", ui-monospace, Menlo, Consolas, monospace;
      font-size: 0.77rem;
      line-height: 1.55;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .event-list {
      max-height: 310px;
      overflow: auto;
      border-radius: var(--radius-md);
      border: 1px solid var(--border);
      background: var(--surface-solid);
    }
    .ev-row {
      display: grid;
      grid-template-columns: 74px 120px 1fr;
      gap: 10px;
      padding: 9px 12px;
      border-bottom: 1px solid var(--border);
      font-size: 0.8rem;
      align-items: start;
    }
    .ev-row:last-child { border-bottom: 0; }
    .ev-time { color: var(--subtle); font-family: "SF Mono", ui-monospace, Menlo, Consolas, monospace; font-size: 0.74rem; padding-top: 1px; }
    .ev-tag {
      font-weight: 600; font-size: 0.7rem;
      padding: 2px 8px; border-radius: 999px;
      background: var(--surface-soft); color: var(--subtle);
      text-align: center;
    }
    .ev-tag.tool { background: var(--info-soft); color: var(--accent); }
    .ev-tag.perm { background: var(--warn-soft); color: var(--warn-text); }
    .ev-tag.ok { background: var(--ok-soft); color: var(--ok-text); }
    .ev-tag.err { background: var(--err-soft); color: var(--err-text); }
    .ev-msg { color: var(--text); word-break: break-word; }

    .run-list { max-height: 340px; overflow: auto; margin: 0 -6px; padding: 0 6px; }
    .run-item {
      padding: 11px 13px;
      border-radius: var(--radius-md);
      margin-bottom: 6px;
      cursor: pointer;
      background: var(--surface-soft);
      border: 1px solid transparent;
      transition: background 0.2s var(--ease), border-color 0.2s var(--ease), transform 0.15s var(--ease);
    }
    .run-item:hover { background: var(--accent-soft); }
    .run-item:active { transform: scale(0.99); }
    .run-item.selected { background: var(--accent-soft); border-color: var(--accent); }
    .run-meta { font-size: 0.76rem; color: var(--subtle); margin-top: 4px; display: flex; justify-content: space-between; gap: 6px; }
    .toast {
      margin-top: 10px; padding: 9px 12px; border-radius: var(--radius-sm);
      font-size: 0.82rem; font-weight: 500; display: none;
    }
    .toast.ok { display: block; background: var(--ok-soft); color: var(--ok-text); }
    .toast.err { display: block; background: var(--err-soft); color: var(--err-text); }

    ::-webkit-scrollbar { width: 10px; height: 10px; }
    ::-webkit-scrollbar-thumb { background: var(--border-strong); border-radius: 999px; border: 3px solid transparent; background-clip: content-box; }
    ::-webkit-scrollbar-track { background: transparent; }
    @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }
    /* ===== Vurgu: tek renk (mavi). Yeşil/turuncu/kırmızı yalnızca durum bildirir. ===== */
    .intro-inner > div:first-child strong:first-child {
      font-size: 2.9rem;
      background: linear-gradient(100deg, #0071e3 0%, #5856d6 100%);
      -webkit-background-clip: text; background-clip: text;
      color: transparent;
      padding-bottom: 4px;
    }
    @media (prefers-color-scheme: dark) {
      .intro-inner > div:first-child strong:first-child { background-image: linear-gradient(100deg, #409cff 0%, #8e8cff 100%); }
    }

    /* Teknik ayrıntılar: kapalı başlar */
    details.teknik { margin-top: 18px; border-top: 1px solid var(--border); padding-top: 12px; }
    details.teknik > summary {
      cursor: pointer; font-weight: 600; font-size: 0.9rem; color: var(--text);
      list-style-position: inside; padding: 4px 0;
    }
    details.teknik > summary:focus-visible { outline: none; box-shadow: 0 0 0 4px var(--accent-soft); border-radius: 6px; }
  </style>
</head>
<body>
  <header>
    <div class="header-inner">
      <div class="brand">
        <div class="brand-icon">PB</div>
        <div>
          <h1>PrimeBee — Yerli Perakendeci Aktüel Moda Öneri Paneli</h1>
          <div class="subtitle">Üç ajanlı ürün öneri programı · Grup G</div>
        </div>
      </div>
      <div class="header-pills">
        <span class="pill">Ajan 1: Yerli Üretici Katalog &amp; Trend</span>
        <span class="pill">Ajan 2: Trend &amp; Fiyat Bandı Sıralama</span>
        <span class="pill">Ajan 3: Katalog, Fiyat &amp; Trend Denetimi</span>
      </div>
    </div>
  </header>

  <div class="intro-bar">
    <div class="intro-inner">
      <div>
        <strong>Aktüel moda önerileri, üç ajanla.</strong> Soldan bir <strong>yapay zekâ aracı</strong> seçip <strong>Zinciri Başlat</strong>'a <strong>1 kez</strong> basın. Ajanlar sırayla web verisi toplar, trend olan ve fiyat bandına uygun yerli ürünler önerir, ardından öneriler denetlenir; uygun olmayan ürün reddedilirse iş otomatik geri gönderilir ve yerine başka ürün istenir.
      </div>
      <div><em>İpucu: Önceki gerçek koşuları görmek için soldaki <strong>Geçmiş Koşular</strong> listesine tıklayın.</em></div>
    </div>
  </div>

  <main>
    <section>
      <div class="card">
        <div class="card-head">
          <h2><span class="num-badge">1</span> İş Girişi ve Yapay Zekâ Aracı Seçimi</h2>
        </div>

        <label for="arac">Yapay zekâ aracı</label>
        <div style="display:flex;gap:8px;">
          <select id="arac"></select>
          <button type="button" class="sec" onclick="ayariKaydet()">Kaydet</button>
        </div>
        <div id="ayar_mesaj" class="toast"></div>

        <label for="gorev">Görev Tanımı</label>
        <textarea id="gorev">Yerli üretici kataloglarından güncel giyim/ayakkabı ürünlerini ve arama trendlerini topla, hedef fiyat bandına uygun ürün önerileri oluştur ve katalog, fiyat bandı ile trend kanıtına göre denetle.</textarea>

        <div class="row">
          <div>
            <label for="kategori">Kategori</label>
            <select id="kategori">
              <option value="Moda" selected>Moda (Giyim &amp; Ayakkabı)</option>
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
            <label for="fiyat_min">Aktüel Fiyat Alt Sınır (TL)</label>
            <input id="fiyat_min" type="number" value="150" min="0" step="50" />
          </div>
          <div>
            <label for="fiyat_max">Aktüel Fiyat Üst Sınır (TL)</label>
            <input id="fiyat_max" type="number" value="750" min="50" step="50" />
          </div>
        </div>

        <div class="row">
          <div>
            <label for="kampanya">Öneri Sayısı</label>
            <input id="kampanya" type="number" value="3" min="1" max="5" />
          </div>
          <div>
            <label for="max_red">Üst Red Sınırı (Tur)</label>
            <input id="max_red" type="number" value="2" min="0" max="5" />
          </div>
        </div>

        <div class="tip-box">
          <strong>İpucu:</strong> Ajan 3 trend gerekçesi zayıf, fiyat bandı dışında ya da ham veriyle tutarsız bir ürünü reddederse <strong>geri gönderme döngüsü</strong> çalışır ve o ürünün yerine yenisi istenir. Hızlı test için <code>mock</code> aracını kullanabilirsiniz.
        </div>

        <div class="check-row">
          <input id="oto_onay" type="checkbox" />
          <label for="oto_onay">İzinleri otomatik onayla (işaretsizse ekrandan sorar)</label>
        </div>

        <div class="action-row">
          <button id="baslat_btn" type="button" class="btn-primary" onclick="kosuBaslat()">Zinciri Başlat</button>
          <button id="iptal_btn" type="button" class="err btn-cancel" onclick="kosuIptalEt()" disabled>Durdur</button>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <h2>Geçmiş Koşular</h2>
          <button type="button" class="sec" onclick="gecmisiYukle()">Yenile</button>
        </div>
        <div id="gecmis_liste" class="run-list" style="color:var(--subtle);font-size:0.84rem;">Yükleniyor...</div>
      </div>
    </section>

    <section id="sag_sutun">
      <div id="ilerleme_karti" class="card">
        <div class="card-head">
          <h2><span class="num-badge">2</span> Canlı İlerleme</h2>
          <span id="durum_rozet" class="badge">Hazır</span>
        </div>

        <div class="pipeline">
          <div id="st_ajan1" class="step">
            <div class="step-top"><strong>Ajan 1</strong><span id="st_lbl_ajan1" class="step-state">Bekliyor</span></div>
            <div class="step-desc">Yerli üretici katalogları + arama trendlerini toplar</div>
          </div>
          <div class="pipe-arrow">›</div>
          <div id="st_ajan2" class="step">
            <div class="step-top"><strong>Ajan 2</strong><span id="st_lbl_ajan2" class="step-state">Bekliyor</span></div>
            <div class="step-desc">Katalog ürünlerini trend artışına ve fiyat bandına göre sıralar</div>
          </div>
          <div class="pipe-arrow">›</div>
          <div id="st_ajan3" class="step">
            <div class="step-top"><strong>Ajan 3</strong><span id="st_lbl_ajan3" class="step-state">Bekliyor</span></div>
            <div class="step-desc">Katalog, üretici, fiyat bandı ve trend kanıtını denetler</div>
          </div>
        </div>

        <div class="meta-strip">
          <div class="meta-chip"><span>Oturum</span><strong id="oid_lbl">-</strong></div>
          <div class="meta-chip"><span>Yapay zekâ aracı</span><strong id="arac_lbl">-</strong></div>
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

      <div id="sonuc_karti" class="card">
        <div class="card-head">
          <h2><span class="num-badge">4</span> Sonuç</h2>
        </div>
        <div id="sonuc_alani" style="font-size:0.88rem;color:var(--subtle);">Koşu tamamlandığında (veya geçmiş bir koşu seçildiğinde) önerilen ürünler burada görünür.</div>

        <details id="teknik_ayrintilar" class="teknik">
        <summary>Teknik ayrıntılar</summary>
        <div class="tabs">
          <button id="tab_btn_ozet" type="button" class="tab-btn active" onclick="sekmeAc('ozet')">Olay Özeti</button>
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
        </details>
      </div>
    </section>
  </main>

  <script>
    const CSRF_TOKEN = document.querySelector('meta[name="csrf-token"]')?.content || '';
    let aktifOturumId = null;
    let pollTimer = null;
    let kosuAktif = false;

    function postBasliklari() {
      return {
        'Content-Type': 'application/json',
        'X-CSRF-Token': CSRF_TOKEN
      };
    }

    function sonucKartiniYerlestir(bitti) {
      const sutun = document.getElementById('sag_sutun');
      const kart = document.getElementById('sonuc_karti');
      if (!sutun || !kart) return;
      if (bitti) {
        if (sutun.firstElementChild !== kart) sutun.prepend(kart);
      } else if (sutun.lastElementChild !== kart) {
        sutun.appendChild(kart);
      }
    }

    function sekmeAc(ad) {
      ['ozet', 'yanit', 'ham'].forEach(k => {
        document.getElementById('tab_' + k).classList.toggle('active', k === ad);
        document.getElementById('tab_btn_' + k).classList.toggle('active', k === ad);
      });
    }

    function butonDurumu(calisiyor, metin) {
      kosuAktif = calisiyor;
      const btn = document.getElementById('baslat_btn');
      const iptalBtn = document.getElementById('iptal_btn');
      btn.disabled = calisiyor;
      btn.innerHTML = calisiyor
        ? `<span class="spinner"></span><span class="btn-metin">${escapeHtml(metin || 'Çalışıyor — lütfen bekleyin...')}</span>`
        : 'Zinciri Başlat';
      if (iptalBtn) {
        iptalBtn.disabled = !calisiyor;
        iptalBtn.textContent = 'Durdur';
      }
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
        headers: postBasliklari(),
        body: JSON.stringify({ aktif_arac: arac, max_red_turu: maxRed })
      });
      const res = await r.json();
      ayarMesajGoster(res.ok ? `Varsayılan araç kaydedildi: ${arac}` : (res.error || 'Kayıt hatası'), !!res.ok);
    }

    async function kosuBaslat() {
      if (kosuAktif) return;
      const arac = document.getElementById('arac').value;
      butonDurumu(true, arac === 'mock' ? 'Başlatılıyor...' : `${arac} başlatılıyor...`);
      try {
        const payload = {
          arac_adi: arac,
          gorev_metni: document.getElementById('gorev').value,
          aktuel_fiyat_min_tl: Number(document.getElementById('fiyat_min').value),
          aktuel_fiyat_max_tl: Number(document.getElementById('fiyat_max').value),
          kategori: document.getElementById('kategori').value,
          hedef_bolge: document.getElementById('bolge').value,
          kampanya_sayisi: Number(document.getElementById('kampanya').value),
          max_red_turu: Number(document.getElementById('max_red').value),
          otomatik_onay: document.getElementById('oto_onay').checked
        };
        const r = await fetch('/api/run', {
          method: 'POST',
          headers: postBasliklari(),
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

    async function kosuIptalEt() {
      if (!kosuAktif || !aktifOturumId) return;
      const iptalBtn = document.getElementById('iptal_btn');
      if (iptalBtn) {
        iptalBtn.disabled = true;
        iptalBtn.textContent = 'Durduruluyor...';
      }
      try {
        const r = await fetch(`/api/runs/${encodeURIComponent(aktifOturumId)}/cancel`, {
          method: 'POST',
          headers: postBasliklari(),
          body: JSON.stringify({})
        });
        const data = await r.json();
        ayarMesajGoster(r.ok ? 'Koşu durdurma isteği gönderildi.' : (data.error || 'Koşu durdurulamadı.'), r.ok);
        await durumuGuncelle();
      } catch (err) {
        ayarMesajGoster('İptal isteği gönderilemedi: ' + err, false);
      }
    }

    async function izinYanitla(izinId, karar) {
      await fetch('/api/permission', {
        method: 'POST',
        headers: postBasliklari(),
        body: JSON.stringify({ izin_id: izinId, karar })
      });
      await durumuGuncelle();
    }

    function escapeHtml(s) {
      return String(s ?? '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
    }

    // Sonuç tablosu (#135, #136, #138)
    function sayiTr(n, basamak) {
      return Number(n).toLocaleString('tr-TR', { minimumFractionDigits: basamak, maximumFractionDigits: basamak });
    }

    function fiyatMetni(k, varsayilanBant) {
      if (k.fiyat_tl != null && k.fiyat_tl !== '' && !isNaN(Number(k.fiyat_tl))) return `${sayiTr(k.fiyat_tl, 2)} TL`;
      if ('fiyat_tl' in k) return 'fiyat yok';
      if (k.aktuel_fiyat_bandi_tl) return k.aktuel_fiyat_bandi_tl;
      if (k.aktuel_fiyat_min_tl != null && k.aktuel_fiyat_max_tl != null) return `${k.aktuel_fiyat_min_tl}-${k.aktuel_fiyat_max_tl} TL`;
      return varsayilanBant;
    }

    function trendHucresi(k) {
      const yuzde = k.trend_artis_yuzdesi;
      if (yuzde != null && yuzde !== '' && !isNaN(Number(yuzde))) {
        const n = Number(yuzde);
        const tarih = k.trend_tarihi ? `<div class="alt-bilgi">${escapeHtml(k.trend_tarihi)}</div>` : '';
        return `<strong>${n > 0 ? '+' : ''}%${escapeHtml(sayiTr(n, 1))}</strong>${tarih}`;
      }
      if (k.trend_kanit === 'mevsimsel') return 'Mevsimsel<div class="alt-bilgi">trend kanıtı değil</div>';
      return escapeHtml(k.trend_notu || '-');
    }

    function denetimNotu(denetimler) {
      const adlar = { segment_uyumu: 'fiyat bandı', katalog_eslesmesi: 'katalog', trend_kaniti: 'trend' };
      const d = denetimler || {};
      const birlestir = l => l.length > 1 ? `${l.slice(0, -1).join(', ')} ve ${l[l.length - 1]}` : (l[0] || '');
      const gecen = Object.keys(adlar).filter(a => d[a] === 'gecti').map(a => adlar[a]);
      const calismayan = Object.keys(adlar).filter(a => d[a] === 'calistirilmadi').map(a => adlar[a]);
      if (!gecen.length && !calismayan.length) return 'Öneriler Ajan 3 denetiminden geçti.';
      let metin = gecen.length ? `Öneriler ${birlestir(gecen)} denetiminden geçti.` : '';
      if (calismayan.length) metin += `${metin ? ' ' : ''}Bu koşuda ${birlestir(calismayan)} denetimi çalışmadı.`;
      return metin;
    }

    function kaynakNotu(sc, kamp) {
      const rapor = (sc && sc.nihai_rapor) || {};
      const trendKaynak = rapor.trend_kaynagi || (sc && sc.trend_kaynagi) || '';
      const kaynak = (sc && sc.kaynak) || trendKaynak;
      const tamKaynak = (kaynak && trendKaynak && !kaynak.includes(trendKaynak))
        ? `${kaynak} (${trendKaynak})`
        : kaynak;
      const cekim = rapor.trend_cekim_tarihi || (sc && sc.trend_cekim_tarihi) || '';
      const trendTarih = (kamp || []).map(k => k.trend_tarihi).find(Boolean) || '';
      const esik = rapor.trend_min_artis_yuzdesi ?? (sc && sc.trend_min_artis_yuzdesi);
      const parcalar = [];
      if (tamKaynak) parcalar.push(`Kaynak: ${tamKaynak}`);
      if (cekim) parcalar.push(`Çekim tarihi: ${cekim}`);
      else if (trendTarih) parcalar.push(`Veri tarihi: ${trendTarih}`);
      if (esik != null && Number(esik) > 0) parcalar.push(`Trend alt eşiği: >= %${Number(esik)}`);
      return parcalar.join(' · ');
    }

    function katalogBaglantisi(url) {
      const adres = String(url || '').trim();
      if (!/^https?:[/][/]/i.test(adres)) return '-';
      return `<a href="${escapeHtml(adres)}" target="_blank" rel="noopener noreferrer">Ürün sayfası</a>`;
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
      if (o.event === 'zincir_basladi') {
        const bant = (d.aktuel_fiyat_min_tl != null && d.aktuel_fiyat_max_tl != null)
          ? `${d.aktuel_fiyat_min_tl}-${d.aktuel_fiyat_max_tl} TL · ` : '';
        return `Görev başladı (${bant}${d.kategori || '-'})`;
      }
      if (o.event === 'ajan_basladi') return `${d.ajan || 'ajan'} başlatıldı → ${d.hedef_dosya || ''}`;
      if (o.event === 'process_started') return `ACP alt süreci başlatıldı: ${(d.komut || []).join(' ')}`;
      if (o.event === 'initialize_response') return `ACP bağlantısı kuruldu (protokol v${d.protocolVersion ?? 1})`;
      if (o.event === 'permission_requested') return `İzin istendi: ${d.tool || d.title || '-'} (${d.kind || '-'})`;
      if (o.event === 'permission_decision') return `İzin kararı: ${d.decision === 'allow' ? 'ONAYLANDI' : 'REDDEDİLDİ'} (${d.tool || '-'})`;
      if (o.event === 'geri_gonderme') return `Geri gönderme: ${d.gonderen || d.gonderen_ajan || '-'} → ${d.hedef || d.hedef_ajan || '-'} | ${d.gerekce || ''}`;
      if (o.event === 'zincir_iptal_edildi' || o.event === 'process_cancelled') return `Koşu durduruldu: ${d.mesaj || 'Kullanıcı iptal etti'}`;
      if (o.event === 'rpc_timeout') return `ACP zaman aşımı (${d.zaman_asimi_sn ?? '-'} sn): alt süreç sonlandırıldı`;
      if (o.event === 'zincir_tamamlandi') return `Zincir tamamlandı: durum=${d.durum || '-'} (red=${d.red_turu ?? 0})`;
      if (o.event === 'session_update') {
        const su = d.sessionUpdate || d.type || '';
        if (su === 'tool_call') return `Araç çağrısı: ${d.title || d.toolCallId || 'komut'}`;
        if (su === 'tool_call_update') return `Araç güncelleme: ${d.status || d.title || '-'}`;
        if (su === 'agent_message_chunk') return (d.content && d.content.text) ? d.content.text.slice(0, 140) : 'Ajan yanıtı';
      }
      return JSON.stringify(d).slice(0, 140);
    }

    async function durumuGuncelle(formuEsitle = false) {
      if (!aktifOturumId) return;
      const r = await fetch(`/api/runs/${encodeURIComponent(aktifOturumId)}`);
      if (!r.ok) return;
      const d = await r.json();

      if (formuEsitle && d.ozet && d.ozet.istek) {
        const ist = d.ozet.istek;
        const setVal = (id, val) => { const el = document.getElementById(id); if (el && val != null) el.value = val; };
        setVal('fiyat_min', ist.aktuel_fiyat_min_tl);
        setVal('fiyat_max', ist.aktuel_fiyat_max_tl);
        setVal('kampanya', ist.kampanya_sayisi);
        if (ist.hedef_bolge) setVal('bolge', ist.hedef_bolge);
      }

      document.getElementById('oid_lbl').textContent = d.oturum_id;
      document.getElementById('arac_lbl').textContent = d.arac || '-';
      document.getElementById('tur_lbl').textContent = d.tur ?? 0;
      document.getElementById('red_lbl').textContent = `${d.red_turu ?? 0}/${d.max_red_turu ?? 2}`;
      document.getElementById('mesaj_lbl').textContent = d.mesaj || 'İşlem sürüyor...';

      const rozet = document.getElementById('durum_rozet');
      const durumMetni = {
        onay: 'Onaylandı',
        calisiyor: 'Çalışıyor',
        ust_sinir_asildi: 'Üst Sınır Aşıldı',
        izin_reddedildi: 'İzin Reddedildi',
        iptal_edildi: 'İptal Edildi',
        hata: 'Hata'
      }[d.durum] || d.durum;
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
          const kamp = sc.nihai_rapor.onaylanan_urunler || sc.nihai_rapor.onaylanan_kampanyalar || [];
          const istekBilgi = (d.ozet && d.ozet.istek) || {};
          const varsayilanBant = (istekBilgi.aktuel_fiyat_min_tl != null && istekBilgi.aktuel_fiyat_max_tl != null)
            ? `${istekBilgi.aktuel_fiyat_min_tl}-${istekBilgi.aktuel_fiyat_max_tl} TL`
            : '-';
          sonucDiv.innerHTML = `
            <div class="kpi-grid">
              <div class="kpi"><span>Nihai Durum</span><strong style="color:var(--ok-text);">ONAYLANDI</strong></div>
              <div class="kpi"><span>Önerilen Ürün</span><strong>${kamp.length} adet (Red: ${d.ozet.red_turu ?? 0}/${d.ozet.max_red_turu ?? 2})</strong></div>
              <div class="kpi"><span>Hedef Fiyat Bandı</span><strong>${escapeHtml(varsayilanBant)}</strong></div>
            </div>
            <div class="table-wrap">
              <table class="sonuc-tablosu">
                <thead><tr><th class="sayi">Sıra</th><th>Ürün</th><th>Üretici</th><th class="sayi">Fiyat</th><th>Trend</th><th>Neden önerildi?</th><th class="tek-satir">Katalog</th></tr></thead>
                <tbody>
                  ${kamp.map((k, i) => `<tr>
                      <td class="sayi">${escapeHtml(k.sira ?? i + 1)}</td>
                      <td><strong>${escapeHtml(k.urun_adi || k.urun_tipi || '-')}</strong>${k.urun_adi && k.urun_tipi ? `<div class="alt-bilgi">${escapeHtml(k.urun_tipi)}</div>` : ''}</td>
                      <td>${escapeHtml(k.uretici || k.yerli_marka || '-')}</td>
                      <td class="sayi">${escapeHtml(fiyatMetni(k, varsayilanBant))}</td>
                      <td>${trendHucresi(k)}</td>
                      <td>${escapeHtml(k.trend_gerekcesi || '-')}</td>
                      <td class="tek-satir">${katalogBaglantisi(k.urun_url)}</td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>
            <div style="font-size:0.9rem;color:var(--muted);margin-top:8px;">${escapeHtml(denetimNotu(sc.nihai_rapor.denetimler))}</div>
            ${kaynakNotu(sc, kamp) ? `<div style="font-size:0.84rem;color:var(--subtle);margin-top:4px;">${escapeHtml(kaynakNotu(sc, kamp))}</div>` : ''}`;
        } else {
          const sorunlar = Array.isArray(sc.sorunlu_alanlar) ? sc.sorunlu_alanlar : [];
          const aciklama = sc.gerekce || d.mesaj || '';
          const sorunHtml = sorunlar.length
            ? `<ul style="margin:6px 0 10px 18px;font-size:0.88rem;color:var(--muted);">${sorunlar.map(s => `<li>${escapeHtml(s.mesaj || '')}</li>`).join('')}</ul>`
            : '';
          sonucDiv.innerHTML = `
            <div class="badge err" style="margin-bottom:8px;">${escapeHtml(durumMetni)}</div>
            <p style="margin:6px 0 8px;font-weight:500;">${escapeHtml(aciklama)}</p>
            ${sorunHtml}
            <pre class="log-box">${escapeHtml(JSON.stringify(sc, null, 2))}</pre>`;
        }
      } else if (d.durum === 'calisiyor') {
        sonucDiv.innerHTML = '<div style="color:var(--muted);">Ajan zinciri çalışıyor; tamamlandığında önerilen ürünler burada görüntülenecek...</div>';
      }

      sonucKartiniYerlestir(d.durum !== 'calisiyor');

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
      durumuGuncelle(true);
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
    izinli_hostlar = {"127.0.0.1", "localhost", "::1", host.strip().lower()}

    class PrimeBeeHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _json_gonder(self, kod: int, veri: Any) -> None:
            govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
            self.send_response(kod)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(govde)))
            self.end_headers()
            self.wfile.write(govde)

        def _host_dogrula(self) -> bool:
            """DNS rebinding ve yabancı Host başlığı isteklerini engeller (#120)."""
            host_basligi = self.headers.get("Host", "")
            ad, gelen_port = _host_ayristir(host_basligi)
            if not ad or ad not in izinli_hostlar:
                self._json_gonder(HTTPStatus.FORBIDDEN, {"error": "Geçersiz Host başlığı."})
                return False
            aktif_port = self.server.server_address[1]
            if gelen_port is not None and gelen_port != aktif_port:
                self._json_gonder(HTTPStatus.FORBIDDEN, {"error": "Geçersiz Host portu."})
                return False
            return True

        def _csrf_ve_origin_dogrula(self) -> bool:
            """POST isteklerinde oturum bazlı X-CSRF-Token ve (varsa) Origin başlığını doğrular (#120)."""
            origin = (self.headers.get("Origin") or "").strip()
            if origin:
                parsed = urlparse(origin)
                o_host = (parsed.hostname or "").lower()
                aktif_port = self.server.server_address[1]
                if parsed.scheme not in ("http", "https") or o_host not in izinli_hostlar:
                    self._json_gonder(HTTPStatus.FORBIDDEN, {"error": "Geçersiz Origin başlığı."})
                    return False
                if parsed.port is not None and parsed.port != aktif_port:
                    self._json_gonder(HTTPStatus.FORBIDDEN, {"error": "Geçersiz Origin portu."})
                    return False

            gelen_token = (self.headers.get("X-CSRF-Token") or "").strip()
            if not gelen_token or not secrets.compare_digest(gelen_token, yonetici.csrf_token):
                self._json_gonder(HTTPStatus.FORBIDDEN, {"error": "Geçersiz veya eksik CSRF belirteci."})
                return False
            return True

        def _govde_ham_oku(self) -> bytes:
            """İstek gövdesini her durumda soketten okur. Okunmadan 403 ile kapatılan bağlantıda
            Windows RST gönderir ve istemci 403 yerine ConnectionAbortedError (WinError 10053) görür."""
            try:
                uzunluk = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return b""
            return self.rfile.read(uzunluk) if uzunluk > 0 else b""

        @staticmethod
        def _govde_coz(ham: bytes) -> Dict[str, Any]:
            metin = ham.decode("utf-8")
            return json.loads(metin) if metin.strip() else {}

        def do_GET(self) -> None:
            if not self._host_dogrula():
                return
            yol = urlparse(self.path).path
            if yol in ("/", "/index.html"):
                sayfa = HTML_SAYFASI.replace("__CSRF_TOKEN__", yonetici.csrf_token)
                govde = sayfa.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-CSRF-Token", yonetici.csrf_token)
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
                ham_oid = unquote(yol.split("/api/runs/", 1)[1])
                oid = ham_oid.strip("/")
                if "/" in oid or not gecerli_oturum_id_mi(oid):
                    self._json_gonder(HTTPStatus.BAD_REQUEST, {"error": "Geçersiz oturum kimliği."})
                    return
                veri = yonetici.kosu_durumu(oid)
                if veri is None:
                    self._json_gonder(HTTPStatus.NOT_FOUND, {"error": "Oturum bulunamadı."})
                else:
                    self._json_gonder(HTTPStatus.OK, veri)
                return
            self._json_gonder(HTTPStatus.NOT_FOUND, {"error": "Bilinmeyen uç nokta."})

        def do_POST(self) -> None:
            ham_govde = self._govde_ham_oku()  # reddetmeden önce oku (bkz. _govde_ham_oku)
            if not self._host_dogrula():
                return
            if not self._csrf_ve_origin_dogrula():
                return
            yol = urlparse(self.path).path
            try:
                veri = self._govde_coz(ham_govde)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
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
                if yol.startswith("/api/runs/") and yol.endswith("/cancel"):
                    parca = unquote(yol[len("/api/runs/") : -len("/cancel")]).strip("/")
                    if "/" in parca or not gecerli_oturum_id_mi(parca):
                        self._json_gonder(HTTPStatus.BAD_REQUEST, {"error": "Geçersiz oturum kimliği."})
                        return
                    iptal_edildi = yonetici.kosu_iptal_et(parca)
                    if not iptal_edildi:
                        self._json_gonder(HTTPStatus.NOT_FOUND, {"error": "Çalışan oturum bulunamadı."})
                    else:
                        self._json_gonder(HTTPStatus.OK, {"ok": True, "oturum_id": parca, "durum": "iptal_istendi"})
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
