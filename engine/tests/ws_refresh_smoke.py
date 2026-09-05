"""WebSocket smoke: mock engine refresh_orders over ws."""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


async def main() -> int:
    env = os.environ.copy()
    env["GUADAN_MOCK"] = "1"
    env["GUADAN_ENGINE_PORT"] = "18765"
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "main.py")],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        import websockets

        for _ in range(40):
            await asyncio.sleep(0.25)
            try:
                ws = await websockets.connect("ws://127.0.0.1:18765")
                break
            except Exception:
                continue
        else:
            out = proc.stdout.read(2000) if proc.stdout else ""
            print("engine failed to start:", out)
            return 1

        req_id = "t1"
        req = {
            "id": req_id,
            "action": "platform.refresh_orders",
            "payload": {"platform": "itemmania"},
        }
        await ws.send(json.dumps(req))
        data = None
        for _ in range(20):
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            msg = json.loads(raw)
            if msg.get("id") == req_id and msg.get("type") == "response":
                data = msg
                break
        await ws.close()
        if not data:
            print("no matching response")
            return 1
        orders = (data.get("payload") or {}).get("orders") or []
        if not orders:
            print("no orders in payload")
            return 1
        print("ok refresh_orders mock:", len(orders), "orders")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
