from datetime import date


def clean_row(row):
    return {"day": date.fromisoformat(row["day"].strip()),
            "customer": row["customer"],
            "cents": round(float(row["amount"]) * 100)}
