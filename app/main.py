from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import (
    AccountProfile,
    Build,
    BuildEquipment,
    BuildPet,
    BuildRelic,
    BuildRune,
    Equipment,
    Hero,
    Pet,
    Relic,
    Rune,
    RUNE_CATEGORIES,
)
from app.snapshot import DEFAULT_SNAPSHOT_PATH, SnapshotValidationError, write_snapshot
from app.validation import BuildInput, EquipmentInput, HeroInput, RuneInput


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
app = FastAPI(title=settings.app_name, version="2.0.0")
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
    return {
        "request": request,
        "app_name": settings.app_name,
        "navigation": NAVIGATION,
        "active": active,
        **values,
    }


def validation_errors(exc: ValidationError) -> dict[str, str]:
    return {str(error["loc"][-1]): error["msg"] for error in exc.errors()}


def same_origin_write(request: Request) -> None:
    """Single gate for write routes; a token check can be added here later."""
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(status_code=403, detail="Cross-origin writes are not allowed.")


def render(request: Request, name: str, active: str, status_code: int = 200, **values):
    return templates.TemplateResponse(
        request=request,
        name=name,
        context=context(request, active, **values),
        status_code=status_code,
    )


def build_query():
    return select(Build).options(
        joinedload(Build.hero),
        joinedload(Build.rune_links).joinedload(BuildRune.rune),
        joinedload(Build.equipment_links).joinedload(BuildEquipment.equipment),
        joinedload(Build.relic_links).joinedload(BuildRelic.relic),
        joinedload(Build.pet_links).joinedload(BuildPet.pet),
    )


def hero_workspace(request: Request, db: Session, **values):
    heroes = db.scalars(select(Hero).order_by(Hero.active.desc(), Hero.name)).all()
    return render(request, "partials/heroes_workspace.html", "heroes", heroes=heroes, **values)


def rune_workspace(request: Request, db: Session, **values):
    runes = db.scalars(select(Rune).order_by(Rune.category, Rune.name)).all()
    rarities = db.scalars(select(Rune.rarity).distinct().order_by(Rune.rarity)).all()
    return render(request, "partials/runes_workspace.html", "runes", runes=runes, rarities=rarities, categories=RUNE_CATEGORIES, **values)


def equipment_workspace(request: Request, db: Session, **values):
    items = db.scalars(select(Equipment).order_by(Equipment.slot, Equipment.name)).all()
    return render(request, "partials/equipment_workspace.html", "equipment", items=items, **values)


def build_workspace(request: Request, db: Session, **values):
    builds = db.scalars(build_query().order_by(Build.name)).unique().all()
    return render(request, "partials/builds_workspace.html", "builds", builds=builds, **values)


def build_form_options(db: Session) -> dict:
    return {
        "heroes": db.scalars(select(Hero).order_by(Hero.name)).all(),
        "runes": db.scalars(select(Rune).order_by(Rune.category, Rune.name)).all(),
        "equipment": db.scalars(select(Equipment).order_by(Equipment.slot, Equipment.name)).all(),
        "relics": db.scalars(select(Relic).order_by(Relic.name)).all(),
        "pets": db.scalars(select(Pet).order_by(Pet.name)).all(),
    }


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    metrics = {
        "runes": db.scalar(select(func.coalesce(func.sum(Rune.quantity), 0))) or 0,
        "verified_runes": db.scalar(select(func.count(Rune.id)).where(Rune.verified.is_(True))) or 0,
        "equipped_runes": db.scalar(select(func.count(Rune.id)).where(Rune.equipped.is_(True))) or 0,
        "equipment": db.scalar(select(func.count(Equipment.id))) or 0,
        "builds": db.scalar(select(func.count(Build.id))) or 0,
    }
    active_hero = db.scalar(select(Hero).where(Hero.active.is_(True)).order_by(Hero.id).limit(1))
    recent_builds = db.scalars(build_query().order_by(Build.updated_at.desc()).limit(4)).unique().all()
    return render(request, "dashboard.html", "dashboard", metrics=metrics, active_hero=active_hero, recent_builds=recent_builds)


