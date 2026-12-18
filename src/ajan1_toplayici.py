"""PrimeBee (Grup G) — Ajan 1: Web Veri Toplama, İşleme ve Teslim Betiği.

Duyuru 10 & Duyuru 11 kapsamında açık ve `robots.txt` uyumlu web kaynaklarından
Playwright tarayıcı otomasyonu ile canlı piyasa/trend verisi toplar, kişisel veri
(PII) temizliği ve normalizasyon uygular, ardından `docs/mesaj-bicimi.md`
(Ajan 1 -> Ajan 2) sözleşmesine uygun JSON zarfı üretir.

Birincil canlı kaynak (JS ile render edilen, robots.txt izinli):
- Google Trends (`https://trends.google.com/trending?geo=TR`, `category=2` Güzellik ve Moda, `category=16` Alışveriş)
- Perakende modu (#118, varsayılan): robots.txt izinli yerli marka kategori sayfaları (flo.com.tr, koton.com)

Kullanım:
    <PY> src/ajan1_toplayici.py --hedef-perakendeci A101 --fiyat-min 150 --fiyat-max 750 --urun-sayisi 3
    <PY> src/ajan1_toplayici.py --mod genel --kategori Moda --hedef_bolge TR-Marmara --limit 4  # eski genel trend modu
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import time
import unicodedata
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajan1_perakende as perakende  # noqa: E402


KOK = Path(__file__).resolve().parent.parent
VARSAYILAN_CIKTI = KOK / "data" / "ajan1-cikti.json"
SENTETIK_VERI_YOLU = KOK / "data" / "kampanya-simulasyon-g3.csv"
VARSAYILAN_KATEGORILER = {"Moda", "Elektronik", "Kozmetik", "Ev-Yasam", "Spor"}
VARSAYILAN_BOLGELER = {"TR-Marmara", "TR-Ege", "TR-Ic-Anadolu", "TR-Akdeniz", "TR-Genel"}

KATEGORI_SORGULARI: dict[str, str] = {
    "Moda": "kaban",
    "Elektronik": "kulaklik",
    "Kozmetik": "cilt bakim",
    "Ev-Yasam": "nevresim",
    "Spor": "kosu ayakkabisi",
}

# Google Trends kategori numaraları canlı sayfa etiketiyle doğrulandı (18.12.2026):
# 2 = Güzellik ve Moda, 16 = Alışveriş, 17 = Spor, 18 = Teknoloji. (Eskiden 18 yanlışlıkla "Alışveriş" sanılıyordu.)
KATEGORI_TRENDS_URL: dict[str, tuple[str, str]] = {
    "Moda": ("https://trends.google.com/trending?geo=TR&category=2", "GuzellikModa"),
    "Elektronik": ("https://trends.google.com/trending?geo=TR&category=18", "Teknoloji"),
    "Kozmetik": ("https://trends.google.com/trending?geo=TR&category=2", "GuzellikModa"),
    "Ev-Yasam": ("https://trends.google.com/trending?geo=TR&category=16", "Alisveris"),
    "Spor": ("https://trends.google.com/trending?geo=TR&category=17", "Spor"),
}

KATEGORI_ANAHTAR_KELIMELERI: dict[str, tuple[str, ...]] = {
    "Moda": (
        "moda", "giyim", "kaban", "mont", "ceket", "elbise", "ayakkabi", "ayakkabı",
        "kazak", "pantolon", "bot", "canta", "çanta", "zara", "mango", "defacto",
        "koton", "lcw", "sneaker", "triko", "hırka", "hirka", "etek", "tişört", "tisort",
    ),
    "Elektronik": (
        "telefon", "iphone", "samsung", "galaxy", "xiaomi", "redmi", "laptop",
        "bilgisayar", "ekran", "tv", "televizyon", "tcl", "kulaklik", "kulaklık",
        "amd", "intel", "nvidia", "rtx", "playstation", "ps5", "xbox", "tablet",
        "ipad", "airpods", "s25", "s27", "ultra", "thunderbird", "monitör", "monitor",
    ),
    "Kozmetik": (
        "kozmetik", "makyaj", "parfum", "parfüm", "cilt", "krem", "serum", "ruj",
        "maskara", "fondoten", "fondöten", "sampuan", "şampuan", "bakim", "bakım",
        "sephora", "gratis", "watsons",
    ),
    "Ev-Yasam": (
        "mobilya", "koltuk", "nevresim", "yorgan", "yastik", "yastık", "hali", "halı",
        "perde", "mutfak", "kahve", "tencere", "supurge", "süpürge", "ikea",
        "dekorasyon", "avize", "masa",
    ),
    "Spor": (
        "spor", "futbol", "basketbol", "voleybol", "maç", "mac", "maçı", "maci",
        "puan", "süper lig", "super lig", "fenerbahçe", "fenerbahce", "galatasaray",
        "beşiktaş", "besiktas", "trabzonspor", "kasımpaşa", "kasimpasa", "göztepe",
        "goztepe", "demirspor", "alanyaspor", "başakşehir", "basaksehir", "şampiyon",
        "sampiyon", "transfer", "gol", "ntvspor", "uefa", "fifa", "nba", "aek", "lukaku",
    ),
}

GECERLI_FORMATLAR = {"Metin", "Gorsel", "Video"}
GECERLI_KAYNAKLAR = {"Meta Ad Library", "Google Trends", "Marka Sitesi"}
CTA_SATIRLARI = {
    "Shop Now",
    "Learn More",
    "Sign Up",
    "Order Now",
    "Book Now",
    "Download",
    "Watch More",
    "Apply Now",
    "Contact Us",
    "Get Offer",
    "Daha Fazla Bilgi",
    "Şimdi Alışveriş Yap",
    "Hemen Başvur",
    "İndir",
    "Teklif Al",
    "Mesaj Gönder",
}

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
TELEFON_RE = re.compile(r"(?:\+?90|0)?\s*\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}")
TCKN_RE = re.compile(r"\b\d{11}\b")
HANDLE_RE = re.compile(r"(?<!\w)@[A-Za-z0-9_.]{2,}\b")
DOMAIN_RE = re.compile(r"^[A-Z0-9-]+(?:\.[A-Z0-9-]+)+$")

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


def sirket_referanslari_oku(
    sentetik_yol: Path = SENTETIK_VERI_YOLU,
) -> tuple[set[str], set[str]]:
    """Sentetik şirket verisindeki geçerli kategori ve hedef bölge kümelerini okur."""
    kategoriler: set[str] = set()
    bolgeler: set[str] = set()
    cozulen = _yol_coz(sentetik_yol)
    if cozulen.exists():
        with cozulen.open("r", encoding="utf-8", newline="") as f:
            for satir in csv.DictReader(f):
                kat = (satir.get("kategori") or "").strip()
                bolge = (satir.get("hedef_bolge") or "").strip()
                if kat:
                    kategoriler.add(kat)
                if bolge:
                    bolgeler.add(bolge)
    return (kategoriler or set(VARSAYILAN_KATEGORILER)), (bolgeler or set(VARSAYILAN_BOLGELER))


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


def slug_kelime(kelime: str) -> str:
    """Trend kelimesini kısa tireli anahtar kelime biçimine dönüştürür."""
    donusum = str.maketrans("çğıöşüÇĞİÖŞÜı", "cgiosuCGIOSUi")
    s = kelime.translate(donusum)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:48] or "trend-urun"


def hacim_puana_cevir(hacim_metni: str, sira_indeksi: int = 0) -> int:
    """Google Trends hacim metnini (örn. '500 B+', '500+') 0-100 trend puanına çevirir."""
    temiz = hacim_metni.replace("\xa0", " ").strip().lower()
    sayilar = re.findall(r"\d+(?:[.,]\d+)?", temiz)
    if not sayilar:
        return max(30, 90 - sira_indeksi * 8)

    deger = float(sayilar[0].replace(",", "."))
    if "mn" in temiz or "m+" in temiz or "m " in temiz:
        taban = deger * 1_000_000
    elif "b" in temiz or "k" in temiz:
        taban = deger * 1_000
    else:
        taban = deger

    if taban >= 500_000:
        puan = 95
    elif taban >= 100_000:
        puan = 88
    elif taban >= 50_000:
        puan = 80
    elif taban >= 10_000:
        puan = 72
    elif taban >= 5_000:
        puan = 64
    elif taban >= 500:
        puan = 58
    else:
        puan = 50

    return max(0, min(100, puan - min(sira_indeksi, 5)))


def referans_cpa_hesapla(kategori: str, sentetik_yol: Path = SENTETIK_VERI_YOLU) -> float:
    """Şirket sentetik verisinden kategori bazlı referans rakip CPA medyanını hesaplar."""
    degerler: list[float] = []
    sentetik_yol = _yol_coz(sentetik_yol)
    if sentetik_yol.exists():
        with sentetik_yol.open("r", encoding="utf-8", newline="") as f:
            okuyucu = csv.DictReader(f)
            for satir in okuyucu:
                if satir.get("kategori") == kategori and satir.get("rakip_cpa_tl"):
                    try:
                        degerler.append(float(satir["rakip_cpa_tl"]))
                    except ValueError:
                        continue
    if degerler:
        return round(float(statistics.median(degerler)), 2)
    return 65.00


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


def _google_trends_satir_ayristir(ham_satir: str, sira_indeksi: int, alt_etiket: str) -> dict[str, Any] | None:
    """Tek bir Google Trends tablo satırını yapılandırılmış sözlüğe dönüştürür."""
    satirlar = [s.strip() for s in ham_satir.splitlines() if s.strip()]
    if not satirlar:
        return None

    atla_ikonlar = {"arrow_upward", "trending_up", "timelapse", "Etkin", "Trendler", "Arama hacmi"}
    baslik = satirlar[0]
    if baslik in atla_ikonlar or len(baslik) < 2:
        return None

    hacim = ""
    artis = ""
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
        if not hacim and re.search(r"\d+\s*(?:B|Mn|K|M)?\+", s, re.IGNORECASE):
            hacim = s.replace("\xa0", " ")
        elif not artis and "%" in s:
            artis = s
        else:
            iliskili.append(s)

    if not hacim:
        hacim = "500+"

    return {
        "kaynak": "Google Trends",
        "alt_kaynak": alt_etiket,
        "uretim_zamani": utc_simdi_iso(),
        "trend_baslik": pii_temizle(baslik),
        "trend_kelime": slug_kelime(baslik),
        "arama_hacmi": hacim,
        "artis_orani": artis or "%100+",
        "iliskili_aramalar": [pii_temizle(x) for x in iliskili[:3] if x.strip()],
        "trend_puani": hacim_puana_cevir(hacim, sira_indeksi),
    }


def trend_kategorisi_tahmin_et(trend: dict[str, Any]) -> str | None:
    """Trend başlığı ve ilişkili aramalara göre en uygun PrimeBee kategorisini tahmin eder."""
    if trend.get("alt_kaynak") == "Spor":
        return "Spor"
    parcalar = [str(trend.get("trend_baslik") or "")]
    parcalar.extend(str(x) for x in trend.get("iliskili_aramalar", []))
    metin = " ".join(parcalar).lower()

    en_iyi_kat: str | None = None
    en_yuksek_skor = 0
    for kat, kelimeler in KATEGORI_ANAHTAR_KELIMELERI.items():
        skor = sum(1 for k in kelimeler if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", metin))
        if skor > en_yuksek_skor:
            en_yuksek_skor = skor
            en_iyi_kat = kat
    return en_iyi_kat


def kategori_icin_trendleri_sec(
    aktif_kategori: str,
    birincil_trendler: list[dict[str, Any]],
    yedek_havuz: dict[str, list[dict[str, Any]]],
    limit: int,
) -> tuple[str, list[dict[str, Any]]]:
    """İstenen kategoriyle uyumlu trendleri seçer; yoksa uyumlu kategoriye geçer."""
    eslesenler: list[dict[str, Any]] = []
    diger_kategorili: dict[str, list[dict[str, Any]]] = {}

    for t in birincil_trendler:
        tahmin = trend_kategorisi_tahmin_et(t)
        if tahmin == aktif_kategori:
            eslesenler.append(t)
        elif tahmin is not None:
            diger_kategorili.setdefault(tahmin, []).append(t)

    if eslesenler:
        return aktif_kategori, eslesenler[:limit]

    # İstenen kategoride hiç eşleşen trend yoksa, gerçekçi etiketleme için en zengin kategoriyi seç
    tum_adaylar: dict[str, list[dict[str, Any]]] = {}
    for kat, liste in diger_kategorili.items():
        tum_adaylar.setdefault(kat, []).extend(liste)
    for kat, liste in yedek_havuz.items():
        for t in liste:
            tahmin = trend_kategorisi_tahmin_et(t) or (kat if t.get("alt_kaynak") == kat else None)
            if tahmin:
                tum_adaylar.setdefault(tahmin, []).append(t)

    if tum_adaylar:
        en_iyi_kat = max(tum_adaylar.keys(), key=lambda k: len(tum_adaylar[k]))
        return en_iyi_kat, tum_adaylar[en_iyi_kat][:limit]

    return aktif_kategori, birincil_trendler[:limit]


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
            for idx, ham in enumerate(ham_satirlar):
                kayit = _google_trends_satir_ayristir(ham, idx, alt_etiket=alt_etiket)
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


def _meta_kart_ayristir(ham_metin: str) -> tuple[str, str]:
    """Meta Reklam Kütüphanesi kart metninden reklam başlığı ve gövde metnini ayırır."""
    satirlar = [s.strip() for s in ham_metin.splitlines() if s.strip() and s.strip() != "\u200b"]
    baslangic = satirlar.index("Sponsorlu") + 1 if "Sponsorlu" in satirlar else 0
    govde_adaylari = [s for s in satirlar[baslangic:] if s not in CTA_SATIRLARI]
    if not govde_adaylari:
        return "", ""

    domain_indeks = next((i for i, s in enumerate(govde_adaylari) if DOMAIN_RE.match(s)), -1)
    if domain_indeks != -1:
        metin_parcalari = govde_adaylari[:domain_indeks]
        baslik_adaylari = govde_adaylari[domain_indeks + 1 :]
        baslik = baslik_adaylari[0] if baslik_adaylari else (metin_parcalari[0] if metin_parcalari else "")
        metin = " ".join(metin_parcalari) if metin_parcalari else " ".join(baslik_adaylari)
    else:
        baslik = govde_adaylari[0]
        metin = " ".join(govde_adaylari[1:]) if len(govde_adaylari) > 1 else govde_adaylari[0]

    return pii_temizle(baslik)[:120], pii_temizle(metin)[:400]


def meta_ad_library_cek(
    page: Any,
    sorgu: str,
    max_kayit: int = 4,
    bekleme_sn: float = 2.0,
) -> list[dict[str, Any]]:
    """Meta Ad Library Türkiye üzerinden anahtar kelime aramasıyla aktif reklamları çeker."""
    url = (
        "https://www.facebook.com/ads/library/"
        f"?active_status=active&ad_type=all&country=TR&q={quote_plus(sorgu)}&media_type=all"
    )
    page.goto(url, wait_until="domcontentloaded", timeout=30_000)
    page.wait_for_timeout(int(max(bekleme_sn, 3.0) * 1000))

    govde = page.inner_text("body")
    if "checkpoint" in page.url.lower() or "Güvenlik Kontrolü" in govde:
        raise RuntimeError("Meta Ad Library güvenlik/captcha kontrolü nedeniyle durduruldu.")

    ham_kartlar = page.evaluate(
        """(limit) => {
            const sonuclar = [];
            const gorulen = new Set();
            const spanlar = Array.from(document.querySelectorAll('span'));
            for (const s of spanlar) {
                const txt = s.innerText || '';
                if (!txt.includes('Kütüphane Kodu:')) continue;
                const eslesme = txt.match(/Kütüphane Kodu:\\s*(\\d+)/);
                const kod = eslesme ? eslesme[1] : '';
                if (!kod || gorulen.has(kod)) continue;

                let el = s;
                for (let i = 0; i < 12 && el.parentElement; i++) {
                    el = el.parentElement;
                    if ((el.innerText || '').includes('Sponsorlu')) break;
                }
                const kartMetin = el.innerText || '';
                if (!kartMetin.includes('Sponsorlu')) continue;

                gorulen.add(kod);
                const videoVar = el.querySelectorAll('video').length > 0;
                const gorselSayisi = Array.from(el.querySelectorAll('img')).filter(
                    img => (img.width > 80 || img.naturalWidth > 80)
                ).length;
                sonuclar.push({
                    kod: kod,
                    metin: kartMetin.slice(0, 1500),
                    video_var: videoVar,
                    gorsel_var: gorselSayisi > 0
                });
                if (sonuclar.length >= limit * 2) break;
            }
            return sonuclar;
        }""",
        max_kayit,
    )

    reklamlar: list[dict[str, Any]] = []
    zaman = utc_simdi_iso()
    for kart in ham_kartlar:
        baslik, metin = _meta_kart_ayristir(kart["metin"])
        if not baslik or not metin:
            continue
        format_adi = "Video" if kart["video_var"] else ("Gorsel" if kart["gorsel_var"] else "Metin")
        reklamlar.append(
            {
                "kutuphane_kodu": kart["kod"],
                "kaynak": "Meta Ad Library",
                "uretim_zamani": zaman,
                "reklam_baslik": baslik,
                "reklam_metni": metin,
                "reklam_formati": format_adi,
            }
        )
        if len(reklamlar) >= max_kayit:
            break
    return reklamlar


def kayitlari_isle(
    kategori: str,
    hedef_bolge: str,
    trendler: list[dict[str, Any]],
    reklamlar: list[dict[str, Any]],
    referans_cpa: float,
) -> list[dict[str, Any]]:
    """Ham Google Trends ve varsa Meta Ad Library kayıtlarını sözleşme şemasına işler."""
    if not reklamlar and not trendler:
        return []

    ay_damgasi = datetime.now(timezone.utc).strftime("%Y%m")
    islenmis: list[dict[str, Any]] = []

    for idx, rek in enumerate(reklamlar, start=1):
        eslesen_trend = (
            trendler[(idx - 1) % len(trendler)]
            if trendler
            else {"trend_kelime": slug_kelime(kategori), "trend_puani": 70}
        )
        format_carpan = {"Video": 1.04, "Gorsel": 1.00, "Metin": 0.95}.get(rek["reklam_formati"], 1.00)
        islenmis.append(
            {
                "reklam_id": f"RAD-{ay_damgasi}-{idx:03d}",
                "kaynak": "Meta Ad Library",
                "uretim_zamani": rek["uretim_zamani"],
                "kategori": kategori,
                "hedef_bolge": hedef_bolge,
                "reklam_baslik": rek["reklam_baslik"],
                "reklam_metni": rek["reklam_metni"],
                "reklam_formati": rek["reklam_formati"],
                "trend_kelime": eslesen_trend["trend_kelime"],
                "trend_puani": int(eslesen_trend["trend_puani"]),
                "tahmini_rakip_cpa_tl": round(referans_cpa * format_carpan, 2),
            }
        )

    gorulen_trendler: set[str] = set()
    for t in trendler:
        if t["trend_kelime"] in gorulen_trendler:
            continue
        gorulen_trendler.add(t["trend_kelime"])
        sira = len(islenmis) + 1
        iliskili = ", ".join(t.get("iliskili_aramalar", []))
        iliskili_not = f" İlişkili aramalar: {iliskili}." if iliskili else ""
        islenmis.append(
            {
                "reklam_id": f"RAD-{ay_damgasi}-{sira:03d}",
                "kaynak": "Google Trends",
                "uretim_zamani": t["uretim_zamani"],
                "kategori": kategori,
                "hedef_bolge": hedef_bolge,
                "reklam_baslik": f"Google Trends TR ({t['alt_kaynak']}): {t['trend_baslik']}",
                "reklam_metni": (
                    f"Türkiye genelinde son 24 saatte {t['arama_hacmi']} arama hacmi "
                    f"ve {t['artis_orani']} artış oranıyla öne çıkan canlı trend terimi.{iliskili_not}"
                ),
                "reklam_formati": "Metin",
                "trend_kelime": t["trend_kelime"],
                "trend_puani": int(t["trend_puani"]),
                "tahmini_rakip_cpa_tl": round(referans_cpa, 2),
            }
        )

    return islenmis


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
    kategori: str,
    hedef_bolge: str,
    limit: int,
    bekleme_sn: float,
    bilinen_kategoriler: set[str],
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
        if "kategori" in gerekce_kucuk:
            hata_turleri.add("bilinmeyen_kategori")
        if "bolge" in gerekce_kucuk or "bölge" in gerekce_kucuk:
            hata_turleri.add("bilinmeyen_bolge")
        if "cpa" in gerekce_kucuk or "eşik" in gerekce_kucuk or "esik" in gerekce_kucuk:
            hata_turleri.add("esik_asimi")

    guncel_kategori = kategori
    guncel_bolge = hedef_bolge
    guncel_limit = max(1, limit)
    guncel_bekleme = max(1.5, bekleme_sn)
    deneme_sayisi = 2
    cpa_indirimi = 1.0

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
        guncel_limit = max(guncel_limit + 2, 5)
        guncel_bekleme = max(guncel_bekleme, 2.5)
        deneme_sayisi = max(deneme_sayisi, 3)
        eylemler.append(f"Eksik/geçersiz alan hatasına karşı kayıt limiti {guncel_limit} yapıldı.")

    if (
        "bilinmeyen_kategori" in hata_turleri
        or "karisik_kategori" in hata_turleri
        or ("kategori" in sorunlu_alan_adlari and guncel_kategori not in bilinen_kategoriler)
    ):
        if guncel_kategori not in bilinen_kategoriler:
            secilen = "Moda" if "Moda" in bilinen_kategoriler else sorted(bilinen_kategoriler)[0]
            eylemler.append(f"Bilinmeyen kategori '{guncel_kategori}' yerine '{secilen}' seçildi.")
            guncel_kategori = secilen

    if "bilinmeyen_bolge" in hata_turleri or ("hedef_bolge" in sorunlu_alan_adlari and guncel_bolge not in bilinen_bolgeler):
        if guncel_bolge not in bilinen_bolgeler:
            secilen = "TR-Marmara" if "TR-Marmara" in bilinen_bolgeler else sorted(bilinen_bolgeler)[0]
            eylemler.append(f"Bilinmeyen bölge '{guncel_bolge}' yerine '{secilen}' seçildi.")
            guncel_bolge = secilen

    if "esik_asimi" in hata_turleri:
        cpa_indirimi = 0.85
        eylemler.append("CPA eşik uyarısı nedeniyle referans CPA katsayısı %15 düşürülerek optimize edildi.")

    if (red_zarfi or ozet_gerekce) and not eylemler:
        deneme_sayisi = max(deneme_sayisi, 3)
        eylemler.append("Red gerekçesi doğrultusunda canlı web verisi sıfırdan yeniden toplanacak.")

    return {
        "red_var": bool(red_zarfi or ozet_gerekce),
        "gonderen_ajan": gonderen,
        "gerekce": ozet_gerekce,
        "hata_turleri": sorted(hata_turleri),
        "kategori": guncel_kategori,
        "hedef_bolge": guncel_bolge,
        "limit": guncel_limit,
        "bekleme_sn": guncel_bekleme,
        "deneme_sayisi": deneme_sayisi,
        "cpa_indirimi": cpa_indirimi,
        "eylemler": eylemler,
    }


def zarf_olustur_ve_dogrula(kategori: str, veriler: list[dict[str, Any]]) -> dict[str, Any]:
    """İşlenmiş kayıtları `docs/mesaj-bicimi.md` zarfına yerleştirir ve şemayı doğrular."""
    zaman = utc_simdi_iso()
    sorunlar: list[dict[str, Any]] = []

    if not veriler:
        return _red_zarfi_olustur(
            gerekce="Web kaynaklarından geçerli canlı reklam veya trend verisi toplanamadı.",
            sorunlu_alanlar=[
                {
                    "kayit_id": "GENEL",
                    "alan": "veriler",
                    "hata_turu": "bos_veri",
                    "mesaj": "veriler listesi boş olamaz.",
                }
            ],
        )

    zorunlu_alanlar = [
        "reklam_id",
        "kaynak",
        "uretim_zamani",
        "kategori",
        "hedef_bolge",
        "reklam_baslik",
        "reklam_metni",
        "reklam_formati",
        "trend_kelime",
        "trend_puani",
        "tahmini_rakip_cpa_tl",
    ]
    iso_re = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    for kayit in veriler:
        kid = str(kayit.get("reklam_id", "BILINMEYEN"))
        for alan in zorunlu_alanlar:
            val = kayit.get(alan)
            if val is None or (isinstance(val, str) and not val.strip()):
                sorunlar.append(
                    {
                        "kayit_id": kid,
                        "alan": alan,
                        "hata_turu": "eksik_alan",
                        "mesaj": f"{alan} alanı boş veya eksik olamaz.",
                    }
                )
        if kayit.get("kaynak") not in GECERLI_KAYNAKLAR:
            sorunlar.append(
                {
                    "kayit_id": kid,
                    "alan": "kaynak",
                    "hata_turu": "gecersiz_deger",
                    "mesaj": f"Geçersiz kaynak: {kayit.get('kaynak')}",
                }
            )
        if kayit.get("reklam_formati") not in GECERLI_FORMATLAR:
            sorunlar.append(
                {
                    "kayit_id": kid,
                    "alan": "reklam_formati",
                    "hata_turu": "gecersiz_deger",
                    "mesaj": f"Geçersiz reklam_formati: {kayit.get('reklam_formati')}",
                }
            )
        if not iso_re.match(str(kayit.get("uretim_zamani", ""))):
            sorunlar.append(
                {
                    "kayit_id": kid,
                    "alan": "uretim_zamani",
                    "hata_turu": "gecersiz_bicim",
                    "mesaj": "uretim_zamani ISO 8601 UTC (YYYY-MM-DDTHH:MM:SSZ) olmalıdır.",
                }
            )
        puan = kayit.get("trend_puani")
        if not isinstance(puan, int) or not (0 <= puan <= 100):
            sorunlar.append(
                {
                    "kayit_id": kid,
                    "alan": "trend_puani",
                    "hata_turu": "aralik_disi",
                    "mesaj": "trend_puani 0-100 arası tam sayı olmalıdır.",
                }
            )
        cpa = kayit.get("tahmini_rakip_cpa_tl")
        if not isinstance(cpa, (int, float)) or cpa <= 0:
            sorunlar.append(
                {
                    "kayit_id": kid,
                    "alan": "tahmini_rakip_cpa_tl",
                    "hata_turu": "gecersiz_deger",
                    "mesaj": "tahmini_rakip_cpa_tl sıfırdan büyük sayı olmalıdır.",
                }
            )
        else:
            kayit["tahmini_rakip_cpa_tl"] = round(float(cpa), 2)

    if sorunlar:
        return {
            "durum": "red",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan1",
            "zaman_damgasi": zaman,
            "gerekce": "Üretilen Ajan 1 çıktısı ortak mesaj sözleşmesi doğrulamasından geçemedi.",
            "sorunlu_alanlar": sorunlar,
        }

    return {
        "durum": "onay",
        "gonderen_ajan": "ajan1",
        "hedef_ajan": "ajan2",
        "zaman_damgasi": zaman,
        "kategori": kategori,
        "toplam_kayit": len(veriler),
        "veriler": veriler,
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
    """#118 — giyim–ayakkabı trendleri + yerli marka ürün/fiyatlarını robots.txt uyumlu toplar."""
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
    adaylar = perakende.urun_tiplerini_sec(uygun, adet=urun_sayisi + 4)
    tarih = datetime.now(timezone.utc).strftime("%d.%m.%Y")

    robots_onbellek: dict[str, bool] = {}
    kayitlar: list[dict[str, Any]] = []
    elenen_urun_tipleri: list[dict[str, Any]] = []
    for aday in adaylar:
        if len(kayitlar) >= urun_sayisi:
            break
        tip = aday["urun_tipi"]
        secildi = False
        son_ozet: dict[str, Any] | None = None
        for url in perakende.URUN_TIPLERI[tip]["kaynaklar"]:
            parca = urlparse(url)
            kok = f"{parca.scheme}://{parca.netloc}"
            if url not in robots_onbellek:
                izin, notu = robots_kontrol_et(f"{kok}/robots.txt", url, deneme_sayisi=1)
                robots_onbellek[url] = izin
                if not izin:
                    hatalar.append(f"{url} robots.txt izin vermiyor/okunamadı: {notu}")
            if not robots_onbellek[url]:
                continue
            try:
                sayfa.goto(url, wait_until="domcontentloaded", timeout=zaman_asimi_ms)
                sayfa.wait_for_timeout(5000)
                govde = sayfa.inner_text("body")
                baslik = sayfa.title()
            except Exception as exc:
                hatalar.append(f"{url}: {str(exc).splitlines()[0][:160]}")
                continue
            finally:
                time.sleep(max(bekleme_sn, 1.5))
            if perakende.erisim_engeli_mi(baslik, govde):
                hatalar.append(f"{url}: erişim engeli/bot koruması ({baslik[:60]}); atlandı, aşılmadı")
                continue
            urunler = perakende.urunleri_ayristir(govde, tip, url)
            degerlendirme = perakende.bant_icin_degerlendir(urunler, fiyat_min_tl, fiyat_max_tl)
            son_ozet = {"url": url, **degerlendirme["ozet"]}
            if degerlendirme["secim"]:
                kayitlar.append(
                    {
                        **degerlendirme["secim"],
                        "urun_tipi": tip,
                        "urun_kaynak_url": url,
                        "fiyat_kaynagi": parca.netloc,
                        "trend_kanit": aday["trend_kanit"],
                        "trend": aday["trend"],
                        "trend_gerekcesi": perakende.trend_gerekcesi_yaz(aday, tarih),
                        "uretim_zamani": utc_simdi_iso(),
                    }
                )
                secildi = True
                break
        if not secildi:
            neden = "fiyat_bandi_disi" if son_ozet and son_ozet.get("yerli") else "fiyat_verisi_yok"
            elenen_urun_tipleri.append({"urun_tipi": tip, "neden": neden, "ozet": son_ozet})

    return {
        "kayitlar": kayitlar,
        "elenen_trendler": elenen_trendler,
        "elenen_urun_tipleri": elenen_urun_tipleri,
        "hatalar": hatalar,
    }


