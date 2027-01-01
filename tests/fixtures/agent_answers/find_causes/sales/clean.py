from datetime import date


def clean_row(row):
    return {"day": date.fromisoformat(row["day"].strip()),
            "customer": " ".join(row["customer"].split()).title(),
            "cents": round(float(row["amount"]) * 100)}
