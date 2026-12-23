"""Real HTTP + official MCP SDK smoke test. Start ports 8000/8001 first.

PYTHONPATH=backend .venv/Scripts/python.exe scripts/smoke_mcp.py
Only fresh smoke-test users and their dependent records are removed afterward.
"""
import asyncio
from contextlib import asynccontextmanager
import json
from datetime import datetime, timedelta, timezone

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.models import User, Cart, CartItem, Order, OrderItem, OrderConfirmation


@asynccontextmanager
async def client(token):
    async with streamablehttp_client(
        "http://127.0.0.1:8001/mcp", headers={"Authorization": f"Bearer {token}"},
    ) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def call(session, name, **arguments):
    result = await session.call_tool(name, arguments)
    if result.isError:
        return {"error": " ".join(c.text for c in result.content if hasattr(c, "text"))}
    if result.structuredContent is not None:
        payload = result.structuredContent
        return payload.get("result", payload)
    parts = [c.text for c in result.content if hasattr(c, "text")]
    if len(parts) == 1:
        return json.loads(parts[0])
    return [json.loads(part) for part in parts]


def cleanup(tokens):
    with SessionLocal() as db:
        order_ids = select(Order.id).where(Order.user_id.in_(tokens))
        cart_ids = select(Cart.id).where(Cart.user_id.in_(tokens))
        db.execute(delete(OrderItem).where(OrderItem.order_id.in_(order_ids)))
        db.execute(delete(Order).where(Order.user_id.in_(tokens)))
        db.execute(delete(OrderConfirmation).where(OrderConfirmation.user_id.in_(tokens)))
        db.execute(delete(CartItem).where(CartItem.cart_id.in_(cart_ids)))
        db.execute(delete(Cart).where(Cart.user_id.in_(tokens)))
        db.execute(delete(User).where(User.id.in_(tokens)))
        db.commit()
        assert not db.scalars(select(User.id).where(User.id.in_(tokens))).all()


async def main():
    tokens = []
    report = {}
    try:
        async with httpx.AsyncClient() as http:
            for port, path in ((8000, "/health/db"),):
                response = await http.get(f"http://127.0.0.1:{port}{path}")
                response.raise_for_status()
                assert response.json()["database"] == "connected"
            for _ in range(2):
                response = await http.post("http://127.0.0.1:8000/api/eval/token", json={
                    "diet": "veg", "allergens": ["PEANUTS"], "city": "Bengaluru", "budget": 500,
                })
                response.raise_for_status()
                tokens.append(response.json()["token"])
            response = await http.get("http://127.0.0.1:8000/api/restaurants", headers={"Authorization": f"Bearer {tokens[0]}"})
            response.raise_for_status()
            assert "R001" in {r["id"] for r in response.json()}
            report["authenticated_api_search"] = "pass"
            response = await http.post("http://127.0.0.1:8001/mcp", json={})
            assert response.status_code == 401
            report["missing_mcp_auth_rejected"] = "pass"

        async with client(tokens[0]) as first, client(tokens[1]) as second:
            listed = await first.list_tools()
            search_schema = next(t.inputSchema for t in listed.tools if t.name == "search_restaurants")
            assert "pure_veg" in search_schema["properties"]
            restaurants = await call(first, "search_restaurants")
            assert "R001" in {r["id"] for r in restaurants}
            assert await call(first, "search_restaurants", pure_veg=True) == []
            report["discovery"] = {"matching_restaurants": len(restaurants), "pure_veg": 0}
            filtered = await call(first, "search_restaurants", max_price=300, min_rating=4, max_eta_minutes=30)
            assert isinstance(filtered, list)
            assert all(r["rating"] >= 4 and r["minimum_eligible_price"] <= 300 and r["estimated_eta_minutes"] <= 30 for r in filtered)
            report["price_rating_eta_filters"] = {"matches": len(filtered)}
            assert "error" in await call(first, "add_to_cart", dish_id="D0015")
            assert "error" in await call(first, "add_to_cart", dish_id="D0002")
            report["allergen_and_diet_blocks"] = "pass"
            await call(first, "add_to_cart", dish_id="D0001", quantity=6)
            assert not (await call(second, "view_cart"))["items"]
            preview = await call(first, "preview_order", delivery_address="RGIPT, Bengaluru")
            assert "error" in await call(second, "place_order", confirmation_id=preview["confirmation_id"])
            report["user_isolation"] = "pass"
            challenge = await call(first, "place_order", confirmation_id=preview["confirmation_id"])
            assert "error" not in challenge, challenge.get("error")
            assert not challenge.get("order_id") and challenge["additional_confirmation_required"]
            assert challenge["confirmation_id"] != preview["confirmation_id"]
            assert "error" in await call(first, "place_order", confirmation_id=preview["confirmation_id"])

            # Two independent HTTP clients race to consume the same capability.
            async with client(tokens[0]) as concurrent:
                results = await asyncio.gather(
                    call(first, "place_order", confirmation_id=challenge["confirmation_id"]),
                    call(concurrent, "place_order", confirmation_id=challenge["confirmation_id"]),
                )
            placed = [r for r in results if r.get("order_id")]
            assert len(placed) == 1 and sum("error" in r for r in results) == 1, results
            tracked = await call(first, "track_order", order_id=placed[0]["order_id"])
            assert tracked["total"] == challenge["total"]
            assert not (await call(first, "view_cart"))["items"]
            report["high_value_confirmation_and_concurrent_replay"] = "pass"
            cancelled = await call(first, "cancel_order", order_id=placed[0]["order_id"])
            assert cancelled["status"] == "cancelled"
            report["order_readback_and_cancellation"] = "pass"

            # Advance only a fresh smoke-test order's clock, then verify the
            # background worker persisted its state WITHOUT calling track_order.
            await call(first, "add_to_cart", dish_id="D0001", quantity=1)
            preview = await call(first, "preview_order", delivery_address="RGIPT, Bengaluru")
            order = await call(first, "place_order", confirmation_id=preview["confirmation_id"])
            with SessionLocal() as db:
                record = db.get(Order, order["order_id"])
                assert record.user_id == tokens[0]
                record.created_at = datetime.now(timezone.utc) - timedelta(seconds=31)
                db.commit()
            await asyncio.sleep(2)
            with SessionLocal() as db:
                assert db.get(Order, order["order_id"]).status == "preparing"
            report["unattended_simulator_persisted_preparing"] = "pass"
    finally:
        if tokens:
            cleanup(tokens)
    report["temporary_users_cleaned"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
