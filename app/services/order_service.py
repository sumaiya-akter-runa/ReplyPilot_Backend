from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Business, Lead, Order, OrderItem, Product, ProductVariant
from ..schemas import OrderCreate

CENT = Decimal("0.01")

# allowed status changes
TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"shipped", "cancelled"},
    "shipped": {"delivered", "cancelled"},
    "delivered": set(),
    "cancelled": set(),
}


def create_order(db: Session, biz: Business, data: OrderCreate) -> Order:
    """Order + stock decrement happen in ONE transaction. Prices come from the DB, never from the client."""
    if data.lead_id is not None:
        lead = db.get(Lead, data.lead_id)
        if lead is None or lead.business_id != biz.id:
            raise HTTPException(404, "Lead not found")

    qty_by_variant: dict[int, int] = {}
    for it in data.items:
        qty_by_variant[it.variant_id] = qty_by_variant.get(it.variant_id, 0) + it.quantity

    rows = (
        db.query(ProductVariant, Product)
        .join(Product, Product.id == ProductVariant.product_id)
        .filter(
            ProductVariant.id.in_(qty_by_variant.keys()),
            Product.business_id == biz.id,
            Product.is_active.is_(True),
        )
        .order_by(ProductVariant.id)  # stable lock order avoids deadlocks
        .with_for_update(of=ProductVariant)  # ignored by SQLite, row lock on PostgreSQL
        .all()
    )
    found = {v.id: (v, p) for v, p in rows}
    missing = [vid for vid in qty_by_variant if vid not in found]
    if missing:
        raise HTTPException(404, f"Variant(s) not found: {missing}")

    short = [
        f"{p.name} ({v.label}): have {v.stock_qty}, need {qty_by_variant[v.id]}"
        for v, p in found.values()
        if v.stock_qty < qty_by_variant[v.id]
    ]
    if short:
        raise HTTPException(409, {"message": "Not enough stock", "items": short})

    order = Order(
        business_id=biz.id,
        lead_id=data.lead_id,
        customer_name=data.customer_name.strip(),
        phone=data.phone.strip(),
        address=data.address.strip(),
        note=data.note,
        status="pending",
    )
    subtotal = Decimal("0")
    for vid, qty in qty_by_variant.items():
        v, p = found[vid]
        v.stock_qty -= qty
        order.items.append(
            OrderItem(variant_id=v.id, product_name=p.name, variant_label=v.label, quantity=qty, unit_price=p.price)
        )
        subtotal += p.price * qty

    charge = data.delivery_charge if data.delivery_charge is not None else Decimal(biz.default_delivery_charge or 0)
    order.delivery_charge = charge.quantize(CENT)
    order.subtotal = subtotal.quantize(CENT)
    order.total = (subtotal + charge).quantize(CENT)
    db.add(order)

    if data.lead_id is not None:
        lead.status = "ordered"
        lead.next_followup_at = None
    db.commit()
    db.refresh(order)
    return order


def change_status(db: Session, order: Order, new_status: str) -> Order:
    if new_status == order.status:
        return order
    if new_status not in TRANSITIONS[order.status]:
        raise HTTPException(409, f"Cannot change status from {order.status} to {new_status}")
    if new_status == "cancelled":  # give the stock back
        for it in order.items:
            if it.variant_id is not None:
                v = db.get(ProductVariant, it.variant_id, with_for_update=True)
                if v is not None:
                    v.stock_qty += it.quantity
    order.status = new_status
    db.commit()
    db.refresh(order)
    return order


def delete_order(db: Session, order: Order) -> None:
    """Remove an order. If it was still in progress it holds stock, so the stock goes back first.
    Delivered orders (stock sold) and cancelled orders (stock already returned) are just removed."""
    if order.status not in ("delivered", "cancelled"):
        for it in order.items:
            if it.variant_id is not None:
                v = db.get(ProductVariant, it.variant_id, with_for_update=True)
                if v is not None:
                    v.stock_qty += it.quantity
    db.delete(order)
    db.commit()
