from sqlalchemy import Column, Integer, String, Date, DateTime, Boolean, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from database import Base


class Category(Base):
    """
    A user-defined grouping of stock, e.g. "Milk & Dairy", "Bakery".
    Items optionally belong to one category; the dashboard shows one
    card per category.
    """

    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False, unique=True)
    # Optional hex colour used as the accent stripe on the dashboard card.
    color = Column(String, nullable=True)
    date_added = Column(DateTime, server_default=func.now())

    items = relationship("Item", back_populates="category")


class Item(Base):
    """
    One row = one batch of stock with a single expiry date.
    The same product (same barcode) can have many rows over time,
    e.g. "Milk 1L" scanned in on three different delivery days
    will create three rows, each with its own expiry_date.
    """

    __tablename__ = "items"

    id = Column(Integer, primary_key=True, index=True)
    barcode = Column(String, index=True, nullable=True)
    name = Column(String, nullable=False)
    quantity = Column(Integer, default=1, nullable=False)
    expiry_date = Column(Date, nullable=False, index=True)
    notes = Column(String, nullable=True)
    date_added = Column(DateTime, server_default=func.now())
    removed = Column(Boolean, default=False, nullable=False)  # soft delete

    # Nullable: items can be left uncategorised. ON DELETE is handled in the
    # app (items are detached before a category is deleted).
    category_id = Column(
        Integer, ForeignKey("categories.id"), nullable=True, index=True
    )
    category = relationship("Category", back_populates="items")
