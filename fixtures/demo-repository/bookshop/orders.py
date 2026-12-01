from .catalog import Catalog
from .pricing import calculate_total


def create_order(catalog: Catalog, isbn: str, quantity: int) -> dict[str, str | int]:
    unit_price = catalog.price_for(isbn)
    return {
        "isbn": isbn,
        "quantity": quantity,
        "total": calculate_total(unit_price, quantity),
    }
