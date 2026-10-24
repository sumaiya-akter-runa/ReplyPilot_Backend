from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..deps import get_business
from ..models import Business, Order
from ..schemas import OrderCreate, OrderOut, OrderStatus, OrderStatusIn, SummaryOut
from ..services import order_service

router = APIRouter(prefix="/orders", tags=["7 - Orders"])


def _own(db: Session, biz: Business, oid: int) -> Order:
    o = db.get(Order, oid)
    if o is None or o.business_id != biz.id:
        raise HTTPException(404, "Order not found")
    return o


def _out(o: Order) -> OrderOut:
    out = OrderOut.model_validate(o)
    for item, src in zip(out.items, o.items):
        item.line_total = src.unit_price * src.quantity
    return out


@router.get("", response_model=list[OrderOut])
def list_orders(
    status: Optional[OrderStatus] = None, lead_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    biz: Business = Depends(get_business), db: Session = Depends(get_db),
):
    qs = db.query(Order).options(selectinload(Order.items)).filter(Order.business_id == biz.id)
    if status:
        qs = qs.filter(Order.status == status)
    if lead_id:
        qs = qs.filter(Order.lead_id == lead_id)
    return [_out(o) for o in qs.order_by(Order.id.desc()).limit(limit).offset(offset).all()]


@router.post("", response_model=OrderOut, status_code=201)
def create_order(data: OrderCreate, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    return _out(order_service.create_order(db, biz, data))


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    return _out(_own(db, biz, order_id))


def _m(v) -> str:
    f = float(v)
    return str(int(f)) if f == int(f) else f"{f:.2f}"


@router.get("/{order_id}/summary", response_model=SummaryOut)
def order_summary(order_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Plain text the seller can copy and send to the customer to confirm the order."""
    o = _own(db, biz, order_id)
    lines = [f"Order #{o.id} - {biz.name}", f"Name: {o.customer_name}", f"Phone: {o.phone}",
             f"Address: {o.address}", ""]
    for i in o.items:
        label = f" ({i.variant_label})" if i.variant_label else ""
        lines.append(f"- {i.product_name}{label} x{i.quantity} = {_m(i.unit_price * i.quantity)} Tk")
    lines += ["", f"Subtotal: {_m(o.subtotal)} Tk", f"Delivery: {_m(o.delivery_charge)} Tk", f"Total: {_m(o.total)} Tk"]
    if biz.payment_methods:
        lines.append(f"Payment: {biz.payment_methods}")
    return SummaryOut(text="\n".join(lines))


@router.patch("/{order_id}/status", response_model=OrderOut)
def set_status(order_id: int, data: OrderStatusIn, biz: Business = Depends(get_business),
               db: Session = Depends(get_db)):
    return _out(order_service.change_status(db, _own(db, biz, order_id), data.status))


@router.delete("/{order_id}", status_code=204)
def delete_order(order_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    """Delete an order. In-progress orders give their stock back; the customer (lead) is kept."""
    order_service.delete_order(db, _own(db, biz, order_id))
