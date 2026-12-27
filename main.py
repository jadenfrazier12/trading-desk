import asyncio
import json
import os
import time
from typing import Optional
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from anthropic import AsyncAnthropic
import httpx
from tradovate import TradovateClient

load_dotenv()

app = FastAPI(title="My Trading Desk")

ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
HYPERPROP_KEY = os.getenv("HYPERPROP_API_KEY", "").strip()

mffu_client = TradovateClient("MFFU")
lucid_client = TradovateClient("LUCID")


class HyperpropClient:
    BASE_URL = "https://api.hyperprop.com/trade"

    def __init__(self, api_key: str):
        self.api_key = api_key
        self._token: Optional[str] = None
        self._expiry: float = 0.0

    def is_configured(self) -> bool:
        return bool(self.api_key and not self.api_key.startswith("your_"))

    async def get_token(self) -> str:
        if self._token and time.time() < self._expiry:
            return self._token
        if not self.is_configured():
            raise ValueError("HYPERPROP_API_KEY is not set in .env")

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{self.BASE_URL}/api-keys/session",
                json={"api_key": self.api_key},
            )
            resp.raise_for_status()
            data = resp.json()

        token = data.get("access_token") or data.get("token")
        if not token:
            raise ValueError(f"Unexpected session response: {data}")

        expires_in = int(data.get("expires_in", 900))
        self._token = token
        self._expiry = time.time() + max(expires_in - 30, 60)
        return self._token

    async def request(self, method: str, path: str, json_body: Optional[dict] = None):
        token = await self.get_token()
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.request(
                method,
                f"{self.BASE_URL}{path}",
                headers=headers,
                json=json_body,
            )
            resp.raise_for_status()
            return resp.json()

    async def get_overview(self) -> dict:
        account, positions, pending = await asyncio.gather(
            self.request("GET", "/account"),
            self.request("GET", "/positions"),
            self.request("GET", "/orders/pending"),
        )
        return {
            "account": account,
            "positions": positions,
            "pending_orders": pending,
        }


hyperprop_client = HyperpropClient(HYPERPROP_KEY)

SYSTEM_PROMPT = (
    "You are an AI trading desk copilot for futures and equities. "
    "You help analyze setups, calculate position sizing, and enforce prop-firm risk rules: "
    "My Funded Futures (Tradovate EOD drawdown), Lucid Trading (4:45 PM ET hard flatten, "
    "no cross-account hedging, minimum 5-second hold), and Hyperprop (limit/stop orders only "
    "for futures). Live account snapshots from connected firms are injected into each message "
    "when available—use those exact balances, P&L, open positions, and pending orders to tailor "
    "your sizing and risk advice. Never execute trades without explicit user confirmation."
)


class ChatRequest(BaseModel):
    message: str
    symbol: str = "TradingView"
    include_live_data: bool = True


class HyperpropOrderRequest(BaseModel):
    account_id: Optional[str] = None
    symbol: str
    side: str          # "buy" or "sell"
    order_type: str    # "limit" or "stop" (futures require limit/stop)
    quantity: int
    price: float
    take_profit: Optional[float] = None
    stop_loss: Optional[float] = None
    confirm: bool = False  # Must be True to actually submit


async def fetch_safe(name: str, coro):
    try:
        data = await asyncio.wait_for(coro, timeout=8.0)
        return name, {"status": "connected", "data": data}
    except Exception as e:
        return name, {"status": "error", "detail": str(e)}


async def build_live_context() -> dict:
    tasks = []

    if hyperprop_client.is_configured():
        tasks.append(fetch_safe("hyperprop", hyperprop_client.get_overview()))
    if mffu_client.is_configured():
        tasks.append(fetch_safe("mffu", mffu_client.get_summary()))
    if lucid_client.is_configured():
        tasks.append(fetch_safe("lucid", lucid_client.get_summary()))

    snapshot = {
        "hyperprop": {"status": "not_configured"},
        "mffu": {"status": "not_configured"},
        "lucid": {"status": "not_configured"},
    }

    if tasks:
        results = await asyncio.gather(*tasks)
        for name, result in results:
            snapshot[name] = result

    return snapshot


@app.get("/")
def serve_dashboard():
    return FileResponse("index.html")


@app.get("/api/status")
def get_status():
    return {
        "claude": bool(ANTHROPIC_KEY and not ANTHROPIC_KEY.startswith("your_")),
        "hyperprop": hyperprop_client.is_configured(),
        "mffu": mffu_client.is_configured(),
        "lucid": lucid_client.is_configured(),
    }


@app.post("/api/hyperprop/test")
async def test_hyperprop():
    try:
        token = await hyperprop_client.get_token()
        return {"status_code": 200, "response": f"Session active (token prefix: {token[:10]}...)"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/hyperprop/overview")
async def hyperprop_overview():
    try:
        return await hyperprop_client.get_overview()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/hyperprop/orders/stage")
async def hyperprop_stage_order(order: HyperpropOrderRequest):
    payload = {
        "symbol": order.symbol,
        "side": order.side.lower(),
        "type": order.order_type.lower(),
        "quantity": order.quantity,
        "price": order.price,
    }
    if order.account_id:
        payload["account_id"] = order.account_id
    if order.take_profit is not None:
        payload["take_profit"] = order.take_profit
    if order.stop_loss is not None:
        payload["stop_loss"] = order.stop_loss

    if not order.confirm:
        return {
            "status": "staged_only",
            "message": "Order staged. Resend with confirm=true to submit live.",
            "payload": payload,
        }

    try:
        result = await hyperprop_client.request("POST", "/orders", json_body=payload)
        return {"status": "submitted", "result": result}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/tradovate/{firm}/summary")
async def get_tradovate_summary(firm: str):
    client = (
        mffu_client
        if firm.lower() == "mffu"
        else lucid_client
        if firm.lower() == "lucid"
        else None
    )
    if not client:
        raise HTTPException(status_code=404, detail="Unknown firm. Use 'mffu' or 'lucid'.")
    try:
        return await client.get_summary()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/context/live")
async def get_live_context():
    return await build_live_context()


@app.post("/api/chat")
async def chat_with_claude(req: ChatRequest):
    if not ANTHROPIC_KEY or ANTHROPIC_KEY.startswith("your_"):
        raise HTTPException(status_code=400, detail="ANTHROPIC_API_KEY is not set in .env")

    context_block = ""
    if req.include_live_data:
        live_snapshot = await build_live_context()
        context_block = (
            "[Live Account Snapshot]\n"
            f"{json.dumps(live_snapshot, indent=2)}\n\n"
        )

    client = AsyncAnthropic(api_key=ANTHROPIC_KEY)
    response = await client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": f"[Active Tab: {req.symbol}]\n{context_block}[User Question]\n{req.message}",
            }
        ],
    )
    return {"reply": response.content[0].text}