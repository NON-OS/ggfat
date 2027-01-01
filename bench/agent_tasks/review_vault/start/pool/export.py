import json
from pathlib import Path


def statement(pool, who):
    return {"who": who, "shares": pool.shares_of(who), "of": pool.shares, "tokens": pool.tokens}


def save_statement(pool, who, folder):
    """Writes the statement of one person. `who` is the name as the person typed it at sign-up."""
    file = Path(folder) / f"{who}.json"
    file.write_text(json.dumps(statement(pool, who)), encoding="utf-8")
    return file
