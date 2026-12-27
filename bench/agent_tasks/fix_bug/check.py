from shop.cart import total

mugs = [{"name": "mug", "price": 900, "count": 3}]
assert total(mugs) == 2700, total(mugs)
assert total(mugs, {"kind": "percent", "value": 10}) == 2430, total(mugs, {"kind": "percent", "value": 10})
assert total(mugs, {"kind": "fixed", "value": 200}) == 2500
assert total(mugs, {"kind": "fixed", "value": 9999}) == 0
