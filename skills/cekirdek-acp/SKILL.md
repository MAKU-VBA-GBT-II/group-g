---
name: cekirdek-acp
description: "PrimeBee (Grup G) Çekirdek ve Arayüz rolü için Zed ACP (Agent Client Protocol) standardında alt süreç bağlantısı kurar, izin yönetimini sağlar ve oturum loglarını tutar."
---

# Çekirdek — Zed ACP İstemcisi ve İzin Yönetimi (cekirdek-acp)

## Amaç Cümlesi
Bu skill, PrimeBee (Grup G) çok ajanlı sisteminin omurgası olarak, `config.json` üzerinden yapılandırılan Zed ACP uyumlu bir yapay zekâ aracını (`vibe-acp`, Claude Code, Codex veya yerel test adaptörü) alt süreç (`subprocess`) olarak başlatmak, JSON-RPC 2.0 üzerinden oturum yönetmek, araç izin isteklerini denetlemek ve oturum loglarını kaydetmektir.

## Ne İşe Yarar?
- `config.json` dosyasını okuyarak `--arac` parametresiyle seçilen ACP aracını alt süreç olarak ayağa kaldırır.
- `agentclientprotocol.com` standardına uygun olarak `stdin/stdout` üzerinden JSON-RPC 2.0 el sıkışmasını (`initialize` -> `session/new` -> `session/prompt`) yürütür.
- Ajanın dosya/terminal gibi araçları çalıştırmadan önce gönderdiği `session/requestPermission` isteklerini yakalar.
- İzin politikasını denetler veya terminalden kullanıcı onayını (`allow`/`deny`) alarak kararı ajana iletir.
- Ajanın canlı ilerleme bildirimlerini (`session/update`) terminalde şeffaf olarak gösterir.
- Oturumun her adımını (başlatma, el sıkışma, izin, araç izi, tamamlama) ISO 8601 UTC zaman damgasıyla `logs/session.jsonl` dosyasına yazar.

## Konfigürasyon (`config.json`)
```json
{
  "aktif_arac": "mock",
  "araclar": {
    "vibe": { "tanim": "Mistral Vibe ACP", "komut": "vibe-acp", "args": [] },
    "claude": { "tanim": "Claude Code ACP", "komut": "npx", "args": ["-y", "@agentclientprotocol/claude-agent-acp"] },
    "codex": { "tanim": "Codex (ChatGPT) ACP", "komut": "npx", "args": ["-y", "@agentclientprotocol/codex-acp"] },
    "mock": { "tanim": "Yerel Test ve Demo Zed ACP Ajanı", "komut": "python", "args": ["src/acp_mock_ajan.py"] }
  },
  "izin_politikasi": {
    "varsayilan_karar": "sor",
    "otomatik_onaylanan_araclar": ["fs/readFile"],
    "onay_istenen_araclar": ["terminal/runCommand", "fs/writeFile"]
  },
  "log_dizini": "logs",
  "oturum_log_dosyasi": "logs/session.jsonl"
}
```

## Kullanılan Dosyalar ve Kaynaklar
- `config.json` — ACP araçları ve izin politikası ayarları
- `src/cekirdek.py` — Çekirdek ACP istemcisi ve izin yöneticisi
- `src/acp_mock_ajan.py` — Yerel test ve demo Zed ACP ajanı
- `logs/session.jsonl` — Gerçekleştirilen çalıştırmanın oturum günlüğü
- `tests/test_cekirdek.py` — Çekirdek birim testleri

## Nasıl Çalıştırılır?
* Yerel test ajanıyla (otomatik onay):
  > `python src/cekirdek.py --otomatik-onay`
* Etkileşimli izin onayı ile:
  > `python src/cekirdek.py`
* Farklı bir araç seçerek (ör. Vibe veya Claude):
  > `python src/cekirdek.py --arac vibe`
  > `python src/cekirdek.py --arac claude`
