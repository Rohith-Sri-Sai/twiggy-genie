"""Accelerated demo lifecycle, based on persisted UTC creation timestamps.

Each step takes 15 seconds by default (one minute total). This is a demo
clock, not a promise of real delivery time. Restarts do not reset the clock.
"""
import asyncio
from contextlib import suppress
from datetime import datetime, timezone
import logging
import os

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import Order


STAGES = ("placed", "accepted", "preparing", "out_for_delivery", "delivered")
STEP_SECONDS = max(1, int(os.getenv("ORDER_SIMULATOR_STEP_SECONDS", "15")))
logger = logging.getLogger(__name__)


def advance_order(order: Order, now: datetime | None = None) -> bool:
    if order.status not in STAGES or order.status == "delivered":
        return False
    created = order.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    elapsed = max(0, ((now or datetime.now(timezone.utc)) - created).total_seconds())
    target_index = min(int(elapsed // STEP_SECONDS), len(STAGES) - 1)
    if target_index <= STAGES.index(order.status):
        return False
    order.status = STAGES[target_index]
    return True


def tick() -> int:
    with SessionLocal() as db:
        orders = db.scalars(select(Order).where(
            Order.status.in_(STAGES[:-1]),
        ).with_for_update(skip_locked=True)).all()
        changed = sum(advance_order(order) for order in orders)
        if changed:
            db.commit()
        return changed


async def run_simulator():
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            logger.exception("Order simulator tick failed")
        await asyncio.sleep(1)


async def stop_simulator(task):
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
