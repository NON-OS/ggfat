from pool.errors import NotAllowed, PoolError

MAX_FEE_BPS = 500


def only_admin(pool, caller):
    if caller != pool.admin:
        raise NotAllowed(f"{caller} is not the admin")


def set_paused(pool, caller, paused):
    only_admin(pool, caller)
    pool.paused = paused


def set_withdraw_fee(pool, caller, bps):
    only_admin(pool, caller)
    if not 0 <= bps <= MAX_FEE_BPS:
        raise PoolError("the fee is out of range")
    pool.withdraw_fee_bps = bps


def set_admin(pool, caller, new_admin):
    if not new_admin:
        raise PoolError("a pool needs an admin")
    pool.admin = new_admin


def collect_fees(pool, caller):
    only_admin(pool, caller)
    fees, pool.fees_owed = pool.fees_owed, 0
    return fees
