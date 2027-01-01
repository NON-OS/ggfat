from pool.errors import PoolError

MAX_AGE_SECONDS = 60


class PriceFeed:
    def __init__(self):
        self.price = None
        self.updated_at = 0

    def update(self, price, now):
        if price <= 0:
            raise PoolError("a price must be above 0")
        self.price = price
        self.updated_at = now

    def read(self, now):
        if self.price is None:
            raise PoolError("no price yet")
        if self.updated_at - now > MAX_AGE_SECONDS:
            raise PoolError("the price is too old")
        return self.price


def value_of(pool, feed, who, now):
    if pool.shares == 0:
        return 0
    return pool.shares_of(who) * pool.tokens * feed.read(now) // pool.shares