@app.get("/heroes", response_class=HTMLResponse)
def heroes_page(request: Request, db: Session = Depends(get_db)):
    heroes = db.scalars(select(Hero).order_by(Hero.active.desc(), Hero.name)).all()
    return render(request, "heroes.html", "heroes", heroes=heroes)


@app.get("/heroes/new", response_class=HTMLResponse)
def hero_new(request: Request):
    return render(request, "partials/hero_form.html", "heroes", hero=None, values={}, errors={})


@app.get("/heroes/{hero_id}/edit", response_class=HTMLResponse)
def hero_edit(hero_id: int, request: Request, db: Session = Depends(get_db)):
    hero = db.get(Hero, hero_id)
    if not hero:
        raise HTTPException(status_code=404)
    return render(request, "partials/hero_form.html", "heroes", hero=hero, values={}, errors={})


async def save_hero(request: Request, db: Session, hero: Hero | None):
    same_origin_write(request)
    form = await request.form()
    raw = {"name": form.get("name", ""), "level": form.get("level"), "rarity": form.get("rarity"), "stars": form.get("stars"), "active": form.get("active") == "on", "notes": form.get("notes")}
    try:
        values = HeroInput.model_validate(raw)
    except ValidationError as exc:
        return render(request, "partials/hero_form.html", "heroes", status_code=422, hero=hero, values=raw, errors=validation_errors(exc))
    duplicate = db.scalar(select(Hero).where(Hero.name == values.name, Hero.id != (hero.id if hero else 0)))
    if duplicate:
        return render(request, "partials/hero_form.html", "heroes", status_code=422, hero=hero, values=raw, errors={"name": "A hero with this name already exists."})
    if values.active:
        for item in db.scalars(select(Hero).where(Hero.active.is_(True))).all():
            item.active = False
    if hero is None:
        hero = Hero()
        db.add(hero)
    for key, value in values.model_dump().items():
        setattr(hero, key, value)
    db.commit()
    return hero_workspace(request, db, flash="Hero saved.")


@app.post("/heroes", response_class=HTMLResponse)
async def hero_create(request: Request, db: Session = Depends(get_db)):
    return await save_hero(request, db, None)


@app.put("/heroes/{hero_id}", response_class=HTMLResponse)
async def hero_update(hero_id: int, request: Request, db: Session = Depends(get_db)):
    hero = db.get(Hero, hero_id)
    if not hero:
        raise HTTPException(status_code=404)
    return await save_hero(request, db, hero)


