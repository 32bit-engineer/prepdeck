class OutOfStock(Exception):
    """There is not enough of these products."""

    def __init__(self, products):
        super().__init__(", ".join(products))
        self.products = products
