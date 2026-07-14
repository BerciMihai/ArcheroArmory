from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import SessionLocal, get_db
from app.models import Build, CollectionItem, Hero
from app.seed import seed_database


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Schema creation is deliberately handled by Alembic; startup only adds demo data.
    with SessionLocal() as db:
        seed_database(db)
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


NAVIGATION = [
    ("dashboard", "Dashboard", "bi-speedometer2", "/"),
    ("heroes", "Heroes", "bi-person-badge", "/heroes"),
    ("equipment", "Equipment", "bi-shield-shaded", "/equipment"),
    ("runes", "Runes", "bi-gem", "/runes"),
    ("relics", "Relics", "bi-trophy", "/relics"),
    ("pets", "Pets", "bi-stars", "/pets"),
    ("builds", "Builds", "bi-tools", "/builds"),
    ("settings", "Settings", "bi-gear", "/settings"),
]


def context(request: Request, active: str, **values):
    return {"request": request, "app_name": settings.app_name, "navigation": NAVIGATION, "active": active, **values}


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    categories = ["equipment", "runes", "relics", "pets"]
    counts = {category: db.scalar(select(func.count(CollectionItem.id)).where(CollectionItem.category == category)) or 0 for category in categories}
    counts["heroes"] = db.scalar(select(func.count(Hero.id))) or 0
    counts["builds"] = db.scalar(select(func.count(Build.id))) or 0
    active_hero = db.scalar(select(Hero).where(Hero.active.is_(True)))
    recent_builds = db.scalars(select(Build).options(joinedload(Build.hero)).order_by(Build.updated_at.desc()).limit(4)).all()
    return templates.TemplateResponse(request=request, name="dashboard.html", context=context(request, "dashboard", counts=counts, active_hero=active_hero, recent_builds=recent_builds))


@app.get("/heroes", response_class=HTMLResponse)
def heroes(request: Request, db: Session = Depends(get_db)):
    items = db.scalars(select(Hero).order_by(Hero.active.desc(), Hero.level.desc())).all()
    return templates.TemplateResponse(request=request, name="heroes.html", context=context(request, "heroes", heroes=items))


@app.get("/builds", response_class=HTMLResponse)
def builds(request: Request, db: Session = Depends(get_db)):
    items = db.scalars(select(Build).options(joinedload(Build.hero)).order_by(Build.updated_at.desc())).all()
    return templates.TemplateResponse(request=request, name="builds.html", context=context(request, "builds", builds=items))


@app.get("/settings", response_class=HTMLResponse)
def app_settings(request: Request):
    return templates.TemplateResponse(request=request, name="settings.html", context=context(request, "settings", database_url=settings.database_url, port=settings.port))


@app.get("/{category}", response_class=HTMLResponse)
def collection_page(category: str, request: Request, q: str = "", db: Session = Depends(get_db)):
    if category not in {"equipment", "runes", "relics", "pets"}:
        from fastapi import HTTPException
        raise HTTPException(status_code=404)
    statement = select(CollectionItem).where(CollectionItem.category == category)
    if q.strip():
        term = f"%{q.strip()}%"
        statement = statement.where(or_(CollectionItem.name.ilike(term), CollectionItem.rarity.ilike(term)))
    items = db.scalars(statement.order_by(CollectionItem.equipped.desc(), CollectionItem.level.desc())).all()
    template = "partials/collection_table.html" if request.headers.get("HX-Request") == "true" else "collection.html"
    return templates.TemplateResponse(request=request, name=template, context=context(request, category, category=category, items=items, q=q))
