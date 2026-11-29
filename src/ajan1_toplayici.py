"""PrimeBee (Grup G) — Ajan 1: Web Veri Toplama, İşleme ve Teslim Betiği.

Duyuru 10 & Duyuru 11 kapsamında açık ve `robots.txt` uyumlu web kaynaklarından
Playwright tarayıcı otomasyonu ile canlı piyasa/trend verisi toplar, kişisel veri
(PII) temizliği ve normalizasyon uygular, ardından `docs/mesaj-bicimi.md`
(Ajan 1 -> Ajan 2) sözleşmesine uygun JSON zarfı üretir.

Birincil canlı kaynak (JS ile render edilen, robots.txt izinli):
- Google Trends (`https://trends.google.com/trending?geo=TR` ve `category=18`)

Kullanım:
    python src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import time
import unicodedata
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus


KOK = Path(__file__).resolve().parent.parent
VARSAYILAN_CIKTI = KOK / "data" / "ajan1-cikti.json"
SENTETIK_VERI_YOLU = KOK / "data" / "kampanya-simulasyon-g3.csv"

KATEGORI_SORGULARI: dict[str, str] = {
    "Moda": "kaban",
    "Elektronik": "kulaklik",
    "Kozmetik": "cilt bakim",
    "Ev-Yasam": "nevresim",
    "Spor": "kosu ayakkabisi",
}

GECERLI_FORMATLAR = {"Metin", "Gorsel", "Video"}
GECERLI_KAYNAKLAR = {"Meta Ad Library", "Google Trends"}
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


def utc_simdi_iso() -> str:
    """ISO 8601 UTC zaman damgası üretir (YYYY-MM-DDTHH:MM:SSZ)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def robots_kontrol_et(robots_url: str, hedef_yol: str, user_agent: str = "*") -> tuple[bool, str]:
    """Hedef sitenin robots.txt kurallarını kontrol eder."""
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
        return False, f"robots.txt okunamadı: {exc}"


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
    """Sistemde kurulu Chrome/Edge veya Playwright Chromium tarayıcısını başlatır."""
    deneme_kanallari = ["chrome", "msedge", None]
    son_hata: Exception | None = None
    for kanal in deneme_kanallari:
        try:
            kwargs: dict[str, Any] = {"headless": not gorunur}
            if kanal is not None:
                kwargs["channel"] = kanal
            return playwright_obj.chromium.launch(**kwargs)
        except Exception as exc:
            son_hata = exc
    raise RuntimeError(f"Tarayıcı başlatılamadı: {son_hata}")


def _google_trends_satir_ayristir(ham_satir: str, sira_indeksi: int, alt_etiket: str) -> dict[str, Any] | None:
    """Tek bir Google Trends tablo satırını yapılandırılmış sözlüğe dönüştürür."""
    satirlar = [s.strip() for s in ham_satir.splitlines() if s.strip()]
    if not satirlar:
        return None

    baslik = satirlar[0]
    hacim = ""
    artis = ""
    iliskili: list[str] = []
    atla_ikonlar = {"arrow_upward", "trending_up", "timelapse", "Etkin"}

    for s in satirlar[1:]:
        if s in atla_ikonlar or "saat önce" in s or "dk." in s or "tane daha" in s:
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
        "iliskili_aramalar": [pii_temizle(x) for x in iliskili[:3]],
        "trend_puani": hacim_puana_cevir(hacim, sira_indeksi),
    }


def google_trends_cek(
    page: Any,
    url: str = "https://trends.google.com/trending?geo=TR",
    max_kayit: int = 5,
    alt_etiket: str = "TR-Genel",
) -> list[dict[str, Any]]:
    """Google Trends Türkiye tablosundan canlı trendleri Playwright ile çeker."""
    page.goto(url, wait_until="networkidle", timeout=30_000)
    page.wait_for_selector("table tbody tr", state="attached", timeout=15_000)
    page.wait_for_timeout(800)

    govde = page.inner_text("body")
    if "unusual traffic" in govde.lower() or "olağan dışı trafik" in govde.lower():
        raise RuntimeError("Google Trends doğrulama duvarı tespit edildi; durduruldu.")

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
    return sonuclar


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


