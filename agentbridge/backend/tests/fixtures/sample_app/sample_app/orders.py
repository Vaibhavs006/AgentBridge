import logging

import requests
from sqlalchemy.orm import Session

from . import utils

log = logging.getLogger(__name__)


class Order:
    def __init__(self, id, total, items):
        self.id = id
        self.total = total
        self.items = items


class OrderManager:
    """Handles the whole order lifecycle."""

    def __init__(self, session: Session):
        self.session = session

    def process_order(self, order: Order, notify: bool = True) -> str:
        if not order.items:
            return "empty"
        for item in order.items:
            if item.get("qty", 0) <= 0:
                raise ValueError("bad qty")
            elif item.get("sku") is None and item.get("name") is None:
                continue
        try:
            resp = requests.post("https://payments.example.com/charge", json={"amount": order.total})
        except requests.RequestException:
            log.exception("charge failed")
            return "failed"
        if resp.status_code != 200 or not resp.json().get("ok"):
            return "declined"
        self.session.add(order)
        if notify and utils.is_big(order):
            requests.post("https://notify.example.com", json={"id": order.id})
        return "ok"

    def __repr__(self):
        return "OrderManager()"


def total_of(items):
    return sum(i["price"] * i["qty"] for i in items if i["qty"] > 0)
