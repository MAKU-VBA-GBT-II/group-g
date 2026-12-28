#!/usr/bin/env python3
"""PrimeBee Çekirdek — Zed ACP (Agent Client Protocol) v1 İstemcisi ve Yöneticisi.

Bu modül, Duyuru 10 ve 11 standartlarına ve resmi Zed ACP spesifikasyonuna
(https://agentclientprotocol.com) uygun olarak:
- config.json üzerinden seçilen Zed ACP aracını (gemini --acp, vibe-acp,
  claude-agent-acp, codex-acp veya mock) alt süreç olarak başlatır.
- stdin/stdout üzerinden JSON-RPC 2.0 protokolüyle iletişim kurar
  (initialize -> session/new -> session/prompt).
- Ajanın izin isteklerini (session/request_permission) ve dosya sistemi
  çağrılarını (fs/read_text_file, fs/write_text_file) yakalar, izin politikası
  veya kullanıcı onayı ile yönetir.
- Ajanın canlı cevabını ve araç çağrısı izlerini (session/update) terminalde
  gösterir.
- Tüm oturum adımlarını ISO 8601 UTC zaman damgalarıyla JSONL kütüğüne kaydeder.
"""

import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ACP_PROTOCOL_VERSION = 1
VARSAYILAN_YANIT_ZAMAN_ASIMI_SN = 300.0

# ACP alt sürecine yerel makineden sızabilecek LLM/sağlayıcı API anahtarları (#120).
# Not: SERPAPI_API_KEY (#136) Ajan 1'in trend verisi çekebilmesi için bilerek burada
# temizlenmez; bunun yerine oturum kayıtlarına sızmaması için yollari_anonimize_et() ile maskelenir.
TEMIZLENECEK_API_ANAHTARLARI = frozenset({
    "OPENAI_API_KEY",
    "CODEX_API_KEY",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "MISTRAL_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_GENERATIVE_AI_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "COHERE_API_KEY",
    "TOGETHER_API_KEY",
    "DEEPSEEK_API_KEY",
    "XAI_API_KEY",
})


class IptalEdildiHatasi(RuntimeError):
    """ACP koşusu kullanıcı tarafından durdurulduğunda/iptal edildiğinde fırlatılır."""

_MUTLAK_KULLANICI_DIZINI_DESENLERI = (
    # Windows file:/// URL veya mutlak kullanıcı profili yolları (mevcut repo dışındaki hesaplar dahil)
    re.compile(r"(?i)file:///[A-Za-z]:/(?:Users|Documents%20and%20Settings)/[^/\s\"'<>)\]]+"),
    re.compile(
        r"(?i)(?<![A-Za-z0-9._:-])/?[A-Za-z]:[/\\]{1,2}(?:Users|Documents and Settings)[/\\]{1,2}[^/\\\s\"'<>)\]]+"
    ),
    # Git Bash / MSYS2 / Cygwin sürücü yolları (ör. /c/Users/..., /mnt/c/Users/...)
    re.compile(
        r"(?i)(?<![A-Za-z0-9._:/-])/(?:mnt/)?[A-Za-z]/(?:Users|Documents and Settings)/[^/\s\"'<>)\]]+"
    ),
    # macOS / Linux file:/// veya mutlak kullanıcı ev dizini yolları
    re.compile(r"file:///(?:Users|home)/[^/\s\"'<>)\]]+"),
    re.compile(r"(?<![A-Za-z0-9._:/-])/(?:Users|home)/[^/\s\"'<>)\]]+"),
)


def _kok_varyantlari(dizin: Path) -> List[str]:
    """Bir dizinin Windows, POSIX, MSYS2 (/c/...) ve file:// URI biçimlerini uzunluk sırasıyla döner."""
    adaylar = set()
    for taban in (dizin, dizin.resolve()):
        str_yol = str(taban)
        if str_yol:
            adaylar.add(str_yol)
            if "\\" in str_yol:
                adaylar.add(str_yol.replace("\\", "\\\\"))
        posix_yol = taban.as_posix()
        if posix_yol:
            adaylar.add(posix_yol)
            # Windows sürücü yolunun Git Bash / MSYS2 (/c/...) ve WSL (/mnt/c/...) biçimleri
            if len(posix_yol) >= 3 and posix_yol[1:3] == ":/" and posix_yol[0].isalpha():
                surucu = posix_yol[0].lower()
                kalan = posix_yol[2:]
                adaylar.add(f"/{surucu}{kalan}")
                adaylar.add(f"/mnt/{surucu}{kalan}")
        try:
            uri_yol = taban.as_uri()
        except ValueError:
            uri_yol = ""
        if uri_yol:
            adaylar.add(uri_yol)
    return sorted((a for a in adaylar if a), key=len, reverse=True)


_GIZLI_ANAHTAR_DESENLERI = (
    (re.compile(r"(?i)([?&]api_key=)[^&\s\"'<>)\]]+"), r"\1<API_KEY>"),
    (re.compile(r"(?i)\b(SERPAPI_API_KEY\s*=\s*)[^\s\"'<>)\]]+"), r"\1<SERPAPI_API_KEY>"),
)


