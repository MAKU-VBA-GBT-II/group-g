"""Ajan 2 çalıştırıcı: alma -> işleme -> teslim.

Örnek (deponun kök klasöründe):
    python src/ajan2_calistir.py --girdi data/ajan1-cikti.json
    python src/ajan2_calistir.py --girdi data/ajan1-cikti.json --haric_urunler https://ornek.com/urun-1

Sonuç: onay -> --cikti dosyası, red -> --red_cikti dosyası. İkisi de normal sonuçtur (çıkış kodu 0).
--haric_urunler: Ajan 3'ün reddettiği ürünlerin urun_url değerleri; yerlerine başka ürün seçilir.
Gerçek kullanımda --simdi verilmez (şu anki UTC zamanı kullanılır); sadece test içindir.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajan2_dogrula as dogrulama  # noqa: E402
import ajan2_isle as isleme  # noqa: E402

KOK = Path(__file__).resolve().parent.parent


def _yol_coz(yol: Path) -> Path:
    """Göreceli yolları depo köküne (KOK) bağlar, mutlak yolları korur."""
    return yol if yol.is_absolute() else (KOK / yol)


def _red_yaz(sorunlar, simdi, red_cikti_yolu):
    red = dogrulama.red_zarfi(sorunlar, simdi)
    red_cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    isleme.json_yaz(red, red_cikti_yolu)
    print(f"RED: {red['gerekce']} ({len(sorunlar)} sorun) -> {red_cikti_yolu}")
    for s in sorunlar[:10]:
        print(f"  - {s['kayit_id']} | {s['alan']} | {s['hata_turu']}: {s['mesaj']}")
    if len(sorunlar) > 10:
        print(f"  ... ve {len(sorunlar) - 10} sorun daha (ayrıntı red dosyasında)")


def main():
    ap = argparse.ArgumentParser(description="Ajan 2: Ajan 1 kataloğunu doğrula, trend artışına göre ürün öner.")
    ap.add_argument("--girdi", type=Path, default=KOK / "data" / "ajan1-cikti.json")
    ap.add_argument("--cikti", type=Path, default=KOK / "data" / "ajan2-uretilen.json")
    ap.add_argument("--red_cikti", type=Path, default=KOK / "data" / "ajan2-red.json")
    ap.add_argument("--oneri_sayisi", "--kampanya_sayisi", dest="oneri_sayisi", type=int, default=5,
                    help="Önerilecek ürün sayısı (--kampanya_sayisi: çekirdek geçiş dönemi takma adı)")
    ap.add_argument("--min_artis", "--min-artis", dest="min_artis", type=float, default=None,
                    help="Önerilecek ürünün en az trend artışı (%%); verilmezse ayar dosyasından (trend_min_artis_yuzdesi) okunur")
    ap.add_argument("--haric_urunler", nargs="*", default=[], help="Ajan 3'ün reddettiği ürünlerin urun_url değerleri")
    ap.add_argument("--simdi", default=None, help="Test için sabit zaman (YYYY-MM-DDTHH:MM:SSZ); verilmezse şu an (UTC)")
    a = ap.parse_args()

    girdi = _yol_coz(a.girdi)
    cikti_yolu = _yol_coz(a.cikti)
    red_cikti_yolu = _yol_coz(a.red_cikti)

    simdi = dogrulama.zaman_oku(a.simdi) if a.simdi else datetime.now(timezone.utc).replace(microsecond=0)
    if not girdi.exists():
        sys.exit(f"HATA: girdi dosyası bulunamadı: {girdi}")
    try:
        mesaj = json.loads(girdi.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        _red_yaz([{"kayit_id": "-", "alan": "mesaj", "hata_turu": "zarf_hatasi", "mesaj": f"Geçerli JSON değil: {e}"}],
                 simdi, red_cikti_yolu)
        return

    sorunlar = dogrulama.dogrula(mesaj, simdi)  # ALMA
    if sorunlar:
        _red_yaz(sorunlar, simdi, red_cikti_yolu)
        return

    cikti = isleme.uret(mesaj, simdi, a.oneri_sayisi, a.haric_urunler, a.min_artis)  # İŞLEME
    if cikti["durum"] == "red":
        _red_yaz(cikti["sorunlu_alanlar"], simdi, red_cikti_yolu)
        return

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    isleme.json_yaz(cikti, cikti_yolu)  # TESLİM
    print(f"ONAY: {len(cikti['onerilen_urunler'])} ürün önerisi -> {cikti_yolu}")
    for o in cikti["onerilen_urunler"]:
        print(f"  {o['sira']}. {o['uretici']:<12} {o['urun_tipi']:<14} {o['fiyat_tl']:>8.2f} TL  "
              f"artış {o['trend_artis_yuzdesi']:+.1f}% ({o['trend_tarihi']})")


if __name__ == "__main__":
    main()