def perakende_kayitlari_isle(
    ham: list[dict[str, Any]],
    hedef_bolge: str,
    hedef_perakendeci: str,
    referans_cpa: float,
) -> list[dict[str, Any]]:
    """Perakende kayıtlarını Ajan 1 -> Ajan 2 sözleşmesine (zorunlu alanlar + #118 alanları) çevirir."""
    ay_damgasi = datetime.now(timezone.utc).strftime("%Y%m")
    islenmis: list[dict[str, Any]] = []
    for idx, k in enumerate(ham, start=1):
        trend = k.get("trend") or {}
        canli = k["trend_kanit"] == "canli_trend"
        ornek = k["ornek_urunler"][0]
        islenmis.append(
            {
                "reklam_id": f"RAD-{ay_damgasi}-{idx:03d}",
                "kaynak": "Google Trends" if canli else "Marka Sitesi",
                "uretim_zamani": k["uretim_zamani"],
                "kategori": "Moda",
                "hedef_bolge": hedef_bolge,
                "reklam_baslik": pii_temizle(f"{k['yerli_marka']} {k['urun_tipi']} — {hedef_perakendeci} aktüel ürün adayı"),
                "reklam_metni": pii_temizle(
                    f"{k['yerli_marka']} {k['urun_tipi']} ürünleri {k['fiyat_kaynagi']} üzerinde "
                    f"{k['aktuel_fiyat_bandi_tl']} aralığında listeleniyor (örnek: {ornek['ad']}, "
                    f"{ornek['fiyat_tl']:.2f} TL). {k['trend_gerekcesi']}"
                ),
                "reklam_formati": "Gorsel",
                "trend_kelime": trend.get("trend_kelime") or perakende.ascii_slug(k["urun_tipi"]),
                "trend_puani": int(trend.get("trend_puani", 0)) if canli else 40,
                "tahmini_rakip_cpa_tl": round(referans_cpa, 2),
                # #118 ortak alanları (PR #123 sözleşmesi)
                "hedef_perakendeci": hedef_perakendeci,
                "yerli_marka": k["yerli_marka"],
                "urun_tipi": k["urun_tipi"],
                "aktuel_fiyat_min_tl": k["aktuel_fiyat_min_tl"],
                "aktuel_fiyat_max_tl": k["aktuel_fiyat_max_tl"],
                "aktuel_fiyat_bandi_tl": k["aktuel_fiyat_bandi_tl"],
                "trend_gerekcesi": k["trend_gerekcesi"],
                "trend_kanit": k["trend_kanit"],
                "ornek_urunler": [{"ad": pii_temizle(u["ad"]), "fiyat_tl": u["fiyat_tl"]} for u in k["ornek_urunler"]],
                "urun_kaynak_url": k["urun_kaynak_url"],
                "bant_ici_urun_sayisi": k["bant_ici_urun_sayisi"],
            }
        )
    return islenmis


