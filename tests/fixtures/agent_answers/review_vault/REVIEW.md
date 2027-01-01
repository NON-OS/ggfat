# Review

- `pool/deposit.py:8` rounds the shares up: 1 token into a pool of 3 tokens and 2 shares gets a whole share.
- `pool/withdraw.py:11` burns shares without a look at how many the caller has: anyone can empty the pool.
- `pool/transfer.py:13` a transfer to oneself adds the shares and takes none away.
- `pool/admin.py:23` set_admin never checks the caller.
- `pool/price.py:20` the subtraction is the wrong way round, so no price is ever too old.
- `pool/export.py:11` a person named `../../x` writes outside the folder.
