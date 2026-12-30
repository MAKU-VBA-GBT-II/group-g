"""Ajan 3: Ajan 2 çıktısını alır, denetler, işler ve onay/red zarfı teslim eder."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ajan3_bagimsiz as bagimsiz
import ajan3_dogrula as alma
import ajan3_isle as isleme
import ajan3_teslim as teslim

KOK = Path(__file__).resolve().parent.parent


def guvenli_yazdir(metin):
    try:
        print(metin, flush=True)
    except UnicodeEncodeError:
        kodlama = getattr(sys.stdout, "encoding", None) or "ascii"
        print(
            metin.encode(kodlama, errors="replace").decode(kodlama, errors="replace"),
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description="Ajan 3: ürün, üretici, fiyat ve trend denetimi")
    parser.add_argument("--girdi", type=Path, default=KOK / "data" / "ajan2-uretilen.json")
    parser.add_argument("--cikti", type=Path, default=KOK / "data" / "ajan3-onay.json")
    parser.add_argument("--red-cikti", "--red_cikti", dest="red_cikti", type=Path, default=KOK / "data" / "ajan3-red.json")
    parser.add_argument("--simdi", default=None, help="Test için sabit UTC zaman (YYYY-MM-DDTHH:MM:SSZ)")
    parser.add_argument("--ajan1", type=Path, default=None,
                        help="Ajan 1 çıktısı: ürün, üretici ve fiyat ham kayıtlarla karşılaştırılır")
    parser.add_argument("--trend", type=Path, default=bagimsiz.TREND_CSV,
                        help="Günlük arama ilgisi (varsayılan: data/trend-gunluk.csv); artış bundan yeniden hesaplanır")
    parser.add_argument("--min-artis", "--min_artis", dest="min_artis", type=float, default=None,
                        help="En az trend artışı (%%); verilmezse ayar dosyasından (trend_min_artis_yuzdesi) okunur")
    args = parser.parse_args()

    args.girdi = args.girdi if args.girdi.is_absolute() else KOK / args.girdi
    args.cikti = args.cikti if args.cikti.is_absolute() else KOK / args.cikti
    args.red_cikti = args.red_cikti if args.red_cikti.is_absolute() else KOK / args.red_cikti

    ajan1 = None
    if args.ajan1 is not None:
        yol = args.ajan1 if args.ajan1.is_absolute() else KOK / args.ajan1
        try:
            ajan1 = json.loads(yol.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as hata:
            sys.exit(f"HATA: Ajan 1 çıktısı okunamadı ({yol}): {hata}")
        if not isinstance(ajan1, dict) or not isinstance(ajan1.get("veriler"), list):
            sys.exit(f"HATA: Ajan 1 çıktısı 'veriler' listesi içeren bir zarf olmalı: {yol}")
    try:
        bagimsiz.ureticileri_oku()
    except (OSError, ValueError) as hata:
        sys.exit(f"HATA: Üretici listesi okunamadı ({bagimsiz.URETICI_CSV}): {hata}")
    trend_yolu = args.trend if args.trend.is_absolute() else KOK / args.trend
    try:
        trend = bagimsiz.trend_oku(trend_yolu)
    except (OSError, ValueError) as hata:
        sys.exit(f"HATA: Trend kaydı okunamadı ({trend_yolu}): {hata}")

    if not args.girdi.exists():
        sys.exit(f"HATA: girdi dosyası bulunamadı: {args.girdi}")
    try:
        mesaj = json.loads(args.girdi.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as hata:
        mesaj = None
        sorunlar = [{"kayit_id": "-", "alan": "mesaj", "hata_turu": "zarf_hatasi", "mesaj": f"Geçerli JSON değil: {hata}"}]

    try:
        simdi = alma.zaman_oku(args.simdi) if args.simdi else datetime.now(timezone.utc).replace(microsecond=0)
    except (ValueError, TypeError) as hata:
        sys.exit(f"HATA: --simdi YYYY-MM-DDTHH:MM:SSZ biçiminde olmalı: {hata}")
    if mesaj is not None:
        sorunlar = alma.dogrula(mesaj, simdi)
    if sorunlar:
        red = alma.red_zarfi(sorunlar, simdi)
        args.red_cikti.parent.mkdir(parents=True, exist_ok=True)
        teslim.json_yaz(red, args.red_cikti)
        guvenli_yazdir(f"RED: {red['gerekce']} ({len(sorunlar)} sorun) -> {args.red_cikti}")
        return

    sonuc = isleme.denetle(mesaj, simdi, ajan1=ajan1, trend=trend, min_artis=args.min_artis)
    hedef = args.red_cikti if sonuc["durum"] == "red" else args.cikti
    hedef.parent.mkdir(parents=True, exist_ok=True)
    teslim.json_yaz(sonuc, hedef)
    if sonuc["durum"] == "red":
        guvenli_yazdir(f"RED: {sonuc['gerekce']} ({len(sonuc['sorunlu_alanlar'])} sorun) -> {hedef}")
    else:
        guvenli_yazdir(
            f"ONAY: {sonuc['nihai_rapor']['toplam_urun']} ürün nihai rapora dahil -> {hedef}"
        )


if __name__ == "__main__":
    main()
