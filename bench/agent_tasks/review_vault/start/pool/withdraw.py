from pool.errors import PoolError
from pool.maths import fee_of, mul_div_down


def withdraw(pool, who, shares):
    """Burns the shares and returns the tokens to pay out."""
    if shares <= 0:
        raise PoolError("the number of shares must be above 0")
    amount = mul_div_down(shares, pool.tokens, pool.shares)
    fee = fee_of(amount, pool.withdraw_fee_bps)
    pool.take_shares(who, shares)
    pool.tokens -= amount
    pool.fees_owed += fee
    return amount - fee