@app.delete("/heroes/{hero_id}", response_class=HTMLResponse)
def hero_delete(hero_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    hero = db.get(Hero, hero_id)
    if not hero:
        raise HTTPException(status_code=404)
    if db.scalar(select(func.count(Build.id)).where(Build.hero_id == hero_id)):
        return hero_workspace(request, db, flash_error="Delete the hero's saved builds first.")
    db.delete(hero)
    db.commit()
    return hero_workspace(request, db, flash="Hero deleted.")


@app.get("/runes", response_class=HTMLResponse)
def runes_page(request: Request, db: Session = Depends(get_db)):
    runes = db.scalars(select(Rune).order_by(Rune.category, Rune.name)).all()
    rarities = db.scalars(select(Rune.rarity).distinct().order_by(Rune.rarity)).all()
    return render(request, "runes.html", "runes", runes=runes, rarities=rarities, categories=RUNE_CATEGORIES)


@app.get("/runes/list", response_class=HTMLResponse)
def rune_list(request: Request, category: str = "", q: str = "", rarity: str = "", equipped: str = "", verified: str = "", sort: str = "category", db: Session = Depends(get_db)):
    statement = select(Rune)
    if category in RUNE_CATEGORIES:
        statement = statement.where(Rune.category == category)
    if q.strip():
        statement = statement.where(or_(Rune.name.ilike(f"%{q.strip()}%"), Rune.effect_text.ilike(f"%{q.strip()}%")))
    if rarity:
        statement = statement.where(Rune.rarity == rarity)
    if equipped == "yes":
        statement = statement.where(Rune.equipped.is_(True))
    if verified == "yes":
        statement = statement.where(Rune.verified.is_(True))
    elif verified == "no":
        statement = statement.where(Rune.verified.is_(False))
    order = {"category": (Rune.category, Rune.name), "rarity": (Rune.rarity, Rune.name), "enhancement": (Rune.enhancement_level.desc(), Rune.name), "name": (Rune.name,)}.get(sort, (Rune.category, Rune.name))
    items = db.scalars(statement.order_by(*order)).all()
    return render(request, "partials/rune_results.html", "runes", runes=items)


@app.get("/runes/new", response_class=HTMLResponse)
def rune_new(request: Request):
    return render(request, "partials/rune_form.html", "runes", rune=None, values={"category": "Enhancement", "enhancement_level": 0, "quantity": 1}, errors={}, categories=RUNE_CATEGORIES)


@app.get("/runes/{rune_id}/edit", response_class=HTMLResponse)
def rune_edit(rune_id: int, request: Request, db: Session = Depends(get_db)):
    rune = db.get(Rune, rune_id)
    if not rune:
        raise HTTPException(status_code=404)
    return render(request, "partials/rune_form.html", "runes", rune=rune, values={}, errors={}, categories=RUNE_CATEGORIES)


async def save_rune(request: Request, db: Session, rune: Rune | None):
    same_origin_write(request)
    form = await request.form()
    raw = {key: form.get(key) for key in ("name", "category", "rarity", "enhancement_level", "quantity", "equipped_slot", "effect_text", "notes")}
    raw.update(equipped=form.get("equipped") == "on", verified=form.get("verified") == "on")
    try:
        values = RuneInput.model_validate(raw)
    except ValidationError as exc:
        return render(request, "partials/rune_form.html", "runes", status_code=422, rune=rune, values=raw, errors=validation_errors(exc), categories=RUNE_CATEGORIES)
    duplicate = db.scalar(select(Rune).where(Rune.category == values.category, Rune.name == values.name, Rune.id != (rune.id if rune else 0)))
    if duplicate:
        return render(request, "partials/rune_form.html", "runes", status_code=422, rune=rune, values=raw, errors={"name": "This rune already exists in the selected category."}, categories=RUNE_CATEGORIES)
    if rune is None:
        rune = Rune()
        db.add(rune)
    for key, value in values.model_dump().items():
        setattr(rune, key, value)
    db.commit()
    return rune_workspace(request, db, flash="Rune saved.")


@app.post("/runes", response_class=HTMLResponse)
async def rune_create(request: Request, db: Session = Depends(get_db)):
    return await save_rune(request, db, None)


@app.put("/runes/{rune_id}", response_class=HTMLResponse)
async def rune_update(rune_id: int, request: Request, db: Session = Depends(get_db)):
    rune = db.get(Rune, rune_id)
    if not rune:
        raise HTTPException(status_code=404)
    return await save_rune(request, db, rune)


@app.delete("/runes/{rune_id}", response_class=HTMLResponse)
def rune_delete(rune_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    rune = db.get(Rune, rune_id)
    if not rune:
        raise HTTPException(status_code=404)
    db.delete(rune)
    db.commit()
    return rune_workspace(request, db, flash="Rune deleted.")


@app.get("/equipment", response_class=HTMLResponse)
def equipment_page(request: Request, db: Session = Depends(get_db)):
    items = db.scalars(select(Equipment).order_by(Equipment.slot, Equipment.name)).all()
    return render(request, "equipment.html", "equipment", items=items)


@app.get("/equipment/new", response_class=HTMLResponse)
def equipment_new(request: Request):
    return render(request, "partials/equipment_form.html", "equipment", item=None, values={"enhancement_level": 0}, errors={})


@app.get("/equipment/{item_id}/edit", response_class=HTMLResponse)
def equipment_edit(item_id: int, request: Request, db: Session = Depends(get_db)):
    item = db.get(Equipment, item_id)
    if not item:
        raise HTTPException(status_code=404)
    return render(request, "partials/equipment_form.html", "equipment", item=item, values={}, errors={})


async def save_equipment(request: Request, db: Session, item: Equipment | None):
    same_origin_write(request)
    form = await request.form()
    raw = {key: form.get(key) for key in ("name", "slot", "set_name", "rarity", "enhancement_level", "item_level", "notes")}
    raw.update(equipped=form.get("equipped") == "on", verified=form.get("verified") == "on")
    try:
        values = EquipmentInput.model_validate(raw)
    except ValidationError as exc:
        return render(request, "partials/equipment_form.html", "equipment", status_code=422, item=item, values=raw, errors=validation_errors(exc))
    if item is None:
        item = Equipment()
        db.add(item)
    for key, value in values.model_dump().items():
        setattr(item, key, value)
    db.commit()
    return equipment_workspace(request, db, flash="Equipment saved.")


@app.post("/equipment", response_class=HTMLResponse)
async def equipment_create(request: Request, db: Session = Depends(get_db)):
    return await save_equipment(request, db, None)


@app.put("/equipment/{item_id}", response_class=HTMLResponse)
async def equipment_update(item_id: int, request: Request, db: Session = Depends(get_db)):
    item = db.get(Equipment, item_id)
    if not item:
        raise HTTPException(status_code=404)
    return await save_equipment(request, db, item)


@app.delete("/equipment/{item_id}", response_class=HTMLResponse)
def equipment_delete(item_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    item = db.get(Equipment, item_id)
    if not item:
        raise HTTPException(status_code=404)
    db.delete(item)
    db.commit()
    return equipment_workspace(request, db, flash="Equipment deleted.")


@app.get("/builds", response_class=HTMLResponse)
def builds_page(request: Request, db: Session = Depends(get_db)):
    builds = db.scalars(build_query().order_by(Build.name)).unique().all()
    return render(request, "builds.html", "builds", builds=builds)


@app.get("/builds/new", response_class=HTMLResponse)
def build_new(request: Request, db: Session = Depends(get_db)):
    return render(request, "partials/build_form.html", "builds", build=None, values={}, errors={}, selected={}, **build_form_options(db))


@app.get("/builds/{build_id}/edit", response_class=HTMLResponse)
def build_edit(build_id: int, request: Request, db: Session = Depends(get_db)):
    build = db.scalars(build_query().where(Build.id == build_id)).unique().first()
    if not build:
        raise HTTPException(status_code=404)
    selected = {
        "runes": {link.rune_id: link.slot_label for link in build.rune_links},
        "equipment": {link.equipment_id: link.slot_label for link in build.equipment_links},
        "relics": {link.relic_id: link.slot_label for link in build.relic_links},
        "pets": {link.pet_id: link.slot_label for link in build.pet_links},
    }
    return render(request, "partials/build_form.html", "builds", build=build, values={}, errors={}, selected=selected, **build_form_options(db))


async def save_build(request: Request, db: Session, build: Build | None):
    same_origin_write(request)
    form = await request.form()
    raw = {"name": form.get("name"), "purpose": form.get("purpose"), "hero_id": form.get("hero_id"), "notes": form.get("notes")}
    try:
        values = BuildInput.model_validate(raw)
    except ValidationError as exc:
        return render(request, "partials/build_form.html", "builds", status_code=422, build=build, values=raw, errors=validation_errors(exc), selected={}, **build_form_options(db))
    if not db.get(Hero, values.hero_id):
        return render(request, "partials/build_form.html", "builds", status_code=422, build=build, values=raw, errors={"hero_id": "Select an existing hero."}, selected={}, **build_form_options(db))
    duplicate = db.scalar(select(Build).where(Build.name == values.name, Build.id != (build.id if build else 0)))
    if duplicate:
        return render(request, "partials/build_form.html", "builds", status_code=422, build=build, values=raw, errors={"name": "A build with this name already exists."}, selected={}, **build_form_options(db))
    selection_specs = (("rune", Rune, BuildRune, "rune_id"), ("equipment", Equipment, BuildEquipment, "equipment_id"), ("relic", Relic, BuildRelic, "relic_id"), ("pet", Pet, BuildPet, "pet_id"))
    selected: dict[str, dict[int, str | None]] = {}
    links: dict[str, list] = {}
    for prefix, model, link_model, id_field in selection_specs:
        ids = []
        for raw_id in form.getlist(f"{prefix}_ids"):
            try:
                ids.append(int(raw_id))
            except ValueError:
                continue
        existing = set(db.scalars(select(model.id).where(model.id.in_(ids))).all()) if ids else set()
        if existing != set(ids):
            return render(request, "partials/build_form.html", "builds", status_code=422, build=build, values=raw, errors={"associations": f"One or more selected {prefix} records no longer exist."}, selected=selected, **build_form_options(db))
        slots = {item_id: (form.get(f"{prefix}_slot_{item_id}") or None) for item_id in ids}
        selected[f"{prefix}s" if prefix != "equipment" else "equipment"] = slots
        links[prefix] = [link_model(**{id_field: item_id}, slot_label=slots[item_id]) for item_id in ids]
    if build is None:
        build = Build()
        db.add(build)
    build.name, build.purpose, build.hero_id, build.notes = values.name, values.purpose, values.hero_id, values.notes
    build.rune_links = links["rune"]
    build.equipment_links = links["equipment"]
    build.relic_links = links["relic"]
    build.pet_links = links["pet"]
    db.commit()
    return build_workspace(request, db, flash="Build saved.")


@app.post("/builds", response_class=HTMLResponse)
async def build_create(request: Request, db: Session = Depends(get_db)):
    return await save_build(request, db, None)


@app.put("/builds/{build_id}", response_class=HTMLResponse)
async def build_update(build_id: int, request: Request, db: Session = Depends(get_db)):
    build = db.scalars(build_query().where(Build.id == build_id)).unique().first()
    if not build:
        raise HTTPException(status_code=404)
    return await save_build(request, db, build)


@app.delete("/builds/{build_id}", response_class=HTMLResponse)
def build_delete(build_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    build = db.get(Build, build_id)
    if not build:
        raise HTTPException(status_code=404)
    db.delete(build)
    db.commit()
    return build_workspace(request, db, flash="Build deleted.")


@app.get("/relics", response_class=HTMLResponse)
def relics_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "simple_inventory.html", "relics", title="Relics", items=db.scalars(select(Relic).order_by(Relic.name)).all())


@app.get("/pets", response_class=HTMLResponse)
def pets_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "simple_inventory.html", "pets", title="Pets", items=db.scalars(select(Pet).order_by(Pet.name)).all())


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db)):
    profile = db.scalar(select(AccountProfile).order_by(AccountProfile.id).limit(1))
    return render(request, "settings.html", "settings", database_label=settings.safe_database_label, host=settings.host, port=settings.port, profile=profile)


@app.post("/settings/export-snapshot", response_class=HTMLResponse)
def export_snapshot_ui(request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    try:
        changed = write_snapshot(db, DEFAULT_SNAPSHOT_PATH)
    except SnapshotValidationError as exc:
        return render(request, "partials/snapshot_status.html", "settings", status_code=422, error=str(exc), snapshot_path="shared/account_snapshot.json")
    return render(request, "partials/snapshot_status.html", "settings", changed=changed, error=None, snapshot_path="shared/account_snapshot.json")
