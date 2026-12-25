from typing import Callable, Dict

from errors import OutOfStock


class Stock:
    """items is always {product: how many}. clock() gives the time in seconds."""

    def __init__(self, counts: Dict[str, int], clock: Callable[[], float]):
        self._in_stock = dict(counts)
        self.clock = clock

    def available(self, product_id: str) -> int:
        """How many a new shopper could buy now. The product page shows this."""
        return self._in_stock.get(product_id, 0)

    def hold(self, cart_id: str, items: Dict[str, int]) -> None:
        """A shopper opens the checkout, or comes back to it with a changed cart. Raises OutOfStock."""
        raise NotImplementedError("holding stock is not built yet")

    def release(self, cart_id: str) -> None:
        """The shopper closed the checkout. Browsers do not always tell us, and sometimes tell us twice."""
        raise NotImplementedError("holding stock is not built yet")

    def sell(self, cart_id: str, items: Dict[str, int]) -> None:
        """The money has arrived, however long that took. The payment provider repeats this call when our answer gets lost.
        Raises OutOfStock when we cannot deliver; the shop then pays the money back."""
        short = [p for p, n in items.items() if n > self.available(p)]
        if short:
            raise OutOfStock(short)
        for product_id, n in items.items():
            self._in_stock[product_id] -= n