def yollari_anonimize_et(deger: Any, calisma_dizini: Path) -> Any:
    """Repo kökü, repo dışındaki kullanıcı yolları ve API anahtarlarını (SERPAPI_API_KEY / api_key=) maskeler."""
    if isinstance(deger, dict):
        return {anahtar: yollari_anonimize_et(alt, calisma_dizini) for anahtar, alt in deger.items()}
    if isinstance(deger, list):
        return [yollari_anonimize_et(alt, calisma_dizini) for alt in deger]
    if not isinstance(deger, str):
        return deger

    metin = deger
    serpapi_key = (os.environ.get("SERPAPI_API_KEY") or "").strip()
    if len(serpapi_key) >= 6:
        metin = metin.replace(serpapi_key, "<SERPAPI_API_KEY>")
    for desen, yedek in _GIZLI_ANAHTAR_DESENLERI:
        metin = desen.sub(yedek, metin)

    for kok in _kok_varyantlari(calisma_dizini):
        bayrak = re.IGNORECASE if (os.name == "nt" or ":" in kok) else 0
        metin = re.sub(re.escape(kok), lambda _m: "<REPO>", metin, flags=bayrak)

    metin = re.sub(r"(?i)file://+<REPO>", "<REPO>", metin)

    try:
        ev_dizini = Path.home()
    except RuntimeError:
        ev_dizini = None
    if ev_dizini is not None:
        for ev_kok in _kok_varyantlari(ev_dizini):
            bayrak = re.IGNORECASE if (os.name == "nt" or ":" in ev_kok) else 0
            metin = re.sub(re.escape(ev_kok), lambda _m: "<USER_HOME>", metin, flags=bayrak)

    for desen in _MUTLAK_KULLANICI_DIZINI_DESENLERI:
        metin = desen.sub("<USER_HOME>", metin)

    metin = re.sub(r"(?i)file://+<USER_HOME>", "<USER_HOME>", metin)
    return metin


def utc_now() -> str:
    """ISO 8601 UTC zaman damgası döner."""
    return datetime.now(timezone.utc).isoformat()


def _guvenli_yazdir(metin: str, **kwargs: Any) -> None:
    """Windows CP1254 veya farklı terminal kodlamalarında UnicodeEncodeError vermeden yazdırır."""
    try:
        print(metin, **kwargs)
    except UnicodeEncodeError:
        kodlama = sys.stdout.encoding or "ascii"
        guvenli = metin.encode(kodlama, errors="replace").decode(kodlama)
        print(guvenli, **kwargs)


def _secenek_sec(options: List[Dict[str, Any]], karar: str) -> Dict[str, Any]:
    """Zed ACP session/request_permission seçeneklerinden karara uygun outcome döner."""
    if not options:
        return {"outcome": "cancelled"}

    if karar == "allow":
        tercih_sirasi = ("allow_once", "allow_always")
        for kind in tercih_sirasi:
            for opt in options:
                if opt.get("kind") == kind and opt.get("optionId"):
                    return {"outcome": "selected", "optionId": opt["optionId"]}
        for opt in options:
            opt_id = str(opt.get("optionId", ""))
            kind = str(opt.get("kind", ""))
            if "allow" in kind.lower() or "allow" in opt_id.lower() or "proceed" in opt_id.lower():
                return {"outcome": "selected", "optionId": opt_id}
        first_id = options[0].get("optionId")
        return {"outcome": "selected", "optionId": first_id} if first_id else {"outcome": "cancelled"}

    tercih_sirasi = ("reject_once", "reject_always")
    for kind in tercih_sirasi:
        for opt in options:
            if opt.get("kind") == kind and opt.get("optionId"):
                return {"outcome": "selected", "optionId": opt["optionId"]}
    for opt in options:
        opt_id = str(opt.get("optionId", ""))
        kind = str(opt.get("kind", ""))
        if "reject" in kind.lower() or "deny" in opt_id.lower() or "cancel" in opt_id.lower():
            return {"outcome": "selected", "optionId": opt_id}
    return {"outcome": "cancelled"}


