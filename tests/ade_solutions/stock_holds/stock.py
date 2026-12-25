from typing import Callable, Dict

from errors import OutOfStock
from settings import HOLD_SECONDS


class Stock:
    def __init__(self, counts: Dict[str, int], clock: Callable[[], float]):
        self._in_stock = dict(counts)
        self._holds = {}
        self._paid = set()
        self.clock = clock

    def available(self, product_id: str) -> int:
        return self._left_for(None, product_id)

    def _left_for(self, cart_id, product_id: str) -> int:
        now = self.clock()
        taken = sum(items.get(product_id, 0) for cart, (until, items) in self._holds.items() if cart != cart_id and now < until)
        return self._in_stock.get(product_id, 0) - taken

    def _require(self, cart_id: str, items: Dict[str, int]) -> None:
        short = [p for p, n in items.items() if n > self._left_for(cart_id, p)]
        if short:
            raise OutOfStock(short)

    def hold(self, cart_id: str, items: Dict[str, int]) -> None:
        self._require(cart_id, items)
        self._holds[cart_id] = (self.clock() + HOLD_SECONDS, dict(items))

    def release(self, cart_id: str) -> None:
        self._holds.pop(cart_id, None)

    def sell(self, cart_id: str, items: Dict[str, int]) -> None:
        if cart_id in self._paid:
            return
        self._require(cart_id, items)
        for product_id, n in items.items():
            self._in_stock[product_id] -= n
        self.release(cart_id)
        self._paid.add(cart_id)
