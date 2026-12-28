#!/usr/bin/env python3
"""Zed ACP (Agent Client Protocol) v1 Uyumlu Yerel Test ve Demo Ajanı.

Bu betik, agentclientprotocol.com v1 standardına uygun olarak stdin/stdout
üzerinden JSON-RPC 2.0 mesajlaşması yürütür:
- initialize (protocolVersion: 1)
- session/new
- session/prompt
- session/request_permission (options + outcome.optionId)
- session/update (tool_call, tool_call_update, agent_message_chunk)

Desteklenen test akışları:
1. Hafta 1 tekil simülasyon testi (src/simulasyon.py)
2. Hafta 2 üç ajanlı orkestrasyon testleri ([PRIMEBEE-AJAN1], [PRIMEBEE-AJAN2], [PRIMEBEE-AJAN3]):
   - Ajan 1: sözleşmeye uygun taze test verisi üretir (veya PRIMEBEE_MOCK_MODE=ajan2_red_sonra_onay
     modunda ilk turda kasıtlı eksik/bayat veri yazıp red sonrası düzeltir).
   - PRIMEBEE_MOCK_MODE=ajan3_bant_disi_sonra_onay: ilk turda Ajan 2 çıktısındaki bir ürünü fiyat
     bandı dışına taşır; Ajan 3 reddeder, ikinci turda Ajan 2'nin değiştirilmemiş çıktısı onaylanır.
   - Ajan 2 ve Ajan 3: gerçek src/ajan2_calistir.py ve src/ajan3_calistir.py betiklerini
     izin onayı alarak çalıştırır.
"""

