#!/usr/bin/env python3
"""Zed ACP (Agent Client Protocol) v1 Uyumlu Yerel Test ve Demo Ajanı.

Bu betik, agentclientprotocol.com v1 standardına uygun olarak stdin/stdout
üzerinden JSON-RPC 2.0 mesajlaşması yürütür:
- initialize (protocolVersion: 1)
- session/new
- session/prompt
- session/request_permission (options + outcome.optionId)
- session/update (tool_call, tool_call_update, agent_message_chunk)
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
                    "protocolVersion": 1,
                    "agentInfo": {
                        "name": "PrimeBee-ZedACP-TestAgent",
                        "title": "PrimeBee Zed ACP v1 Test Ajanı",
                        "version": "1.1.0",
                    },
                    "agentCapabilities": {
                        "loadSession": False,
                    },
                },
            }
            send_message(res)

        elif method == "session/new":
            session_id = "sess-primebee-001"
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "sessionId": session_id,
                },
            }
            send_message(res)

        elif method == "session/prompt":
            perm_counter += 1
            perm_req_id = f"perm-{perm_counter}"
            tool_call_id = f"call-{perm_counter}"
            cmd = f'"{sys.executable}" src/simulasyon.py --kampanya_sayisi 5 --tohum 42'

            # 1. Araç çağrısını bildir (session/update: tool_call)
            send_message({
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": session_id,
                    "update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": tool_call_id,
                        "title": "PrimeBee kampanya simülasyonunu çalıştır",
                        "kind": "execute",
                        "status": "pending",
                        "rawInput": {"command": cmd},
                    },
                },
            })

            # 2. Çekirdek'ten resmi Zed ACP izin isteği (session/request_permission)
            perm_request = {
                "jsonrpc": "2.0",
                "id": perm_req_id,
                "method": "session/request_permission",
                "params": {
                    "sessionId": session_id,
                    "toolCall": {
                        "toolCallId": tool_call_id,
                        "title": "PrimeBee kampanya simülasyonunu çalıştır",
                        "kind": "execute",
                        "status": "pending",
                        "rawInput": {"command": cmd},
                    },
                    "options": [
                        {"optionId": "allow_once", "name": "Bir kez izin ver", "kind": "allow_once"},
                        {"optionId": "reject_once", "name": "Reddet", "kind": "reject_once"},
                    ],
                },
            }
            send_message(perm_request)

            # 3. İstemcinin kararını bekle
            izin_verildi = False
            for perm_line in sys.stdin:
                perm_line = perm_line.strip()
                if not perm_line:
                    continue
                try:
                    perm_resp = json.loads(perm_line)
                    if perm_resp.get("id") == perm_req_id:
                        result = perm_resp.get("result", {})
                        outcome = result.get("outcome", {})
                        if outcome.get("outcome") == "selected" and outcome.get("optionId") == "allow_once":
                            izin_verildi = True
                        elif result.get("decision") == "allow":
                            izin_verildi = True
                        break
                except json.JSONDecodeError:
                    continue

            # 4. İzin sonucuna göre işlemi yürüt
            if izin_verildi:
                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "tool_call_update",
                            "toolCallId": tool_call_id,
                            "title": "PrimeBee kampanya simülasyonunu çalıştır",
                            "status": "in_progress",
                        },
                    },
                })

                try:
                    run_res = subprocess.run(
                        cmd,
                        shell=True,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=30,
                    )
                    cmd_success = run_res.returncode == 0
                    cmd_stdout = run_res.stdout.strip()
                except Exception as exc:
                    cmd_success = False
                    cmd_stdout = str(exc)

                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "tool_call_update",
                            "toolCallId": tool_call_id,
                            "title": "PrimeBee kampanya simülasyonunu çalıştır",
                            "status": "completed" if cmd_success else "failed",
                            "rawOutput": {"stdout": cmd_stdout[:200], "timestamp": utc_now()},
                        },
                    },
                })

                ozet = (
                    "PrimeBee kampanya simülasyonu başarıyla çalıştırıldı (5 kampanya üretildi). "
                    f"Çıktı: {cmd_stdout[:150]}"
                )
                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": ozet},
                        },
                    },
                })

                prompt_result = {
                    "stopReason": "end_turn",
                    "command_executed": cmd,
                    "success": cmd_success,
                }
            else:
                send_message({
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "tool_call_update",
                            "toolCallId": tool_call_id,
                            "status": "failed",
                        },
                    },
                })
                prompt_result = {
                    "stopReason": "refusal",
                    "reason": "Kullanıcı veya izin politikası araç çalıştırma isteğini reddetti.",
                }

            send_message({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": prompt_result,
            })


if __name__ == "__main__":
    run_acp_agent()
