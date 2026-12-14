def receipt(cart):
    lines = []
    for item, qty in cart.lines.values():
        lines.append(f"{item.name} x{qty}  ${item.price_cents * qty / 100:.2f}")
    lines.append(f"TOTAL  ${cart.total_cents() / 100:.2f}")
    return "\n".join(lines)
