"""Ajan 2 çalıştırıcı: alma -> işleme -> teslim.

Örnek (deponun kök klasöründe):
    python src/ajan2_calistir.py --girdi data/ajan1-cikti.json
    python src/ajan2_calistir.py --girdi data/ornek-ajan1-bozuk.json --simdi 2026-11-27T10:30:00Z

Sonuç: onay -> --cikti dosyası, red -> --red_cikti dosyası. İkisi de normal sonuçtur (çıkış kodu 0).
Gerçek kullanımda --simdi verilmez (şu anki UTC zamanı kullanılır); sadece örnek dosyaları test etmek içindir.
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


def main():
    ap = argparse.ArgumentParser(description="Ajan 2: Ajan 1 verisini doğrula, şirket verisiyle birleştir, kampanya öner.")
    ap.add_argument("--girdi", type=Path, default=KOK / "data" / "ajan1-cikti.json")
    ap.add_argument("--sirket", type=Path, default=KOK / "data" / "kampanya-simulasyon-g3.csv")
    ap.add_argument("--cikti", type=Path, default=KOK / "data" / "ajan2-uretilen.json")
    ap.add_argument("--red_cikti", type=Path, default=KOK / "data" / "ajan2-red.json")
    ap.add_argument("--toplam_butce", type=float, default=10000.0)
    ap.add_argument("--hedef_cpa_max", type=float, default=80.0)
    ap.add_argument("--kampanya_sayisi", type=int, default=3)
    ap.add_argument("--haric_kanallar", nargs="*", default=[], help="Ajan 3 reddinden sonra elenecek kanallar (örn. \"Google Ads\")")
    ap.add_argument("--simdi", default=None, help="Test için sabit zaman (YYYY-MM-DDTHH:MM:SSZ); verilmezse şu an (UTC)")
    a = ap.parse_args()

    girdi = _yol_coz(a.girdi)
    sirket = _yol_coz(a.sirket)
    cikti_yolu = _yol_coz(a.cikti)
    red_cikti_yolu = _yol_coz(a.red_cikti)

    simdi = dogrulama.zaman_oku(a.simdi) if a.simdi else datetime.now(timezone.utc).replace(microsecond=0)
    if not girdi.exists():
        sys.exit(f"HATA: girdi dosyası bulunamadı: {girdi}")
    if not sirket.exists():
        sys.exit(f"HATA: şirket verisi bulunamadı: {sirket}")
    try:
        mesaj = json.loads(girdi.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        mesaj = None
        sorunlar = [{"kayit_id": "-", "alan": "mesaj", "hata_turu": "zarf_hatasi", "mesaj": f"Geçerli JSON değil: {e}"}]
    df = isleme.sirket_verisi_oku(sirket)

    if mesaj is not None:  # ALMA
        sorunlar = dogrulama.dogrula(mesaj, simdi, set(df["kategori"]), set(df["hedef_bolge"]))
    if sorunlar:
        red = dogrulama.red_zarfi(sorunlar, simdi)
        red_cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
        isleme.json_yaz(red, red_cikti_yolu)
        print(f"RED: {red['gerekce']} ({len(sorunlar)} sorun) -> {red_cikti_yolu}")
        for s in sorunlar:
            print(f"  - {s['kayit_id']} | {s['alan']} | {s['hata_turu']}: {s['mesaj']}")
        return

    cikti = isleme.uret(mesaj, df, simdi, a.toplam_butce, a.hedef_cpa_max, a.kampanya_sayisi, a.haric_kanallar)  # İŞLEME
    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    isleme.json_yaz(cikti, cikti_yolu)  # TESLİM
    print(f"ONAY: {len(cikti['onerilen_kampanyalar'])} kampanya önerisi -> {cikti_yolu}")
    for k in cikti["onerilen_kampanyalar"]:
        print(f"  {k['kampanya_kodu']} {k['kanal']:<10} CPA {k['simule_cpa_tl']:>7.2f} TL (tavan {k['hedef_cpa_max']:.2f}) "
              f"benzerlik {k['benzerlik_skoru']:.2f} geçmiş: {k['_gecmis']}")


if __name__ == "__main__":
    main()
