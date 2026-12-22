#!/usr/bin/env python3
"""PrimeBee Çekirdek — 3 Ajanlı Zed ACP Orkestratörü ve Geri Gönderme Döngüsü.

Duyuru 12 kapsamında:
- Kullanıcıdan tek bir iş alır ve ayar dosyasından (config.json) veya parametreden
  seçilen Zed ACP aracını kullanarak Ajan 1 -> Ajan 2 -> Ajan 3 zincirini sırayla
  çalıştırır.
- Her ajan adımının çıktısını docs/mesaj-bicimi.md sözleşmesine göre doğrular.
- Ajan 2 veya Ajan 3 standart red zarfı (durum: "red", hedef_ajan, gerekce,
  sorunlu_alanlar) döndüğünde hedef ajanı gerekçesiyle yeniden çalıştırır.
- Sonsuz döngüyü önlemek için üst sınır (varsayılan: max_red_turu = 2) uygular;
  sınır aşılırsa program çökmeden kontrollü biçimde durur ve son durumu raporlar.
- Tek bir koşudaki tüm adımların araç izlerini, izin kararlarını ve ara çıktı
  referanslarını runs/<oturum-id>/session.jsonl dosyasında tek kayıtta toplar.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cekirdek import (  # noqa: E402
    CekirdekACP,
    IptalEdildiHatasi,
    _guvenli_yazdir,
    utc_now,
    yollari_anonimize_et,
)


AJAN_ETIKETLERI = {
    "ajan1": "Ajan 1 (Web Veri Toplama)",
    "ajan2": "Ajan 2 (Birleştirme ve Analiz)",
    "ajan3": "Ajan 3 (Denetim ve Son Çıktı)",
}

ONAY_HEDEFLERI: Dict[str, Tuple[str, ...]] = {
    "ajan1": ("ajan2",),
    "ajan2": ("ajan3",),
    "ajan3": ("kullanici",),
}

RED_HEDEFLERI: Dict[str, Tuple[str, ...]] = {
    "ajan1": ("ajan1",),
    "ajan2": ("ajan1",),
    "ajan3": ("ajan2", "ajan1"),
}


@dataclass
class GorevIstegi:
    """Kullanıcının programa verdiği tekil iş tanımı."""

    gorev_metni: str = (
        "Yerli perakendeci için güncel giyim/ayakkabı moda trendlerini topla, "
        "yerli markalardan hedef aktüel fiyat bandına uygun ürün önerileri oluştur ve maksimum 80 TL CPA ile denetle."
    )
    kategori: str = "Moda"
    hedef_bolge: str = "TR-Marmara"
    hedef_perakendeci: str = "A101"
    aktuel_fiyat_min_tl: float = 150.0
    aktuel_fiyat_max_tl: float = 750.0
    toplam_butce: float = 10000.0
    hedef_cpa_max: float = 80.0
    kampanya_sayisi: int = 3
    limit: int = 4
    arac_adi: Optional[str] = None
    max_red_turu: Optional[int] = None
    sorgu: Optional[str] = None
    haric_kanallar: List[str] = field(default_factory=list)


def _anonimize_et(deger: Any, kok: Path) -> Any:
    """Mutlak depo yollarını <REPO>, repo dışındaki kullanıcı dizinlerini <USER_HOME> ile maskeler."""
    return yollari_anonimize_et(deger, kok)


def _goreceli_yol(yol: Path, kok: Path) -> str:
    """Dosya yolunu depo köküne göre POSIX göreceli yoluna çevirir."""
    try:
        return yol.resolve().relative_to(kok.resolve()).as_posix()
    except ValueError:
        return yol.as_posix()


def zarf_oku(yol: Path) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """JSON zarf dosyasını okur; hata varsa açıklayıcı mesaj döner."""
    if not yol.exists():
        return None, f"Beklenen çıktı dosyası üretilmedi: {yol.name}"
    try:
        veri = json.loads(yol.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return None, f"Çıktı geçerli JSON değil ({yol.name}): {exc}"
    if not isinstance(veri, dict):
        return None, f"Çıktı JSON nesnesi olmalıdır ({yol.name})."
    return veri, None


def _iso8601_utc_gecerli_mi(deger: Any) -> bool:
    """ISO 8601 UTC zaman damgasını katı biçimde (YYYY-MM-DDTHH:MM:SSZ) doğrular."""
    if not isinstance(deger, str):
        return False
    try:
        dt = datetime.strptime(deger, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") == deger


def zarf_dogrula(ajan: str, zarf: Dict[str, Any]) -> Tuple[bool, str]:
    """Ajan zarfının docs/mesaj-bicimi.md sözleşme yapısını ve yön/kimlik kurallarını doğrular."""
    if not isinstance(zarf, dict):
        return False, f"{ajan} zarfı JSON nesnesi olmalıdır."

    if ajan not in ONAY_HEDEFLERI:
        return False, f"Bilinmeyen ajan kimliği: {ajan!r}"

    durum = zarf.get("durum")
    if durum not in ("onay", "red"):
        return False, f"{ajan} zarfında geçersiz durum değeri: {durum!r}"

    for alan in ("gonderen_ajan", "hedef_ajan", "zaman_damgasi"):
        deger = zarf.get(alan)
        if not isinstance(deger, str) or not deger.strip():
            return False, f"{ajan} zarfında zorunlu alan eksik: {alan}"

    gonderen = zarf["gonderen_ajan"]
    if gonderen != ajan:
        return False, f"{ajan} zarfında gonderen_ajan '{ajan}' olmalıdır (gelen: {gonderen!r})."

    zaman_damgasi = zarf["zaman_damgasi"]
    if not _iso8601_utc_gecerli_mi(zaman_damgasi):
        return False, (
            f"{ajan} zarfında zaman_damgasi geçerli ISO 8601 UTC biçiminde "
            f"(YYYY-MM-DDTHH:MM:SSZ) olmalıdır (gelen: {zaman_damgasi!r})."
        )

    hedef = zarf["hedef_ajan"]
    izinli_hedefler = RED_HEDEFLERI[ajan] if durum == "red" else ONAY_HEDEFLERI[ajan]
    if hedef not in izinli_hedefler:
        beklenen_metin = ", ".join(izinli_hedefler)
        return False, (
            f"{ajan} {durum} zarfında hedef_ajan sözleşmeye aykırı: {hedef!r} "
            f"(beklenen: {beklenen_metin})."
        )

    if durum == "red":
        gerekce = zarf.get("gerekce")
        if not isinstance(gerekce, str) or not gerekce.strip():
            return False, f"{ajan} red zarfında 'gerekce' alanı eksik."
        sorunlu_alanlar = zarf.get("sorunlu_alanlar")
        if (
            not isinstance(sorunlu_alanlar, list)
            or not sorunlu_alanlar
            or not all(isinstance(s, dict) for s in sorunlu_alanlar)
        ):
            return False, f"{ajan} red zarfında 'sorunlu_alanlar' boş olmayan nesne listesi olmalıdır."
        return True, "ok"

    if ajan == "ajan1":
        veriler = zarf.get("veriler")
        if not isinstance(veriler, list) or not veriler:
            return False, "Ajan 1 onay zarfında 'veriler' boş olamaz."
        for kayit in veriler:
            if not isinstance(kayit, dict) or not kayit.get("kaynak") or not kayit.get("uretim_zamani"):
                return False, "Ajan 1 kayıtlarında 'kaynak' ve 'uretim_zamani' zorunludur."
    elif ajan == "ajan2":
        for alan in ("oneri_id", "kaynak", "uretim_zamani"):
            if not zarf.get(alan):
                return False, f"Ajan 2 onay zarfında zorunlu alan eksik: {alan}"
        if not _iso8601_utc_gecerli_mi(zarf.get("uretim_zamani")):
            return False, (
                "Ajan 2 onay zarfında uretim_zamani geçerli ISO 8601 UTC biçiminde "
                f"(YYYY-MM-DDTHH:MM:SSZ) olmalıdır (gelen: {zarf.get('uretim_zamani')!r})."
            )
        kampanyalar = zarf.get("onerilen_kampanyalar")
        if not isinstance(kampanyalar, list) or not kampanyalar:
            return False, "Ajan 2 onay zarfında 'onerilen_kampanyalar' boş olamaz."
    elif ajan == "ajan3":
        rapor = zarf.get("nihai_rapor")
        if not isinstance(rapor, dict) or not isinstance(rapor.get("onaylanan_kampanyalar"), list):
            return False, "Ajan 3 onay zarfında 'nihai_rapor.onaylanan_kampanyalar' bulunamadı."

    return True, "ok"


def red_kanallarini_cikar(
    red_zarfi: Dict[str, Any],
    son_ajan2_zarfi: Optional[Dict[str, Any]],
) -> List[str]:
    """Ajan 3 red zarfındaki yalnızca CPA eşik aşımı (esik_asimi) kampanya kanallarını çıkarır.

    Segment uyumu (segment_uyumsuzlugu), ham veri tutarlılığı (ham_veri_uyumsuzlugu) veya eksik
    alan (eksik_alan) redleri kanal kaynaklı olmadığı için pazarlama kanallarını hariç tutmaz.
    """
    if not son_ajan2_zarfi:
        return []
    kampanyalar = son_ajan2_zarfi.get("onerilen_kampanyalar", [])
    kod_kanal = {
        k.get("kampanya_kodu"): k.get("kanal")
        for k in kampanyalar
        if isinstance(k, dict) and k.get("kampanya_kodu") and k.get("kanal")
    }
    kanallar: List[str] = []
    for sorun in red_zarfi.get("sorunlu_alanlar", []):
        if not isinstance(sorun, dict):
            continue
        hata_turu = sorun.get("hata_turu")
        alan = sorun.get("alan")
        cpa_esik_hatasi = (hata_turu == "esik_asimi") or (not hata_turu and alan == "simule_cpa_tl")
        if not cpa_esik_hatasi:
            continue
        kod = sorun.get("kampanya_kodu") or sorun.get("kayit_id")
        kanal = kod_kanal.get(kod)
        if kanal and kanal not in kanallar:
            kanallar.append(kanal)
    return kanallar


def _komut_bicimle(parcalar: List[str]) -> str:
    """Komut parçalarını işletim sisteminden bağımsız okunaklı CLI satırına çevirir."""
    sonuc: List[str] = []
    for p in parcalar:
        if " " in p or "\t" in p:
            sonuc.append(f'"{p}"')
        else:
            sonuc.append(p)
    return " ".join(sonuc)


class ZincirOrkestrator:
    """Ajan 1 -> Ajan 2 -> Ajan 3 zincirini Zed ACP üzerinden yönetir."""

    def __init__(
        self,
        config_path: Path,
        arac_adi: Optional[str] = None,
        otomatik_onay: bool = False,
        max_red_turu: Optional[int] = None,
        izin_callback: Optional[Callable[[Dict[str, Any]], str]] = None,
        olay_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        runs_dizini: Optional[Path] = None,
        ek_env: Optional[Dict[str, str]] = None,
        yanit_zaman_asimi_sn: Optional[float] = None,
        iptal_event: Optional[threading.Event] = None,
    ):
        self.config_path = Path(config_path).resolve()
        self.calisma_dizini = self.config_path.parent
        self.config = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.arac_adi = arac_adi or self.config.get("aktif_arac", "antigravity")
        self.otomatik_onay = otomatik_onay
        cfg_max_red = int(self.config.get("max_red_turu", 2))
        self.max_red_turu = cfg_max_red if max_red_turu is None else max(0, int(max_red_turu))
        self.izin_callback = izin_callback
        self.olay_callback = olay_callback
        self.ek_env = dict(ek_env or {})
        self.yanit_zaman_asimi_sn = yanit_zaman_asimi_sn
        self.iptal_event = iptal_event

        if runs_dizini is not None:
            self.runs_dizini = Path(runs_dizini)
        else:
            cfg_runs = Path(self.config.get("runs_dizini", "runs"))
            self.runs_dizini = cfg_runs if cfg_runs.is_absolute() else (self.calisma_dizini / cfg_runs)
        self.runs_dizini.mkdir(parents=True, exist_ok=True)

    def _oturum_id_uret(self) -> str:
        zaman = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        ek = uuid.uuid4().hex[:6]
        return f"run-{zaman}-{ek}"

    def _olay_yaz(
        self,
        log_dosyasi: Path,
        oturum_id: str,
        event: str,
        data: Dict[str, Any],
        aktif_ajan: Optional[str] = None,
        tur: int = 0,
        red_turu: int = 0,
    ) -> Dict[str, Any]:
        kayit: Dict[str, Any] = {
            "timestamp": utc_now(),
            "arac": self.arac_adi,
            "session_id": oturum_id,
            "event": event,
            "baglam": {
                "oturum_id": oturum_id,
                "aktif_ajan": aktif_ajan,
                "tur": tur,
                "red_turu": red_turu,
                "max_red_turu": self.max_red_turu,
            },
            "data": _anonimize_et(data, self.calisma_dizini),
        }
        with open(log_dosyasi, "a", encoding="utf-8") as f:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
        if self.olay_callback is not None:
            try:
                self.olay_callback(kayit)
            except Exception:
                pass
        return kayit

    def _ajan1_prompt_hazirla(
        self,
        istek: GorevIstegi,
        cikti_yol: str,
        red_zarfi: Optional[Dict[str, Any]],
    ) -> str:
        # OS bağımsız: sabit "python"/"python3" yerine çekirdeği çalıştıran (.venv) yorumlayıcı
        komut_parcalari = [
            sys.executable,
            str(Path("src") / "ajan1_toplayici.py"),
            "--kategori",
            istek.kategori,
            "--hedef_bolge",
            istek.hedef_bolge,
            "--limit",
            str(istek.limit),
            "--cikti",
            cikti_yol,
        ]
        if istek.kategori == "Moda":
            komut_parcalari.extend([
                "--mod",
                "perakende",
                "--hedef-perakendeci",
                istek.hedef_perakendeci,
                "--fiyat-min",
                f"{istek.aktuel_fiyat_min_tl:g}",
                "--fiyat-max",
                f"{istek.aktuel_fiyat_max_tl:g}",
                "--urun-sayisi",
                str(max(1, istek.kampanya_sayisi)),
            ])
        else:
            komut_parcalari.extend(["--mod", "genel"])
        if istek.sorgu:
            komut_parcalari.extend(["--sorgu", istek.sorgu])
        komut = _komut_bicimle(komut_parcalari)

        red_notu = ""
        if red_zarfi:
            red_notu = (
                "\nÖNCEKİ ADIMDAN GERİ GÖNDERME (RED) GELDİ:\n"
                f"- Gönderen: {red_zarfi.get('gonderen_ajan')}\n"
                f"- Gerekçe: {red_zarfi.get('gerekce')}\n"
                f"- Sorunlu alanlar: {json.dumps(red_zarfi.get('sorunlu_alanlar', []), ensure_ascii=False)}\n"
                "Lütfen bu sorunları giderecek şekilde güncel canlı veriyi yeniden topla.\n"
            )

        return (
            "[PRIMEBEE-AJAN1] Sen PrimeBee Ajan 1 (Web Veri Toplama) rolündesin.\n"
            f"Kullanıcı görevi: {istek.gorev_metni}\n"
            f"Hedef perakendeci: {istek.hedef_perakendeci} | Aktüel fiyat bandı: {istek.aktuel_fiyat_min_tl:.0f}-{istek.aktuel_fiyat_max_tl:.0f} TL\n"
            "Skill dosyaların: skills/ajan1-alma/SKILL.md, skills/ajan1-isleme/SKILL.md, skills/ajan1-teslim/SKILL.md.\n"
            f"{red_notu}"
            f"Lütfen aşağıdaki komutu çalıştırarak güncel ve sözleşmeye (docs/mesaj-bicimi.md) uygun çıktıyı üret:\n"
            f"KOMUT: {komut}\n"
            f"Beklenen çıktı dosyası: {cikti_yol}\n"
            "Çalıştırma tamamlandığında sonucu kısaca Türkçe özetle."
        )

    def _ajan2_prompt_hazirla(
        self,
        istek: GorevIstegi,
        girdi_yol: str,
        cikti_yol: str,
        red_yol: str,
        haric_kanallar: List[str],
        red_zarfi: Optional[Dict[str, Any]],
    ) -> str:
        komut_parcalari = [
            sys.executable,
            str(Path("src") / "ajan2_calistir.py"),
            "--girdi",
            girdi_yol,
            "--sirket",
            "data/kampanya-simulasyon-g3.csv",
            "--cikti",
            cikti_yol,
            "--red_cikti",
            red_yol,
            "--toplam_butce",
            f"{istek.toplam_butce:.2f}",
            "--hedef_cpa_max",
            f"{istek.hedef_cpa_max:.2f}",
            "--kampanya_sayisi",
            str(istek.kampanya_sayisi),
        ]
        if haric_kanallar:
            komut_parcalari.append("--haric_kanallar")
            komut_parcalari.extend(haric_kanallar)
        komut = _komut_bicimle(komut_parcalari)

        red_notu = ""
        if red_zarfi:
            red_notu = (
                "\nÖNCEKİ ADIMDAN GERİ GÖNDERME (RED) GELDİ:\n"
                f"- Gönderen: {red_zarfi.get('gonderen_ajan')}\n"
                f"- Gerekçe: {red_zarfi.get('gerekce')}\n"
                f"- Sorunlu alanlar: {json.dumps(red_zarfi.get('sorunlu_alanlar', []), ensure_ascii=False)}\n"
                f"- Hariç tutulan kanallar: {', '.join(haric_kanallar) if haric_kanallar else 'yok'}\n"
                "Lütfen CPA eşik ihlalini giderecek şekilde kampanya önerilerini yeniden üret.\n"
            )

        return (
            "[PRIMEBEE-AJAN2] Sen PrimeBee Ajan 2 (Birleştirme ve Analiz) rolündesin.\n"
            f"Kullanıcı görevi: {istek.gorev_metni}\n"
            f"Hedef perakendeci: {istek.hedef_perakendeci} | Aktüel fiyat bandı: {istek.aktuel_fiyat_min_tl:.0f}-{istek.aktuel_fiyat_max_tl:.0f} TL\n"
            "Skill dosyaların: skills/ajan2-alma/SKILL.md, skills/ajan2-isleme/SKILL.md, skills/ajan2-teslim/SKILL.md.\n"
            f"{red_notu}"
            f"Lütfen Ajan 1'in gerçek çıktısını ({girdi_yol}) şirketin sentetik verisiyle birleştirmek için şu komutu çalıştır:\n"
            f"KOMUT: {komut}\n"
            f"Onay çıktı dosyası: {cikti_yol} | Red çıktı dosyası: {red_yol}\n"
            "Çalıştırma tamamlandığında sonucu kısaca Türkçe özetle."
        )

    def _ajan3_prompt_hazirla(
        self,
        istek: GorevIstegi,
        girdi_yol: str,
        onay_yol: str,
        red_yol: str,
        ajan1_yol: Optional[str] = None,
        sirket_yol: str = "data/kampanya-simulasyon-g3.csv",
    ) -> str:
        komut_parcalari = [
            sys.executable,
            str(Path("src") / "ajan3_calistir.py"),
            "--girdi",
            girdi_yol,
            "--cikti",
            onay_yol,
            "--red-cikti",
            red_yol,
        ]
        if ajan1_yol:
            komut_parcalari.extend(["--ajan1", ajan1_yol])
        if sirket_yol:
            komut_parcalari.extend(["--sirket", sirket_yol])
        komut = _komut_bicimle(komut_parcalari)
        ham_veri_bilgi = ""
        if ajan1_yol:
            ham_veri_bilgi = f" Ajan 1 ham çıktısı ({ajan1_yol}) ve şirket verisi ({sirket_yol}) ile bağımsız denetim yap."
        return (
            "[PRIMEBEE-AJAN3] Sen PrimeBee Ajan 3 (Denetim ve Son Çıktı) rolündesin.\n"
            f"Kullanıcı görevi: {istek.gorev_metni}\n"
            f"Hedef perakendeci: {istek.hedef_perakendeci} | Aktüel fiyat bandı: {istek.aktuel_fiyat_min_tl:.0f}-{istek.aktuel_fiyat_max_tl:.0f} TL\n"
            "Skill dosyaların: skills/ajan3-alma/SKILL.md, skills/ajan3-isleme/SKILL.md, skills/ajan3-teslim/SKILL.md.\n"
            f"Lütfen Ajan 2 çıktısını ({girdi_yol}) denetlemek için şu komutu çalıştır:{ham_veri_bilgi}\n"
            f"KOMUT: {komut}\n"
            f"Onay çıktı dosyası: {onay_yol} | Red çıktı dosyası: {red_yol}\n"
            "Çalıştırma tamamlandığında onay/red kararını kısaca Türkçe özetle."
        )

    def _acp_adimi_calistir(
        self,
        oturum_id: str,
        log_dosyasi: Path,
        aktif_ajan: str,
        tur: int,
        red_turu: int,
        prompt: str,
        arac_adi: str,
    ) -> Dict[str, Any]:
        """Tek bir ajan adımını Zed ACP üzerinden çalıştırır ve birleşik loga yazar."""
        max_baslatma_denemesi = 1 if arac_adi == "mock" else 3
        son_hata: Optional[Exception] = None

        for deneme in range(1, max_baslatma_denemesi + 1):
            if self.iptal_event is not None and self.iptal_event.is_set():
                raise IptalEdildiHatasi("Koşu kullanıcı tarafından durduruldu.")

            cekirdek = CekirdekACP(
                config_path=self.config_path,
                arac_adi=arac_adi,
                otomatik_onay=self.otomatik_onay,
                log_dosyasi=log_dosyasi,
                izin_callback=self.izin_callback,
                olay_callback=self.olay_callback,
                oturum_baglami={
                    "oturum_id": oturum_id,
                    "aktif_ajan": aktif_ajan,
                    "tur": tur,
                    "red_turu": red_turu,
                    "max_red_turu": self.max_red_turu,
                },
                ek_env={
                    **self.ek_env,
                    "PRIMEBEE_OTURUM_ID": oturum_id,
                    "PRIMEBEE_AKTIF_AJAN": aktif_ajan,
                    "PRIMEBEE_TUR": str(tur),
                    "PRIMEBEE_RED_TURU": str(red_turu),
                },
                yanit_zaman_asimi_sn=self.yanit_zaman_asimi_sn,
                iptal_event=self.iptal_event,
            )
            oturum_acildi = False
            try:
                cekirdek.ajani_baslat()
                cekirdek.acp_el_sikisma()
                cekirdek.oturum_olustur()
                oturum_acildi = True
                return cekirdek.gorev_calistir(prompt)
            except IptalEdildiHatasi:
                raise
            except Exception as exc:
                son_hata = exc
                if oturum_acildi or deneme >= max_baslatma_denemesi:
                    raise
                bekleme = 3 * deneme
                self._olay_yaz(
                    log_dosyasi,
                    oturum_id,
                    "acp_oturum_yeniden_deneme",
                    {
                        "deneme": deneme,
                        "max_deneme": max_baslatma_denemesi,
                        "bekleme_sn": bekleme,
                        "hata": str(exc),
                    },
                    aktif_ajan=aktif_ajan,
                    tur=tur,
                    red_turu=red_turu,
                )
                _guvenli_yazdir(
                    f"[Orkestratör] ACP oturumu başlatılamadı (deneme {deneme}/{max_baslatma_denemesi}): "
                    f"{exc} — {bekleme} sn sonra tekrar deneniyor..."
                )
            finally:
                cekirdek.kapat()
            if self.iptal_event is not None:
                if self.iptal_event.wait(timeout=3 * deneme):
                    raise IptalEdildiHatasi("Koşu kullanıcı tarafından durduruldu.")
            else:
                time.sleep(3 * deneme)

        raise son_hata or RuntimeError("ACP oturumu başlatılamadı.")

    def calistir(self, istek: GorevIstegi, oturum_id: Optional[str] = None) -> Dict[str, Any]:
        """Üç ajanlı zinciri uçtan uca çalıştırır ve oturum özetini döner."""
        secilen_arac = istek.arac_adi or self.arac_adi
        max_red = self.max_red_turu if istek.max_red_turu is None else max(0, int(istek.max_red_turu))
        onceki_arac = self.arac_adi
        onceki_max_red = self.max_red_turu
        self.arac_adi = secilen_arac
        self.max_red_turu = max_red

        oid = oturum_id or self._oturum_id_uret()
        run_dir = self.runs_dizini / oid
        run_dir.mkdir(parents=True, exist_ok=True)
        log_dosyasi = run_dir / "session.jsonl"
        ozet_dosyasi = run_dir / "ozet.json"

        baslangic_zamani = utc_now()
        adimlar: List[Dict[str, Any]] = []
        red_gecmisi: List[Dict[str, Any]] = []
        haric_kanallar: List[str] = list(istek.haric_kanallar)
        aktif_kampanya_sayisi = istek.kampanya_sayisi
        son_ajan1_yol: Optional[Path] = None
        son_ajan2_yol: Optional[Path] = None
        son_ajan2_zarfi: Optional[Dict[str, Any]] = None
        son_red_zarfi: Optional[Dict[str, Any]] = None

        self._olay_yaz(
            log_dosyasi,
            oid,
            "zincir_basladi",
            {
                "gorev_metni": istek.gorev_metni,
                "kategori": istek.kategori,
                "hedef_bolge": istek.hedef_bolge,
                "hedef_perakendeci": istek.hedef_perakendeci,
                "aktuel_fiyat_min_tl": istek.aktuel_fiyat_min_tl,
                "aktuel_fiyat_max_tl": istek.aktuel_fiyat_max_tl,
                "toplam_butce": istek.toplam_butce,
                "hedef_cpa_max": istek.hedef_cpa_max,
                "kampanya_sayisi": istek.kampanya_sayisi,
                "arac_adi": secilen_arac,
                "max_red_turu": max_red,
            },
            aktif_ajan="cekirdek",
            tur=0,
            red_turu=0,
        )

        aktif_ajan = "ajan1"
        tur = 0
        red_turu = 0
        nihai_durum = "hata"
        nihai_mesaj = ""
        son_cikti: Optional[Dict[str, Any]] = None
        max_toplam_adim = (max_red + 1) * 4 + 2

        try:
            while tur < max_toplam_adim:
                if self.iptal_event is not None and self.iptal_event.is_set():
                    raise IptalEdildiHatasi("Koşu kullanıcı tarafından durduruldu.")
                tur += 1
                _guvenli_yazdir(
                    f"\n{'#' * 64}\n"
                    f"[Orkestratör] Tur {tur} | {AJAN_ETIKETLERI.get(aktif_ajan, aktif_ajan)} "
                    f"| Geri Gönderme: {red_turu}/{max_red}\n"
                    f"{'#' * 64}"
                )

                if aktif_ajan == "ajan1":
                    cikti_yol = run_dir / f"tur{tur}-ajan1-cikti.json"
                    cikti_rel = _goreceli_yol(cikti_yol, self.calisma_dizini)
                    prompt = self._ajan1_prompt_hazirla(istek, cikti_rel, son_red_zarfi)
                    self._olay_yaz(
                        log_dosyasi,
                        oid,
                        "ajan_basladi",
                        {"ajan": "ajan1", "hedef_dosya": cikti_rel, "red_baglami": son_red_zarfi},
                        aktif_ajan="ajan1",
                        tur=tur,
                        red_turu=red_turu,
                    )
                    acp_sonuc = self._acp_adimi_calistir(oid, log_dosyasi, "ajan1", tur, red_turu, prompt, secilen_arac)
                    if acp_sonuc.get("stopReason") == "refusal":
                        nihai_durum = "izin_reddedildi"
                        nihai_mesaj = "Kullanıcı Ajan 1 araç iznini reddettiği için koşu durduruldu."
                        break

                    zarf, okuma_hata = zarf_oku(cikti_yol)
                    if okuma_hata or zarf is None:
                        nihai_durum = "hata"
                        nihai_mesaj = okuma_hata or "Ajan 1 çıktısı okunamadı."
                        break

                    gecerli, dogrulama_not = zarf_dogrula("ajan1", zarf)
                    if not gecerli:
                        self._olay_yaz(
                            log_dosyasi,
                            oid,
                            "zarf_hatasi",
                            {"ajan": "ajan1", "dosya": cikti_rel, "hata": dogrulama_not},
                            aktif_ajan="ajan1",
                            tur=tur,
                            red_turu=red_turu,
                        )
                        nihai_durum = "hata"
                        nihai_mesaj = dogrulama_not
                        break

                    self._olay_yaz(
                        log_dosyasi,
                        oid,
                        "zarf_dogrulandi",
                        {"ajan": "ajan1", "dosya": cikti_rel, "durum": zarf.get("durum")},
                        aktif_ajan="ajan1",
                        tur=tur,
                        red_turu=red_turu,
                    )
                    adimlar.append({
                        "tur": tur,
                        "ajan": "ajan1",
                        "durum": zarf["durum"],
                        "dosya": cikti_rel,
                        "acp_ozet": acp_sonuc.get("summary", ""),
                    })

                    if zarf["durum"] == "red":
                        hedef = zarf["hedef_ajan"]
                        if hedef not in RED_HEDEFLERI["ajan1"]:
                            nihai_durum = "hata"
                            nihai_mesaj = f"Ajan 1 red zarfında geçersiz hedef_ajan: {hedef!r}"
                            break
                        red_turu += 1
                        red_gecmisi.append({"tur": tur, "red_turu": red_turu, "zarf": zarf})
                        if red_turu > max_red:
                            nihai_durum = "ust_sinir_asildi"
                            nihai_mesaj = (
                                f"Geri gönderme üst sınırı ({max_red} tur) aşıldı. "
                                f"Son gerekçe (Ajan 1): {zarf.get('gerekce')}"
                            )
                            son_cikti = zarf
                            self._olay_yaz(
                                log_dosyasi,
                                oid,
                                "ust_sinir_asildi",
                                {"red_turu": red_turu, "max_red_turu": max_red, "son_red": zarf},
                                aktif_ajan="ajan1",
                                tur=tur,
                                red_turu=red_turu,
                            )
                            break
                        son_red_zarfi = zarf
                        self._olay_yaz(
                            log_dosyasi,
                            oid,
                            "geri_gonderme",
                            {"red_turu": red_turu, "hedef_ajan": hedef, "gerekce": zarf.get("gerekce")},
                            aktif_ajan="ajan1",
                            tur=tur,
                            red_turu=red_turu,
                        )
                        aktif_ajan = hedef
                        continue

                    son_ajan1_yol = cikti_yol
                    son_red_zarfi = None
                    aktif_ajan = "ajan2"

                elif aktif_ajan == "ajan2":
                    if son_ajan1_yol is None:
                        nihai_durum = "hata"
                        nihai_mesaj = "Ajan 2 için geçerli Ajan 1 çıktısı bulunamadı."
                        break

                    girdi_rel = _goreceli_yol(son_ajan1_yol, self.calisma_dizini)
                    cikti_yol = run_dir / f"tur{tur}-ajan2-cikti.json"
                    red_yol = run_dir / f"tur{tur}-ajan2-red.json"
                    cikti_rel = _goreceli_yol(cikti_yol, self.calisma_dizini)
                    red_rel = _goreceli_yol(red_yol, self.calisma_dizini)

                    guncel_istek = GorevIstegi(
                        gorev_metni=istek.gorev_metni,
                        kategori=istek.kategori,
                        hedef_bolge=istek.hedef_bolge,
                        hedef_perakendeci=istek.hedef_perakendeci,
                        aktuel_fiyat_min_tl=istek.aktuel_fiyat_min_tl,
                        aktuel_fiyat_max_tl=istek.aktuel_fiyat_max_tl,
                        toplam_butce=istek.toplam_butce,
                        hedef_cpa_max=istek.hedef_cpa_max,
                        kampanya_sayisi=aktif_kampanya_sayisi,
                        limit=istek.limit,
                        arac_adi=istek.arac_adi,
                        max_red_turu=istek.max_red_turu,
                        sorgu=istek.sorgu,
                        haric_kanallar=haric_kanallar,
                    )
                    prompt = self._ajan2_prompt_hazirla(
                        guncel_istek, girdi_rel, cikti_rel, red_rel, haric_kanallar, son_red_zarfi
                    )
                    self._olay_yaz(
                        log_dosyasi,
                        oid,
                        "ajan_basladi",
                        {
                            "ajan": "ajan2",
                            "girdi_dosya": girdi_rel,
                            "hedef_dosya": cikti_rel,
                            "red_dosya": red_rel,
                            "haric_kanallar": haric_kanallar,
                            "red_baglami": son_red_zarfi,
                        },
                        aktif_ajan="ajan2",
                        tur=tur,
                        red_turu=red_turu,
                    )
                    acp_sonuc = self._acp_adimi_calistir(oid, log_dosyasi, "ajan2", tur, red_turu, prompt, secilen_arac)
                    if acp_sonuc.get("stopReason") == "refusal":
                        nihai_durum = "izin_reddedildi"
                        nihai_mesaj = "Kullanıcı Ajan 2 araç iznini reddettiği için koşu durduruldu."
                        break

                    secili_yol = red_yol if red_yol.exists() else cikti_yol
                    secili_rel = _goreceli_yol(secili_yol, self.calisma_dizini)
                    zarf, okuma_hata = zarf_oku(secili_yol)
                    if okuma_hata or zarf is None:
                        nihai_durum = "hata"
                        nihai_mesaj = okuma_hata or "Ajan 2 çıktısı okunamadı."
                        break

                    gecerli, dogrulama_not = zarf_dogrula("ajan2", zarf)
                    if not gecerli:
                        self._olay_yaz(
                            log_dosyasi,
                            oid,
                            "zarf_hatasi",
                            {"ajan": "ajan2", "dosya": secili_rel, "hata": dogrulama_not},
                            aktif_ajan="ajan2",
                            tur=tur,
                            red_turu=red_turu,
                        )
                        nihai_durum = "hata"
                        nihai_mesaj = dogrulama_not
                        break

                    self._olay_yaz(
                        log_dosyasi,
                        oid,
                        "zarf_dogrulandi",
                        {"ajan": "ajan2", "dosya": secili_rel, "durum": zarf.get("durum")},
                        aktif_ajan="ajan2",
                        tur=tur,
                        red_turu=red_turu,
                    )
                    adimlar.append({
                        "tur": tur,
                        "ajan": "ajan2",
                        "durum": zarf["durum"],
                        "dosya": secili_rel,
                        "acp_ozet": acp_sonuc.get("summary", ""),
                    })

                    if zarf["durum"] == "red":
                        hedef = zarf["hedef_ajan"]
                        if hedef not in RED_HEDEFLERI["ajan2"]:
                            nihai_durum = "hata"
                            nihai_mesaj = f"Ajan 2 red zarfında geçersiz hedef_ajan: {hedef!r}"
                            break
                        red_turu += 1
                        red_gecmisi.append({"tur": tur, "red_turu": red_turu, "zarf": zarf})
                        if red_turu > max_red:
                            nihai_durum = "ust_sinir_asildi"
                            nihai_mesaj = (
                                f"Geri gönderme üst sınırı ({max_red} tur) aşıldı. "
                                f"Son gerekçe (Ajan 2 -> {hedef}): {zarf.get('gerekce')}"
                            )
                            son_cikti = zarf
                            self._olay_yaz(
                                log_dosyasi,
                                oid,
                                "ust_sinir_asildi",
                                {"red_turu": red_turu, "max_red_turu": max_red, "son_red": zarf},
                                aktif_ajan="ajan2",
                                tur=tur,
                                red_turu=red_turu,
                            )
                            break
                        son_red_zarfi = zarf
                        self._olay_yaz(
                            log_dosyasi,
                            oid,
                            "geri_gonderme",
                            {
                                "red_turu": red_turu,
                                "max_red_turu": max_red,
                                "gonderen_ajan": "ajan2",
                                "hedef_ajan": hedef,
                                "gerekce": zarf.get("gerekce"),
                                "sorunlu_alanlar": zarf.get("sorunlu_alanlar", []),
                            },
                            aktif_ajan="ajan2",
                            tur=tur,
                            red_turu=red_turu,
                        )
                        aktif_ajan = hedef
                        continue

                    son_ajan2_yol = secili_yol
                    son_ajan2_zarfi = zarf
                    son_red_zarfi = None
                    aktif_ajan = "ajan3"

                elif aktif_ajan == "ajan3":
                    if son_ajan2_yol is None:
                        nihai_durum = "hata"
                        nihai_mesaj = "Ajan 3 için geçerli Ajan 2 çıktısı bulunamadı."
                        break

                    girdi_rel = _goreceli_yol(son_ajan2_yol, self.calisma_dizini)
                    ajan1_rel = _goreceli_yol(son_ajan1_yol, self.calisma_dizini) if son_ajan1_yol else None
                    onay_yol = run_dir / f"tur{tur}-ajan3-onay.json"
                    red_yol = run_dir / f"tur{tur}-ajan3-red.json"
                    onay_rel = _goreceli_yol(onay_yol, self.calisma_dizini)
                    red_rel = _goreceli_yol(red_yol, self.calisma_dizini)

                    prompt = self._ajan3_prompt_hazirla(
                        istek, girdi_rel, onay_rel, red_rel, ajan1_yol=ajan1_rel
                    )
                    self._olay_yaz(
                        log_dosyasi,
                        oid,
                        "ajan_basladi",
                        {
                            "ajan": "ajan3",
                            "girdi_dosya": girdi_rel,
                            "ajan1_dosya": ajan1_rel,
                            "sirket_dosya": "data/kampanya-simulasyon-g3.csv",
                            "onay_dosya": onay_rel,
                            "red_dosya": red_rel,
                        },
                        aktif_ajan="ajan3",
                        tur=tur,
                        red_turu=red_turu,
                    )
                    acp_sonuc = self._acp_adimi_calistir(oid, log_dosyasi, "ajan3", tur, red_turu, prompt, secilen_arac)
                    if acp_sonuc.get("stopReason") == "refusal":
                        nihai_durum = "izin_reddedildi"
                        nihai_mesaj = "Kullanıcı Ajan 3 araç iznini reddettiği için koşu durduruldu."
                        break

                    secili_yol = red_yol if red_yol.exists() else onay_yol
                    secili_rel = _goreceli_yol(secili_yol, self.calisma_dizini)
                    zarf, okuma_hata = zarf_oku(secili_yol)
                    if okuma_hata or zarf is None:
                        nihai_durum = "hata"
                        nihai_mesaj = okuma_hata or "Ajan 3 çıktısı okunamadı."
                        break

                    gecerli, dogrulama_not = zarf_dogrula("ajan3", zarf)
                    if not gecerli:
                        self._olay_yaz(
                            log_dosyasi,
                            oid,
                            "zarf_hatasi",
                            {"ajan": "ajan3", "dosya": secili_rel, "hata": dogrulama_not},
                            aktif_ajan="ajan3",
                            tur=tur,
                            red_turu=red_turu,
                        )
                        nihai_durum = "hata"
                        nihai_mesaj = dogrulama_not
                        break

                    self._olay_yaz(
                        log_dosyasi,
                        oid,
                        "zarf_dogrulandi",
                        {"ajan": "ajan3", "dosya": secili_rel, "durum": zarf.get("durum")},
                        aktif_ajan="ajan3",
                        tur=tur,
                        red_turu=red_turu,
                    )
                    adimlar.append({
                        "tur": tur,
                        "ajan": "ajan3",
                        "durum": zarf["durum"],
                        "dosya": secili_rel,
                        "acp_ozet": acp_sonuc.get("summary", ""),
                    })

                    if zarf["durum"] == "red":
                        hedef = zarf["hedef_ajan"]
                        if hedef not in RED_HEDEFLERI["ajan3"]:
                            nihai_durum = "hata"
                            nihai_mesaj = f"Ajan 3 red zarfında geçersiz hedef_ajan: {hedef!r}"
                            break
                        yeni_haric = red_kanallarini_cikar(zarf, son_ajan2_zarfi)
                        for k in yeni_haric:
                            if k not in haric_kanallar:
                                haric_kanallar.append(k)
                        esik_ihlal_sayisi = sum(
                            1
                            for s in zarf.get("sorunlu_alanlar", [])
                            if isinstance(s, dict) and s.get("hata_turu") == "esik_asimi"
                        )
                        if esik_ihlal_sayisi > 0 and son_ajan2_zarfi:
                            onceki_adet = len(son_ajan2_zarfi.get("onerilen_kampanyalar", []))
                            uygun_adet = onceki_adet - esik_ihlal_sayisi
                            if uygun_adet >= 1:
                                aktif_kampanya_sayisi = min(aktif_kampanya_sayisi, uygun_adet)

                        red_turu += 1
                        red_gecmisi.append({"tur": tur, "red_turu": red_turu, "zarf": zarf})
                        if red_turu > max_red:
                            nihai_durum = "ust_sinir_asildi"
                            nihai_mesaj = (
                                f"Geri gönderme üst sınırı ({max_red} tur) aşıldı. "
                                f"Son gerekçe (Ajan 3 -> {hedef}): {zarf.get('gerekce')}"
                            )
                            son_cikti = zarf
                            self._olay_yaz(
                                log_dosyasi,
                                oid,
                                "ust_sinir_asildi",
                                {"red_turu": red_turu, "max_red_turu": max_red, "son_red": zarf},
                                aktif_ajan="ajan3",
                                tur=tur,
                                red_turu=red_turu,
                            )
                            break

                        son_red_zarfi = zarf
                        self._olay_yaz(
                            log_dosyasi,
                            oid,
                            "geri_gonderme",
                            {
                                "red_turu": red_turu,
                                "max_red_turu": max_red,
                                "gonderen_ajan": "ajan3",
                                "hedef_ajan": hedef,
                                "gerekce": zarf.get("gerekce"),
                                "haric_kanallar": haric_kanallar,
                                "sorunlu_alanlar": zarf.get("sorunlu_alanlar", []),
                            },
                            aktif_ajan="ajan3",
                            tur=tur,
                            red_turu=red_turu,
                        )
                        aktif_ajan = hedef
                        continue

                    nihai_durum = "onay"
                    nihai_mesaj = (
                        f"Zincir başarıyla tamamlandı: "
                        f"{zarf['nihai_rapor'].get('toplam_kampanya', 0)} kampanya onaylandı."
                    )
                    son_cikti = zarf
                    break
        except IptalEdildiHatasi as exc:
            nihai_durum = "iptal_edildi"
            nihai_mesaj = str(exc) or "Koşu kullanıcı tarafından durduruldu."
            self._olay_yaz(
                log_dosyasi,
                oid,
                "zincir_iptal_edildi",
                {"mesaj": nihai_mesaj},
                aktif_ajan=aktif_ajan,
                tur=tur,
                red_turu=red_turu,
            )
        except Exception as exc:
            nihai_durum = "hata"
            nihai_mesaj = f"Orkestratör çalışırken hata oluştu: {exc}"
            self._olay_yaz(
                log_dosyasi,
                oid,
                "zincir_hata",
                {"hata": str(exc)},
                aktif_ajan=aktif_ajan,
                tur=tur,
                red_turu=red_turu,
            )
        finally:
            self.arac_adi = onceki_arac
            self.max_red_turu = onceki_max_red

        bitis_zamani = utc_now()
        if son_cikti is not None:
            son_cikti_yol = run_dir / "son-cikti.json"
            son_cikti_yol.write_text(
                json.dumps(son_cikti, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        ozet = _anonimize_et(
            {
                "oturum_id": oid,
                "durum": nihai_durum,
                "mesaj": nihai_mesaj,
                "arac": secilen_arac,
                "baslangic_zamani": baslangic_zamani,
                "bitis_zamani": bitis_zamani,
                "toplam_adim": len(adimlar),
                "red_turu": red_turu,
                "max_red_turu": max_red,
                "haric_kanallar": haric_kanallar,
                "istek": {
                    "gorev_metni": istek.gorev_metni,
                    "kategori": istek.kategori,
                    "hedef_bolge": istek.hedef_bolge,
                    "hedef_perakendeci": istek.hedef_perakendeci,
                    "aktuel_fiyat_min_tl": istek.aktuel_fiyat_min_tl,
                    "aktuel_fiyat_max_tl": istek.aktuel_fiyat_max_tl,
                    "toplam_butce": istek.toplam_butce,
                    "hedef_cpa_max": istek.hedef_cpa_max,
                    "kampanya_sayisi": istek.kampanya_sayisi,
                    "limit": istek.limit,
                },
                "log_dosyasi": _goreceli_yol(log_dosyasi, self.calisma_dizini),
                "adimlar": adimlar,
                "red_gecmisi": red_gecmisi,
                "son_cikti": son_cikti,
            },
            self.calisma_dizini,
        )

        ozet_dosyasi.write_text(
            json.dumps(ozet, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self._olay_yaz(
            log_dosyasi,
            oid,
            "zincir_tamamlandi",
            {
                "durum": nihai_durum,
                "mesaj": nihai_mesaj,
                "toplam_adim": len(adimlar),
                "red_turu": red_turu,
                "max_red_turu": max_red,
                "ozet_dosyasi": _goreceli_yol(ozet_dosyasi, self.calisma_dizini),
            },
            aktif_ajan="cekirdek",
            tur=tur,
            red_turu=red_turu,
        )

        _guvenli_yazdir(f"\n[Orkestratör] Koşu Bitti -> Durum: {nihai_durum} | {nihai_mesaj}")
        _guvenli_yazdir(f"[Orkestratör] Birleşik oturum kaydı: {_goreceli_yol(log_dosyasi, self.calisma_dizini)}")
        return ozet


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PrimeBee Çekirdek — 3 Ajanlı Zed ACP Orkestratörü (Ajan 1 -> Ajan 2 -> Ajan 3)"
    )
    parser.add_argument("--config", type=Path, default=Path("config.json"), help="Ayar dosyası yolu")
    parser.add_argument("--arac", type=str, default=None, help="Zed ACP aracı (config.json anahtarı)")
    parser.add_argument("--gorev", type=str, default=GorevIstegi.gorev_metni, help="Kullanıcı iş tanımı")
    parser.add_argument("--kategori", type=str, default="Moda", help="Hedef sektör/kategori")
    parser.add_argument("--hedef-bolge", type=str, default="TR-Marmara", help="Hedef coğrafi pazar")
    parser.add_argument("--hedef-perakendeci", type=str, default="A101", help="Hedef yerli perakendeci (A101/BİM/Şok/Migros)")
    parser.add_argument("--fiyat-min", type=float, default=150.0, help="Aktüel fiyat bandı alt sınırı (TL)")
    parser.add_argument("--fiyat-max", type=float, default=750.0, help="Aktüel fiyat bandı üst sınırı (TL)")
    parser.add_argument("--toplam-butce", type=float, default=10000.0, help="Toplam kampanya bütçesi (TL)")
    parser.add_argument("--hedef-cpa-max", type=float, default=80.0, help="Hedef tavan CPA eşiği (TL)")
    parser.add_argument("--kampanya-sayisi", type=int, default=3, help="Önerilecek kampanya sayısı")
    parser.add_argument("--limit", type=int, default=4, help="Ajan 1 maksimum kayıt sayısı")
    parser.add_argument("--max-red-turu", type=int, default=None, help="Maksimum geri gönderme turu (varsayılan: 2)")
    parser.add_argument("--otomatik-onay", action="store_true", help="İzin isteklerini otomatik onayla")
    args = parser.parse_args()

    orkestrator = ZincirOrkestrator(
        config_path=args.config,
        arac_adi=args.arac,
        otomatik_onay=args.otomatik_onay,
        max_red_turu=args.max_red_turu,
    )
    istek = GorevIstegi(
        gorev_metni=args.gorev,
        kategori=args.kategori,
        hedef_bolge=args.hedef_bolge,
        hedef_perakendeci=args.hedef_perakendeci,
        aktuel_fiyat_min_tl=args.fiyat_min,
        aktuel_fiyat_max_tl=args.fiyat_max,
        toplam_butce=args.toplam_butce,
        hedef_cpa_max=args.hedef_cpa_max,
        kampanya_sayisi=args.kampanya_sayisi,
        limit=args.limit,
        arac_adi=args.arac,
        max_red_turu=args.max_red_turu,
    )
    ozet = orkestrator.calistir(istek)
    return 0 if ozet["durum"] in ("onay", "ust_sinir_asildi") else 1


if __name__ == "__main__":
    sys.exit(main())
