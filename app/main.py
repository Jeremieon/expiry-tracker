import os
import random
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import SessionLocal, engine, Base
from models import Item, Category

Base.metadata.create_all(bind=engine)

# ---- configuration (all overridable via .env / docker-compose env) --------
APP_PASSWORD = os.getenv("APP_PASSWORD", "changeme")
SECRET_KEY = os.getenv("SECRET_KEY", "please-change-this-secret-key")
CRITICAL_DAYS = int(os.getenv("CRITICAL_DAYS", "7"))   # red: expires within this many days
WARNING_DAYS = int(os.getenv("WARNING_DAYS", "30"))    # amber: expires within this many days

# Distinct palette; each new category is auto-assigned a random swatch from
# here (preferring an unused one) so the dashboard cards stay distinguishable.
CATEGORY_PALETTE = [
    "#ff385c", "#e07a5f", "#f2a541", "#f6c350", "#8ab17d",
    "#2a9d8f", "#0d8abc", "#3d5a80", "#6a4c93", "#b5179e",
    "#d62828", "#c1121f", "#588157", "#386641", "#1d7874",
]

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Kiosk Expiry Tracker")
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, max_age=60 * 60 * 12)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.globals["now_year"] = datetime.now().year


# ---- db session dependency -------------------------------------------------
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---- simple shared-password auth ------------------------------------------
class NotAuthenticated(Exception):
    pass


@app.exception_handler(NotAuthenticated)
async def not_authenticated_handler(request: Request, exc: NotAuthenticated):
    return RedirectResponse(url="/login")


def require_login(request: Request):
    if not request.session.get("logged_in"):
        raise NotAuthenticated()
    return True


@app.get("/healthz", response_class=PlainTextResponse)
def healthz():
    """Used by docker-compose / monitoring to confirm the app is alive."""
    return "ok"


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    if request.session.get("logged_in"):
        return RedirectResponse(url="/")
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login")
def login(request: Request, password: str = Form(...)):
    if password == APP_PASSWORD:
        request.session["logged_in"] = True
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        request,
        "login.html",
        {"error": "Wrong password, try again."},
        status_code=401,
    )


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login")


# ---- expiry categorisation --------------------------------------------------
def categorize(expiry: date):
    days_left = (expiry - date.today()).days
    if days_left < 0:
        return "expired", days_left
    if days_left <= CRITICAL_DAYS:
        return "critical", days_left
    if days_left <= WARNING_DAYS:
        return "warning", days_left
    return "ok", days_left


def empty_counts():
    return {"expired": 0, "critical": 0, "warning": 0, "ok": 0}


def group_by_status(items):
    """Bucket a list of Items into expiry-status groups, each carrying days_left."""
    grouped = {"expired": [], "critical": [], "warning": [], "ok": []}
    for item in items:
        cat, days_left = categorize(item.expiry_date)
        grouped[cat].append({"item": item, "days_left": days_left})
    return grouped


# ---- dashboard: overview cards + full stock list ---------------------------
@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_login),
):
    categories = db.query(Category).order_by(Category.name).all()
    items = db.query(Item).filter(Item.removed == False).all()  # noqa: E712

    # Bucket active items by category_id (None == uncategorised).
    by_cat: dict = {}
    for item in items:
        by_cat.setdefault(item.category_id, []).append(item)

    def make_card(category, cat_items):
        counts = empty_counts()
        for it in cat_items:
            status, _days = categorize(it.expiry_date)
            counts[status] += 1
        return {"category": category, "counts": counts, "total": len(cat_items)}

    cards = [make_card(c, by_cat.get(c.id, [])) for c in categories]
    uncategorized = make_card(None, by_cat.get(None, []))

    # Full stock list, grouped by expiry status (most urgent first).
    items_sorted = sorted(items, key=lambda i: i.expiry_date)
    grouped = group_by_status(items_sorted)

    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "cards": cards,
            "uncategorized": uncategorized,
            "grouped": grouped,
            "critical_days": CRITICAL_DAYS,
            "warning_days": WARNING_DAYS,
            "total_count": len(items),
        },
    )


# ---- per-category detail: what's expiring inside one category --------------
@app.get("/category/{cat_id}", response_class=HTMLResponse)
def category_detail(
    request: Request,
    cat_id: str,
    db: Session = Depends(get_db),
    _=Depends(require_login),
):
    if cat_id == "none":
        category = None
        title = "Uncategorised"
        q = db.query(Item).filter(
            Item.removed == False, Item.category_id.is_(None)  # noqa: E712
        )
    else:
        category = db.query(Category).filter(Category.id == int(cat_id)).first()
        if not category:
            raise HTTPException(status_code=404, detail="Category not found")
        title = category.name
        q = db.query(Item).filter(
            Item.removed == False, Item.category_id == category.id  # noqa: E712
        )

    items = q.order_by(Item.expiry_date.asc()).all()
    grouped = group_by_status(items)

    return templates.TemplateResponse(
        request,
        "category_detail.html",
        {
            "category": category,
            "title": title,
            "grouped": grouped,
            "critical_days": CRITICAL_DAYS,
            "warning_days": WARNING_DAYS,
            "total_count": len(items),
        },
    )