class CekirdekACP:
    def __init__(
        self,
        config_path: Path,
        arac_adi: Optional[str] = None,
        otomatik_onay: bool = False,
        log_dosyasi: Optional[Path] = None,
        izin_callback: Optional[Callable[[Dict[str, Any]], str]] = None,
        olay_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        oturum_baglami: Optional[Dict[str, Any]] = None,
        ek_env: Optional[Dict[str, str]] = None,
        yanit_zaman_asimi_sn: Optional[float] = None,
        iptal_event: Optional[threading.Event] = None,
    ):
        self.config_path = Path(config_path)
        self.calisma_dizini = self.config_path.resolve().parent
        self.config = self._ayarlari_yukle()
        self.arac_adi = arac_adi or self.config.get("aktif_arac", "gemini")
        self.otomatik_onay = otomatik_onay
        self.izin_callback = izin_callback
        self.olay_callback = olay_callback
        self.oturum_baglami: Dict[str, Any] = dict(oturum_baglami or {})
        self.ek_env: Dict[str, str] = dict(ek_env or {})
        self.req_id_counter = 0

        if yanit_zaman_asimi_sn is None:
            cfg_timeout = self.config.get("yanit_zaman_asimi_sn", VARSAYILAN_YANIT_ZAMAN_ASIMI_SN)
            self.yanit_zaman_asimi_sn: Optional[float] = float(cfg_timeout) if cfg_timeout is not None else None
        else:
            self.yanit_zaman_asimi_sn = float(yanit_zaman_asimi_sn)
        if self.yanit_zaman_asimi_sn is not None and self.yanit_zaman_asimi_sn <= 0:
            self.yanit_zaman_asimi_sn = None
        self.iptal_event = iptal_event

        if log_dosyasi is not None:
            self.log_dosyasi = Path(log_dosyasi)
            self.log_dosyasi.parent.mkdir(parents=True, exist_ok=True)
        else:
            log_dizini = Path(self.config.get("log_dizini", "logs"))
            if not log_dizini.is_absolute():
                log_dizini = self.calisma_dizini / log_dizini
            log_dizini.mkdir(parents=True, exist_ok=True)
            cfg_log = Path(self.config.get("oturum_log_dosyasi", "logs/session.jsonl"))
            self.log_dosyasi = cfg_log if cfg_log.is_absolute() else (self.calisma_dizini / cfg_log)
            self.log_dosyasi.parent.mkdir(parents=True, exist_ok=True)

        self.proc: Optional[subprocess.Popen] = None
        self.session_id: Optional[str] = None
        self.init_result: Dict[str, Any] = {}
        self.stderr_satirlari: List[str] = []
        self._stderr_thread: Optional[threading.Thread] = None
        self._stdout_kuyruk: Optional[queue.Queue[Optional[str]]] = None
        self._stdout_thread: Optional[threading.Thread] = None
        self._stdout_kaynak: Any = None
        self._mesaj_tamponu: List[str] = []
        self._mesaj_tampon_bicimi: str = "content"

    def _ayarlari_yukle(self) -> Dict[str, Any]:
        """Ayar dosyasını (config.json) okur."""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Ayar dosyası bulunamadı: {self.config_path}")
        with open(self.config_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def baglam_guncelle(self, **kwargs: Any) -> None:
        """Oturum kayıtlarına eklenecek orkestrasyon bağlamını (aktif_ajan, tur vb.) günceller."""
        self.oturum_baglami.update(kwargs)

    def _kayit_yaz(self, event: str, data: Dict[str, Any]) -> None:
        """Oturum olayını anonimleştirerek JSONL kütüğüne yazar."""
        kayit: Dict[str, Any] = {
            "timestamp": utc_now(),
            "arac": self.arac_adi,
            "session_id": self.session_id,
            "event": event,
            "data": self._gizlilik_icin_anonimize_et(data),
        }
        if self.oturum_baglami:
            kayit["baglam"] = self._gizlilik_icin_anonimize_et(dict(self.oturum_baglami))
        with open(self.log_dosyasi, "a", encoding="utf-8") as f:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
        if self.olay_callback is not None:
            try:
                self.olay_callback(kayit)
            except Exception:
                pass

    def _mesaj_tamponunu_bosalt(self, yalnizca_tam_satirlar: bool = False) -> None:
        """Akış hâlindeki agent_message_chunk parçalarını yol bütünlüğü korunarak loga yazar."""
        if not self._mesaj_tamponu:
            return
        birlesik = "".join(self._mesaj_tamponu)
        if yalnizca_tam_satirlar:
            son_satir_sonu = birlesik.rfind("\n")
            if son_satir_sonu == -1:
                return
            yazilacak = birlesik[: son_satir_sonu + 1]
            kalan = birlesik[son_satir_sonu + 1 :]
            self._mesaj_tamponu = [kalan] if kalan else []
        else:
            yazilacak = birlesik
            self._mesaj_tamponu = []

        if not yazilacak:
            return

        if self._mesaj_tampon_bicimi == "delta":
            guncelleme: Dict[str, Any] = {
                "sessionUpdate": "agent_message_chunk",
                "delta": yazilacak,
            }
        else:
            guncelleme = {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": yazilacak},
            }
        self._kayit_yaz("session_update", guncelleme)

    def log_yaz(self, event: str, data: Dict[str, Any]) -> None:
        """Oturum olayını JSONL formatında kaydeder."""
        self._mesaj_tamponunu_bosalt()
        self._kayit_yaz(event, data)

    def _gizlilik_icin_anonimize_et(self, deger: Any) -> Any:
        """Çalışma dizini ve repo dışındaki mutlak kullanıcı yollarını oturum kayıtlarında gizler."""
        return yollari_anonimize_et(deger, self.calisma_dizini)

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

    def _stdout_dinle(self, akis: Any, kuyruk: "queue.Queue[Optional[str]]") -> None:
        """Alt sürecin stdout satırlarını zaman aşımı/iptal destekli kuyruğa aktarır."""
        try:
            while True:
                satir = akis.readline()
                if not satir:
                    break
                kuyruk.put(satir)
        except (StopIteration, OSError, ValueError):
            pass
        finally:
            kuyruk.put(None)

    def _stdout_okuyucu_hazirla(self) -> "queue.Queue[Optional[str]]":
        """Aktif alt süreç stdout akışı için arka plan okuyucu iş parçacığını hazırlar."""
        if not self.proc or not self.proc.stdout:
            raise RuntimeError("Ajan alt süreci çalışmıyor!")
        if self._stdout_kuyruk is None or self._stdout_kaynak is not self.proc.stdout:
            kuyruk: "queue.Queue[Optional[str]]" = queue.Queue()
            self._stdout_kuyruk = kuyruk
            self._stdout_kaynak = self.proc.stdout
            self._stdout_thread = threading.Thread(
                target=self._stdout_dinle,
                args=(self.proc.stdout, kuyruk),
                daemon=True,
            )
            self._stdout_thread.start()
        return self._stdout_kuyruk

    def _mesaj_oku(
        self,
        bitis_zamani: Optional[float] = None,
        zaman_asimi_sn: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Ajanın stdout kanalından zaman aşımı ve iptal destekli JSON-RPC mesajı okur."""
        if not self.proc or not self.proc.stdout:
            raise RuntimeError("Ajan alt süreci çalışmıyor!")

        kuyruk = self._stdout_okuyucu_hazirla()
        while True:
            if self.iptal_event is not None and self.iptal_event.is_set():
                self.log_yaz("process_cancelled", {"mesaj": "Koşu kullanıcı tarafından durduruldu."})
                self.kapat(zorla=True)
                raise IptalEdildiHatasi("Koşu kullanıcı tarafından durduruldu.")

            bekleme = 0.2
            if bitis_zamani is not None:
                kalan = bitis_zamani - time.monotonic()
                if kalan <= 0:
                    sure = zaman_asimi_sn if zaman_asimi_sn is not None else (self.yanit_zaman_asimi_sn or 0.0)
                    self.log_yaz("rpc_timeout", {"zaman_asimi_sn": sure})
                    self.kapat(zorla=True)
                    raise TimeoutError(
                        f"ACP alt süreci zaman aşımına uğradı ({sure:.1f} sn); alt süreç temizce sonlandırıldı."
                    )
                bekleme = min(0.2, kalan)

            try:
                satir = kuyruk.get(timeout=bekleme)
            except queue.Empty:
                continue

            if satir is None:
                return None
            temiz = satir.strip()
            if not temiz:
                continue
            try:
                mesaj = json.loads(temiz)
            except json.JSONDecodeError:
                self.log_yaz("stdout_non_json", {"line": temiz[:500]})
                continue
            if isinstance(mesaj, dict):
                return mesaj

    def _stderr_dinle(self) -> None:
        """Alt sürecin stderr çıktısını deadlock oluşmadan arka planda okur."""
        if not self.proc or not self.proc.stderr:
            return
        try:
            for satir in self.proc.stderr:
                temiz = satir.rstrip("\r\n")
                if temiz:
                    self.stderr_satirlari.append(temiz)
                    if len(self.stderr_satirlari) > 200:
                        self.stderr_satirlari.pop(0)
        except Exception:
            pass

    def _venv_bin_dizinleri(self) -> List[Path]:
        """Depo içindeki izole .venv ve (varsa) aktif sanal ortamın çalıştırılabilir dizinleri."""
        dizinler: List[Path] = []
        alt_klasor = "Scripts" if os.name == "nt" else "bin"
        yerel = self.calisma_dizini / ".venv" / alt_klasor
        if yerel.is_dir():
            dizinler.append(yerel)
        if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
            aktif = Path(sys.executable).resolve().parent
            if all(aktif != d.resolve() for d in dizinler):
                dizinler.append(aktif)
        return dizinler

    def alt_surec_ortami(self) -> Dict[str, str]:
        """ACP alt sürecinin ortamı: sağlayıcı API anahtarları temiz, .venv PATH başında, UTF-8 zorunlu."""
        alt_env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() not in TEMIZLENECEK_API_ANAHTARLARI
        }
        venv_dizinleri = self._venv_bin_dizinleri()
        if venv_dizinleri:
            mevcut = alt_env.get("PATH", "")
            alt_env["PATH"] = os.pathsep.join([str(d) for d in venv_dizinleri] + ([mevcut] if mevcut else []))
            alt_env["VIRTUAL_ENV"] = str(venv_dizinleri[0].parent)
        alt_env["PYTHONIOENCODING"] = "utf-8"
        alt_env["PYTHONUTF8"] = "1"
        for k, v in self.ek_env.items():
            alt_env[str(k)] = str(v)
        return alt_env

    def _komut_listesi_coz(self, komut_adi: str, args: List[str], path: Optional[str] = None) -> List[str]:
        """Komutu ve argümanlarını çözer; kurulu ACP adaptörü varsa npx yerine doğrudan onu kullanır."""
        if komut_adi == "npx":
            for i, arg in enumerate(args):
                if arg.startswith("@agentclientprotocol/"):
                    paket = arg.split("/", 1)[1].split("@", 1)[0]
                    dogrudan = shutil.which(paket, path=path)
                    if dogrudan:
                        return [dogrudan] + list(args[i + 1:])
                    break
        return [self._komut_coz(komut_adi, path)] + list(args)

    def _komut_coz(self, komut_adi: str, path: Optional[str] = None) -> str:
        """Windows/macOS/Linux ortamında çalıştırılabilir komut yolunu çözer (npx.cmd, .exe dâhil)."""
        if komut_adi in ("python", "python3"):
            return sys.executable
        bulunan = shutil.which(komut_adi, path=path)
        if bulunan:
            return bulunan
        if os.name == "nt":
            for uzanti in (".cmd", ".exe", ".bat"):
                bulunan = shutil.which(komut_adi + uzanti, path=path)
                if bulunan:
                    return bulunan
            if komut_adi == "agy":
                yerel_agy = Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
                if yerel_agy.exists():
                    return str(yerel_agy)
        return komut_adi

    def ajani_baslat(self) -> None:
        """Ayar dosyasından seçilen Zed ACP aracını alt süreç olarak başlatır."""
        araclar = self.config.get("araclar", {})
        if self.arac_adi not in araclar:
            raise ValueError(
                f"Tanımsız ACP aracı: '{self.arac_adi}'. "
                f"Kullanılabilir: {list(araclar.keys())}"
            )

        arac_bilgi = araclar[self.arac_adi]
        ham_komut = [arac_bilgi["komut"]] + list(arac_bilgi.get("args", []))
        alt_env = self.alt_surec_ortami()
        cozulen_komut = self._komut_listesi_coz(
            arac_bilgi["komut"], list(arac_bilgi.get("args", [])), alt_env.get("PATH")
        )

        _guvenli_yazdir(f"\n[Çekirdek] ACP Aracı Başlatılıyor: {arac_bilgi.get('tanim', self.arac_adi)}")
        _guvenli_yazdir(f"[Çekirdek] Çalıştırılan Komut: {' '.join(ham_komut)}")

        try:
            self.proc = subprocess.Popen(
                cozulen_komut,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=str(self.calisma_dizini),
                env=alt_env,
            )
        except FileNotFoundError as exc:
            raise FileNotFoundError(
                f"ACP aracı bulunamadı: '{arac_bilgi['komut']}'. "
                "Lütfen ilgili CLI aracının kurulu ve PATH içinde olduğunu doğrulayın."
            ) from exc

        self._stderr_thread = threading.Thread(target=self._stderr_dinle, daemon=True)
        self._stderr_thread.start()
        self._stdout_okuyucu_hazirla()

        self.log_yaz("process_started", {
            "arac_adi": self.arac_adi,
            "komut": ham_komut,
            "pid": self.proc.pid,
        })

    def _bitis_zamani_hesapla(self, zaman_asimi_sn: Optional[float] = None) -> tuple[Optional[float], Optional[float]]:
        """Aktif zaman aşımı süresi ve tekdüze saat bitiş eşiğini döner."""
        sure = self.yanit_zaman_asimi_sn if zaman_asimi_sn is None else float(zaman_asimi_sn)
        if sure is None or sure <= 0:
            return None, None
        return sure, time.monotonic() + sure

    def _yanit_bekle(self, beklenen_id: int, zaman_asimi_sn: Optional[float] = None) -> Dict[str, Any]:
        """Belirli bir JSON-RPC istek ID'sine karşılık gelen yanıtı zaman aşımıyla bekler."""
        sure, bitis_zamani = self._bitis_zamani_hesapla(zaman_asimi_sn)
        while True:
            mesaj = self._mesaj_oku(bitis_zamani=bitis_zamani, zaman_asimi_sn=sure)
            if mesaj is None:
                stderr_ozet = " | ".join(self.stderr_satirlari[-5:])
                raise RuntimeError(
                    f"ACP alt süreci yanıt vermeden kapandı (istek id={beklenen_id}). "
                    f"Stderr: {stderr_ozet}"
                )
            if mesaj.get("id") == beklenen_id and ("result" in mesaj or "error" in mesaj):
                if "error" in mesaj:
                    hata = mesaj["error"]
                    self.log_yaz("rpc_error", {"id": beklenen_id, "error": hata})
                    raise RuntimeError(f"ACP RPC Hatası: {hata}")
                return mesaj
            if mesaj.get("method"):
                bas = time.monotonic()
                self._gelen_bildirim_veya_istek_isle(mesaj)
                # İzin/dosya onayında kullanıcının bekleme süresi zaman aşımından düşülmez
                if bitis_zamani is not None and mesaj.get("method") in (
                    "session/request_permission",
                    "session/requestPermission",
                    "fs/read_text_file",
                    "fs/write_text_file",
                ):
                    bitis_zamani += time.monotonic() - bas

    def acp_el_sikisma(self) -> Dict[str, Any]:
        """Zed ACP v1 'initialize' çağrısını yürütür."""
        init_id = self._sonraki_id()
        init_req = {
            "jsonrpc": "2.0",
            "id": init_id,
            "method": "initialize",
            "params": {
                "protocolVersion": ACP_PROTOCOL_VERSION,
                "clientInfo": {
                    "name": "PrimeBee-Cekirdek",
                    "version": "1.1.0",
                },
                "clientCapabilities": {
                    "fs": {
                        "readTextFile": True,
                        "writeTextFile": True,
                    },
                    "terminal": False,
                },
            },
        }

        self.log_yaz("initialize_request", init_req)
        self._mesaj_gonder(init_req)

        resp = self._yanit_bekle(init_id)
        result = resp.get("result", {})
        ajan_protokolu = result.get("protocolVersion")
        if ajan_protokolu != ACP_PROTOCOL_VERSION:
            raise RuntimeError(
                f"Zed ACP sürüm uyumsuzluğu: istemci v{ACP_PROTOCOL_VERSION}, "
                f"ajan v{ajan_protokolu if ajan_protokolu is not None else 'bilinmiyor'}."
            )
        self.init_result = result
        self.log_yaz("initialize_response", result)

        agent_info = result.get("agentInfo", {})
        ad = agent_info.get("title") or agent_info.get("name") or self.arac_adi
        surum = agent_info.get("version") or "bilinmiyor"
        _guvenli_yazdir(
            f"[Çekirdek] ACP Bağlantısı Kuruldu: {ad} (v{surum}, protokol v{result.get('protocolVersion')})"
        )
        return result

    def oturum_olustur(self) -> str:
        """Zed ACP 'session/new' çağrısını yürütür."""
        sess_id_req = self._sonraki_id()
        req = {
            "jsonrpc": "2.0",
            "id": sess_id_req,
            "method": "session/new",
            "params": {
                "cwd": str(self.calisma_dizini),
                "mcpServers": [],
            },
        }

        self.log_yaz("session_new_request", req)
        self._mesaj_gonder(req)

        try:
            resp = self._yanit_bekle(sess_id_req)
        except RuntimeError as exc:
            hata_metni = str(exc)
            if "-32000" in hata_metni or "auth" in hata_metni.lower() or "key is missing" in hata_metni.lower():
                raise RuntimeError(
                    f"ACP aracı ({self.arac_adi}) yerel oturum gerektiriyor. "
                    f"API anahtarı gerekmez; lütfen terminalde '{self.arac_adi}' aracını bir kez açıp "
                    "kendi aboneliğinizle/hesabınızla oturum açın ve tekrar deneyin. "
                    f"(Detay: {hata_metni})"
                ) from exc
            raise
        self.session_id = resp.get("result", {}).get("sessionId")
        if not self.session_id:
            raise RuntimeError(f"session/new yanıtında sessionId bulunamadı: {resp}")

        self.log_yaz("session_created", {"session_id": self.session_id})
        _guvenli_yazdir(f"[Çekirdek] Yeni Oturum Açıldı: {self.session_id}")
        return self.session_id

    def izin_karari_ver(
        self,
        tool_name: str,
        params: Dict[str, Any],
        aciklama: str,
        tool_kind: str = "",
    ) -> str:
        """Ajanın izin isteğine onay ('allow') veya red ('deny') kararı verir."""
        izin_pol = self.config.get("izin_politikasi", {})
        oto_onaylanan = izin_pol.get("otomatik_onaylanan_araclar", [])

        if self.otomatik_onay or tool_name in oto_onaylanan or (tool_kind and tool_kind in oto_onaylanan):
            _guvenli_yazdir(f"[İzin Yönetimi] '{tool_name}' aracı otomatik olarak ONAYLANDI.")
            return "allow"

        _guvenli_yazdir("\n" + "=" * 60)
        _guvenli_yazdir(" [İZİN İSTEĞİ] Ajan bir bilgisayar aracı çalıştırmak istiyor:")
        _guvenli_yazdir(f"   Araç: {tool_name}" + (f" ({tool_kind})" if tool_kind else ""))
        if aciklama:
            _guvenli_yazdir(f"   Açıklama: {aciklama}")
        if isinstance(params, dict):
            if "command" in params:
                _guvenli_yazdir(f"   Çalıştırılacak Komut: {params['command']}")
            elif "path" in params:
                _guvenli_yazdir(f"   Hedef Yol: {params['path']}")
            elif params:
                _guvenli_yazdir(f"   Parametreler: {json.dumps(params, ensure_ascii=False)[:200]}")
        _guvenli_yazdir("=" * 60)

        if self.izin_callback is not None:
            istek_bilgisi = self._gizlilik_icin_anonimize_et({
                "tool": tool_name,
                "kind": tool_kind,
                "params": params,
                "description": aciklama,
                "baglam": dict(self.oturum_baglami),
            })
            karar = self.izin_callback(istek_bilgisi)
            return "allow" if karar == "allow" else "deny"

        if sys.stdin.isatty():
            cevap = input("Bu işlemin çalıştırılmasına izin veriyor musunuz? [e/H]: ").strip().lower()
            if cevap in ("e", "evet", "y", "yes"):
                return "allow"
            return "deny"

        varsayilan = izin_pol.get("varsayilan_karar", "deny")
        karar = "allow" if varsayilan == "allow" else "deny"
        _guvenli_yazdir(f"[İzin Yönetimi] Etkileşimsiz ortam — Politika gereği: {karar}")
        return karar

    def _guvenli_yol_coz(self, hedef_yol: str) -> Path:
        """Verilen dosya yolunun çalışma dizini içinde kaldığını doğrular."""
        p = Path(hedef_yol)
        cozulen = p.resolve() if p.is_absolute() else (self.calisma_dizini / p).resolve()
        try:
            cozulen.relative_to(self.calisma_dizini)
        except ValueError as exc:
            raise PermissionError(f"Çalışma dizini dışına erişim engellendi: {hedef_yol}") from exc
        return cozulen

    def _fs_oku_isle(self, req_id: Any, params: Dict[str, Any]) -> None:
        """Zed ACP fs/read_text_file isteğini karşılar."""
        yol = params.get("path", "")
        self.log_yaz("tool_call_client", {"method": "fs/read_text_file", "path": yol})
        karar = self.izin_karari_ver("fs/read_text_file", {"path": yol}, "Dosya okuma isteği", tool_kind="read")
        self.log_yaz("permission_decision", {"tool": "fs/read_text_file", "decision": karar})

        if karar != "allow":
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": "Kullanıcı dosya okuma iznini reddetti."},
            })
            return

        try:
            hedef = self._guvenli_yol_coz(yol)
            icerik = hedef.read_text(encoding="utf-8", errors="replace")
            baslangic = params.get("line")
            limit = params.get("limit")
            if baslangic is not None or limit is not None:
                satirlar = icerik.splitlines(keepends=True)
                start_idx = max(0, int(baslangic) - 1) if baslangic else 0
                end_idx = start_idx + int(limit) if limit else len(satirlar)
                icerik = "".join(satirlar[start_idx:end_idx])
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": icerik},
            })
        except Exception as exc:
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32001, "message": str(exc)},
            })

    def _fs_yaz_isle(self, req_id: Any, params: Dict[str, Any]) -> None:
        """Zed ACP fs/write_text_file isteğini karşılar."""
        yol = params.get("path", "")
        icerik = params.get("content", "")
        self.log_yaz("tool_call_client", {"method": "fs/write_text_file", "path": yol, "bytes": len(icerik)})
        karar = self.izin_karari_ver("fs/write_text_file", {"path": yol}, "Dosya yazma isteği", tool_kind="edit")
        self.log_yaz("permission_decision", {"tool": "fs/write_text_file", "decision": karar})

        if karar != "allow":
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": "Kullanıcı dosya yazma iznini reddetti."},
            })
            return

        try:
            hedef = self._guvenli_yol_coz(yol)
            hedef.parent.mkdir(parents=True, exist_ok=True)
            hedef.write_text(icerik, encoding="utf-8")
            self._mesaj_gonder({"jsonrpc": "2.0", "id": req_id, "result": {}})
        except Exception as exc:
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32001, "message": str(exc)},
            })

    def _izin_istegi_isle(self, mesaj: Dict[str, Any]) -> None:
        """Zed ACP session/request_permission (ve geriye dönük requestPermission) isteğini yönetir."""
        perm_id = mesaj.get("id")
        params = mesaj.get("params", {})
        tool_call = params.get("toolCall", {})
        options = params.get("options", [])

        if tool_call:
            tool_name = (
                tool_call.get("title")
                or tool_call.get("name")
                or tool_call.get("kind")
                or "arac"
            )
            tool_kind = tool_call.get("kind", "")
            tool_params = tool_call.get("rawInput") if isinstance(tool_call.get("rawInput"), dict) else {}
            aciklama = tool_call.get("title", "")
        else:
            tool_name = params.get("tool", "bilinmeyen")
            tool_kind = ""
            tool_params = params.get("params", {})
            aciklama = params.get("description", "")

        self.log_yaz("permission_requested", {
            "tool": tool_name,
            "kind": tool_kind,
            "params": tool_params,
            "description": aciklama,
            "options": [opt.get("optionId") for opt in options] if isinstance(options, list) else [],
        })

        karar = self.izin_karari_ver(tool_name, tool_params, aciklama, tool_kind=tool_kind)

        if isinstance(options, list) and options:
            outcome = _secenek_sec(options, karar)
            self.log_yaz("permission_decision", {
                "tool": tool_name,
                "decision": karar,
                "outcome": outcome,
            })
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": perm_id,
                "result": {"outcome": outcome},
            })
        else:
            self.log_yaz("permission_decision", {"tool": tool_name, "decision": karar})
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": perm_id,
                "result": {"decision": karar},
            })

    def _gelen_bildirim_veya_istek_isle(
        self,
        mesaj: Dict[str, Any],
        metin_parcalari: Optional[List[str]] = None,
    ) -> None:
        """Gelen bildirim (session/update) veya ters RPC isteklerini işler."""
        metot = mesaj.get("method")
        if metot in ("session/request_permission", "session/requestPermission"):
            self._izin_istegi_isle(mesaj)
        elif metot == "fs/read_text_file":
            self._fs_oku_isle(mesaj.get("id"), mesaj.get("params", {}))
        elif metot == "fs/write_text_file":
            self._fs_yaz_isle(mesaj.get("id"), mesaj.get("params", {}))
        elif metot == "session/update":
            update = mesaj.get("params", {}).get("update", {})
            su_tipi = update.get("sessionUpdate") or update.get("type")

            if su_tipi == "agent_message_chunk":
                icerik = update.get("content", {})
                if isinstance(icerik, dict) and icerik.get("text") is not None:
                    parca = icerik.get("text")
                    bicim = "content"
                else:
                    parca = update.get("delta", "")
                    bicim = "delta"
                if parca:
                    if metin_parcalari is not None:
                        metin_parcalari.append(parca)
                    _guvenli_yazdir(parca, end="", flush=True)
                    if self._mesaj_tamponu and self._mesaj_tampon_bicimi != bicim:
                        self._mesaj_tamponunu_bosalt()
                    self._mesaj_tampon_bicimi = bicim
                    self._mesaj_tamponu.append(parca)
                    if "\n" in parca:
                        self._mesaj_tamponunu_bosalt(yalnizca_tam_satirlar=True)
            else:
                self.log_yaz("session_update", update)
                if su_tipi == "tool_call":
                    tc = update.get("toolCall", update)
                    baslik = tc.get("title") or tc.get("name") or tc.get("toolCallId", "arac")
                    durum = tc.get("status", "pending")
                    _guvenli_yazdir(f"\n  * [Araç Çağrısı] {baslik} ({durum})", flush=True)
                elif su_tipi == "tool_call_update":
                    tc_id = update.get("toolCallId", "arac")
                    durum = update.get("status", "")
                    baslik = update.get("title", tc_id)
                    if durum:
                        _guvenli_yazdir(f"\n  + [Araç Güncelleme] {baslik}: {durum}", flush=True)
                elif su_tipi == "progress":
                    _guvenli_yazdir(f"  * [Canlı İlerleme] {update.get('message')}", flush=True)
                elif su_tipi == "tool_result":
                    _guvenli_yazdir(
                        f"  + [Araç Çıktısı] {update.get('tool')}: Başarılı={update.get('success')}",
                        flush=True,
                    )
        elif mesaj.get("id") is not None and metot:
            # Desteklenmeyen ters RPC çağrısına standart JSON-RPC yanıtı dön
            self.log_yaz("unsupported_client_method", {"method": metot})
            self._mesaj_gonder({
                "jsonrpc": "2.0",
                "id": mesaj["id"],
                "error": {"code": -32601, "message": f"Desteklenmeyen istemci metodu: {metot}"},
            })

    def gorev_calistir(self, gorev_metni: str, zaman_asimi_sn: Optional[float] = None) -> Dict[str, Any]:
        """Ajana session/prompt ile görev verir, izin, zaman aşımı ve canlı akışı yönetir."""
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

        _guvenli_yazdir(f'\n[Çekirdek] Görev Gönderildi: "{gorev_metni}"')
        self.log_yaz("session_prompt", {"prompt": gorev_metni})
        self._mesaj_gonder(prompt_req)

        metin_parcalari: List[str] = []
        sure, bitis_zamani = self._bitis_zamani_hesapla(zaman_asimi_sn)

        while True:
            mesaj = self._mesaj_oku(bitis_zamani=bitis_zamani, zaman_asimi_sn=sure)
            if mesaj is None:
                stderr_ozet = " | ".join(self.stderr_satirlari[-5:])
                raise RuntimeError(f"Ajan görev tamamlanmadan kapandı. Stderr: {stderr_ozet}")

            if mesaj.get("id") == prompt_id and ("result" in mesaj or "error" in mesaj):
                if "error" in mesaj:
                    hata = mesaj["error"]
                    self.log_yaz("session_error", {"error": hata})
                    raise RuntimeError(f"session/prompt hatası: {hata}")

                sonuc = dict(mesaj.get("result", {}))
                birlesik_cevap = "".join(metin_parcalari).strip()
                if birlesik_cevap and "summary" not in sonuc:
                    sonuc["summary"] = self._gizlilik_icin_anonimize_et(birlesik_cevap)
                if "status" not in sonuc:
                    stop_reason = sonuc.get("stopReason", "")
                    sonuc["status"] = "completed" if stop_reason == "end_turn" else (stop_reason or "completed")

                self.log_yaz("session_completed", sonuc)
                _guvenli_yazdir("\n\n[Çekirdek] Ajan Görevi Tamamladı!")
                _guvenli_yazdir(f"  Durum: {sonuc.get('status')}")
                if sonuc.get("stopReason"):
                    _guvenli_yazdir(f"  Stop Reason: {sonuc.get('stopReason')}")
                if sonuc.get("command_executed"):
                    _guvenli_yazdir(f"  Çalıştırılan Komut: {sonuc.get('command_executed')}")
                return sonuc

            bas = time.monotonic()
            self._gelen_bildirim_veya_istek_isle(mesaj, metin_parcalari=metin_parcalari)
            if bitis_zamani is not None and mesaj.get("method") in (
                "session/request_permission",
                "session/requestPermission",
                "fs/read_text_file",
                "fs/write_text_file",
            ):
                bitis_zamani += time.monotonic() - bas

    def kapat(self, zorla: bool = False) -> None:
        """Alt süreci ve açık boruları düzgünce sonlandırır."""
        self._mesaj_tamponunu_bosalt()
        proc = self.proc
        self.proc = None
        self._stdout_kuyruk = None
        self._stdout_kaynak = None
        if not proc:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            if proc.poll() is None:
                if zorla:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=3)
                else:
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        proc.terminate()
                        proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=3)
            except Exception:
                pass
        for kanal in (proc.stdout, proc.stderr):
            try:
                if kanal:
                    kanal.close()
            except Exception:
                pass
        self.log_yaz("process_terminated", {"returncode": proc.returncode})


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
        help="Kullanılacak ACP aracı (antigravity, vibe, claude, codex, gemini, mock)",
    )
    parser.add_argument(
        "--otomatik-onay",
        action="store_true",
        help="İzin isteklerini otomatik olarak onayla",
    )
    parser.add_argument(
        "--log-dosyasi",
        type=Path,
        default=None,
        help="Oturum günlüğü dosya yolu (isteğe bağlı, config.json değerini ezer)",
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
        log_dosyasi=args.log_dosyasi,
    )

    try:
        cekirdek.ajani_baslat()
        cekirdek.acp_el_sikisma()
        cekirdek.oturum_olustur()
        sonuc = cekirdek.gorev_calistir(args.gorev)
        _guvenli_yazdir(f"\n[Çekirdek] Oturum günlüğü kaydedildi: {cekirdek.log_dosyasi}")
        basarili = sonuc.get("status") == "completed" or sonuc.get("stopReason") == "end_turn"
        return 0 if basarili else 1
    except Exception as exc:
        _guvenli_yazdir(f"\n[HATA] Çekirdek çalışırken bir hata oluştu: {exc}", file=sys.stderr)
        return 1
    finally:
        cekirdek.kapat()


if __name__ == "__main__":
    sys.exit(main())
