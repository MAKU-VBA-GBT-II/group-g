"""Ajan 2 - İŞLEME: yerli üretici kataloğundaki ürünleri trend artışına göre sıralar ve Ajan 3'e gidecek zarfı hazırlar.

Akış (#131, #135, #136, #138):
  1. Adaylar Ajan 1'in `katalog_urunleri` listesidir (üretici, ürün adı, fiyat, bağlantı, trend artışı).
  2. Trend artışı olmayan, artışı sıfır ya da negatif olan, fiyatı bilinmeyen ya da aktüel fiyat bandı dışındaki ürünler elenir.
  3. Ürün tipleri artış yüzdesine göre sıralanır; her tipten tek ürün seçilir, farklı üreticiler tercih edilir.
  4. Her önerinin gerekçesinde gerçek artış yüzdesi ve tarihi yazar. Sayı uydurulmaz.
Ajan 3 bir ürünü reddederse reklam kanalı değil, o ürün (urun_url) `haric_urunler` ile dışarıda bırakılıp yerine başkası seçilir.
"""
import json
import math
from collections import Counter
from pathlib import Path

import ajan2_dogrula as dogrulama

KOK = Path(__file__).resolve().parent.parent
KAYNAK = "Yerli Üretici Katalogları + Google Trends (SerpApi üzerinden)"
VARSAYILAN_MIN_ARTIS = 10.0


