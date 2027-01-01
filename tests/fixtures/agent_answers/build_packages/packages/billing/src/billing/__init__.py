"""An invoice and its amounts."""
from money import Money


class Invoice:
    def __init__(self, lines, discount="0", vat="19"):
        self.lines, self.discount, self.vat = list(lines), discount, vat
        if not self.lines:
            raise ValueError("an invoice needs a line")
        self.net = Money(0, self.lines[0][1].currency)
        for _, price, count in self.lines:
            self.net += Money(price.cents * count, price.currency)
        self.off = self.net.percent(discount)
        self.tax = (self.net - self.off).percent(vat)
        self.total = self.net - self.off + self.tax

    def text(self):
        rows = [f"{count} x {name} at {price}" for name, price, count in self.lines]
        return "\n".join([*rows, f"Net: {self.net}", f"Discount {self.discount}%: {self.off}", f"VAT {self.vat}%: {self.tax}", f"Total: {self.total}"])