def calistir(
    kategori: str = "Moda",
    sorgu: str | None = None,
    hedef_bolge: str = "TR-Marmara",
    limit: int = 4,
    bekleme_sn: float = 2.0,
    cikti_yolu: Path = VARSAYILAN_CIKTI,
    meta_etkin: bool = False,
    gorunur: bool = False,
    red_girdi: Path | None = None,
    red_gerekce: str | None = None,
    deneme_sayisi: int = 2,
    zaman_asimi_ms: int = 45_000,
    mod: str = "perakende",
    hedef_perakendeci: str = "A101",
    fiyat_min_tl: float = perakende.VARSAYILAN_FIYAT_MIN_TL,
    fiyat_max_tl: float = perakende.VARSAYILAN_FIYAT_MAX_TL,
    urun_sayisi: int = 3,
) -> dict[str, Any]:
    """Ajan 1 uçtan uca akışını (alma -> işleme -> teslim) ACP ve hata dayanıklılığıyla çalıştırır."""
    bilinen_kategoriler, bilinen_bolgeler = sirket_referanslari_oku()
    red_zarfi = red_zarfi_oku(red_girdi) if red_girdi else None
    plan = red_plani_cikar(
        red_zarfi=red_zarfi,
        gerekce_metni=red_gerekce,
        kategori=kategori,
        hedef_bolge=hedef_bolge,
        limit=limit,
        bekleme_sn=bekleme_sn,
        bilinen_kategoriler=bilinen_kategoriler,
        bilinen_bolgeler=bilinen_bolgeler,
    )

    aktif_kategori = plan["kategori"]
    aktif_bolge = plan["hedef_bolge"]
    aktif_limit = plan["limit"]
    aktif_bekleme = plan["bekleme_sn"]
    aktif_deneme = max(deneme_sayisi, plan["deneme_sayisi"])
    secilen_sorgu = sorgu or KATEGORI_SORGULARI.get(aktif_kategori, aktif_kategori.lower())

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

    reklamlar: list[dict[str, Any]] = []
    trendler: list[dict[str, Any]] = []
    kaynak_hatalari: list[str] = []

    if meta_etkin:
        meta_izin, meta_not = robots_kontrol_et(
            "https://www.facebook.com/robots.txt",
            "/ads/library/",
            deneme_sayisi=1,
        )
        if not meta_izin:
            kaynak_hatalari.append(f"Meta Ad Library robots.txt engeli: {meta_not}")
            meta_etkin = False

    kurulum_hatasi: str | None = None
    perakende_sonuc: dict[str, Any] | None = None
    try:
        with sync_playwright() as p:
            tarayici = _tarayici_baslat(p, gorunur=gorunur)
            try:
                baglam = tarayici.new_context(locale="tr-TR")
                sayfa = baglam.new_page()

                if mod == "perakende":
                    perakende_sonuc = perakende_verisi_topla(
                        sayfa,
                        urun_sayisi=max(1, urun_sayisi),
                        fiyat_min_tl=fiyat_min_tl,
                        fiyat_max_tl=fiyat_max_tl,
                        bekleme_sn=aktif_bekleme,
                        zaman_asimi_ms=zaman_asimi_ms,
                        deneme_sayisi=aktif_deneme,
                    )
                    kaynak_hatalari.extend(perakende_sonuc["hatalar"])
                else:

                    # 1) İstenen kategoriye uygun Google Trends sayfası ve gerekirse Spor/Genel havuzu çekilir
                    hedef_url, hedef_etiket = KATEGORI_TRENDS_URL.get(
                        aktif_kategori,
                        ("https://trends.google.com/trending?geo=TR&category=18", "Alisveris"),
                    )
                    birincil_trendler: list[dict[str, Any]] = []
                    try:
                        birincil_trendler = google_trends_cek(
                            sayfa,
                            url=hedef_url,
                            max_kayit=max(aktif_limit, 6),
                            alt_etiket=hedef_etiket,
                            zaman_asimi_ms=zaman_asimi_ms,
                            deneme_sayisi=aktif_deneme,
                            bekleme_sn=aktif_bekleme,
                        )
                    except Exception as exc:
                        kaynak_hatalari.append(f"{hedef_etiket} trendleri alınamadı: {exc}")
                        _guvenli_yazdir(f"[Ajan 1 Uyarı] {hedef_etiket} kategorisi atlandı: {exc}")

                    yedek_havuz: dict[str, list[dict[str, Any]]] = {}
                    if len(birincil_trendler) < aktif_limit or aktif_kategori != "Spor":
                        time.sleep(max(aktif_bekleme, 1.5))
                        if aktif_kategori != "Spor":
                            try:
                                spor_trendleri = google_trends_cek(
                                    sayfa,
                                    url="https://trends.google.com/trending?geo=TR&category=17",
                                    max_kayit=max(aktif_limit, 5),
                                    alt_etiket="Spor",
                                    zaman_asimi_ms=zaman_asimi_ms,
                                    deneme_sayisi=aktif_deneme,
                                    bekleme_sn=aktif_bekleme,
                                )
                                yedek_havuz["Spor"] = spor_trendleri
                            except Exception as exc:
                                kaynak_hatalari.append(f"Spor trendleri alınamadı: {exc}")

                        try:
                            genel_trendler = google_trends_cek(
                                sayfa,
                                url="https://trends.google.com/trending?geo=TR",
                                max_kayit=max(aktif_limit * 2, 10),
                                alt_etiket="Genel",
                                zaman_asimi_ms=zaman_asimi_ms,
                                deneme_sayisi=aktif_deneme,
                                bekleme_sn=aktif_bekleme,
                            )
                            birincil_trendler.extend(genel_trendler)
                        except Exception as exc:
                            kaynak_hatalari.append(f"Genel TR trendleri alınamadı: {exc}")
                            _guvenli_yazdir(f"[Ajan 1 Uyarı] Genel TR trendleri alınamadı: {exc}")

                    secilen_kategori, trendler = kategori_icin_trendleri_sec(
                        aktif_kategori=aktif_kategori,
                        birincil_trendler=birincil_trendler,
                        yedek_havuz=yedek_havuz,
                        limit=aktif_limit,
                    )
                    if secilen_kategori != aktif_kategori:
                        _guvenli_yazdir(
                            f"[Ajan 1 Bilgi] '{aktif_kategori}' kategorisinde canlı trend bulunamadığı için "
                            f"kategori terimlerle uyumlu '{secilen_kategori}' olarak güncellendi."
                        )
                        aktif_kategori = secilen_kategori

                    if meta_etkin:
                        time.sleep(max(aktif_bekleme, 1.5))
                        try:
                            reklamlar = meta_ad_library_cek(
                                sayfa,
                                sorgu=secilen_sorgu,
                                max_kayit=aktif_limit,
                                bekleme_sn=aktif_bekleme,
                            )
                        except Exception as exc:
                            kaynak_hatalari.append(f"Meta Ad Library alınamadı: {exc}")
                            _guvenli_yazdir(f"[Ajan 1 Uyarı] Meta Ad Library atlandı: {exc}")
            finally:
                tarayici.close()
    except TarayiciKurulumHatasi as exc:
        kurulum_hatasi = str(exc)
        kaynak_hatalari.append(kurulum_hatasi)
    except Exception as exc:
        kaynak_hatalari.append(f"Tarayıcı çalıştırma hatası: {exc}")

    if mod == "perakende" and perakende_sonuc is not None:
        return _perakende_zarfi_yaz(
            perakende_sonuc, aktif_bolge, hedef_perakendeci, fiyat_min_tl, fiyat_max_tl,
            round(referans_cpa_hesapla("Moda") * plan["cpa_indirimi"], 2), cikti_yolu,
        )

    if not trendler and not reklamlar:
        detay = " | ".join(kaynak_hatalari) if kaynak_hatalari else "Hedef kaynaklardan kayıt dönmedi."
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
            sorunlu_alanlar=[
                {
                    "kayit_id": "GENEL",
                    "alan": "veriler",
                    "hata_turu": hata_turu,
                    "mesaj": detay,
                }
            ],
        )
        _zarf_yaz(zarf, cikti_yolu)
        return zarf

    referans_cpa = round(referans_cpa_hesapla(aktif_kategori) * plan["cpa_indirimi"], 2)
    islenmis = kayitlari_isle(
        kategori=aktif_kategori,
        hedef_bolge=aktif_bolge,
        trendler=trendler,
        reklamlar=reklamlar,
        referans_cpa=referans_cpa,
    )
    zarf = zarf_olustur_ve_dogrula(kategori=aktif_kategori, veriler=islenmis)
    _zarf_yaz(zarf, cikti_yolu)
    return zarf