def varsayilan_min_artis(ayar_yolu=None):
    """Trend alt eşiğini (trend_min_artis_yuzdesi) tek ayar dosyasından okur (#136)."""
    adaylar = [Path(ayar_yolu)] if ayar_yolu else [KOK / "config.json", KOK / "config.example.json"]
    for yol in adaylar:
        if not yol.exists():
            continue
        try:
            veri = json.loads(yol.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        deger = veri.get("trend_min_artis_yuzdesi") if isinstance(veri, dict) else None
        if dogrulama.sayi_mi(deger) and deger >= 0:
            return float(deger)
    return VARSAYILAN_MIN_ARTIS


def tr_kucuk(metin):
    return metin.replace("İ", "i").replace("I", "ı").lower()


def bas_harf_buyuk(metin):
    if not metin:
        return metin
    ilk = {"i": "İ", "ı": "I"}.get(metin[0], metin[0].upper())
    return ilk + metin[1:]


def yuzde_yaz(deger):
    """51.9 -> '%52' (yarım yukarı yuvarlar)."""
    return f"%{int(math.floor(deger + 0.5))}"


def neden_uret(urun, fiyat_min, fiyat_max):
    """Ürüne özel gerekçe: gerçek artış yüzdesi, tarihi, üretici ve fiyat."""
    tip = bas_harf_buyuk(tr_kucuk(urun["urun_tipi"]))
    cumle1 = (f"{tip} aramaları son 7 günde {yuzde_yaz(urun['trend_artis_yuzdesi'])} arttı "
              f"({urun['trend_tarihi']} itibarıyla).")
    cumle2 = f"{urun['uretici']} kataloğunda {urun['fiyat_tl']:.2f} TL"
    if dogrulama.sayi_mi(fiyat_min) and dogrulama.sayi_mi(fiyat_max):
        cumle2 += f", aktüel bandın ({fiyat_min:.0f}–{fiyat_max:.0f} TL) içinde"
    return f"{cumle1} {cumle2}."


def aday_ayikla(urunler, fiyat_min, fiyat_max, haric_urunler, min_artis=0.0):
    """Önerilebilir ürünleri ve neden elendiklerinin sayacını döndürür."""
    adaylar, sayac = [], Counter()
    for u in urunler:
        if u.get("urun_url") in haric_urunler:
            sayac["reddedilmis"] += 1
            continue
        artis = u.get("trend_artis_yuzdesi")
        if not dogrulama.sayi_mi(artis):
            sayac["trend_yok"] += 1
            continue
        if artis <= 0:
            sayac["trend_yukselmiyor"] += 1
            continue
        if artis < min_artis:
            sayac["trend_esik_alti"] += 1
            continue
        fiyat = u.get("fiyat_tl")
        if not dogrulama.sayi_mi(fiyat):
            sayac["fiyat_yok"] += 1
            continue
        if (dogrulama.sayi_mi(fiyat_min) and fiyat < fiyat_min) or (dogrulama.sayi_mi(fiyat_max) and fiyat > fiyat_max):
            sayac["fiyat_bandi_disi"] += 1
            continue
        adaylar.append(u)
    return adaylar, sayac


def sec(adaylar, oneri_sayisi):
    """Ürün tiplerini artışa göre sıralar; her tipten bir ürün seçer, farklı üreticileri tercih eder."""
    sira_anahtari = lambda u: (-u["trend_artis_yuzdesi"], u["fiyat_tl"], u["urun_adi"])
    tipler = {}
    for u in adaylar:
        tipler.setdefault(u["urun_tipi"], []).append(u)
    tip_sirasi = sorted(tipler, key=lambda t: (-max(u["trend_artis_yuzdesi"] for u in tipler[t]), t))
    secilen, kullanilan = [], set()
    for tip in tip_sirasi:
        if len(secilen) >= oneri_sayisi:
            break
        liste = sorted(tipler[tip], key=sira_anahtari)
        secim = next((u for u in liste if u["uretici"] not in kullanilan), liste[0])
        kullanilan.add(secim["uretici"])
        secilen.append(secim)
    if len(secilen) < oneri_sayisi:  # tip sayısı yetmezse yalnız eşiği geçen kalan ürünlerle tamamla (farklı üretici öncelikli)
        kalan = sorted((u for u in adaylar if u not in secilen), key=sira_anahtari)
        farkli = [u for u in kalan if u["uretici"] not in kullanilan]
        diger = [u for u in kalan if u["uretici"] in kullanilan]
        for u in farkli + diger:
            if len(secilen) >= oneri_sayisi:
                break
            kullanilan.add(u["uretici"])
            secilen.append(u)
    return sorted(secilen, key=sira_anahtari)


def _red_sorunu(sayac, toplam, min_artis=0.0):
    kalan = toplam - sayac["reddedilmis"]
    if kalan > 0 and sayac["trend_yok"] == kalan:
        return {"kayit_id": "-", "alan": "trend_artis_yuzdesi", "hata_turu": "trend_verisi_alinamadi",
                "mesaj": "trend verisi alınamadı: hiçbir üründe trend_artis_yuzdesi yok."}
    ozet = (f"trendi olmayan: {sayac['trend_yok']}, trendi yükselmeyen: {sayac['trend_yukselmiyor']}, "
            f"eşik altı (<%{min_artis:g}): {sayac['trend_esik_alti']}, "
            f"fiyatı olmayan: {sayac['fiyat_yok']}, fiyat bandı dışı: {sayac['fiyat_bandi_disi']}, "
            f"reddedilmiş: {sayac['reddedilmis']}")
    if min_artis > 0 and (sayac["trend_esik_alti"] > 0 or sayac["trend_yukselmiyor"] > 0):
        return {"kayit_id": "-", "alan": "trend_artis_yuzdesi", "hata_turu": "uygun_urun_yok",
                "mesaj": f"Belirlenen %{min_artis:g} trend artış eşiğini geçen uygun ürün bulunamadı ({ozet})."}
    return {"kayit_id": "-", "alan": "katalog_urunleri", "hata_turu": "uygun_urun_yok",
            "mesaj": f"Önerilecek uygun ürün kalmadı ({ozet})."}


def uret(mesaj, simdi, oneri_sayisi=5, haric_urunler=(), min_artis=None):
    """Doğrulanmış Ajan 1 mesajından 'Ajan 2 -> Ajan 3' zarfını (docs/mesaj-bicimi.md §3) ya da red zarfını üretir."""
    esik = varsayilan_min_artis() if min_artis is None else float(min_artis)
    urunler = dogrulama.urunleri_al(mesaj)
    fiyat_min, fiyat_max = mesaj.get("aktuel_fiyat_min_tl"), mesaj.get("aktuel_fiyat_max_tl")
    adaylar, sayac = aday_ayikla(urunler, fiyat_min, fiyat_max, set(haric_urunler), esik)
    if not adaylar:
        return dogrulama.red_zarfi([_red_sorunu(sayac, len(urunler), esik)], simdi)

    secilen = sec(adaylar, oneri_sayisi)
    oneriler = []
    for sira, u in enumerate(secilen, start=1):
        oneriler.append({
            "sira": sira,
            "uretici": u["uretici"],
            "urun_adi": u["urun_adi"],
            "urun_tipi": u["urun_tipi"],
            "fiyat_tl": u["fiyat_tl"],
            "urun_url": u["urun_url"],
            "trend_kanit": "canli_trend",
            "trend_artis_yuzdesi": u["trend_artis_yuzdesi"],
            "trend_tarihi": u["trend_tarihi"],
            "trend_gerekcesi": neden_uret(u, fiyat_min, fiyat_max),
        })
    zarf = {"durum": "onay", "gonderen_ajan": "ajan2", "hedef_ajan": "ajan3",
            "zaman_damgasi": dogrulama.zaman_yaz(simdi), "oneri_id": f"PROP-{simdi:%Y%m}-01",
            "kaynak": KAYNAK, "uretim_zamani": dogrulama.zaman_yaz(simdi),
            "trend_min_artis_yuzdesi": esik}
    trend_kaynagi = next((u.get("trend_kaynagi") for u in secilen if u.get("trend_kaynagi")), None) or mesaj.get("trend_kaynagi")
    trend_cekim = next((u.get("trend_cekim_tarihi") for u in secilen if u.get("trend_cekim_tarihi")), None) or mesaj.get("trend_cekim_tarihi")
    if trend_kaynagi:
        zarf["trend_kaynagi"] = trend_kaynagi
    if trend_cekim:
        zarf["trend_cekim_tarihi"] = trend_cekim
    for alan in ("aktuel_fiyat_min_tl", "aktuel_fiyat_max_tl"):
        if mesaj.get(alan) is not None:
            zarf[alan] = mesaj[alan]
    zarf["onerilen_urunler"] = oneriler
    return zarf


def json_yaz(nesne, yol):
    """UTF-8 JSON yazar; '_' ile başlayan alanlar çıktıdan atılır."""
    def hazirla(x):
        if isinstance(x, dict):
            return {k: hazirla(v) for k, v in x.items() if not k.startswith("_")}
        if isinstance(x, list):
            return [hazirla(i) for i in x]
        return x

    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(hazirla(nesne), ensure_ascii=False, indent=2) + "\n")
