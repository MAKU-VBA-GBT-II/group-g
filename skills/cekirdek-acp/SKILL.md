---
name: cekirdek-acp
description: "PrimeBee (Grup G) Çekirdek ve Arayüz rolü için resmi Zed ACP v1 (Agent Client Protocol) standardında alt süreç bağlantısı kurar, izin yönetimini sağlar ve oturum loglarını tutar."
---

# Çekirdek — Zed ACP v1 İstemcisi ve İzin Yönetimi (cekirdek-acp)

## Amaç Cümlesi
Bu skill, PrimeBee (Grup G) çok ajanlı sisteminin omurgası olarak, `config.json` üzerinden yapılandırılan Zed ACP v1 uyumlu bir yapay zekâ aracını (`gemini --acp`, `vibe-acp`, `@agentclientprotocol/claude-agent-acp`, `@agentclientprotocol/codex-acp` veya yerel test adaptörü) alt süreç (`subprocess`) olarak başlatmak, JSON-RPC 2.0 üzerinden oturum yönetmek, araç izin isteklerini denetlemek ve oturum loglarını kaydetmektir.

## Ne İşe Yarar?
- `config.json` dosyasını okuyarak `--arac` parametresiyle seçilen Zed ACP aracını alt süreç olarak ayağa kaldırır.
- Resmi `agentclientprotocol.com` v1 standardına uygun olarak `stdin/stdout` üzerinden JSON-RPC 2.0 el sıkışmasını (`initialize` (`protocolVersion: 1`) -> `session/new` -> `session/prompt`) yürütür.
- Ajanın dosya/terminal gibi araçları çalıştırmadan önce gönderdiği `session/request_permission` isteklerini yakalar; izin politikasını denetler veya terminalden kullanıcı onayını alarak resmi Zed ACP `outcome` (`selected` / `optionId` veya `cancelled`) yanıtını ajana iletir.
- İstemci tarafı dosya erişim isteklerini (`fs/read_text_file`, `fs/write_text_file`) çalışma dizini sınırları içinde güvenli biçimde karşılar.
- Ajanın canlı cevap parçalarını ve araç çağrısı izlerini (`session/update`: `agent_message_chunk`, `tool_call`, `tool_call_update`) terminalde canlı gösterir.
- Oturumun her adımını ISO 8601 UTC zaman damgasıyla `logs/session.jsonl` dosyasına yazar.

## Konfigürasyon (`config.json`)
`config.json` içindeki `aktif_arac` alanıyla veya `--arac` CLI parametresiyle araç değiştirilebilir:
- `antigravity` → `agy acp` (Google Antigravity CLI, yerel Google oturumu ile — varsayılan)
- `vibe` → `vibe-acp` (Mistral Vibe)
- `claude` → `npx -y @agentclientprotocol/claude-agent-acp` (Claude Code)
- `codex` → `npx -y @agentclientprotocol/codex-acp` (Codex)
- `gemini` → `gemini --acp` (Google Gemini CLI)
- `mock` → `python src/acp_mock_ajan.py` (Yerel Zed ACP v1 test ve demo ajanı)

## Kullanılan Dosyalar ve Kaynaklar
- `config.json` — ACP araçları ve izin politikası ayarları
- `src/cekirdek.py` — Çekirdek Zed ACP v1 istemcisi ve izin yöneticisi
- `src/acp_mock_ajan.py` — Yerel Zed ACP v1 uyumlu test ajanı
- `logs/session.jsonl` — Gerçekleştirilen çalıştırmanın oturum günlüğü
- `tests/test_cekirdek.py` — Çekirdek birim testleri

## Nasıl Çalıştırılır?
* Varsayılan araçla etkileşimli izin onayı:
  > `python src/cekirdek.py`
* Belirli bir Zed ACP aracı seçerek:
  > `python src/cekirdek.py --arac antigravity`
  > `python src/cekirdek.py --arac vibe`
  > `python src/cekirdek.py --arac claude`
  > `python src/cekirdek.py --arac codex`
* Yerel test ajanıyla (otomatik onay):
  > `python src/cekirdek.py --arac mock --otomatik-onay`