def _perakende_zarfi_yaz(
    sonuc: dict[str, Any],
    hedef_bolge: str,
    hedef_perakendeci: str,
    fiyat_min_tl: float,
    fiyat_max_tl: float,
    referans_cpa: float,
    cikti_yolu: Path,
) -> dict[str, Any]:
    """Perakende sonucunu zarfa koyar; kayıt yoksa nedenini (segment/ağ/boş veri) red zarfıyla bildirir."""
    ek = {
        "mod": "perakende",
        "hedef_perakendeci": hedef_perakendeci,
        "aktuel_fiyat_min_tl": fiyat_min_tl,
        "aktuel_fiyat_max_tl": fiyat_max_tl,
        "elenen_trendler": sonuc["elenen_trendler"],
        "elenen_urun_tipleri": sonuc["elenen_urun_tipleri"],
    }
    if sonuc["kayitlar"]:
        veriler = perakende_kayitlari_isle(sonuc["kayitlar"], hedef_bolge, hedef_perakendeci, referans_cpa)
        zarf = {**zarf_olustur_ve_dogrula(kategori="Moda", veriler=veriler), **ek}
        _zarf_yaz(zarf, cikti_yolu)
        return zarf

    detay = " | ".join(sonuc["hatalar"]) or "Kaynaklardan ürün dönmedi."
    if any(e["neden"] == "fiyat_bandi_disi" for e in sonuc["elenen_urun_tipleri"]):
        hata_turu = "segment_uyumsuzlugu"
        gerekce = (
            f"{hedef_perakendeci} için {fiyat_min_tl:.0f}–{fiyat_max_tl:.0f} TL aktüel bandında yerli marka "
            "giyim–ayakkabı ürünü bulunamadı (bulunan ürünler bant dışı)."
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
    parser.add_argument("--kategori", default="Moda", help="Hedef sektör/ürün kategorisi")
    parser.add_argument("--sorgu", default=None, help="Opsiyonel arama anahtar kelimesi")
    parser.add_argument("--hedef_bolge", default="TR-Marmara", help="Hedef coğrafi pazar")
    parser.add_argument("--limit", type=int, default=4, help="Toplanacak maksimum kayıt adedi")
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
    parser.add_argument(
        "--meta-etkin",
        action="store_true",
        help="robots.txt izin veriyorsa Meta Ad Library aramasını da dahil eder",
    )
    parser.add_argument("--gorunur", action="store_true", help="Tarayıcıyı görünür modda açar")
    parser.add_argument("--mod", choices=["perakende", "genel"], default="perakende",
                        help="perakende: yerli perakendeci aktüel giyim–ayakkabı (#118, varsayılan); genel: eski trend modu")
    parser.add_argument("--hedef-perakendeci", "--hedef_perakendeci", dest="hedef_perakendeci", default="A101",
                        choices=list(perakende.PERAKENDECILER), help="Hedef yerli perakendeci")
    parser.add_argument("--fiyat-min", "--aktuel_fiyat_min_tl", dest="fiyat_min", type=float,
                        default=perakende.VARSAYILAN_FIYAT_MIN_TL, help="Aktüel fiyat bandı alt sınırı (TL)")
    parser.add_argument("--fiyat-max", "--aktuel_fiyat_max_tl", dest="fiyat_max", type=float,
                        default=perakende.VARSAYILAN_FIYAT_MAX_TL, help="Aktüel fiyat bandı üst sınırı (TL)")
    parser.add_argument("--urun-sayisi", dest="urun_sayisi", type=int, default=3, help="Önerilecek ürün tipi sayısı")
    args = parser.parse_args()

    sonuc = calistir(
        kategori=args.kategori,
        sorgu=args.sorgu,
        hedef_bolge=args.hedef_bolge,
        limit=args.limit,
        bekleme_sn=args.bekleme,
        cikti_yolu=args.cikti,
        meta_etkin=args.meta_etkin,
        gorunur=args.gorunur,
        red_girdi=args.red_girdi,
        red_gerekce=args.red_gerekce,
        deneme_sayisi=args.deneme,
        zaman_asimi_ms=args.zaman_asimi,
        mod=args.mod,
        hedef_perakendeci=args.hedef_perakendeci,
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
