from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..deps import get_business
from ..models import Business, Product, ProductVariant
from ..schemas import (
    LowStockOut, ProductCreate, ProductOut, ProductUpdate, VariantIn, VariantOut, VariantUpdate,
)

router = APIRouter(prefix="/products", tags=["3 - Products"])


def _out(p: Product) -> ProductOut:
    return ProductOut(
        id=p.id, name=p.name, description=p.description, price=p.price, is_active=p.is_active,
        total_stock=sum(v.stock_qty for v in p.variants),
        has_low_stock=any(v.stock_qty <= v.low_stock_threshold for v in p.variants),
        variants=[VariantOut.from_orm_variant(v) for v in p.variants],
    )


def _own_product(db: Session, biz: Business, pid: int) -> Product:
    p = db.get(Product, pid)
    if p is None or p.business_id != biz.id or not p.is_active:
        raise HTTPException(404, "Product not found")
    return p


@router.get("", response_model=list[ProductOut])
def list_products(
    q: Optional[str] = None, active_only: bool = True,
    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    biz: Business = Depends(get_business), db: Session = Depends(get_db),
):
    qs = db.query(Product).options(selectinload(Product.variants)).filter(Product.business_id == biz.id)
    if active_only:
        qs = qs.filter(Product.is_active.is_(True))
    if q:
        qs = qs.filter(Product.name.ilike(f"%{q}%"))
    return [_out(p) for p in qs.order_by(Product.id.desc()).limit(limit).offset(offset).all()]


@router.post("", response_model=ProductOut, status_code=201)
def create_product(data: ProductCreate, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    p = Product(business_id=biz.id, name=data.name.strip(), description=data.description, price=data.price)
    p.variants = [ProductVariant(**v.model_dump()) for v in data.variants]
    db.add(p)
    db.commit()
    return _out(p)


@router.get("/low-stock", response_model=list[LowStockOut])
def low_stock(biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    rows = (
        db.query(ProductVariant, Product)
        .join(Product, Product.id == ProductVariant.product_id)
        .filter(Product.business_id == biz.id, Product.is_active.is_(True),
                ProductVariant.stock_qty <= ProductVariant.low_stock_threshold)
        .order_by(ProductVariant.stock_qty)
        .all()
    )
    return [LowStockOut(variant_id=v.id, product_id=p.id, product_name=p.name, label=v.label,
                        stock_qty=v.stock_qty, low_stock_threshold=v.low_stock_threshold) for v, p in rows]


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    return _out(_own_product(db, biz, product_id))


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(product_id: int, data: ProductUpdate, biz: Business = Depends(get_business),
                   db: Session = Depends(get_db)):
    p = _own_product(db, biz, product_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(p, k, v)
    db.commit()
    return _out(p)


@router.delete("/{product_id}", status_code=204)
def delete_product(product_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    p = _own_product(db, biz, product_id)
    p.is_active = False  # soft delete: old orders keep their history
    db.commit()


@router.post("/{product_id}/variants", response_model=VariantOut, status_code=201)
def add_variant(product_id: int, data: VariantIn, biz: Business = Depends(get_business),
                db: Session = Depends(get_db)):
    p = _own_product(db, biz, product_id)
    v = ProductVariant(product_id=p.id, **data.model_dump())
    db.add(v)
    db.commit()
    return VariantOut.from_orm_variant(v)


def _own_variant(db: Session, biz: Business, vid: int) -> ProductVariant:
    v = db.get(ProductVariant, vid)
    if v is None or v.product.business_id != biz.id:
        raise HTTPException(404, "Variant not found")
    return v


@router.patch("/variants/{variant_id}", response_model=VariantOut)
def update_variant(variant_id: int, data: VariantUpdate, biz: Business = Depends(get_business),
                   db: Session = Depends(get_db)):
    v = _own_variant(db, biz, variant_id)
    for k, val in data.model_dump(exclude_unset=True).items():
        if val is not None:
            setattr(v, k, val)
    db.commit()
    return VariantOut.from_orm_variant(v)


@router.delete("/variants/{variant_id}", status_code=204)
def delete_variant(variant_id: int, biz: Business = Depends(get_business), db: Session = Depends(get_db)):
    v = _own_variant(db, biz, variant_id)
    if len(v.product.variants) <= 1:
        raise HTTPException(409, "A product needs at least one variant")
    db.delete(v)
    db.commit()
