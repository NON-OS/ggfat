import unittest

from pool.deposit import deposit
from pool.state import Pool
from pool.transfer import transfer
from pool.withdraw import withdraw


class PoolTest(unittest.TestCase):
    def test_a_deposit_can_be_withdrawn_less_the_fee(self):
        pool = Pool(admin="ann")
        shares = deposit(pool, "bob", 10_000)
        self.assertEqual(withdraw(pool, "bob", shares), 9_990)
        self.assertEqual(pool.fees_owed, 10)

    def test_a_transfer_moves_shares(self):
        pool = Pool(admin="ann")
        deposit(pool, "bob", 100)
        transfer(pool, "bob", "cid", 40)
        self.assertEqual((pool.shares_of("bob"), pool.shares_of("cid")), (60, 40))


if __name__ == "__main__":
    unittest.main()
