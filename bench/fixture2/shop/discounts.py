def percent_off_cents(amount_cents, pct):
    """Return the discount in cents for pct percent off amount_cents (e.g. 10 -> 10%)."""
    return amount_cents * pct // 10
