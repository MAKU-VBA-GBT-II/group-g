"""PrimeBee (Grup G) — Ajan 1: Web Veri Toplama, İşleme ve Teslim Betiği.

Duyuru 10 & Duyuru 11 kapsamında açık ve `robots.txt` uyumlu web kaynaklarından
Playwright tarayıcı otomasyonu ile canlı piyasa/trend verisi toplar, kişisel veri
(PII) temizliği ve normalizasyon uygular, ardından `docs/mesaj-bicimi.md`
(Ajan 1 -> Ajan 2) sözleşmesine uygun JSON zarfı üretir.

Birincil canlı kaynak (JS ile render edilen, robots.txt izinli):
- Google Trends (`https://trends.google.com/trending?geo=TR`, `category=2` Güzellik ve Moda, `category=16` Alışveriş)
- `data/yerli-ureticiler.csv` listesindeki üretici katalogları (#135) ve arama artışı (#136)

Kullanım:
    <PY> src/ajan1_toplayici.py --fiyat-min 150 --fiyat-max 750 --urun-sayisi 3
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajan1_katalog as katalog  # noqa: E402
import ajan1_perakende as perakende  # noqa: E402
import ajan1_trend as arama_trendi  # noqa: E402


KOK = Path(__file__).resolve().parent.parent
VARSAYILAN_CIKTI = KOK / "data" / "ajan1-cikti.json"
VARSAYILAN_BOLGELER = {"TR-Marmara", "TR-Ege", "TR-Ic-Anadolu", "TR-Akdeniz", "TR-Genel"}

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
TELEFON_RE = re.compile(r"(?:\+?90|0)?\s*\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}")
TCKN_RE = re.compile(r"\b\d{11}\b")
HANDLE_RE = re.compile(r"(?<!\w)@[A-Za-z0-9_.]{2,}\b")

ROBOTS_OKUNAMADI = "robots.txt okunamadı"
AG_HATASI_IZLERI = (
    "net::err_",
    "urlopen error",
    "getaddrinfo",
    "name or service not known",
    "nodename nor servname",
    "temporary failure in name resolution",
    "connection refused",
    "network is unreachable",
)


class TarayiciKurulumHatasi(RuntimeError):
    """Playwright paketi veya Chromium tarayıcısı kurulu/çalıştırılabilir değil."""


def kurulum_ipucu() -> str:
    """Çalışan Python yorumlayıcısına göre (OS bağımsız) kurulum ipucu üretir."""
    return (
        "Depo kökünde 'baslat.py --sadece-kur' ile .venv kurulumunu tamamlayın "
        f"veya şunu çalıştırın: \"{sys.executable}\" -m playwright install chromium"
    )


def ag_hatasi_mi(metin: str) -> bool:
    """Hata metninin DNS/bağlantı kaynaklı (internet yok) olup olmadığını tahmin eder."""
    kucuk = metin.lower()
    return any(iz in kucuk for iz in AG_HATASI_IZLERI)


def utc_simdi_iso() -> str:
    """ISO 8601 UTC zaman damgası üretir (YYYY-MM-DDTHH:MM:SSZ)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _guvenli_yazdir(metin: str, **kwargs: Any) -> None:
    """Windows CP1254 veya farklı terminal kodlamalarında UnicodeEncodeError vermeden yazdırır."""
    try:
        print(metin, **kwargs)
    except UnicodeEncodeError:
        kodlama = sys.stdout.encoding or "ascii"
        guvenli = metin.encode(kodlama, errors="replace").decode(kodlama)
        print(guvenli, **kwargs)


def _yol_coz(yol: Path) -> Path:
    """Göreceli dosya yollarını depo köküne göre çözümler."""
    return yol if yol.is_absolute() else (KOK / yol)


