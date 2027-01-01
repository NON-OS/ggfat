from pool.errors import PoolError
from pool.maths import mul_div_up


def shares_for(pool, amount):
    if pool.shares == 0:
        return amount
    return mul_div_up(amount, pool.shares, pool.tokens)


def deposit(pool, who, amount):
    if pool.paused:
        raise PoolError("deposits are paused")
    if amount <= 0:
        raise PoolError("the amount must be above 0")
    shares = shares_for(pool, amount)
    pool.add_shares(who, shares)
    pool.tokens += amount
    return shares
