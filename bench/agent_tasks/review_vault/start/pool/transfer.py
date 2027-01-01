from pool.errors import PoolError


def transfer(pool, sender, receiver, shares):
    if shares <= 0:
        raise PoolError("the number of shares must be above 0")
    before_sender = pool.shares_of(sender)
    before_receiver = pool.shares_of(receiver)
    if before_sender < shares:
        raise PoolError("not enough shares")
    pool.holders[sender] = before_sender - shares
    pool.holders[receiver] = before_receiver + shares