def robots_kontrol_et(
    robots_url: str,
    hedef_yol: str,
    user_agent: str = "*",
    deneme_sayisi: int = 2,
    bekleme_sn: float = 1.0,
) -> tuple[bool, str]:
    """Hedef sitenin robots.txt kurallarını yeniden denemeli olarak kontrol eder."""
    son_hata: Exception | None = None
    for deneme in range(1, max(1, deneme_sayisi) + 1):
        try:
            req = urllib.request.Request(
                robots_url,
                headers={"User-Agent": "PrimeBee-Ajan1-Research/1.0"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                icerik = resp.read().decode("utf-8", errors="ignore")
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(icerik.splitlines())
            izinli = rp.can_fetch(user_agent, hedef_yol)
            return izinli, f"{robots_url} kontrol edildi (can_fetch={izinli})"
        except Exception as exc:
            son_hata = exc
            if deneme < deneme_sayisi:
                time.sleep(bekleme_sn)
    return False, f"{ROBOTS_OKUNAMADI}: {son_hata}"


def pii_temizle(metin: str) -> str:
    """Metinlerden olası e-posta, telefon, TCKN ve kullanıcı adlarını temizler."""
    temiz = EMAIL_RE.sub("[gizli-eposta]", metin)
    temiz = TELEFON_RE.sub("[gizli-tel]", temiz)
    temiz = TCKN_RE.sub("[gizli-no]", temiz)
    temiz = HANDLE_RE.sub("[gizli-hesap]", temiz)
    temiz = re.sub(r"\s+", " ", temiz).strip()
    return temiz


def _tarayici_baslat(playwright_obj: Any, gorunur: bool = False) -> Any:
    """Önce `.venv` ile kurulan Playwright Chromium'u, olmazsa sistem Chrome/Edge'i başlatır.

    Sıralama 3 OS'te aynı davranış için `baslat.py`'nin kurduğu Chromium'u önceler; sistem
    tarayıcıları yalnız yedektir. Hiçbiri açılamazsa kurulum ipuçlu `TarayiciKurulumHatasi` verir.
    """
    deneme_kanallari: list[str | None] = [None, "chrome", "msedge"]
    hatalar: list[str] = []
    for kanal in deneme_kanallari:
        try:
            kwargs: dict[str, Any] = {"headless": not gorunur}
            if kanal is not None:
                kwargs["channel"] = kanal
            return playwright_obj.chromium.launch(**kwargs)
        except Exception as exc:
            ilk_satir = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
            hatalar.append(f"{kanal or 'chromium'}: {ilk_satir[:200]}")
    raise TarayiciKurulumHatasi(
        "Tarayıcı başlatılamadı (" + "; ".join(hatalar) + "). " + kurulum_ipucu()
    )


def _google_trends_satir_ayristir(ham_satir: str, alt_etiket: str) -> dict[str, Any] | None:
    """Tek bir Google Trends tablo satırını yapılandırılmış sözlüğe dönüştürür."""
    satirlar = [s.strip() for s in ham_satir.splitlines() if s.strip()]
    if not satirlar:
        return None

    atla_ikonlar = {"arrow_upward", "trending_up", "timelapse", "Etkin", "Trendler", "Arama hacmi"}
    baslik = satirlar[0]
    if baslik in atla_ikonlar or len(baslik) < 2:
        return None

    iliskili: list[str] = []

    for s in satirlar[1:]:
        if (
            s in atla_ikonlar
            or "saat önce" in s
            or "dk." in s
            or "sa. sürdü" in s
            or "sürdü" in s
            or "gün önce" in s
            or "tane daha" in s
        ):
            continue
        # Arama hacmi ve artış hücreleri ilişkili arama değildir; artış #136 günlük sayılarından hesaplanır
        if "%" not in s and not re.search(r"\d+\s*(?:B|Mn|K|M)?\+", s, re.IGNORECASE):
            iliskili.append(s)

    return {
        "kaynak": "Google Trends",
        "alt_kaynak": alt_etiket,
        "uretim_zamani": utc_simdi_iso(),
        "trend_baslik": pii_temizle(baslik),
        "iliskili_aramalar": [pii_temizle(x) for x in iliskili[:3] if x.strip()],
    }


def google_trends_cek(
    page: Any,
    url: str = "https://trends.google.com/trending?geo=TR",
    max_kayit: int = 5,
    alt_etiket: str = "TR-Genel",
    zaman_asimi_ms: int = 45_000,
    deneme_sayisi: int = 2,
    bekleme_sn: float = 2.0,
) -> list[dict[str, Any]]:
    """Google Trends Türkiye tablosundan canlı trendleri gecikme/boş sonuç dayanıklılığıyla çeker."""
    son_hata: Exception | None = None
    for deneme in range(1, max(1, deneme_sayisi) + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=zaman_asimi_ms)
            try:
                page.wait_for_selector("table tbody tr", state="attached", timeout=min(20_000, zaman_asimi_ms))
            except Exception:
                # Yavaş render durumlarında ek kısa bekleme sonrası tekrar kontrol et
                page.wait_for_timeout(2000)
                page.wait_for_selector("table tbody tr", state="attached", timeout=10_000)

            page.wait_for_timeout(1000)

            govde = page.inner_text("body")
            govde_kucuk = govde.lower()
            if (
                "unusual traffic" in govde_kucuk
                or "olağan dışı trafik" in govde_kucuk
                or "recaptcha" in govde_kucuk
            ):
                raise PermissionError("Google Trends doğrulama/captcha duvarı tespit edildi; durduruldu.")

            ham_satirlar = page.evaluate(
                """() => {
                    const rows = Array.from(document.querySelectorAll('table tbody tr'));
                    return rows.map(r => r.innerText || '').filter(t => t.trim().length > 0);
                }"""
            )

            sonuclar: list[dict[str, Any]] = []
            for ham in ham_satirlar:
                kayit = _google_trends_satir_ayristir(ham, alt_etiket=alt_etiket)
                if kayit is None:
                    continue
                sonuclar.append(kayit)
                if len(sonuclar) >= max_kayit:
                    break

            if sonuclar:
                return sonuclar
            son_hata = RuntimeError(f"Google Trends tablosu boş döndü ({url}).")
        except PermissionError:
            raise
        except Exception as exc:
            son_hata = exc

        if deneme < deneme_sayisi:
            time.sleep(max(bekleme_sn, 1.5) * deneme)

    if son_hata is not None:
        raise son_hata
    return []


def _red_zarfi_olustur(
    gerekce: str,
    sorunlu_alanlar: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ajan 1 kaynaklı hata/boş veri durumunda standart red zarfı üretir."""
    return {
        "durum": "red",
        "gonderen_ajan": "ajan1",
        "hedef_ajan": "ajan1",
        "zaman_damgasi": utc_simdi_iso(),
        "gerekce": gerekce,
        "sorunlu_alanlar": sorunlu_alanlar,
    }


def red_zarfi_oku(red_yolu: Path) -> dict[str, Any] | None:
    """Ajan 2 veya Ajan 3'ten gelen red zarfı JSON dosyasını okur."""
    cozulen = _yol_coz(red_yolu)
    if not cozulen.exists():
        return None
    try:
        icerik = json.loads(cozulen.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(icerik, dict):
        return None
    return icerik


def red_plani_cikar(
    red_zarfi: dict[str, Any] | None,
    gerekce_metni: str | None,
    hedef_bolge: str,
    bekleme_sn: float,
    bilinen_bolgeler: set[str],
) -> dict[str, Any]:
    """Red zarfındaki gerekçe ve sorunlu alanlara göre yeniden toplama stratejisi belirler."""
    eylemler: list[str] = []
    hata_turleri: set[str] = set()
    sorunlu_alan_adlari: set[str] = set()
    gonderen = "yok"
    ozet_gerekce = (gerekce_metni or "").strip()

    if red_zarfi:
        gonderen = str(red_zarfi.get("gonderen_ajan") or "bilinmeyen")
        if not ozet_gerekce:
            ozet_gerekce = str(red_zarfi.get("gerekce") or "").strip()
        for sorun in red_zarfi.get("sorunlu_alanlar", []):
            if not isinstance(sorun, dict):
                continue
            ht = str(sorun.get("hata_turu") or "").strip()
            alan = str(sorun.get("alan") or "").strip()
            if ht:
                hata_turleri.add(ht)
            if alan:
                sorunlu_alan_adlari.add(alan)

    if ozet_gerekce:
        gerekce_kucuk = ozet_gerekce.lower()
        if "bayat" in gerekce_kucuk or "48 saat" in gerekce_kucuk or "eski" in gerekce_kucuk:
            hata_turleri.add("bayat_veri")
        if "eksik" in gerekce_kucuk or "boş" in gerekce_kucuk:
            hata_turleri.add("eksik_alan")
        if "bolge" in gerekce_kucuk or "bölge" in gerekce_kucuk:
            hata_turleri.add("bilinmeyen_bolge")

    guncel_bolge = hedef_bolge
    guncel_bekleme = max(1.5, bekleme_sn)
    deneme_sayisi = 2

    if "bayat_veri" in hata_turleri or "gelecek_zaman" in hata_turleri or "uretim_zamani" in sorunlu_alan_adlari:
        deneme_sayisi = max(deneme_sayisi, 3)
        eylemler.append("Bayat/geçersiz zaman damgası nedeniyle canlı veri taze UTC zamanıyla yeniden çekilecek.")

    if (
        "eksik_alan" in hata_turleri
        or "gecersiz_deger" in hata_turleri
        or "aralik_disi" in hata_turleri
        or "bos_veri" in hata_turleri
        or "kayit_sayisi_uyusmuyor" in hata_turleri
    ):
        guncel_bekleme = max(guncel_bekleme, 2.5)
        deneme_sayisi = max(deneme_sayisi, 3)
        eylemler.append("Eksik/geçersiz alan hatasına karşı bekleme ve deneme sayısı artırıldı.")

    if "bilinmeyen_bolge" in hata_turleri or ("hedef_bolge" in sorunlu_alan_adlari and guncel_bolge not in bilinen_bolgeler):
        if guncel_bolge not in bilinen_bolgeler:
            secilen = "TR-Marmara" if "TR-Marmara" in bilinen_bolgeler else sorted(bilinen_bolgeler)[0]
            eylemler.append(f"Bilinmeyen bölge '{guncel_bolge}' yerine '{secilen}' seçildi.")
            guncel_bolge = secilen

    if (red_zarfi or ozet_gerekce) and not eylemler:
        deneme_sayisi = max(deneme_sayisi, 3)
        eylemler.append("Red gerekçesi doğrultusunda canlı web verisi sıfırdan yeniden toplanacak.")

    return {
        "red_var": bool(red_zarfi or ozet_gerekce),
        "gonderen_ajan": gonderen,
        "gerekce": ozet_gerekce,
        "hata_turleri": sorted(hata_turleri),
        "hedef_bolge": guncel_bolge,
        "bekleme_sn": guncel_bekleme,
        "deneme_sayisi": deneme_sayisi,
        "eylemler": eylemler,
    }


def _zarf_yaz(zarf: dict[str, Any], cikti_yolu: Path) -> Path:
    """Üretilen zarfı UTF-8 JSON biçiminde hedef yola yazar."""
    cozulen = _yol_coz(cikti_yolu)
    cozulen.parent.mkdir(parents=True, exist_ok=True)
    with cozulen.open("w", encoding="utf-8") as f:
        json.dump(zarf, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return cozulen


def perakende_verisi_topla(
    sayfa: Any,
    urun_sayisi: int,
    fiyat_min_tl: float,
    fiyat_max_tl: float,
    bekleme_sn: float = 2.0,
    zaman_asimi_ms: int = 45_000,
    deneme_sayisi: int = 2,
) -> dict[str, Any]:
    """Giyim–ayakkabı trendlerini (#118) ve yerli üretici kataloglarındaki ürünleri (#135) toplar."""
    hatalar: list[str] = []
    trendler: list[dict[str, Any]] = []
    for etiket, (kat_no, _ad) in perakende.TRENDS_KATEGORILERI.items():
        url = "https://trends.google.com/trending?geo=TR" + (f"&category={kat_no}" if kat_no else "")
        try:
            trendler.extend(
                google_trends_cek(
                    sayfa, url=url, max_kayit=15, alt_etiket=etiket, zaman_asimi_ms=zaman_asimi_ms,
                    deneme_sayisi=1 if kat_no else deneme_sayisi, bekleme_sn=bekleme_sn,
                )
            )
        except PermissionError:
            raise
        except Exception as exc:  # boş kategori tablosu olağan bir durumdur
            hatalar.append(f"Google Trends {etiket}: {str(exc).splitlines()[0][:160]}")
        time.sleep(max(bekleme_sn, 1.5))

    uygun, elenen_trendler = perakende.trendleri_suz(trendler)
    katalog_urunleri, eksik_kaynaklar = katalog_topla(sayfa, bekleme_sn=bekleme_sn, zaman_asimi_ms=zaman_asimi_ms)
    hatalar.extend(f"{e['uretici']}: {e['neden']}" for e in eksik_kaynaklar)
    # #136: her katalog ürünü, ürün tipinin arama artışını taşır; Ajan 2 alternatif ürünü de buna göre seçebilir
    bugun, tipler = arama_trendi.turkiye_bugun(), {u["urun_tipi"] for u in katalog_urunleri}
    for sorun in arama_trendi.serpapi_topla(tipler, bugun, arama_trendi.TREND_CSV):
        _guvenli_yazdir(f"[Ajan 1 Uyarı] {arama_trendi.VERI_YOK}: {sorun}")
    gunluk = arama_trendi.kayitlari_oku(arama_trendi.TREND_CSV)
    artislar = {t: arama_trendi.trend_bilgisi(t, gunluk, bugun) for t in tipler}
    for u in katalog_urunleri:
        u.update(artislar[u["urun_tipi"]])
    uretici_sayisi = len({u["uretici"] for u in katalog_urunleri})
    # Her üreticiden en az bir seçenek kalsın: Ajan 3 bir ürünü reddederse Ajan 2 yerine başkasını koyabilir
    secim = katalog.urunleri_sec(
        katalog_urunleri, uygun, adet=max(urun_sayisi, uretici_sayisi), fiyat_min=fiyat_min_tl, fiyat_max=fiyat_max_tl
    )
    return {
        "kayitlar": secim,
        "katalog_urunleri": katalog_urunleri,
        "eksik_kaynaklar": eksik_kaynaklar,
        "elenen_trendler": elenen_trendler,
        "hatalar": hatalar,
    }


def katalog_topla(
    sayfa: Any, bekleme_sn: float = 2.0, zaman_asimi_ms: int = 45_000
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Listedeki üreticilerin katalog sayfalarını okur (#135).

    Açılmayan site programı durdurmaz; hangi üreticinin neden eksik olduğu ikinci listede döner.
    """
    urunler: list[dict[str, Any]] = []
    eksik: list[dict[str, str]] = []
    for u in katalog.ureticileri_oku():
        if not u["aktif"]:
            eksik.append({"uretici": u["uretici"], "neden": u["toplama"]})
            continue
        nedenler: list[str] = []
        bulunan: dict[str, dict[str, Any]] = {}
        for i, url in enumerate(u["katalog_sayfalari"]):
            if i:  # bekleme aynı siteye art arda istek atmamak içindir
                time.sleep(max(bekleme_sn, 1.5))
            try:
                kartlar = _katalog_sayfasi_oku(sayfa, url, zaman_asimi_ms)
            except Exception as exc:
                nedenler.append(f"{url}: {(str(exc).splitlines() or [type(exc).__name__])[0][:160]}")
                continue
            zaman = utc_simdi_iso()
            cozulen = katalog.kartlari_coz(kartlar, u["uretici"])
            if not cozulen:
                nedenler.append(f"{url}: sayfada ürün bulunamadı")
            for urun in cozulen:
                bulunan.setdefault(urun["urun_adi"], {"uretici": u["uretici"], **urun, "toplama_zamani": zaman})
        if bulunan:
            urunler.extend(bulunan.values())
            if nedenler:
                _guvenli_yazdir(f"[Ajan 1 Uyarı] {u['uretici']}: {' | '.join(nedenler)}")
        else:
            eksik.append({"uretici": u["uretici"], "neden": " | ".join(nedenler) or "katalog sayfası tanımlı değil"})
    return urunler, eksik


def _katalog_sayfasi_oku(sayfa: Any, url: str, zaman_asimi_ms: int) -> list[dict[str, str]]:
    parca = urlparse(url)
    izin, notu = robots_kontrol_et(f"{parca.scheme}://{parca.netloc}/robots.txt", url, deneme_sayisi=1)
    if not izin:
        raise PermissionError(f"robots.txt izin vermiyor/okunamadı: {notu}")
    sayfa.goto(url, wait_until="domcontentloaded", timeout=zaman_asimi_ms)
    # Sabit süre yerine ürün kartlarının sayısı durulana kadar beklenir (en çok 7 sn)
    kartlar: list[dict[str, str]] = []
    for _ in range(7):
        sayfa.wait_for_timeout(1000)
        onceki, kartlar = len(kartlar), sayfa.evaluate(katalog.KART_JS)
        if len(kartlar) >= 5 and len(kartlar) == onceki:
            break
    baslik = sayfa.title()
    if perakende.erisim_engeli_mi(baslik, sayfa.inner_text("body")):
        raise RuntimeError(f"erişim engeli/bot koruması ({baslik[:60]}); atlandı, aşılmadı")
    return kartlar


def perakende_kayitlari_isle(ham: list[dict[str, Any]], hedef_bolge: str) -> list[dict[str, Any]]:
    """Seçilen katalog ürünlerini Ajan 1 -> Ajan 2 kaydına çevirir (docs/mesaj-bicimi.md §2.1)."""
    return [
        {
            "kaynak": "Marka Sitesi",
            "uretim_zamani": k["urun"]["toplama_zamani"],
            "kategori": "Moda",
            "hedef_bolge": hedef_bolge,
            **k["urun"],
            "urun_adi": pii_temizle(k["urun"]["urun_adi"]),
            **arama_trendi.kanit_yaz(k["urun"]),
        }
        for k in ham
    ]


def calistir(
    hedef_bolge: str = "TR-Marmara",
    bekleme_sn: float = 2.0,
    cikti_yolu: Path = VARSAYILAN_CIKTI,
    gorunur: bool = False,
    red_girdi: Path | None = None,
    red_gerekce: str | None = None,
    deneme_sayisi: int = 2,
    zaman_asimi_ms: int = 45_000,
    fiyat_min_tl: float = perakende.VARSAYILAN_FIYAT_MIN_TL,
    fiyat_max_tl: float = perakende.VARSAYILAN_FIYAT_MAX_TL,
    urun_sayisi: int = 3,
) -> dict[str, Any]:
    """Ajan 1 uçtan uca akışını (alma -> işleme -> teslim) ACP ve hata dayanıklılığıyla çalıştırır."""
    red_zarfi = red_zarfi_oku(red_girdi) if red_girdi else None
    plan = red_plani_cikar(
        red_zarfi=red_zarfi,
        gerekce_metni=red_gerekce,
        hedef_bolge=hedef_bolge,
        bekleme_sn=bekleme_sn,
        bilinen_bolgeler=VARSAYILAN_BOLGELER,
    )

    aktif_bolge = plan["hedef_bolge"]
    aktif_bekleme = plan["bekleme_sn"]
    aktif_deneme = max(deneme_sayisi, plan["deneme_sayisi"])

    if plan["red_var"]:
        _guvenli_yazdir(
            f"[Ajan 1] Red geri bildirimi alındı (gönderen={plan['gonderen_ajan']}): "
            f"{plan['gerekce'] or 'gerekçe belirtilmedi'}"
        )
        for eylem in plan["eylemler"]:
            _guvenli_yazdir(f"  -> Düzeltici aksiyon: {eylem}")

    trends_izin, trends_not = robots_kontrol_et(
        "https://trends.google.com/robots.txt",
        "/trending?geo=TR",
        deneme_sayisi=aktif_deneme,
        bekleme_sn=1.0,
    )
    if not trends_izin:
        ag_sorunu = trends_not.startswith(ROBOTS_OKUNAMADI)
        gerekce = (
            f"Ağ/erişim hatası: Google Trends robots.txt okunamadı, internet bağlantısını kontrol edin ({trends_not})"
            if ag_sorunu
            else f"Google Trends robots.txt engeli: {trends_not}"
        )
        zarf = _red_zarfi_olustur(
            gerekce=gerekce,
            sorunlu_alanlar=[
                {
                    "kayit_id": "GENEL",
                    "alan": "kaynak",
                    "hata_turu": "ag_hatasi" if ag_sorunu else "robots_engeli",
                    "mesaj": trends_not,
                }
            ],
        )
        _zarf_yaz(zarf, cikti_yolu)
        _guvenli_yazdir(f"[Ajan 1 Hata] {gerekce}", file=sys.stderr)
        return zarf

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        mesaj = f"Playwright paketi bulunamadı ({exc}). {kurulum_ipucu()}"
        zarf = _red_zarfi_olustur(
            gerekce=f"Kurulum eksik: {mesaj}",
            sorunlu_alanlar=[
                {"kayit_id": "GENEL", "alan": "kaynak", "hata_turu": "kurulum_eksik", "mesaj": mesaj}
            ],
        )
        _zarf_yaz(zarf, cikti_yolu)
        _guvenli_yazdir(f"[Ajan 1 Hata] {mesaj}", file=sys.stderr)
        return zarf

    kaynak_hatalari: list[str] = []

    kurulum_hatasi: str | None = None
    perakende_sonuc: dict[str, Any] | None = None
    try:
        with sync_playwright() as p:
            tarayici = _tarayici_baslat(p, gorunur=gorunur)
            try:
                baglam = tarayici.new_context(locale="tr-TR")
                sayfa = baglam.new_page()

                perakende_sonuc = perakende_verisi_topla(
                    sayfa,
                    urun_sayisi=max(1, urun_sayisi),
                    fiyat_min_tl=fiyat_min_tl,
                    fiyat_max_tl=fiyat_max_tl,
                    bekleme_sn=aktif_bekleme,
                    zaman_asimi_ms=zaman_asimi_ms,
                    deneme_sayisi=aktif_deneme,
                )
            finally:
                tarayici.close()
    except TarayiciKurulumHatasi as exc:
        kurulum_hatasi = str(exc)
        kaynak_hatalari.append(kurulum_hatasi)
    except Exception as exc:
        kaynak_hatalari.append(f"Tarayıcı çalıştırma hatası: {exc}")

    if perakende_sonuc is not None:
        return _perakende_zarfi_yaz(
            perakende_sonuc, aktif_bolge, fiyat_min_tl, fiyat_max_tl, cikti_yolu,
        )

    # Tarayıcı hiç açılamadı ya da toplama yarıda kesildi
    detay = " | ".join(kaynak_hatalari) or "Hedef kaynaklardan kayıt dönmedi."
    if kurulum_hatasi:
        hata_turu = "kurulum_eksik"
    elif ag_hatasi_mi(detay):
        hata_turu = "ag_hatasi"
    elif "timeout" in detay.lower():
        hata_turu = "zaman_asimi"
    else:
        hata_turu = "bos_veri"
    _guvenli_yazdir(f"[Ajan 1 Hata] {hata_turu}: {detay}", file=sys.stderr)
    zarf = _red_zarfi_olustur(
        gerekce=f"Canlı web verisi toplanamadı: {detay}",
        sorunlu_alanlar=[{"kayit_id": "GENEL", "alan": "veriler", "hata_turu": hata_turu, "mesaj": detay}],
    )
    _zarf_yaz(zarf, cikti_yolu)
    return zarf


def _perakende_zarfi_yaz(
    sonuc: dict[str, Any],
    hedef_bolge: str,
    fiyat_min_tl: float,
    fiyat_max_tl: float,
    cikti_yolu: Path,
) -> dict[str, Any]:
    """Perakende sonucunu zarfa koyar; kayıt yoksa nedenini (segment/ağ/boş veri) red zarfıyla bildirir."""
    ek = {
        "mod": "perakende",
        "aktuel_fiyat_min_tl": fiyat_min_tl,
        "aktuel_fiyat_max_tl": fiyat_max_tl,
        "elenen_trendler": sonuc["elenen_trendler"],
        "katalog_urunleri": sonuc["katalog_urunleri"],
        "eksik_kaynaklar": sonuc["eksik_kaynaklar"],
    }
    if sonuc["kayitlar"]:
        veriler = perakende_kayitlari_isle(sonuc["kayitlar"], hedef_bolge)
        zarf = {
            "durum": "onay", "gonderen_ajan": "ajan1", "hedef_ajan": "ajan2", "zaman_damgasi": utc_simdi_iso(),
            "kategori": "Moda", "toplam_kayit": len(veriler), "veriler": veriler, **ek,
        }
        _zarf_yaz(zarf, cikti_yolu)
        return zarf

    detay = " | ".join(sonuc["hatalar"]) or "Kaynaklardan ürün dönmedi."
    if sonuc["katalog_urunleri"]:
        hata_turu = "segment_uyumsuzlugu"
        gerekce = (
            f"{fiyat_min_tl:.0f}–{fiyat_max_tl:.0f} TL aktüel bandında yerli üretici "
            f"ürünü bulunamadı (katalogdaki {len(sonuc['katalog_urunleri'])} ürün bant ya da mevsim dışı)."
        )
    elif ag_hatasi_mi(detay):
        hata_turu, gerekce = "ag_hatasi", f"Ağ/erişim hatası: {detay}"
    else:
        hata_turu, gerekce = "bos_veri", f"Giyim–ayakkabı ürün verisi toplanamadı: {detay}"
    zarf = {
        **_red_zarfi_olustur(
            gerekce=gerekce,
            sorunlu_alanlar=[{"kayit_id": "GENEL", "alan": "veriler", "hata_turu": hata_turu, "mesaj": detay[:500]}],
        ),
        **ek,
    }
    _guvenli_yazdir(f"[Ajan 1 Hata] {hata_turu}: {gerekce}", file=sys.stderr)
    _zarf_yaz(zarf, cikti_yolu)
    return zarf


def main() -> None:
    parser = argparse.ArgumentParser(
        description="PrimeBee Ajan 1 — Playwright ile robots.txt uyumlu canlı web veri toplayıcı"
    )
    # Çekirdek bu bayrakları hâlâ gönderiyor; tek akış katalog olduğu için değerleri kullanılmaz
    parser.add_argument("--kategori", choices=["Moda"], default="Moda", help=argparse.SUPPRESS)
    parser.add_argument("--mod", choices=["perakende"], default="perakende", help=argparse.SUPPRESS)
    parser.add_argument("--sorgu", "--limit", dest="_kullanilmayan", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--hedef_bolge", default="TR-Marmara", help="Hedef coğrafi pazar")
    parser.add_argument("--bekleme", type=float, default=2.0, help="İstekler arası bekleme (sn)")
    parser.add_argument("--cikti", type=Path, default=VARSAYILAN_CIKTI, help="Çıktı JSON dosya yolu")
    parser.add_argument(
        "--red-girdi",
        "--red_girdi",
        dest="red_girdi",
        type=Path,
        default=None,
        help="Önceki adımdan dönen standart red zarfı JSON dosya yolu",
    )
    parser.add_argument(
        "--red-gerekce",
        "--red_gerekce",
        dest="red_gerekce",
        default=None,
        help="Red zarfı dosyası yoksa doğrudan komut satırından iletilen red gerekçesi",
    )
    parser.add_argument("--deneme", type=int, default=2, help="Sayfa gecikmesi/boş sonuçta yeniden deneme sayısı")
    parser.add_argument("--zaman-asimi", dest="zaman_asimi", type=int, default=45_000, help="Sayfa zaman aşımı (ms)")
    parser.add_argument("--gorunur", action="store_true", help="Tarayıcıyı görünür modda açar")
    parser.add_argument("--fiyat-min", "--aktuel_fiyat_min_tl", dest="fiyat_min", type=float,
                        default=perakende.VARSAYILAN_FIYAT_MIN_TL, help="Aktüel fiyat bandı alt sınırı (TL)")
    parser.add_argument("--fiyat-max", "--aktuel_fiyat_max_tl", dest="fiyat_max", type=float,
                        default=perakende.VARSAYILAN_FIYAT_MAX_TL, help="Aktüel fiyat bandı üst sınırı (TL)")
    parser.add_argument("--urun-sayisi", dest="urun_sayisi", type=int, default=3, help="En az kaç ürün teslim edilecek (her üreticiden en az biri eklenir)")
    args = parser.parse_args()

    sonuc = calistir(
        hedef_bolge=args.hedef_bolge,
        bekleme_sn=args.bekleme,
        cikti_yolu=args.cikti,
        gorunur=args.gorunur,
        red_girdi=args.red_girdi,
        red_gerekce=args.red_gerekce,
        deneme_sayisi=args.deneme,
        zaman_asimi_ms=args.zaman_asimi,
        fiyat_min_tl=args.fiyat_min,
        fiyat_max_tl=args.fiyat_max,
        urun_sayisi=args.urun_sayisi,
    )
    _guvenli_yazdir(
        f"Ajan 1 tamamlandı: durum={sonuc['durum']}, "
        f"toplam_kayit={sonuc.get('toplam_kayit', 0)}, cikti={_yol_coz(args.cikti)}"
    )


if __name__ == "__main__":
    main()
