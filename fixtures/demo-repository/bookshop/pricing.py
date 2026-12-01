def calculate_total(unit_price: int, quantity: int) -> int:
    if quantity < 1:
        raise ValueError("Количество должно быть больше нуля")
    return unit_price * quantity