# ---- category management ----------------------------------------------------
@app.get("/categories", response_class=HTMLResponse)
def categories_page(
    request: Request,
    error: str = "",
    db: Session = Depends(get_db),
    _=Depends(require_login),
):
    categories = db.query(Category).order_by(Category.name).all()
    # Active-item counts per category for the management list.
    counts = {}
    items = db.query(Item).filter(Item.removed == False).all()  # noqa: E712
    for it in items:
        counts[it.category_id] = counts.get(it.category_id, 0) + 1
    return templates.TemplateResponse(
        request,
        "categories.html",
        {"categories": categories, "counts": counts, "error": error},
    )


@app.post("/categories")
def create_category(
    request: Request,
    name: str = Form(...),
    db: Session = Depends(get_db),
    _=Depends(require_login),
):
    name = name.strip()
    if not name:
        return RedirectResponse(
            url="/categories?error=Name+cannot+be+empty", status_code=303
        )
    exists = db.query(Category).filter(func.lower(Category.name) == name.lower()).first()
    if exists:
        return RedirectResponse(
            url="/categories?error=That+category+already+exists", status_code=303
        )
    # Auto-assign a random swatch, preferring one not already in use so new
    # categories look distinct on the dashboard.
    used = {(c.color or "").lower() for c in db.query(Category).all()}
    unused = [c for c in CATEGORY_PALETTE if c.lower() not in used]
    color = random.choice(unused or CATEGORY_PALETTE)
    db.add(Category(name=name, color=color))
    db.commit()
    return RedirectResponse(url="/categories", status_code=303)


@app.post("/categories/{cat_id}/delete")
def delete_category(
    cat_id: int, db: Session = Depends(get_db), _=Depends(require_login)
):
    category = db.query(Category).filter(Category.id == cat_id).first()
    if category:
        # Detach items first so they become uncategorised rather than orphaned.
        db.query(Item).filter(Item.category_id == cat_id).update(
            {Item.category_id: None}
        )
        db.delete(category)
        db.commit()
    return RedirectResponse(url="/categories", status_code=303)


# ---- add / edit stock -------------------------------------------------------
@app.get("/add", response_class=HTMLResponse)
def add_form(
    request: Request,
    added: int = 0,
    db: Session = Depends(get_db),
    _=Depends(require_login),
):
    categories = db.query(Category).order_by(Category.name).all()
    return templates.TemplateResponse(
        request,
        "add_item.html",
        {
            "categories": categories,
            "today": date.today().isoformat(),
            "added": added,
        },
    )


@app.get("/lookup/{barcode}", response_class=HTMLResponse)
def lookup_barcode(
    request: Request, barcode: str, db: Session = Depends(get_db), _=Depends(require_login)
):
    """
    HTMX hits this whenever the barcode field changes. If this barcode
    was scanned before, we auto-fill the product name so the user only
    has to confirm quantity + new expiry date.
    """
    match = (
        db.query(Item)
        .filter(Item.barcode == barcode, Item.barcode.isnot(None), barcode != "")
        .order_by(Item.date_added.desc())
        .first()
    )
    name = match.name if match else ""
    found = bool(match)
    return templates.TemplateResponse(
        request, "_name_field.html", {"name": name, "found": found}
    )


@app.post("/add")
def add_item(
    request: Request,
    barcode: str = Form(""),
    name: str = Form(...),
    quantity: int = Form(1),
    expiry_date: str = Form(...),
    notes: str = Form(""),
    category_id: str = Form(""),
    db: Session = Depends(get_db),
    _=Depends(require_login),
):
    exp = datetime.strptime(expiry_date, "%Y-%m-%d").date()
    item = Item(
        barcode=barcode.strip() or None,
        name=name.strip(),
        quantity=max(1, quantity),
        expiry_date=exp,
        notes=notes.strip() or None,
        category_id=int(category_id) if category_id.strip() else None,
    )
    db.add(item)
    db.commit()
    return RedirectResponse(url="/add?added=1", status_code=303)


@app.post("/item/{item_id}/remove")
def remove_item(
    item_id: int, db: Session = Depends(get_db), _=Depends(require_login)
):
    """Soft delete: used when stock is sold out or thrown away."""
    item = db.query(Item).filter(Item.id == item_id).first()
    if item:
        item.removed = True
        db.commit()
    return RedirectResponse(url="/", status_code=303)
