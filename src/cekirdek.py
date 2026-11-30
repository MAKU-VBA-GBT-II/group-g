#!/usr/bin/env python3
"""PrimeBee Çekirdek — Zed ACP (Agent Client Protocol) İstemcisi ve Yöneticisi.

Bu modül, Duyuru 10 ve 11 standartlarına uygun olarak:
- config.json üzerinden seçilen ACP aracını alt süreç (subprocess) olarak başlatır.
- stdin/stdout üzerinden JSON-RPC 2.0 protokolüyle iletişim kurar (initialize, session/new, session/prompt).
- Ajanın izin isteklerini yakalar, izin politikasını veya kullanıcı onayını yönetir.
- Canlı ilerlemeyi ve araç çalıştırma izlerini terminalde gösterir.
- Tüm oturum adımlarını ISO 8601 zaman damgalarıyla logs/session.jsonl kütüğüne kaydeder.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


def utc_now() -> str:
    """ISO 8601 UTC zaman damgası döner."""
    return datetime.now(timezone.utc).isoformat()


def _guvenli_yazdir(metin: str, **kwargs) -> None:
    """Windows CP1254 veya farklı terminal kodlamalarında UnicodeEncodeError vermeden yazdırır."""
    try:
        print(metin, **kwargs)
    except UnicodeEncodeError:
        kodlama = sys.stdout.encoding or "ascii"
        guvenli = metin.encode(kodlama, errors="replace").decode(kodlama)
        print(guvenli, **kwargs)


class CekirdekACP:
    def __init__(
        self,
        config_path: Path,
        arac_adi: Optional[str] = None,
        otomatik_onay: bool = False,
    ):
        self.config_path = config_path
        self.config = self._ayarlari_yukle()
        self.arac_adi = arac_adi or self.config.get("aktif_arac", "mock")
        self.otomatik_onay = otomatik_onay
        self.req_id_counter = 0

        # Log yapılandırması
        log_dizini = Path(self.config.get("log_dizini", "logs"))
        log_dizini.mkdir(parents=True, exist_ok=True)
        self.log_dosyasi = Path(self.config.get("oturum_log_dosyasi", log_dizini / "session.jsonl"))

        self.proc: Optional[subprocess.Popen] = None
        self.session_id: Optional[str] = None

    def _ayarlari_yukle(self) -> Dict[str, Any]:
        """Ayar dosyasını (config.json) okur."""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Ayar dosyası bulunamadı: {self.config_path}")
        with open(self.config_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def log_yaz(self, event: str, data: Dict[str, Any]) -> None:
        """Oturum olayını logs/session.jsonl dosyasına JSONL formatında kaydeder."""
        kayit = {
            "timestamp": utc_now(),
            "arac": self.arac_adi,
            "session_id": self.session_id,
            "event": event,
            "data": data,
        }
        with open(self.log_dosyasi, "a", encoding="utf-8") as f:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")

    def _sonraki_id(self) -> int:
        self.req_id_counter += 1
        return self.req_id_counter

    def _mesaj_gonder(self, msg: Dict[str, Any]) -> None:
        """Ajanın stdin kanalına JSON-RPC satırı yazar."""
        if not self.proc or not self.proc.stdin:
            raise RuntimeError("Ajan alt süreci çalışmıyor!")
        satir = json.dumps(msg, ensure_ascii=False)
        self.proc.stdin.write(satir + "\n")
        self.proc.stdin.flush()

    def _mesaj_oku(self) -> Optional[Dict[str, Any]]:
        """Ajanın stdout kanalından tek bir JSON-RPC satırı okur."""
        if not self.proc or not self.proc.stdout:
            raise RuntimeError("Ajan alt süreci çalışmıyor!")
        satir = self.proc.stdout.readline()
        if not satir:
            return None
        satir = satir.strip()
        if not satir:
            return None
        return json.loads(satir)

    def ajani_baslat(self) -> None:
        """Ayar dosyasından seçilen ACP aracını alt süreç olarak başlatır."""
        araclar = self.config.get("araclar", {})
        if self.arac_adi not in araclar:
            raise ValueError(
                f"Tanımsız ACP aracı: '{self.arac_adi}'. "
                f"Kullanılabilir: {list(araclar.keys())}"
            )

        arac_bilgi = araclar[self.arac_adi]
        komut = [arac_bilgi["komut"]] + arac_bilgi.get("args", [])
        print(f"\n[Çekirdek] ACP Aracı Başlatılıyor: {arac_bilgi.get('tanim', self.arac_adi)}")
        print(f"[Çekirdek] Çalıştırılan Komut: {' '.join(komut)}")

        alt_env = dict(os.environ)
        alt_env["PYTHONIOENCODING"] = "utf-8"
        alt_env["PYTHONUTF8"] = "1"

        self.proc = subprocess.Popen(
            komut,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=str(self.config_path.parent),
            env=alt_env,
        )

        self.log_yaz("process_started", {
            "arac_adi": self.arac_adi,
            "komut": komut,
            "pid": self.proc.pid,
        })

    def acp_el_sikisma(self) -> Dict[str, Any]:
        """Zed ACP 'initialize' çağrısını yürütür."""
        init_id = self._sonraki_id()
        init_req = {
            "jsonrpc": "2.0",
            "id": init_id,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "clientInfo": {
                    "name": "PrimeBee-Cekirdek",
                    "version": "1.0.0",
                },
                "capabilities": {
                    "fs": {"readFile": True, "writeFile": True},
                    "terminal": True,
                },
            },
        }

        self.log_yaz("initialize_request", init_req)
        self._mesaj_gonder(init_req)

        resp = self._mesaj_oku()
        if not resp or resp.get("id") != init_id:
            raise RuntimeError(f"Beklenmeyen initialize yanıtı: {resp}")

        self.log_yaz("initialize_response", resp.get("result", {}))
        agent_info = resp.get("result", {}).get("agentInfo", {})
        print(f"[Çekirdek] ACP Bağlantısı Kuruldu: {agent_info.get('name')} (v{agent_info.get('version')})")

        # 'initialized' bildirimi gönder
        self._mesaj_gonder({
            "jsonrpc": "2.0",
            "method": "initialized",
            "params": {},
        })
        return resp.get("result", {})

    def oturum_olustur(self) -> str:
        """Zed ACP 'session/new' çağrısını yürütür."""
        sess_id_req = self._sonraki_id()
        req = {
            "jsonrpc": "2.0",
            "id": sess_id_req,
            "method": "session/new",
            "params": {
                "cwd": str(self.config_path.parent.resolve()),
                "mcpServers": [],
            },
        }

        self.log_yaz("session_new_request", req)
        self._mesaj_gonder(req)

        resp = self._mesaj_oku()
        if not resp or resp.get("id") != sess_id_req:
            raise RuntimeError(f"Beklenmeyen session/new yanıtı: {resp}")

        self.session_id = resp.get("result", {}).get("sessionId")
        self.log_yaz("session_created", {"session_id": self.session_id})
        print(f"[Çekirdek] Yeni Oturum Açıldı: {self.session_id}")
        return self.session_id

    def izin_karari_ver(self, tool_name: str, params: Dict[str, Any], aciklama: str) -> str:
        """Ajanın izin isteğine onay veya red kararı verir."""
        izin_pol = self.config.get("izin_politikasi", {})
        oto_onaylanan = izin_pol.get("otomatik_onaylanan_araclar", [])

        if self.otomatik_onay or tool_name in oto_onaylanan:
            print(f"[İzin Yönetimi] '{tool_name}' aracı otomatik olarak ONAYLANDI.")
            return "allow"

        print("\n" + "=" * 60)
        print(" [İZİN İSTEĞİ] Ajan bir bilgisayar aracı çalıştırmak istiyor:")
        print(f"   Araç: {tool_name}")
        print(f"   Açıklama: {aciklama}")
        if "command" in params:
            print(f"   Çalıştırılacak Komut: {params['command']}")
        print("=" * 60)

        # Terminalden kullanıcıya sor
        if sys.stdin.isatty():
            cevap = input("Bu komutun çalıştırılmasına izin veriyor musunuz? [e/H]: ").strip().lower()
            if cevap in ["e", "evet", "y", "yes"]:
                return "allow"
            return "deny"
        else:
            # Etkileşimsiz ortamda varsayılan politika
            varsayilan = izin_pol.get("varsayilan_karar", "deny")
            karar = "allow" if varsayilan == "allow" else "deny"
            print(f"[İzin Yönetimi] Etkileşimsiz ortam — Politika gereği: {karar}")
            return karar

    def gorev_calistir(self, gorev_metni: str) -> Dict[str, Any]:
        """Ajana görev promptu verir ve izin/ilerleme döngüsünü yönetir."""
        prompt_id = self._sonraki_id()
        prompt_req = {
            "jsonrpc": "2.0",
            "id": prompt_id,
            "method": "session/prompt",
            "params": {
                "sessionId": self.session_id,
                "prompt": [{"type": "text", "text": gorev_metni}],
            },
        }

        print(f"\n[Çekirdek] Görev Gönderildi: \"{gorev_metni}\"")
        self.log_yaz("session_prompt", {"prompt": gorev_metni})
        self._mesaj_gonder(prompt_req)

        # Yanıt ve izin döngüsü
        while True:
            mesaj = self._mesaj_oku()
            if not mesaj:
                break

            # 1. Ajan izin istiyorsa:
            if mesaj.get("method") == "session/requestPermission":
                perm_id = mesaj.get("id")
                params = mesaj.get("params", {})
                tool = params.get("tool", "bilinmeyen")
                tool_params = params.get("params", {})
                aciklama = params.get("description", "")

                self.log_yaz("permission_requested", {
                    "tool": tool,
                    "params": tool_params,
                    "description": aciklama,
                })

                karar = self.izin_karari_ver(tool, tool_params, aciklama)
                self.log_yaz("permission_decision", {"tool": tool, "decision": karar})

                # Kararı ajana ilet
                self._mesaj_gonder({
                    "jsonrpc": "2.0",
                    "id": perm_id,
                    "result": {"decision": karar},
                })

            # 2. Canlı ilerleme bildirimi geliyorsa:
            elif mesaj.get("method") == "session/update":
                update = mesaj.get("params", {}).get("update", {})
                u_type = update.get("type")
                if u_type == "progress":
                    _guvenli_yazdir(f"  * [Canlı İlerleme] {update.get('message')}")
                elif u_type == "tool_result":
                    _guvenli_yazdir(f"  + [Araç Çıktısı] {update.get('tool')}: Başarılı={update.get('success')}")
                self.log_yaz("session_update", update)

            # 3. Prompt'un nihai yanıtı geldiyse:
            elif mesaj.get("id") == prompt_id:
                sonuc = mesaj.get("result", {})
                self.log_yaz("session_completed", sonuc)
                print("\n[Çekirdek] Ajan Görevi Tamamladı!")
                print(f"  Durum: {sonuc.get('status')}")
                if "summary" in sonuc:
                    print(f"  Özet: {sonuc.get('summary')}")
                if "command_executed" in sonuc:
                    print(f"  Çalıştırılan Komut: {sonuc.get('command_executed')}")
                return sonuc

        return {}

    def kapat(self) -> None:
        """Alt süreci düzgünce sonlandırır."""
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
            self.log_yaz("process_terminated", {"returncode": self.proc.returncode})


def main() -> int:
    parser = argparse.ArgumentParser(description="PrimeBee Zed ACP Çekirdek İstemcisi")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.json"),
        help="Ayar dosyası yolu (varsayılan: config.json)",
    )
    parser.add_argument(
        "--arac",
        type=str,
        default=None,
        help="Kullanılacak ACP aracı (mock, vibe, claude, codex)",
    )
    parser.add_argument(
        "--otomatik-onay",
        action="store_true",
        help="İzin isteklerini otomatik olarak onayla",
    )
    parser.add_argument(
        "--gorev",
        type=str,
        default="Lütfen PrimeBee kampanya simülasyonunu (src/simulasyon.py) çalıştırıp çıktı durumunu özetle.",
        help="Ajana verilecek test görevi",
    )
    args = parser.parse_args()

    cekirdek = CekirdekACP(
        config_path=args.config,
        arac_adi=args.arac,
        otomatik_onay=args.otomatik_onay,
    )

    try:
        cekirdek.ajani_baslat()
        cekirdek.acp_el_sikisma()
        cekirdek.oturum_olustur()
        sonuc = cekirdek.gorev_calistir(args.gorev)
        print(f"\n[Çekirdek] Oturum günlüğü kaydedildi: {cekirdek.log_dosyasi}")
        return 0 if sonuc.get("status") == "completed" else 1
    except Exception as e:
        print(f"\n[HATA] Çekirdek çalışırken bir hata oluştu: {e}", file=sys.stderr)
        return 1
    finally:
        cekirdek.kapat()


if __name__ == "__main__":
    sys.exit(main())