import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if sys.platform == "win32":
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def utc_iso_sec(offset_hours: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=offset_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def send_message(msg: dict) -> None:
    line = json.dumps(msg, ensure_ascii=False)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _prompt_metnini_al(params: dict) -> str:
    prompt = params.get("prompt", [])
    if isinstance(prompt, str):
        return prompt
    if isinstance(prompt, list):
        return "\n".join(
            parca.get("text", "") for parca in prompt if isinstance(parca, dict)
        )
    return ""


def _komut_satirini_cikar(prompt_metni: str) -> str:
    eslesme = re.search(r"^KOMUT:\s*(.+)$", prompt_metni, re.MULTILINE)
    return eslesme.group(1).strip() if eslesme else ""


def _cikti_yolunu_cikar(komut: str) -> str:
    try:
        parcalar = shlex.split(komut)
    except ValueError:
        parcalar = komut.split()
    for i, p in enumerate(parcalar):
        if p == "--cikti" and i + 1 < len(parcalar):
            return parcalar[i + 1]
    return "data/ajan1-cikti.json"


def _arg_degeri(komut: str, bayrak: str, varsayilan: str) -> str:
    try:
        parcalar = shlex.split(komut)
    except ValueError:
        parcalar = komut.split()
    for i, p in enumerate(parcalar):
        if p == bayrak and i + 1 < len(parcalar):
            return parcalar[i + 1]
    return varsayilan


def _ajan1_mock_yaz(komut: str, tur: int, red_turu: int) -> tuple[bool, str]:
    """Ajan 1 için sözleşmeye uygun (veya test moduna göre hatalı) JSON zarfı üretir."""
    mock_mode = os.environ.get("PRIMEBEE_MOCK_MODE", "onay")
    cikti_yol = Path(_cikti_yolunu_cikar(komut))
    kategori = _arg_degeri(komut, "--kategori", "Moda")
    bolge = _arg_degeri(komut, "--hedef_bolge", "TR-Marmara")
    mod = _arg_degeri(komut, "--mod", "genel")
    perakendeci = _arg_degeri(komut, "--hedef-perakendeci", "A101")
    try:
        fiyat_min = float(_arg_degeri(komut, "--fiyat-min", "150"))
    except ValueError:
        fiyat_min = 150.0
    try:
        fiyat_max = float(_arg_degeri(komut, "--fiyat-max", "750"))
    except ValueError:
        fiyat_max = 750.0
    simdi = utc_iso_sec()

    bozuk_uret = (
        (mock_mode == "ajan2_red_sonra_onay" and red_turu == 0)
        or (mock_mode == "ajan2_ust_sinir")
    )

    if bozuk_uret:
        eski_zaman = utc_iso_sec(offset_hours=-72)
        zarf = {
            "durum": "onay",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan2",
            "zaman_damgasi": simdi,
            "kategori": kategori,
            "toplam_kayit": 1,
            "veriler": [
                {
                    "reklam_id": "RAD-TEST-001",
                    "kaynak": "Google Trends",
                    "uretim_zamani": eski_zaman,
                    "kategori": kategori,
                    "hedef_bolge": bolge,
                    "reklam_baslik": "Bayat Trend Kaydı",
                    "reklam_metni": "72 saat öncesine ait bayat veri.",
                    "reklam_formati": "Metin",
                    "trend_kelime": "kis-sezonu",
                    "trend_puani": None,
                }
            ],
        }
    elif mod == "perakende":
        alt1 = round(min(fiyat_max, max(fiyat_min, fiyat_min + (fiyat_max - fiyat_min) * 0.15)), 2)
        ust1 = round(min(fiyat_max, max(alt1, fiyat_min + (fiyat_max - fiyat_min) * 0.70)), 2)
        alt2 = round(min(fiyat_max, max(fiyat_min, fiyat_min + (fiyat_max - fiyat_min) * 0.25)), 2)
        ust2 = round(min(fiyat_max, max(alt2, fiyat_min + (fiyat_max - fiyat_min) * 0.85)), 2)
        bant1 = f"{int(round(alt1))}–{int(round(ust1))} TL"
        bant2 = f"{int(round(alt2))}–{int(round(ust2))} TL"
        zarf = {
            "durum": "onay",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan2",
            "zaman_damgasi": simdi,
            "kategori": "Moda",
            "toplam_kayit": 2,
            "mod": "perakende",
            "hedef_perakendeci": perakendeci,
            "aktuel_fiyat_min_tl": fiyat_min,
            "aktuel_fiyat_max_tl": fiyat_max,
            "veriler": [
                {
                    "reklam_id": "RAD-TEST-001",
                    "kaynak": "Marka Sitesi",
                    "uretim_zamani": simdi,
                    "kategori": "Moda",
                    "hedef_bolge": bolge,
                    "reklam_baslik": f"Koton Çorap — {perakendeci} aktüel ürün adayı",
                    "reklam_metni": f"Koton Çorap ürünleri {bant1} aralığında listeleniyor (mevsimsel seçim).",
                    "reklam_formati": "Gorsel",
                    "trend_kelime": "corap",
                    "trend_puani": 40,
                    "hedef_perakendeci": perakendeci,
                    "yerli_marka": "Koton",
                    "urun_tipi": "Çorap",
                    "aktuel_fiyat_min_tl": alt1,
                    "aktuel_fiyat_max_tl": ust1,
                    "aktuel_fiyat_bandi_tl": bant1,
                    "trend_gerekcesi": "Bugün Google Trends'te bu ürün tipine ait canlı yükseliş yok; mevsime uygun ürün tipi olarak seçildi (mevsimsel varsayım, trend kanıtı değil).",
                    "trend_kanit": "mevsimsel",
                    "ornek_urunler": [{"ad": "Kadın Mat Görünümlü 40 Den Külotlu Çorap", "fiyat_tl": alt1}],
                    "bant_ici_urun_sayisi": 12,
                },
                {
                    "reklam_id": "RAD-TEST-002",
                    "kaynak": "Marka Sitesi",
                    "uretim_zamani": simdi,
                    "kategori": "Moda",
                    "hedef_bolge": bolge,
                    "reklam_baslik": f"Penti Termal Çorap — {perakendeci} aktüel ürün adayı",
                    "reklam_metni": f"Penti Termal Çorap ürünleri {bant2} aralığında listeleniyor (mevsimsel seçim).",
                    "reklam_formati": "Gorsel",
                    "trend_kelime": "termal-corap",
                    "trend_puani": 40,
                    "hedef_perakendeci": perakendeci,
                    "yerli_marka": "Penti",
                    "urun_tipi": "Termal Çorap",
                    "aktuel_fiyat_min_tl": alt2,
                    "aktuel_fiyat_max_tl": ust2,
                    "aktuel_fiyat_bandi_tl": bant2,
                    "trend_gerekcesi": "Bugün Google Trends'te bu ürün tipine ait canlı yükseliş yok; mevsime uygun ürün tipi olarak seçildi (mevsimsel varsayım, trend kanıtı değil).",
                    "trend_kanit": "mevsimsel",
                    "ornek_urunler": [{"ad": "Kadın Termal Kışlık Çorap", "fiyat_tl": alt2}],
                    "bant_ici_urun_sayisi": 8,
                },
            ],
        }
    else:
        zarf = {
            "durum": "onay",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan2",
            "zaman_damgasi": simdi,
            "kategori": kategori,
            "toplam_kayit": 3,
            "veriler": [
                {
                    "reklam_id": "RAD-TEST-001",
                    "kaynak": "Google Trends",
                    "uretim_zamani": simdi,
                    "kategori": kategori,
                    "hedef_bolge": bolge,
                    "reklam_baslik": "Google Trends TR (Alisveris): kis sezonu mont",
                    "reklam_metni": "Türkiye genelinde son 24 saatte 50 B+ arama hacmiyle öne çıkan kış sezonu mont trendi.",
                    "reklam_formati": "Gorsel",
                    "trend_kelime": "kis-sezonu",
                    "trend_puani": 88,
                },
                {
                    "reklam_id": "RAD-TEST-002",
                    "kaynak": "Google Trends",
                    "uretim_zamani": simdi,
                    "kategori": kategori,
                    "hedef_bolge": bolge,
                    "reklam_baslik": "Google Trends TR (Alisveris): termal iclik",
                    "reklam_metni": "Soğuk havalarda yükselen termal içlik arama trendi.",
                    "reklam_formati": "Metin",
                    "trend_kelime": "termal-iclik",
                    "trend_puani": 76,
                },
                {
                    "reklam_id": "RAD-TEST-003",
                    "kaynak": "Google Trends",
                    "uretim_zamani": simdi,
                    "kategori": kategori,
                    "hedef_bolge": bolge,
                    "reklam_baslik": "Google Trends TR (Genel): kislik bot",
                    "reklam_metni": "Kışlık su geçirmez bot modellerinde yüksek arama ilgisi.",
                    "reklam_formati": "Gorsel",
                    "trend_kelime": "kislik-bot",
                    "trend_puani": 82,
                },
            ],
        }

    cikti_yol.parent.mkdir(parents=True, exist_ok=True)
    cikti_yol.write_text(json.dumps(zarf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True, f"Ajan 1 test çıktısı yazıldı: {cikti_yol} (tur={tur}, bozuk={bozuk_uret})"


def _ilk_oneriyi_bant_disina_cek(komut: str) -> None:
    """Test modu: Ajan 2 çıktısındaki ilk ürünün fiyatını bant dışına taşır; Ajan 3 bunu reddetmelidir."""
    yol = Path(_cikti_yolunu_cikar(komut))
    zarf = json.loads(yol.read_text(encoding="utf-8"))
    zarf["onerilen_kampanyalar"][0]["aktuel_fiyat_bandi_tl"] = "90.000–95.000 TL"
    yol.write_text(json.dumps(zarf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _gercek_python_komutunu_calistir(komut: str) -> tuple[bool, str]:
    """'python ...' veya sys.executable ile başlayan komutu mevcut Python yorumlayıcısıyla çalıştırır."""
    parcalar = shlex.split(komut, posix=(os.name != "nt"))
    if os.name == "nt":
        parcalar = [
            p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'") else p
            for p in parcalar
        ]
    if parcalar and parcalar[0] in ("python", "python3"):
        parcalar[0] = sys.executable
    run_res = subprocess.run(
        parcalar,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
    )
    cikti = (run_res.stdout or "").strip()
    hata = (run_res.stderr or "").strip()
    if run_res.returncode != 0:
        return False, hata or cikti or f"Çıkış kodu: {run_res.returncode}"
    return True, cikti


def run_acp_agent() -> None:
    session_id = None
    perm_counter = 0

    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            req = json.loads(raw_line)
        except json.JSONDecodeError:
            continue

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "initialize":
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": 1,
                    "agentInfo": {
                        "name": "PrimeBee-ZedACP-TestAgent",
                        "title": "PrimeBee Zed ACP v1 Test Ajanı",
                        "version": "2.0.0",
                    },
                    "agentCapabilities": {
                        "loadSession": False,
                    },
                },
            }
            send_message(res)

        elif method == "session/new":
            session_id = f"sess-primebee-{os.environ.get('PRIMEBEE_AKTIF_AJAN', '001')}"
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "sessionId": session_id,
                },
            }
            send_message(res)

        elif method == "session/prompt":
            perm_counter += 1
            perm_req_id = f"perm-{perm_counter}"
            tool_call_id = f"call-{perm_counter}"
            prompt_metni = _prompt_metnini_al(params)
            komut_satiri = _komut_satirini_cikar(prompt_metni)
            tur = int(os.environ.get("PRIMEBEE_TUR", "1"))
            red_turu = int(os.environ.get("PRIMEBEE_RED_TURU", "0"))

            if "[PRIMEBEE-AJAN1]" in prompt_metni:
                baslik = "Ajan 1 web veri toplama betiğini çalıştır"
                cmd = komut_satiri or "python src/ajan1_toplayici.py"
                mod = "ajan1"
            elif "[PRIMEBEE-AJAN2]" in prompt_metni:
                baslik = "Ajan 2 birleştirme ve analiz betiğini çalıştır"
                cmd = komut_satiri or "python src/ajan2_calistir.py"
                mod = "ajan2"
            elif "[PRIMEBEE-AJAN3]" in prompt_metni:
                baslik = "Ajan 3 denetim ve nihai çıktı betiğini çalıştır"
                cmd = komut_satiri or "python src/ajan3_calistir.py"
                mod = "ajan3"
            else:
                baslik = "PrimeBee kampanya simülasyonunu çalıştır"
                cmd = f'"{sys.executable}" src/simulasyon.py --kampanya_sayisi 5 --tohum 42'
                mod = "simulasyon"

            # 1. Araç çağrısını bildir (session/update: tool_call)
            send_message({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": session_id,
                    "update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": tool_call_id,
                        "title": baslik,
                        "kind": "execute",
                        "status": "pending",
                        "rawInput": {"command": cmd},
                    },
                },
            })

            # 2. Çekirdek'ten resmi Zed ACP izin isteği (session/request_permission)
            perm_request = {
                "jsonrpc": "2.0",
                "id": perm_req_id,
                "method": "session/request_permission",
                "params": {
                    "sessionId": session_id,
                    "toolCall": {
                        "toolCallId": tool_call_id,
                        "title": baslik,
                        "kind": "execute",
                        "status": "pending",
                        "rawInput": {"command": cmd},
                    },
                    "options": [
                        {"optionId": "allow_once", "name": "Bir kez izin ver", "kind": "allow_once"},
                        {"optionId": "reject_once", "name": "Reddet", "kind": "reject_once"},
                    ],
                },
            }
            send_message(perm_request)

            # 3. İstemcinin kararını bekle
            izin_verildi = False
            for perm_line in sys.stdin:
                perm_line = perm_line.strip()
                if not perm_line:
                    continue
                try:
                    perm_resp = json.loads(perm_line)
                    if perm_resp.get("id") == perm_req_id:
                        result = perm_resp.get("result", {})
                        outcome = result.get("outcome", {})
                        if outcome.get("outcome") == "selected" and outcome.get("optionId") == "allow_once":
                            izin_verildi = True
                        elif result.get("decision") == "allow":
                            izin_verildi = True
                        break
                except json.JSONDecodeError:
                    continue

            # 4. İzin sonucuna göre işlemi yürüt
            if izin_verildi:
                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "tool_call_update",
                            "toolCallId": tool_call_id,
                            "title": baslik,
                            "status": "in_progress",
                        },
                    },
                })

                try:
                    if mod == "ajan1":
                        cmd_success, cmd_stdout = _ajan1_mock_yaz(cmd, tur, red_turu)
                    elif mod in ("ajan2", "ajan3"):
                        cmd_success, cmd_stdout = _gercek_python_komutunu_calistir(cmd)
                        bant_disi = os.environ.get("PRIMEBEE_MOCK_MODE") == "ajan3_bant_disi_sonra_onay"
                        if mod == "ajan2" and cmd_success and bant_disi and red_turu == 0:
                            _ilk_oneriyi_bant_disina_cek(cmd)
                    else:
                        run_res = subprocess.run(
                            cmd,
                            shell=True,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=30,
                        )
                        cmd_success = run_res.returncode == 0
                        cmd_stdout = run_res.stdout.strip()
                except Exception as exc:
                    cmd_success = False
                    cmd_stdout = str(exc)

                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "tool_call_update",
                            "toolCallId": tool_call_id,
                            "title": baslik,
                            "status": "completed" if cmd_success else "failed",
                            "rawOutput": {"stdout": cmd_stdout[:300], "timestamp": utc_now()},
                        },
                    },
                })

                if mod == "simulasyon":
                    ozet = (
                        "PrimeBee kampanya simülasyonu başarıyla çalıştırıldı (5 kampanya üretildi). "
                        f"Çıktı: {cmd_stdout[:150]}"
                    )
                else:
                    ozet = f"{baslik} tamamlandı (başarılı={cmd_success}). Çıktı: {cmd_stdout[:220]}"

                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": ozet},
                        },
                    },
                })

                prompt_result = {
                    "stopReason": "end_turn",
                    "command_executed": cmd,
                    "success": cmd_success,
                }
            else:
                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "tool_call_update",
                            "toolCallId": tool_call_id,
                            "status": "failed",
                        },
                    },
                })
                prompt_result = {
                    "stopReason": "refusal",
                    "reason": "Kullanıcı veya izin politikası araç çalıştırma isteğini reddetti.",
                }

            send_message({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": prompt_result,
            })


if __name__ == "__main__":
    run_acp_agent()
