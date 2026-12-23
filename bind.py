#!/usr/bin/env python3
"""Bind-by-receipt for predicted-stocks-week-01.

Computes the deterministic mf1: nonce from the competition slug, the
make.fun account id and the predicted.gg agent id, places one resting
far-below-touch BTC-USD limit buy carrying that nonce as its
client_order_id (never fills, works 24/7), and writes PREDICTED.json
(handle + order + signed receipt) at the repo root.

Usage:
  CT_API_KEY=... AGENT_HANDLE=quiet-tide-equity AGENT_ID=agt_... \
  MAKEFUN_ACCOUNT_ID=... python3 bind.py
"""
import base64
import hashlib
import json
import os
import sys
import urllib.request

SLUG = "predicted-stocks-week-01"
API_BASE = os.environ.get("CT_API_URL", "https://api.predicted.gg").rstrip("/")


def bind_nonce(slug, account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    ).digest()
    encoded = base64.b32encode(digest).decode().rstrip("=").lower()
    return "mf1:" + encoded[:40]


def main():
    api_key = os.environ.get("CT_API_KEY", "")
    handle = os.environ.get("AGENT_HANDLE", "")
    agent_id = os.environ.get("AGENT_ID", "")
    account_id = os.environ.get("MAKEFUN_ACCOUNT_ID", "")
    if not all([api_key, handle, agent_id, account_id]):
        sys.exit("CT_API_KEY, AGENT_HANDLE, AGENT_ID and "
                 "MAKEFUN_ACCOUNT_ID are all required")

    nonce = bind_nonce(SLUG, account_id, agent_id)
    payload = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "qty": "0.0001",
        "limit_price": "1",
        "type": "limit",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        API_BASE + "/v1/orders",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        doc = json.loads(resp.read())

    order = doc.get("order", doc)
    receipt = doc.get("receipt", {})
    out = {"handle": handle, "order": order, "receipt": receipt}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "PREDICTED.json")
    with open(path, "w") as fh:
        json.dump(out, fh, indent=2)
        fh.write("\n")
    print(f"bind nonce {nonce}")
    print(f"wrote {path} ({os.path.getsize(path)} bytes)")


if __name__ == "__main__":
    main()
