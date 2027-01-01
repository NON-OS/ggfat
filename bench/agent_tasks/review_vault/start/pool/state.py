from dataclasses import dataclass, field


@dataclass
class Pool:
    admin: str
    tokens: int = 0
    shares: int = 0
    fees_owed: int = 0
    withdraw_fee_bps: int = 10
    paused: bool = False
    holders: dict = field(default_factory=dict)

    def shares_of(self, who):
        return self.holders.get(who, 0)

    def add_shares(self, who, count):
        self.holders[who] = self.shares_of(who) + count
        self.shares += count

    def take_shares(self, who, count):
        left = self.shares_of(who) - count
        if left:
            self.holders[who] = left
        else:
            self.holders.pop(who, None)
        self.shares -= count
