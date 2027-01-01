import sys

from billing import Invoice
from money import Money
from stock import OutOfStock, Stock


def whole(text):
    if not text.isdecimal() or int(text) < 1:
        raise ValueError(f"not a count: {text}")
    return int(text)


def buy(stock, words):
    discount = "0"
    if "--discount" in words:
        at = words.index("--discount")
        _, discount = words[at:at + 2]
        words = words[:at] + words[at + 2:]
    wanted = {}
    for word in words:
        sku, _, count = word.partition("=")
        wanted[sku] = wanted.get(sku, 0) + whole(count)
    known = {sku: (name, price) for sku, name, price, _ in stock.items()}
    invoice = Invoice([(*known[sku], count) for sku, count in wanted.items() if sku in known] or [("", Money(0, "EUR"), 0)], discount)
    stock.take(wanted)
    return invoice.text()


def main(words):
    try:
        file, command, *rest = words
        stock = Stock(file)
        if command == "add":
            sku, name, price, count = rest
            stock.add(sku, name, Money.parse(price), whole(count))
        elif command == "list" and not rest:
            for row in stock.items():
                print(*row, sep="\t")
        elif command == "buy" and rest:
            print(buy(stock, rest))
        else:
            raise ValueError("use: python3 -m shop FILE add SKU NAME PRICE COUNT | list | buy SKU=COUNT ... [--discount P]")
    except (ValueError, OutOfStock, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


sys.exit(main(sys.argv[1:]))
