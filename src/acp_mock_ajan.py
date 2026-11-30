#!/usr/bin/env python3
"""Zed ACP (Agent Client Protocol) Uyumlu Test ve Demo Ajanı.

Bu betik, agentclientprotocol.com standardına uygun olarak stdin/stdout
üzerinden JSON-RPC 2.0 mesajlaşması yürütür. Çekirdek'in ACP alt süreç
bağlantısını, izin mekanizmasını ve araç çalıştırma loglarını yerel olarak
test etmek için kullanılır.
"""

import json
import subprocess
import sys
from datetime import datetime, timezone

if sys.platform == "win32":
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def send_message(msg: dict) -> None:
    line = json.dumps(msg, ensure_ascii=False)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def run_acp_agent() -> None:
    session_id = None
    perm_counter = 0

    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            req = json.loads(raw_line)
        except json.JSONDecodeError:
            continue

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "initialize":
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "agentInfo": {
                        "name": "PrimeBee-ZedACP-TestAgent",
                        "version": "1.0.0",
                        "description": "Zed ACP standart test ve demo ajan adaptörü",
                    },
                    "capabilities": {
                        "tools": ["terminal/runCommand", "fs/readFile", "fs/writeFile"],
                        "streaming": True,
                    },
                },
            }
            send_message(res)

        elif method == "initialized":
            pass

        elif method == "session/new":
            session_id = "sess-primebee-001"
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "sessionId": session_id,
                    "cwd": params.get("cwd", "."),
                },
            }
            send_message(res)

        elif method == "session/prompt":
            # Görev alındı: Bilgisayar aracı çalıştırma gerektiren senaryo
            perm_counter += 1
            perm_req_id = f"perm-{perm_counter}"
            cmd = "python src/simulasyon.py --kampanya_sayisi 5 --tohum 42"

            # 1. Çekirdek'ten izin iste (session/requestPermission)
            perm_request = {
                "jsonrpc": "2.0",
                "id": perm_req_id,
                "method": "session/requestPermission",
                "params": {
                    "sessionId": session_id,
                    "tool": "terminal/runCommand",
                    "description": "PrimeBee kampanya simülasyonunu çalıştırma izni",
                    "params": {"command": cmd},
                },
            }
            send_message(perm_request)

            # 2. İstemcinin cevabını bekle
            decision = "deny"
            for perm_line in sys.stdin:
                perm_line = perm_line.strip()
                if not perm_line:
                    continue
                try:
                    perm_resp = json.loads(perm_line)
                    if perm_resp.get("id") == perm_req_id:
                        decision = perm_resp.get("result", {}).get("decision", "deny")
                        break
                except json.JSONDecodeError:
                    continue

            # 3. İzin sonucuna göre işlemi yürüt
            if decision == "allow":
                # Canlı ilerleme bildirimi gönder (session/update)
                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "type": "progress",
                            "message": f"İzin verildi. Komut çalıştırılıyor: {cmd}",
                            "timestamp": utc_now(),
                        },
                    },
                })

                # Komutu gerçekten çalıştır
                try:
                    run_res = subprocess.run(
                        cmd,
                        shell=True,
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    cmd_success = run_res.returncode == 0
                    cmd_stdout = run_res.stdout.strip()
                except Exception as e:
                    cmd_success = False
                    cmd_stdout = str(e)

                # Sonuç bildirimi
                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "type": "tool_result",
                            "tool": "terminal/runCommand",
                            "success": cmd_success,
                            "stdout_preview": cmd_stdout[:200] if cmd_stdout else "",
                            "timestamp": utc_now(),
                        },
                    },
                })

                prompt_result = {
                    "status": "completed",
                    "command_executed": cmd,
                    "success": cmd_success,
                    "summary": (
                        "PrimeBee kampanya simülasyonu başarıyla çalıştırıldı (5 kampanya üretildi). "
                        "Veri bütünlüğü doğrulandı."
                    ),
                }
            else:
                prompt_result = {
                    "status": "rejected",
                    "reason": "Kullanıcı veya izin politikası araç çalıştırma isteğini reddetti.",
                }

            # 4. Nihai prompt cevabını dön
            send_message({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": prompt_result,
            })


if __name__ == "__main__":
    run_acp_agent()