def zarf_olustur_ve_dogrula(kategori: str, veriler: list[dict[str, Any]]) -> dict[str, Any]:
    """İşlenmiş kayıtları `docs/mesaj-bicimi.md` zarfına yerleştirir ve şemayı doğrular."""
    zaman = utc_simdi_iso()
    sorunlar: list[dict[str, Any]] = []

    if not veriler:
        return {
            "durum": "red",
            "gonderen_ajan": "ajan1",
            "hedef_ajan": "ajan1",
            "zaman_damgasi": zaman,
            "gerekce": "Web kaynaklarından geçerli canlı reklam veya trend verisi toplanamadı.",
            "sorunlu_alanlar": [
                {
                    "kayit_id": "GENEL",
                    "alan": "veriler",
                    "hata_turu": "bos_veri",
                    "mesaj": "veriler listesi boş olamaz.",
                }
            ],
        }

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


def calistir(
    kategori: str = "Moda",
    sorgu: str | None = None,
    hedef_bolge: str = "TR-Marmara",
    limit: int = 4,
    bekleme_sn: float = 2.0,
    cikti_yolu: Path = VARSAYILAN_CIKTI,
    meta_etkin: bool = False,
    gorunur: bool = False,
) -> dict[str, Any]:
    """Ajan 1 uçtan uca akışını (alma -> işleme -> teslim) çalıştırır."""
    from playwright.sync_api import sync_playwright

    secilen_sorgu = sorgu or KATEGORI_SORGULARI.get(kategori, kategori.lower())

    trends_izin, trends_not = robots_kontrol_et(
        "https://trends.google.com/robots.txt", "/trending?geo=TR"
    )
    if not trends_izin:
        raise RuntimeError(f"Google Trends robots.txt engeli: {trends_not}")

    reklamlar: list[dict[str, Any]] = []
    if meta_etkin:
        meta_izin, meta_not = robots_kontrol_et(
            "https://www.facebook.com/robots.txt", "/ads/library/"
        )
        if not meta_izin:
            raise RuntimeError(f"Meta Ad Library robots.txt engeli: {meta_not}")

    with sync_playwright() as p:
        tarayici = _tarayici_baslat(p, gorunur=gorunur)
        try:
            baglam = tarayici.new_context(locale="tr-TR")
            sayfa = baglam.new_page()

            # 1) Alışveriş kategorisi (category=18) ve genel Türkiye trendleri
            alisveris_trendleri = google_trends_cek(
                sayfa,
                url="https://trends.google.com/trending?geo=TR&category=18",
                max_kayit=max(2, limit // 2),
                alt_etiket="Alisveris",
            )
            time.sleep(max(bekleme_sn, 1.5))
            genel_trendler = google_trends_cek(
                sayfa,
                url="https://trends.google.com/trending?geo=TR",
                max_kayit=limit,
                alt_etiket="Genel",
            )
            trendler = (alisveris_trendleri + genel_trendler)[:limit]

            if meta_etkin:
                time.sleep(max(bekleme_sn, 1.5))
                reklamlar = meta_ad_library_cek(
                    sayfa, sorgu=secilen_sorgu, max_kayit=limit, bekleme_sn=bekleme_sn
                )
        finally:
            tarayici.close()

    referans_cpa = referans_cpa_hesapla(kategori)
    islenmis = kayitlari_isle(
        kategori=kategori,
        hedef_bolge=hedef_bolge,
        trendler=trendler,
        reklamlar=reklamlar,
        referans_cpa=referans_cpa,
    )
    zarf = zarf_olustur_ve_dogrula(kategori=kategori, veriler=islenmis)

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    with cikti_yolu.open("w", encoding="utf-8") as f:
        json.dump(zarf, f, ensure_ascii=False, indent=2)
        f.write("\n")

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
        "--meta-etkin",
        action="store_true",
        help="robots.txt izin veriyorsa Meta Ad Library aramasını da dahil eder",
    )
    parser.add_argument("--gorunur", action="store_true", help="Tarayıcıyı görünür modda açar")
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
    )
    print(
        f"Ajan 1 tamamlandı: durum={sonuc['durum']}, "
        f"toplam_kayit={sonuc.get('toplam_kayit', 0)}, cikti={args.cikti}"
    )


if __name__ == "__main__":
    main()
