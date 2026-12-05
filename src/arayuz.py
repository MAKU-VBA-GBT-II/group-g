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
            ozet = ork.calistir(istek, oturum_id=oturum_id)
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
  <title>PrimeBee Çekirdek — Zed ACP 3 Ajanlı Orkestrasyon Paneli</title>
  <style>
    :root {
      --bg: #0f172a; --card: #1e293b; --muted: #94a3b8; --text: #f8fafc;
      --accent: #f59e0b; --ok: #10b981; --err: #ef4444; --info: #38bdf8; --border: #334155;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; background: var(--bg); color: var(--text); }
    header { padding: 16px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
    header h1 { margin: 0; font-size: 1.2rem; color: var(--accent); }
    header span { color: var(--muted); font-size: 0.9rem; }
    main { max-width: 1240px; margin: 20px auto; padding: 0 20px 40px; display: grid; grid-template-columns: 380px 1fr; gap: 20px; }
    @media (max-width: 960px) { main { grid-template-columns: 1fr; } }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px; margin-bottom: 16px; }
    .card h2 { margin: 0 0 12px; font-size: 1rem; color: var(--text); display: flex; justify-content: space-between; align-items: center; }
    label { display: block; font-size: 0.82rem; color: var(--muted); margin: 10px 0 4px; }
    input, select, textarea { width: 100%; background: #0f172a; color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; font: inherit; font-size: 0.9rem; }
    textarea { min-height: 76px; resize: vertical; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    button { background: var(--accent); color: #0f172a; font-weight: 700; border: 0; border-radius: 8px; padding: 10px 14px; cursor: pointer; font-size: 0.9rem; }
    button:hover { filter: brightness(1.08); }
    button.sec { background: #334155; color: var(--text); font-weight: 600; }
    button.ok { background: var(--ok); color: #052e16; }
    button.err { background: var(--err); color: #fff; }
    .steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 12px; }
    .step { border: 1px solid var(--border); border-radius: 10px; padding: 10px; text-align: center; background: #0f172a; }
    .step.active { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
    .step.done { border-color: var(--ok); }
    .step.red { border-color: var(--err); }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 999px; font-size: 0.78rem; background: #334155; color: var(--text); }
    .badge.ok { background: rgba(16,185,129,.2); color: #6ee7b7; }
    .badge.err { background: rgba(239,68,68,.2); color: #fca5a5; }
    .badge.warn { background: rgba(245,158,11,.2); color: #fcd34d; }
    .perm-box { border: 2px solid var(--accent); background: rgba(245,158,11,.08); border-radius: 10px; padding: 14px; margin-bottom: 14px; }
    .perm-box pre, .log-box { background: #020617; border: 1px solid var(--border); border-radius: 8px; padding: 10px; overflow: auto; font-family: ui-monospace, Consolas, monospace; font-size: 0.8rem; }
    .log-box { max-height: 260px; white-space: pre-wrap; word-break: break-word; }
    table { width: 100%; border-collapse: collapse; font-size: 0.84rem; margin-top: 8px; }
    th, td { border-bottom: 1px solid var(--border); padding: 7px 8px; text-align: left; }
    th { color: var(--muted); }
    .run-item { padding: 8px; border: 1px solid var(--border); border-radius: 8px; margin-bottom: 8px; cursor: pointer; background: #0f172a; }
    .run-item:hover { border-color: var(--info); }
    .check-row { display: flex; align-items: center; gap: 8px; margin-top: 10px; }
    .check-row input { width: auto; }
  </style>
</head>
<body>
  <header>
    <h1>PrimeBee Çekirdek — Zed ACP Orkestrasyon Arayüzü</h1>
    <span>Ajan 1 → Ajan 2 → Ajan 3 · Geri Gönderme + İzin Onayı + Birleşik Oturum Kaydı</span>
  </header>
  <main>
    <section>
      <div class="card">
        <h2>1. İş Girişi ve Zed ACP Araç Seçimi</h2>
        <label for="arac">Zed ACP Aracı (config.json)</label>
        <div style="display:flex;gap:8px;">
          <select id="arac"></select>
          <button type="button" class="sec" onclick="ayariKaydet()">Kaydet</button>
        </div>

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

        <div class="check-row">
          <input id="oto_onay" type="checkbox" />
          <label for="oto_onay" style="margin:0;">İzinleri otomatik onayla (işaretsizse ekrandan sorar)</label>
        </div>

        <div style="margin-top:14px;display:flex;gap:8px;">
          <button type="button" style="flex:1;" onclick="kosuBaslat()">Zinciri Başlat</button>
        </div>
      </div>

      <div class="card">
        <h2>Geçmiş Koşular (runs/) <button type="button" class="sec" onclick="gecmisiYukle()">Yenile</button></h2>
        <div id="gecmis_liste" style="color:var(--muted);font-size:0.85rem;">Henüz koşu yok.</div>
      </div>
    </section>

    <section>
      <div id="izin_alani"></div>

      <div class="card">
        <h2>
          2. Canlı İlerleme
          <span id="durum_rozet" class="badge">Hazır</span>
        </h2>
        <div class="steps">
          <div id="st_ajan1" class="step"><strong>Ajan 1</strong><div style="font-size:0.78rem;color:var(--muted);">Web Veri Toplama</div></div>
          <div id="st_ajan2" class="step"><strong>Ajan 2</strong><div style="font-size:0.78rem;color:var(--muted);">Birleştirme & Analiz</div></div>
          <div id="st_ajan3" class="step"><strong>Ajan 3</strong><div style="font-size:0.78rem;color:var(--muted);">Denetim & Çıktı</div></div>
        </div>
        <div style="display:flex;gap:12px;flex-wrap:wrap;font-size:0.85rem;color:var(--muted);margin-bottom:10px;">
          <span>Oturum: <strong id="oid_lbl">-</strong></span>
          <span>Tur: <strong id="tur_lbl">0</strong></span>
          <span>Geri Gönderme: <strong id="red_lbl">0/2</strong></span>
        </div>
        <div id="mesaj_lbl" style="font-size:0.9rem;margin-bottom:10px;">Koşu bekleniyor...</div>
        <label>Ajan Yanıt Akışı</label>
        <div id="yanit_akisi" class="log-box" style="max-height:140px;">-</div>
      </div>

      <div class="card">
        <h2>4. Sonuç ve Birleşik Oturum Kaydı</h2>
        <div id="sonuc_alani" style="font-size:0.88rem;color:var(--muted);">Koşu tamamlandığında nihai kampanya raporu veya kontrollü duruş gerekçesi burada görünür.</div>
        <label style="margin-top:14px;">Birleşik Araç & Olay İzleri (session.jsonl)</label>
        <div id="log_alani" class="log-box">-</div>
      </div>
    </section>
  </main>

  <script>
    let aktifOturumId = null;
    let pollTimer = null;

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
      alert(res.ok ? `config.json güncellendi (aktif_arac: ${arac})` : (res.error || 'Hata'));
    }

    async function kosuBaslat() {
      const payload = {
        arac_adi: document.getElementById('arac').value,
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
      if (!r.ok) { alert(data.error || 'Başlatılamadı'); return; }
      aktifOturumId = data.oturum_id;
      if (pollTimer) clearInterval(pollTimer);
      await durumuGuncelle();
      pollTimer = setInterval(durumuGuncelle, 600);
      gecmisiYukle();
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

    async function durumuGuncelle() {
      if (!aktifOturumId) return;
      const r = await fetch(`/api/runs/${encodeURIComponent(aktifOturumId)}`);
      if (!r.ok) return;
      const d = await r.json();

      document.getElementById('oid_lbl').textContent = d.oturum_id;
      document.getElementById('tur_lbl').textContent = d.tur ?? 0;
      document.getElementById('red_lbl').textContent = `${d.red_turu ?? 0}/${d.max_red_turu ?? 2}`;
      document.getElementById('mesaj_lbl').textContent = d.mesaj || '';

      const rozet = document.getElementById('durum_rozet');
      rozet.textContent = d.durum;
      rozet.className = 'badge ' + (d.durum === 'onay' ? 'ok' : (d.durum === 'calisiyor' ? 'warn' : 'err'));

      ['ajan1', 'ajan2', 'ajan3'].forEach(a => {
        const el = document.getElementById('st_' + a);
        el.className = 'step' + (d.aktif_ajan === a && d.durum === 'calisiyor' ? ' active' : '');
      });
      if (d.ozet && d.ozet.adimlar) {
        for (const ad of d.ozet.adimlar) {
          const el = document.getElementById('st_' + ad.ajan);
          if (el) el.className = 'step ' + (ad.durum === 'onay' ? 'done' : 'red');
        }
      }

      // 3. İzin onay ekranı
      const izinDiv = document.getElementById('izin_alani');
      const bekleyen = d.bekleyen_izinler || [];
      if (bekleyen.length > 0) {
        izinDiv.innerHTML = bekleyen.map(b => `
          <div class="perm-box">
            <strong>3. İzin Onay İsteği (${escapeHtml(b.istek.baglam?.aktif_ajan || 'ajan')})</strong>
            <div style="margin:6px 0;font-size:0.86rem;">Araç: <code>${escapeHtml(b.istek.tool)}</code> (${escapeHtml(b.istek.kind || '-')})</div>
            <pre>${escapeHtml(JSON.stringify(b.istek.params || {}, null, 2))}</pre>
            <div style="display:flex;gap:10px;margin-top:8px;">
              <button type="button" class="ok" onclick="izinYanitla('${b.izin_id}', 'allow')">Onayla</button>
              <button type="button" class="err" onclick="izinYanitla('${b.izin_id}', 'deny')">Reddet</button>
            </div>
          </div>
        `).join('');
      } else {
        izinDiv.innerHTML = '';
      }

      document.getElementById('yanit_akisi').textContent = d.yanit_metni || '-';

      const logSatirlari = (d.olaylar || []).map(o => {
        const b = o.baglam || {};
        return `[${o.timestamp}] [${b.aktif_ajan || '-'} T${b.tur ?? 0} R${b.red_turu ?? 0}] ${o.event}: ${JSON.stringify(o.data)}`;
      });
      document.getElementById('log_alani').textContent = logSatirlari.join('\\n') || '-';

      const sonucDiv = document.getElementById('sonuc_alani');
      if (d.ozet && d.ozet.son_cikti) {
        const sc = d.ozet.son_cikti;
        if (sc.durum === 'onay' && sc.nihai_rapor) {
          const kamp = sc.nihai_rapor.onaylanan_kampanyalar || [];
          sonucDiv.innerHTML = `
            <div class="badge ok" style="margin-bottom:8px;">ONAYLANDI (${kamp.length} kampanya · ${d.ozet.red_turu} geri gönderme)</div>
            <table>
              <thead><tr><th>Kod</th><th>Kanal</th><th>Başlık</th><th>Benzerlik</th><th>Simüle CPA</th><th>Tavan</th></tr></thead>
              <tbody>
                ${kamp.map(k => `<tr>
                  <td>${escapeHtml(k.kampanya_kodu)}</td>
                  <td>${escapeHtml(k.kanal)}</td>
                  <td>${escapeHtml(k.uretilmis_baslik)}</td>
                  <td>${escapeHtml(k.benzerlik_skoru)}</td>
                  <td>${escapeHtml(k.simule_cpa_tl)} TL</td>
                  <td>${escapeHtml(k.hedef_cpa_max)} TL</td>
                </tr>`).join('')}
              </tbody>
            </table>`;
        } else {
          sonucDiv.innerHTML = `
            <div class="badge err" style="margin-bottom:8px;">${escapeHtml(d.durum)}</div>
            <p>${escapeHtml(d.mesaj)}</p>
            <pre class="log-box">${escapeHtml(JSON.stringify(sc, null, 2))}</pre>`;
        }
      }

      if (d.durum !== 'calisiyor' && pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
        gecmisiYukle();
      }
    }

    async function gecmisiYukle() {
      const r = await fetch('/api/runs');
      const liste = await r.json();
      const div = document.getElementById('gecmis_liste');
      if (!liste.length) { div.textContent = 'Henüz kayıtlı koşu yok.'; return; }
      div.innerHTML = liste.map(item => `
        <div class="run-item" onclick="oturumSec('${item.oturum_id}')">
          <div style="display:flex;justify-content:space-between;">
            <strong>${escapeHtml(item.oturum_id)}</strong>
            <span class="badge ${item.durum === 'onay' ? 'ok' : 'err'}">${escapeHtml(item.durum)}</span>
          </div>
          <div style="font-size:0.78rem;color:var(--muted);margin-top:4px;">
            Araç: ${escapeHtml(item.arac)} · Red: ${item.red_turu ?? 0}
          </div>
        </div>
      `).join('');
    }

    function oturumSec(oid) {
      aktifOturumId = oid;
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
