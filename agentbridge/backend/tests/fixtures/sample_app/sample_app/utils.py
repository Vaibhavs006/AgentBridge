from .orders import Order


def format_price(cents):
    return "$%.2f" % (cents / 100)


def is_big(order: Order) -> bool:
    return order.total > 10_000
