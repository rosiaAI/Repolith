class Catalog:
    def __init__(self, prices: dict[str, int]) -> None:
        self._prices = prices.copy()

    def price_for(self, isbn: str) -> int:
        return self._prices[isbn]
