import os
import time
import httpx


class TradovateClient:
    def __init__(self, prefix: str):
        self.prefix = prefix.upper()
        self.username = os.getenv(f"{self.prefix}_TRADOVATE_USER", "").strip()
        self.password = os.getenv(f"{self.prefix}_TRADOVATE_PASS", "").strip()
        self.cid = os.getenv(f"{self.prefix}_TRADOVATE_CID", "").strip()
        self.sec = os.getenv(f"{self.prefix}_TRADOVATE_SEC", "").strip()
        env = os.getenv(f"{self.prefix}_TRADOVATE_ENV", "demo").strip().lower()

        self.base_url = (
            "https://live.tradovateapi.com/v1"
            if env == "live"
            else "https://demo.tradovateapi.com/v1"
        )
        self._token: str | None = None
        self._token_expiry: float = 0

    def is_configured(self) -> bool:
        return bool(self.username and self.password and self.cid and self.sec)

    async def authenticate(self) -> str:
        if self._token and time.time() < self._token_expiry:
            return self._token

        if not self.is_configured():
            raise ValueError(f"{self.prefix} Tradovate credentials are incomplete in .env")

        payload = {
            "name": self.username,
            "password": self.password,
            "appId": "MyTradingDesk",
            "appVersion": "1.0",
            "cid": int(self.cid),
            "sec": self.sec,
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{self.base_url}/auth/accesstokenrequest", json=payload)
            resp.raise_for_status()
            data = resp.json()

        if "errorText" in data:
            raise ValueError(f"Tradovate auth failed: {data['errorText']}")

        self._token = data["accessToken"]
        self._token_expiry = time.time() + 2700
        return self._token

    async def _get(self, path: str):
        token = await self.authenticate()
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}{path}", headers=headers)
            resp.raise_for_status()
            return resp.json()

    async def _post(self, path: str, body: dict):
        token = await self.authenticate()
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{self.base_url}{path}", headers=headers, json=body)
            resp.raise_for_status()
            return resp.json()

    async def get_summary(self) -> dict:
        accounts = await self._get("/account/list")
        positions = await self._get("/position/list")

        balances = []
        for acc in accounts:
            snap = await self._post(
                "/cashBalance/getcashbalancesnapshot",
                {"accountId": acc["id"]},
            )
            balances.append({
                "account_id": acc["id"],
                "name": acc.get("name"),
                "cash_balance": snap.get("totalCashValue"),
                "open_pnl": snap.get("openPnL"),
                "realized_pnl": snap.get("realizedPnL"),
            })

        open_positions = [p for p in positions if p.get("netPos", 0) != 0]

        return {
            "firm": self.prefix,
            "accounts": balances,
            "open_positions": open_positions,
        }
