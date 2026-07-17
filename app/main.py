from pathlib import Path
from datetime import UTC, datetime
import json
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.builds.context import DEFAULT_BUILD_CONTEXT_PATH, write_build_context
from app.catalog.adapters import AdapterConfigurationError, load_registered_source
from app.catalog.service import resolve_conflict, synchronize_catalog
from app.catalog.icons import inspect_image, runtime_icon_path
from app.catalog.progression import progression_rows
from app.catalog_sources import CatalogValidationError
from app.config import settings
from app.database import get_db
from app.models import (
    AccountProfile,
    AccountRune,
    AccountRuneEnchantment,
    AccountRuneSlotConfig,
    Build,
    BuildEquipment,
    BuildPet,
    BuildRelic,
    BuildRune,
    CatalogConflict,
    CatalogSource,
    CatalogSourceRecord,
    Equipment,
    Hero,
    ImportCandidate,
    ImportSession,
    Pet,
    Relic,
    RuneBaseStat,
    RuneDefinition,
    RuneEnchantment,
    RuneEvolutionStage,
    RuneTier,
    CATALOG_CONFLICT_RESOLUTIONS,
    CATALOG_VERIFICATION_STATUSES,
    RUNE_CATEGORIES,
    ENCHANTMENT_INVENTORY_STATUSES,
    ENCHANTMENT_VERIFICATION_SOURCES,
)
from app.snapshot import DEFAULT_SNAPSHOT_PATH, SnapshotValidationError, write_snapshot
from app.validation import AccountRuneInput, BuildInput, EquipmentInput, HeroInput, ImportCandidateReviewInput, RuneDefinitionInput


BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
app = FastAPI(title=settings.app_name, version="2.0.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

NAVIGATION = [
    ("dashboard", "Dashboard", "bi-speedometer2", "/"),
    ("heroes", "Heroes", "bi-person-badge", "/heroes"),
    ("equipment", "Equipment", "bi-shield-shaded", "/equipment"),
    ("catalog", "Rune Catalog", "bi-journal-richtext", "/rune-catalog"),
    ("catalog_sources", "Catalog Sources", "bi-database-gear", "/catalog-sources"),
    ("catalog_conflicts", "Catalog Conflicts", "bi-exclamation-diamond", "/catalog-conflicts"),
    ("runes", "My Runes", "bi-gem", "/runes"),
    ("rune_enchantments", "Rune Enchantments", "bi-magic", "/rune-enchantments"),
    ("relics", "Relics", "bi-trophy", "/relics"),
    ("pets", "Pets", "bi-stars", "/pets"),
    ("builds", "Builds", "bi-tools", "/builds"),
    ("upgrade_planner", "Upgrade Planner", "bi-arrow-up-circle", "/rune-upgrade-planner"),
    ("imports", "Import Review", "bi-inboxes", "/imports"),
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
        joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.rune_definition),
        joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.evolution_stage),
        joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
        joinedload(Build.equipment_links).joinedload(BuildEquipment.equipment),
        joinedload(Build.relic_links).joinedload(BuildRelic.relic),
        joinedload(Build.pet_links).joinedload(BuildPet.pet),
        joinedload(Build.unknown_rune_slots),
    )


def hero_workspace(request: Request, db: Session, **values):
    heroes = db.scalars(select(Hero).order_by(Hero.active.desc(), Hero.name)).all()
    return render(request, "partials/heroes_workspace.html", "heroes", heroes=heroes, **values)


def rune_workspace(request: Request, db: Session, **values):
    runes = db.scalars(
        select(AccountRune)
        .options(joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.tiers), joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.icon_metadata), joinedload(AccountRune.evolution_stage), joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment))
        .join(AccountRune.rune_definition)
        .join(AccountRune.evolution_stage)
        .order_by(RuneEvolutionStage.evolution_level.desc(), RuneDefinition.canonical_name)
    ).unique().all()
    stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
    return render(
        request,
        "partials/runes_workspace.html",
        "runes",
        runes=runes,
        stages=stages,
        categories=RUNE_CATEGORIES,
        summary=rune_summary(db, runes),
        **values,
    )


def rune_summary(db: Session, runes: list[AccountRune]) -> dict:
    category_counts = {
        category: sum(rune.rune_definition.category == category for rune in runes)
        for category in RUNE_CATEGORIES
    }
    stage_counts = {
        stage: sum(rune.evolution_stage.display_name == stage for rune in runes)
        for stage in sorted({rune.evolution_stage.display_name for rune in runes})
    }
    family_counts = {
        family: sum(rune.evolution_stage.rarity_family == family for rune in runes)
        for family in sorted({rune.evolution_stage.rarity_family for rune in runes})
    }
    return {
        "owned": len(runes),
        "catalog": db.scalar(select(func.count(RuneDefinition.id))) or 0,
        "category_counts": category_counts,
        "stage_counts": stage_counts,
        "family_counts": family_counts,
        "equipped": sum(rune.equipped for rune in runes),
        "highest_evolution_level": max((rune.evolution_stage.evolution_level for rune in runes), default=0),
        "above_epic": sum(rune.evolution_stage.evolution_level > 4 for rune in runes),
        "legendary_or_higher": sum(rune.evolution_stage.evolution_level >= 7 for rune in runes),
    }


def equipment_workspace(request: Request, db: Session, **values):
    items = db.scalars(select(Equipment).order_by(Equipment.slot, Equipment.name)).all()
    return render(request, "partials/equipment_workspace.html", "equipment", items=items, **values)


def build_workspace(request: Request, db: Session, **values):
    builds = db.scalars(build_query().order_by(Build.name)).unique().all()
    return render(
        request,
        "partials/builds_workspace.html",
        "builds",
        builds=builds,
        **build_form_options(db),
        **values,
    )


def build_form_options(db: Session) -> dict:
    profile = current_account(db)
    slot_configurations = {
        item.category: item
        for item in (
            db.scalars(
                select(AccountRuneSlotConfig).where(AccountRuneSlotConfig.account_id == profile.id)
            ).all()
            if profile
            else []
        )
    }
    return {
        "heroes": db.scalars(select(Hero).order_by(Hero.name)).all(),
        "runes": db.scalars(select(AccountRune).options(joinedload(AccountRune.rune_definition), joinedload(AccountRune.evolution_stage)).join(AccountRune.rune_definition).join(AccountRune.evolution_stage).order_by(RuneDefinition.category, RuneDefinition.canonical_name, RuneEvolutionStage.evolution_level)).all(),
        "equipment": db.scalars(select(Equipment).order_by(Equipment.slot, Equipment.name)).all(),
        "relics": db.scalars(select(Relic).order_by(Relic.name)).all(),
        "pets": db.scalars(select(Pet).order_by(Pet.name)).all(),
        "slot_configurations": slot_configurations,
        "categories": RUNE_CATEGORIES,
    }


def current_account(db: Session) -> AccountProfile | None:
    return db.scalar(select(AccountProfile).order_by(AccountProfile.id).limit(1))


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    metrics = {
        "runes": db.scalar(select(func.coalesce(func.sum(AccountRune.quantity), 0))) or 0,
        "verified_runes": db.scalar(select(func.count(AccountRune.id)).where(AccountRune.verified.is_(True))) or 0,
        "equipped_runes": db.scalar(select(func.count(AccountRune.id)).where(AccountRune.equipped.is_(True))) or 0,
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
    runes = db.scalars(
        select(AccountRune)
        .options(joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.tiers), joinedload(AccountRune.evolution_stage), joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment))
        .join(AccountRune.rune_definition)
        .join(AccountRune.evolution_stage)
        .order_by(RuneEvolutionStage.evolution_level.desc(), RuneDefinition.canonical_name)
    ).unique().all()
    stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
    return render(
        request,
        "runes.html",
        "runes",
        runes=runes,
        stages=stages,
        categories=RUNE_CATEGORIES,
        summary=rune_summary(db, runes),
    )


@app.get("/runes/list", response_class=HTMLResponse)
def rune_list(request: Request, category: str = "", q: str = "", evolution_stage: str = "", equipped: str = "", verified: str = "", sort: str = "evolution", db: Session = Depends(get_db)):
    statement = (
        select(AccountRune)
        .options(joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.tiers), joinedload(AccountRune.evolution_stage), joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment))
        .join(AccountRune.rune_definition)
        .join(AccountRune.evolution_stage)
    )
    if category in RUNE_CATEGORIES:
        statement = statement.where(RuneDefinition.category == category)
    if q.strip():
        statement = statement.where(or_(RuneDefinition.canonical_name.ilike(f"%{q.strip()}%"), AccountRune.notes.ilike(f"%{q.strip()}%")))
    if evolution_stage.isdigit():
        statement = statement.where(AccountRune.evolution_stage_id == int(evolution_stage))
    if equipped == "yes":
        statement = statement.where(AccountRune.equipped.is_(True))
    if verified == "yes":
        statement = statement.where(AccountRune.verified.is_(True))
    elif verified == "no":
        statement = statement.where(AccountRune.verified.is_(False))
    order = {"category": (RuneDefinition.category, RuneDefinition.canonical_name), "evolution": (RuneEvolutionStage.evolution_level.desc(), RuneDefinition.canonical_name), "name": (RuneDefinition.canonical_name,)}.get(sort, (RuneEvolutionStage.evolution_level.desc(), RuneDefinition.canonical_name))
    items = db.scalars(statement.order_by(*order)).unique().all()
    return render(request, "partials/rune_results.html", "runes", runes=items)


@app.post("/runes/export-build-context", response_class=HTMLResponse)
def export_build_context_ui(request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    changed = write_build_context(db, DEFAULT_BUILD_CONTEXT_PATH)
    return render(
        request,
        "partials/build_context_status.html",
        "runes",
        changed=changed,
        output_path="shared/build_context.json",
    )


@app.get("/runes/{rune_id}/edit", response_class=HTMLResponse)
def rune_edit(rune_id: int, request: Request, db: Session = Depends(get_db)):
    rune = db.scalar(select(AccountRune).options(joinedload(AccountRune.rune_definition), joinedload(AccountRune.evolution_stage)).where(AccountRune.id == rune_id))
    if not rune:
        raise HTTPException(status_code=404)
    stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
    return render(request, "partials/rune_form.html", "runes", rune=rune, stages=stages, values={}, errors={})


async def save_rune(request: Request, db: Session, rune: AccountRune):
    same_origin_write(request)
    form = await request.form()
    raw = {key: form.get(key) for key in ("rune_definition_id", "evolution_stage_id", "quantity", "equipped_slot", "notes")}
    raw.update(equipped=form.get("equipped") == "on", verified=form.get("verified") == "on")
    try:
        values = AccountRuneInput.model_validate(raw)
    except ValidationError as exc:
        stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
        return render(request, "partials/rune_form.html", "runes", status_code=422, rune=rune, stages=stages, values=raw, errors=validation_errors(exc))
    stage = db.get(RuneEvolutionStage, values.evolution_stage_id)
    if not stage:
        raise HTTPException(status_code=422, detail="Unknown evolution stage")
    duplicate = db.scalar(select(AccountRune).where(AccountRune.account_id == rune.account_id, AccountRune.rune_definition_id == values.rune_definition_id, AccountRune.evolution_stage_id == values.evolution_stage_id, AccountRune.id != rune.id))
    if duplicate:
        stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
        return render(request, "partials/rune_form.html", "runes", status_code=422, rune=rune, stages=stages, values=raw, errors={"evolution_stage_id": "This inventory entry already exists at the selected evolution stage."})
    for key, value in values.model_dump().items():
        setattr(rune, key, value)
    rune.rarity = stage.rarity_family
    rune.enhancement_level = stage.plus_rank or 0
    db.commit()
    return rune_workspace(request, db, flash="Inventory rune saved.")


@app.put("/runes/{rune_id}", response_class=HTMLResponse)
async def rune_update(rune_id: int, request: Request, db: Session = Depends(get_db)):
    rune = db.get(AccountRune, rune_id)
    if not rune:
        raise HTTPException(status_code=404)
    return await save_rune(request, db, rune)


@app.delete("/runes/{rune_id}", response_class=HTMLResponse)
def rune_delete(rune_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    rune = db.get(AccountRune, rune_id)
    if not rune:
        raise HTTPException(status_code=404)
    db.delete(rune)
    db.commit()
    return rune_workspace(request, db, flash="Inventory rune deleted. The catalog definition was preserved.")


def enchantment_review(request: Request, db: Session, rune_id: int, *, status_code: int = 200, **values):
    rune = db.scalar(
        select(AccountRune)
        .options(
            joinedload(AccountRune.rune_definition),
            joinedload(AccountRune.evolution_stage),
            joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
        )
        .where(AccountRune.id == rune_id)
    )
    if rune is None:
        raise HTTPException(status_code=404)
    compatible = db.scalars(
        select(RuneEnchantment)
        .where(
            or_(
                RuneEnchantment.rune_definition_id == rune.rune_definition_id,
                and_(
                    RuneEnchantment.rune_definition_id.is_(None),
                    RuneEnchantment.category == rune.rune_definition.category,
                ),
            )
        )
        .order_by(RuneEnchantment.tier_label, RuneEnchantment.source_cell_id)
    ).all()
    values.setdefault("form_errors", {})
    values.setdefault("form_values", {})
    return render(
        request,
        "partials/rune_enchantment_review.html",
        "rune_enchantments",
        status_code=status_code,
        rune=rune,
        compatible=compatible,
        inventory_statuses=ENCHANTMENT_INVENTORY_STATUSES,
        verification_sources=ENCHANTMENT_VERIFICATION_SOURCES,
        **values,
    )


@app.get("/rune-enchantments", response_class=HTMLResponse)
def rune_enchantment_inventory(
    request: Request,
    status: str = "",
    category: str = "",
    equipped: str = "",
    used: str = "",
    db: Session = Depends(get_db),
):
    statement = (
        select(AccountRune)
        .options(
            joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.icon_metadata),
            joinedload(AccountRune.evolution_stage),
            joinedload(AccountRune.enchantment_links),
            joinedload(AccountRune.build_links),
        )
        .join(AccountRune.rune_definition)
        .join(AccountRune.evolution_stage)
    )
    if status in ENCHANTMENT_INVENTORY_STATUSES:
        statement = statement.where(AccountRune.enchantment_inventory_status == status)
    if category in RUNE_CATEGORIES:
        statement = statement.where(RuneDefinition.category == category)
    if equipped == "yes":
        statement = statement.where(AccountRune.equipped.is_(True))
    if used == "yes":
        statement = statement.where(AccountRune.build_links.any())
    runes = db.scalars(
        statement.order_by(RuneDefinition.category, RuneEvolutionStage.evolution_level.desc(), RuneDefinition.canonical_name)
    ).unique().all()
    all_runes = db.scalars(select(AccountRune).options(joinedload(AccountRune.enchantment_links))).unique().all()
    reviewed = sum(item.enchantment_inventory_status in {"complete", "confirmed_none"} for item in all_runes)
    not_applicable = sum(item.enchantment_inventory_status == "not_applicable" for item in all_runes)
    enchantable_total = len(all_runes) - not_applicable
    confirmed = sum(
        link.active and link.verified for item in all_runes for link in item.enchantment_links
    )
    unknown = sum(item.enchantment_inventory_status == "unknown" for item in all_runes)
    return render(
        request,
        "rune_enchantment_inventory.html",
        "rune_enchantments",
        runes=runes,
        categories=RUNE_CATEGORIES,
        inventory_statuses=ENCHANTMENT_INVENTORY_STATUSES,
        reviewed=reviewed,
        total=enchantable_total,
        confirmed=confirmed,
        unknown=unknown,
        status_counts={
            value: sum(item.enchantment_inventory_status == value for item in all_runes)
            for value in ENCHANTMENT_INVENTORY_STATUSES
        },
        filters={"status": status, "category": category, "equipped": equipped, "used": used},
    )


@app.get("/runes/{rune_id}/enchantments", response_class=HTMLResponse)
def rune_enchantment_review(rune_id: int, request: Request, db: Session = Depends(get_db)):
    rune = db.scalar(
        select(AccountRune)
        .options(
            joinedload(AccountRune.rune_definition),
            joinedload(AccountRune.evolution_stage),
            joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
        )
        .where(AccountRune.id == rune_id)
    )
    if rune is None:
        raise HTTPException(status_code=404)
    compatible = db.scalars(
        select(RuneEnchantment)
        .where(
            or_(
                RuneEnchantment.rune_definition_id == rune.rune_definition_id,
                and_(
                    RuneEnchantment.rune_definition_id.is_(None),
                    RuneEnchantment.category == rune.rune_definition.category,
                ),
            )
        )
        .order_by(RuneEnchantment.tier_label, RuneEnchantment.source_cell_id)
    ).all()
    return render(
        request,
        "rune_enchantment_review_page.html",
        "rune_enchantments",
        rune=rune,
        compatible=compatible,
        inventory_statuses=ENCHANTMENT_INVENTORY_STATUSES,
        verification_sources=ENCHANTMENT_VERIFICATION_SOURCES,
        form_errors={},
        form_values={},
    )


@app.post("/runes/{rune_id}/enchantments/status", response_class=HTMLResponse)
async def rune_enchantment_status(rune_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    rune = db.get(AccountRune, rune_id)
    if rune is None:
        raise HTTPException(status_code=404)
    form = await request.form()
    status = str(form.get("inventory_status", ""))
    if status not in ENCHANTMENT_INVENTORY_STATUSES:
        return enchantment_review(request, db, rune_id, status_code=422, form_error="Choose a valid inventory status.")
    if status in {"confirmed_none", "not_applicable"} and any(link.active for link in rune.enchantment_links):
        return enchantment_review(
            request, db, rune_id, status_code=422,
            form_error="Deactivate or remove active enchantments before marking confirmed none.",
        )
    if status == "not_applicable" and db.scalar(
        select(func.count(RuneEnchantment.id)).where(
            or_(
                RuneEnchantment.rune_definition_id == rune.rune_definition_id,
                and_(
                    RuneEnchantment.rune_definition_id.is_(None),
                    RuneEnchantment.category == rune.rune_definition.category,
                ),
            )
        )
    ):
        return enchantment_review(
            request,
            db,
            rune_id,
            status_code=422,
            form_error="Not applicable is allowed only when the catalog has no compatible enchantments.",
        )
    rune.enchantment_inventory_status = status
    db.commit()
    return enchantment_review(request, db, rune_id, flash="Inventory status saved.")


def _enchantment_form_values(form) -> tuple[dict, dict[str, str]]:
    errors: dict[str, str] = {}
    try:
        enchantment_id = int(str(form.get("rune_enchantment_id", "")))
    except ValueError:
        enchantment_id = 0
        errors["rune_enchantment_id"] = "Select a compatible enchantment."
    raw_slot = str(form.get("slot_index", "")).strip()
    try:
        slot_index = int(raw_slot) if raw_slot else None
        if slot_index is not None and slot_index < 1:
            raise ValueError
    except ValueError:
        slot_index = None
        errors["slot_index"] = "Slot index must be a positive number."
    source = str(form.get("verification_source", ""))
    if source not in ENCHANTMENT_VERIFICATION_SOURCES:
        errors["verification_source"] = "Choose a valid verification source."
    capture_reference = str(form.get("source_capture_reference", "")).strip() or None
    if capture_reference and (len(capture_reference) > 160 or any(token in capture_reference for token in ("/", "\\", ":\\"))):
        errors["source_capture_reference"] = "Use a short opaque reference, not a local file path."
    raw_observed = str(form.get("observed_at", "")).strip()
    try:
        observed_at = datetime.fromisoformat(raw_observed) if raw_observed else None
    except ValueError:
        observed_at = None
        errors["observed_at"] = "Use a valid date and time."
    return {
        "rune_enchantment_id": enchantment_id,
        "slot_index": slot_index,
        "active": form.get("active") == "on",
        "verified": form.get("verified") == "on",
        "verification_source": source,
        "notes": str(form.get("notes", "")).strip() or None,
        "source_capture_reference": capture_reference,
        "observed_at": observed_at,
        "reviewer_notes": str(form.get("reviewer_notes", "")).strip() or None,
    }, errors


@app.post("/runes/{rune_id}/enchantments", response_class=HTMLResponse)
async def rune_enchantment_create(rune_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    rune = db.get(AccountRune, rune_id)
    if rune is None:
        raise HTTPException(status_code=404)
    values, errors = _enchantment_form_values(await request.form())
    enchantment = db.get(RuneEnchantment, values["rune_enchantment_id"]) if values["rune_enchantment_id"] else None
    if enchantment is None or not (
        enchantment.rune_definition_id == rune.rune_definition_id
        or (
            enchantment.rune_definition_id is None
            and enchantment.category == rune.rune_definition.category
        )
    ):
        errors["rune_enchantment_id"] = "The selected enchantment does not belong to this rune."
    if enchantment and db.scalar(select(AccountRuneEnchantment.id).where(AccountRuneEnchantment.account_rune_id == rune_id, AccountRuneEnchantment.rune_enchantment_id == enchantment.id)):
        errors["rune_enchantment_id"] = "This enchantment has already been recorded."
    if errors:
        return enchantment_review(request, db, rune_id, status_code=422, form_errors=errors, form_values=values)
    db.add(AccountRuneEnchantment(account_rune_id=rune_id, observed_effect_text=enchantment.effect_text, **values))
    if rune.enchantment_inventory_status == "unknown":
        rune.enchantment_inventory_status = "partially_recorded"
    db.commit()
    return enchantment_review(request, db, rune_id, flash="Owned enchantment recorded.")


@app.put("/runes/{rune_id}/enchantments/{link_id}", response_class=HTMLResponse)
async def rune_enchantment_update(rune_id: int, link_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    link = db.scalar(select(AccountRuneEnchantment).where(AccountRuneEnchantment.id == link_id, AccountRuneEnchantment.account_rune_id == rune_id))
    if link is None:
        raise HTTPException(status_code=404)
    values, errors = _enchantment_form_values(await request.form())
    enchantment = db.get(RuneEnchantment, values["rune_enchantment_id"]) if values["rune_enchantment_id"] else None
    rune = db.get(AccountRune, rune_id)
    if enchantment is None or not (
        enchantment.rune_definition_id == rune.rune_definition_id
        or (
            enchantment.rune_definition_id is None
            and enchantment.category == rune.rune_definition.category
        )
    ):
        errors["rune_enchantment_id"] = "The selected enchantment does not belong to this rune."
    duplicate = db.scalar(select(AccountRuneEnchantment.id).where(AccountRuneEnchantment.account_rune_id == rune_id, AccountRuneEnchantment.rune_enchantment_id == values["rune_enchantment_id"], AccountRuneEnchantment.id != link_id))
    if duplicate:
        errors["rune_enchantment_id"] = "This enchantment has already been recorded."
    if errors:
        return enchantment_review(request, db, rune_id, status_code=422, form_errors=errors, form_values=values)
    for name, value in values.items():
        setattr(link, name, value)
    link.observed_effect_text = enchantment.effect_text
    db.commit()
    return enchantment_review(request, db, rune_id, flash="Owned enchantment updated.")


@app.delete("/runes/{rune_id}/enchantments/{link_id}", response_class=HTMLResponse)
def rune_enchantment_delete(rune_id: int, link_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    link = db.scalar(select(AccountRuneEnchantment).where(AccountRuneEnchantment.id == link_id, AccountRuneEnchantment.account_rune_id == rune_id))
    if link is None:
        raise HTTPException(status_code=404)
    db.delete(link)
    db.commit()
    return enchantment_review(request, db, rune_id, flash="Owned enchantment removed.")


def catalog_query(category: str, q: str, rarity: str, active: str, verification: str = "", source: str = ""):
    statement = select(RuneDefinition).options(
        joinedload(RuneDefinition.tiers),
        joinedload(RuneDefinition.tiers).joinedload(RuneTier.evolution_stage),
        joinedload(RuneDefinition.aliases),
        joinedload(RuneDefinition.enchantments),
        joinedload(RuneDefinition.icon_metadata),
        joinedload(RuneDefinition.source_records).joinedload(CatalogSourceRecord.catalog_source),
        joinedload(RuneDefinition.conflicts),
    )
    if rarity:
        statement = statement.join(RuneDefinition.tiers).where(RuneTier.rarity == rarity)
    if category in RUNE_CATEGORIES:
        statement = statement.where(RuneDefinition.category == category)
    if q.strip():
        statement = statement.where(or_(RuneDefinition.canonical_name.ilike(f"%{q.strip()}%"), RuneDefinition.concise_description.ilike(f"%{q.strip()}%")))
    if active == "yes":
        statement = statement.where(RuneDefinition.active.is_(True))
    elif active == "no":
        statement = statement.where(RuneDefinition.active.is_(False))
    if verification in CATALOG_VERIFICATION_STATUSES:
        statement = statement.where(RuneDefinition.verification_status == verification)
    if source:
        statement = statement.join(RuneDefinition.source_records).join(CatalogSourceRecord.catalog_source).where(CatalogSource.slug == source)
    return statement.order_by(RuneDefinition.category, RuneDefinition.canonical_name)


@app.get("/rune-catalog", response_class=HTMLResponse)
def catalog_page(request: Request, category: str = "", q: str = "", rarity: str = "", active: str = "", verification: str = "", source: str = "", effects: str = "show", view: str = "cards", db: Session = Depends(get_db)):
    definitions = db.scalars(catalog_query(category, q, rarity, active, verification, source)).unique().all()
    rarities = db.scalars(select(RuneTier.rarity).distinct().order_by(RuneTier.rarity)).all()
    sources = db.scalars(select(CatalogSource).order_by(CatalogSource.priority, CatalogSource.name)).all()
    return render(request, "catalog.html", "catalog", definitions=definitions, categories=RUNE_CATEGORIES, rarities=rarities, verification_statuses=CATALOG_VERIFICATION_STATUSES, sources=sources, show_effects=effects != "hide", view=view if view in {"compact", "cards", "table"} else "cards", catalog_admin=settings.catalog_admin_enabled)


@app.get("/rune-catalog/list", response_class=HTMLResponse)
def catalog_list(request: Request, category: str = "", q: str = "", rarity: str = "", active: str = "", verification: str = "", source: str = "", effects: str = "show", view: str = "cards", db: Session = Depends(get_db)):
    definitions = db.scalars(catalog_query(category, q, rarity, active, verification, source)).unique().all()
    return render(request, "partials/catalog_results.html", "catalog", definitions=definitions, show_effects=effects != "hide", view=view if view in {"compact", "cards", "table"} else "cards", catalog_admin=settings.catalog_admin_enabled)


@app.get("/rune-catalog/{definition_id}", response_class=HTMLResponse)
def catalog_detail(definition_id: int, request: Request, db: Session = Depends(get_db)):
    definition = db.scalar(
        select(RuneDefinition)
        .options(
            joinedload(RuneDefinition.tiers).joinedload(RuneTier.source_records),
            joinedload(RuneDefinition.tiers).joinedload(RuneTier.evolution_stage),
            joinedload(RuneDefinition.aliases),
            joinedload(RuneDefinition.enchantments),
            joinedload(RuneDefinition.icon_metadata),
            joinedload(RuneDefinition.source_records).joinedload(CatalogSourceRecord.catalog_source),
            joinedload(RuneDefinition.conflicts),
        )
        .where(RuneDefinition.id == definition_id)
    )
    if not definition:
        raise HTTPException(status_code=404)
    base_stats = db.scalars(
        select(RuneBaseStat)
        .where(RuneBaseStat.category == definition.category)
        .options(joinedload(RuneBaseStat.evolution_stage))
        .join(RuneBaseStat.evolution_stage)
        .order_by(RuneEvolutionStage.evolution_level, RuneBaseStat.stat_key)
    ).all()
    owned = db.scalar(
        select(AccountRune).options(
            joinedload(AccountRune.evolution_stage),
            joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
        )
        .where(AccountRune.rune_definition_id == definition.id)
        .order_by(AccountRune.id).limit(1)
    )
    category_enchantments = db.scalars(
        select(RuneEnchantment)
        .where(RuneEnchantment.category == definition.category, RuneEnchantment.rune_definition_id.is_(None))
        .order_by(RuneEnchantment.tier_label)
    ).all()
    return render(
        request,
        "catalog_detail.html",
        "catalog",
        definition=definition,
        base_stats=base_stats,
        category_enchantments=category_enchantments,
        owned=owned,
        progression=progression_rows(db, definition, owned),
    )


PLACEHOLDER_ICON = b'''<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128" role="img" aria-label="Rune icon unavailable"><rect width="128" height="128" rx="18" fill="#202633"/><path d="M64 20 98 47 85 93 43 93 30 47Z" fill="none" stroke="#7e8aa2" stroke-width="7"/><circle cx="64" cy="62" r="12" fill="#7e8aa2"/></svg>'''


@app.get("/catalog/runes/{slug}/icon")
def catalog_rune_icon(slug: str, db: Session = Depends(get_db)):
    if not db.scalar(select(RuneDefinition.id).where(RuneDefinition.slug == slug)):
        raise HTTPException(status_code=404)
    path = runtime_icon_path(slug)
    headers = {"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"}
    if path is None:
        return Response(PLACEHOLDER_ICON, media_type="image/svg+xml", headers=headers)
    mime, _, _, _ = inspect_image(path)
    return FileResponse(path, media_type=mime, headers=headers)


@app.get("/rune-upgrade-planner", response_class=HTMLResponse)
def rune_upgrade_planner(request: Request, db: Session = Depends(get_db)):
    runes = db.scalars(
        select(AccountRune)
        .options(
            joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.tiers),
            joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.icon_metadata),
            joinedload(AccountRune.evolution_stage),
        )
        .join(AccountRune.rune_definition).join(AccountRune.evolution_stage)
        .order_by(RuneEvolutionStage.evolution_level.desc(), RuneDefinition.canonical_name)
    ).unique().all()
    usage = dict(db.execute(select(BuildRune.account_rune_id, func.count(BuildRune.build_id)).group_by(BuildRune.account_rune_id)).all())
    rows = []
    for rune in runes:
        timeline = progression_rows(db, rune.rune_definition, rune)
        index = rune.evolution_stage.evolution_level - 1
        current = timeline[index]
        following = timeline[index + 1] if index + 1 < len(timeline) else None
        current_stats = {item["stat_key"]: item for item in current["base_stats"]}
        gains = [] if following is None else [
            {**item, "delta": item["value"] - current_stats.get(item["stat_key"], {"value": 0})["value"]}
            for item in following["base_stats"]
        ]
        rows.append({"rune": rune, "current": current, "next": following, "stat_gains": gains, "build_usage": usage.get(rune.id, 0)})
    return render(request, "upgrade_planner.html", "upgrade_planner", rows=rows)


@app.get("/rune-catalog/{definition_id}/add", response_class=HTMLResponse)
def catalog_add_form(definition_id: int, request: Request, db: Session = Depends(get_db)):
    definition = db.scalar(select(RuneDefinition).options(joinedload(RuneDefinition.tiers)).where(RuneDefinition.id == definition_id))
    if not definition:
        raise HTTPException(status_code=404)
    stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
    return render(request, "partials/catalog_add_form.html", "catalog", definition=definition, stages=stages, values={"quantity": 1}, errors={})


@app.post("/rune-catalog/{definition_id}/add", response_class=HTMLResponse)
async def catalog_add_inventory(definition_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    definition = db.scalar(select(RuneDefinition).options(joinedload(RuneDefinition.tiers)).where(RuneDefinition.id == definition_id))
    if not definition:
        raise HTTPException(status_code=404)
    account = current_account(db)
    if not account:
        return render(request, "partials/catalog_add_form.html", "catalog", status_code=422, definition=definition, values={}, errors={"account": "Create a local account profile before adding inventory."})
    form = await request.form()
    raw = {key: form.get(key) for key in ("evolution_stage_id", "quantity", "equipped_slot", "notes")}
    raw.update(rune_definition_id=definition_id, equipped=form.get("equipped") == "on", verified=False)
    try:
        values = AccountRuneInput.model_validate(raw)
    except ValidationError as exc:
        stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
        return render(request, "partials/catalog_add_form.html", "catalog", status_code=422, definition=definition, stages=stages, values=raw, errors=validation_errors(exc))
    stage = db.get(RuneEvolutionStage, values.evolution_stage_id)
    if not stage:
        raise HTTPException(status_code=422, detail="Unknown evolution stage")
    existing = db.scalar(select(AccountRune).where(AccountRune.account_id == account.id, AccountRune.rune_definition_id == definition_id, AccountRune.evolution_stage_id == values.evolution_stage_id))
    if existing:
        stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
        return render(request, "partials/catalog_add_form.html", "catalog", status_code=422, definition=definition, stages=stages, values=raw, errors={"evolution_stage_id": "This rune and evolution stage already exist in your inventory."})
    db.add(AccountRune(account_id=account.id, rarity=stage.rarity_family, enhancement_level=stage.plus_rank or 0, **values.model_dump()))
    db.commit()
    stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
    return render(request, "partials/catalog_add_form.html", "catalog", definition=definition, stages=stages, values={}, errors={}, success="Added to My Runes.")


@app.get("/rune-catalog/{definition_id}/edit", response_class=HTMLResponse)
def catalog_edit_form(definition_id: int, request: Request, db: Session = Depends(get_db)):
    if not settings.catalog_admin_enabled:
        raise HTTPException(status_code=403, detail="Catalog administration is disabled.")
    definition = db.scalar(select(RuneDefinition).options(joinedload(RuneDefinition.tiers)).where(RuneDefinition.id == definition_id))
    if not definition:
        raise HTTPException(status_code=404)
    return render(request, "partials/catalog_edit_form.html", "catalog", definition=definition, values={}, errors={}, categories=RUNE_CATEGORIES, verification_statuses=CATALOG_VERIFICATION_STATUSES)


@app.put("/rune-catalog/{definition_id}", response_class=HTMLResponse)
async def catalog_edit(definition_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    if not settings.catalog_admin_enabled:
        raise HTTPException(status_code=403, detail="Catalog administration is disabled.")
    definition = db.scalar(select(RuneDefinition).options(joinedload(RuneDefinition.tiers)).where(RuneDefinition.id == definition_id))
    if not definition:
        raise HTTPException(status_code=404)
    form = await request.form()
    raw = {key: form.get(key) for key in ("canonical_name", "slug", "category", "concise_description", "icon_key", "introduced_in_version", "deprecated_in_version", "verification_status")}
    raw["active"] = form.get("active") == "on"
    try:
        values = RuneDefinitionInput.model_validate(raw)
    except ValidationError as exc:
        return render(request, "partials/catalog_edit_form.html", "catalog", status_code=422, definition=definition, values=raw, errors=validation_errors(exc), categories=RUNE_CATEGORIES, verification_statuses=CATALOG_VERIFICATION_STATUSES)
    conflict = db.scalar(select(RuneDefinition).where(or_(RuneDefinition.slug == values.slug, (RuneDefinition.category == values.category) & (RuneDefinition.canonical_name == values.canonical_name)), RuneDefinition.id != definition.id))
    if conflict:
        return render(request, "partials/catalog_edit_form.html", "catalog", status_code=422, definition=definition, values=raw, errors={"slug": "Slug or category/name already exists."}, categories=RUNE_CATEGORIES, verification_statuses=CATALOG_VERIFICATION_STATUSES)
    for key, value in values.model_dump().items():
        setattr(definition, key, value)
    structured_errors: dict[str, str] = {}
    for tier in definition.tiers:
        tier.effect_text = form.get(f"tier_effect_{tier.id}") or None
        structured = form.get(f"tier_structured_{tier.id}") or None
        if structured:
            try:
                tier.structured_effect_json = json.dumps(json.loads(structured), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            except json.JSONDecodeError:
                structured_errors[f"tier_{tier.id}"] = f"{tier.rarity} structured effect must be valid JSON."
        else:
            tier.structured_effect_json = None
    if structured_errors:
        db.rollback()
        return render(request, "partials/catalog_edit_form.html", "catalog", status_code=422, definition=definition, values=raw, errors=structured_errors, categories=RUNE_CATEGORIES, verification_statuses=CATALOG_VERIFICATION_STATUSES)
    db.commit()
    return render(request, "partials/catalog_edit_form.html", "catalog", definition=definition, values={}, errors={}, categories=RUNE_CATEGORIES, verification_statuses=CATALOG_VERIFICATION_STATUSES, success="Catalog definition updated.")


def source_rows(db: Session):
    sources = db.scalars(select(CatalogSource).order_by(CatalogSource.priority, CatalogSource.name)).all()
    rows = []
    for source in sources:
        record_count = db.scalar(
            select(func.count(CatalogSourceRecord.id)).where(CatalogSourceRecord.catalog_source_id == source.id)
        ) or 0
        conflict_count = db.scalar(
            select(func.count(CatalogConflict.id))
            .join(CatalogConflict.incoming_source_record)
            .where(CatalogSourceRecord.catalog_source_id == source.id, CatalogConflict.status == "open")
        ) or 0
        rows.append({"source": source, "record_count": record_count, "conflict_count": conflict_count})
    return rows


@app.get("/catalog-sources", response_class=HTMLResponse)
def catalog_sources_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "catalog_sources.html", "catalog_sources", rows=source_rows(db), report=None)


@app.post("/catalog-sources/{source_id}/sync", response_class=HTMLResponse)
async def catalog_source_sync(source_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    source = db.get(CatalogSource, source_id)
    if not source:
        raise HTTPException(status_code=404)
    form = await request.form()
    mode = form.get("mode")
    if mode not in ("dry-run", "apply"):
        raise HTTPException(status_code=422, detail="Choose dry-run or apply explicitly.")
    if not source.enabled:
        return render(request, "partials/catalog_sources_workspace.html", "catalog_sources", status_code=422, rows=source_rows(db), report=None, error="This source is disabled.")
    try:
        payload = load_registered_source(source)
        report = synchronize_catalog(db, payload, dry_run=mode != "apply")
    except (AdapterConfigurationError, CatalogValidationError) as exc:
        return render(request, "partials/catalog_sources_workspace.html", "catalog_sources", status_code=422, rows=source_rows(db), report=None, error=str(exc))
    return render(request, "partials/catalog_sources_workspace.html", "catalog_sources", rows=source_rows(db), report=report, mode=mode, source_name=source.name)


@app.post("/catalog-sources/{source_id}/enabled", response_class=HTMLResponse)
async def catalog_source_enabled(source_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    source = db.get(CatalogSource, source_id)
    if not source:
        raise HTTPException(status_code=404)
    form = await request.form()
    requested = form.get("enabled")
    if requested not in ("true", "false"):
        raise HTTPException(status_code=422, detail="enabled must be true or false")
    source.enabled = requested == "true"
    db.commit()
    return render(request, "partials/catalog_sources_workspace.html", "catalog_sources", rows=source_rows(db), report=None, flash=f"{source.name} {'enabled' if source.enabled else 'disabled'}.")


@app.get("/catalog-import-review", response_class=HTMLResponse)
def catalog_import_review_page(request: Request, db: Session = Depends(get_db)):
    records = db.scalars(
        select(CatalogSourceRecord)
        .options(joinedload(CatalogSourceRecord.catalog_source), joinedload(CatalogSourceRecord.rune_definition))
        .order_by(CatalogSourceRecord.last_seen_at.desc())
        .limit(200)
    ).all()
    conflicts = db.scalars(
        select(CatalogConflict)
        .options(joinedload(CatalogConflict.incoming_source_record).joinedload(CatalogSourceRecord.catalog_source))
        .where(CatalogConflict.status == "open")
        .order_by(CatalogConflict.created_at.desc())
    ).all()
    return render(request, "catalog_import_review.html", "catalog_sources", records=records, conflicts=conflicts)


@app.get("/catalog-conflicts", response_class=HTMLResponse)
def catalog_conflicts_page(request: Request, status: str = "open", db: Session = Depends(get_db)):
    statement = select(CatalogConflict).options(
        joinedload(CatalogConflict.rune_definition),
        joinedload(CatalogConflict.rune_tier),
        joinedload(CatalogConflict.incoming_source_record).joinedload(CatalogSourceRecord.catalog_source),
    )
    if status in ("open", "resolved", "ignored"):
        statement = statement.where(CatalogConflict.status == status)
    conflicts = db.scalars(statement.order_by(CatalogConflict.created_at.desc())).all()
    return render(request, "catalog_conflicts.html", "catalog_conflicts", conflicts=conflicts, selected_status=status, resolutions=CATALOG_CONFLICT_RESOLUTIONS)


@app.post("/catalog-conflicts/{conflict_id}/resolve", response_class=HTMLResponse)
async def catalog_conflict_resolve(conflict_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    conflict = db.scalar(
        select(CatalogConflict)
        .options(joinedload(CatalogConflict.rune_definition), joinedload(CatalogConflict.rune_tier))
        .where(CatalogConflict.id == conflict_id)
    )
    if not conflict:
        raise HTTPException(status_code=404)
    form = await request.form()
    resolution = str(form.get("resolution") or "")
    if resolution not in CATALOG_CONFLICT_RESOLUTIONS:
        raise HTTPException(status_code=422, detail="Invalid conflict resolution.")
    resolve_conflict(db, conflict, resolution)
    remaining = db.scalars(
        select(CatalogConflict)
        .options(
            joinedload(CatalogConflict.rune_definition),
            joinedload(CatalogConflict.rune_tier),
            joinedload(CatalogConflict.incoming_source_record).joinedload(CatalogSourceRecord.catalog_source),
        )
        .where(CatalogConflict.status == "open")
        .order_by(CatalogConflict.created_at.desc())
    ).all()
    return render(request, "partials/catalog_conflict_list.html", "catalog_conflicts", conflicts=remaining, selected_status="open", resolutions=CATALOG_CONFLICT_RESOLUTIONS, flash="Conflict resolved.")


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
    return render(request, "builds.html", "builds", builds=builds, **build_form_options(db))


@app.get("/builds/compare", response_class=HTMLResponse)
def compare_builds(request: Request, left: int | None = None, right: int | None = None, db: Session = Depends(get_db)):
    builds = db.scalars(build_query().order_by(Build.name)).unique().all()
    by_id = {item.id: item for item in builds}
    left_build = by_id.get(left)
    right_build = by_id.get(right)
    comparisons = []
    if left_build and right_build:
        left_runes = {link.account_rune.rune_definition.slug: link.account_rune for link in left_build.rune_links}
        right_runes = {link.account_rune.rune_definition.slug: link.account_rune for link in right_build.rune_links}
        for slug in sorted(set(left_runes) | set(right_runes)):
            left_rune = left_runes.get(slug)
            right_rune = right_runes.get(slug)
            comparisons.append(
                {
                    "slug": slug,
                    "name": (left_rune or right_rune).rune_definition.canonical_name,
                    "left": left_rune,
                    "right": right_rune,
                    "level_difference": (
                        right_rune.evolution_stage.evolution_level - left_rune.evolution_stage.evolution_level
                        if left_rune and right_rune else None
                    ),
                }
            )
    return render(request, "build_compare.html", "builds", builds=builds, left_build=left_build, right_build=right_build, comparisons=comparisons)


@app.get("/builds/new", response_class=HTMLResponse)
def build_new(request: Request, db: Session = Depends(get_db)):
    return render(request, "partials/build_form.html", "builds", build=None, values={}, errors={}, selected={}, **build_form_options(db))


@app.get("/builds/{build_id}/edit", response_class=HTMLResponse)
def build_edit(build_id: int, request: Request, db: Session = Depends(get_db)):
    build = db.scalars(build_query().where(Build.id == build_id)).unique().first()
    if not build:
        raise HTTPException(status_code=404)
    selected = {
        "runes": {link.account_rune_id: link.slot_label for link in build.rune_links},
        "equipment": {link.equipment_id: link.slot_label for link in build.equipment_links},
        "relics": {link.relic_id: link.slot_label for link in build.relic_links},
        "pets": {link.pet_id: link.slot_label for link in build.pet_links},
    }
    return render(request, "partials/build_form.html", "builds", build=build, values={}, errors={}, selected=selected, **build_form_options(db))


async def save_build(request: Request, db: Session, build: Build | None):
    same_origin_write(request)
    form = await request.form()
    raw = {
        "name": form.get("name"),
        "purpose": form.get("purpose"),
        "hero_id": form.get("hero_id"),
        "notes": form.get("notes"),
        "status": form.get("status") or "draft",
        "confidence": form.get("confidence") or None,
    }
    try:
        values = BuildInput.model_validate(raw)
    except ValidationError as exc:
        return render(request, "partials/build_form.html", "builds", status_code=422, build=build, values=raw, errors=validation_errors(exc), selected={}, **build_form_options(db))
    if not db.get(Hero, values.hero_id):
        return render(request, "partials/build_form.html", "builds", status_code=422, build=build, values=raw, errors={"hero_id": "Select an existing hero."}, selected={}, **build_form_options(db))
    duplicate = db.scalar(select(Build).where(Build.name == values.name, Build.id != (build.id if build else 0)))
    if duplicate:
        return render(request, "partials/build_form.html", "builds", status_code=422, build=build, values=raw, errors={"name": "A build with this name already exists."}, selected={}, **build_form_options(db))
    selection_specs = (("rune", AccountRune, BuildRune, "account_rune_id"), ("equipment", Equipment, BuildEquipment, "equipment_id"), ("relic", Relic, BuildRelic, "relic_id"), ("pet", Pet, BuildPet, "pet_id"))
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
    slot_configurations = build_form_options(db)["slot_configurations"]
    rune_ids = set(selected.get("runes", {}))
    rune_categories = {
        rune_id: category
        for rune_id, category in db.execute(
            select(AccountRune.id, RuneDefinition.category)
            .join(RuneDefinition, RuneDefinition.id == AccountRune.rune_definition_id)
            .where(AccountRune.id.in_(rune_ids))
        ).all()
    }
    category_counts = {
        category: sum(item_category == category for item_category in rune_categories.values())
        for category in RUNE_CATEGORIES
    }
    exceeded = [
        f"{category}: {category_counts[category]} selected, {config.unlocked_slots} unlocked"
        for category, config in slot_configurations.items()
        if category_counts[category] > config.unlocked_slots
    ]
    if exceeded:
        return render(
            request,
            "partials/build_form.html",
            "builds",
            status_code=422,
            build=build,
            values=raw,
            errors={"associations": "Rune slot capacity exceeded. " + "; ".join(exceeded)},
            selected=selected,
            **build_form_options(db),
        )
    incomplete = [
        f"{category}: {category_counts[category]} / {config.unlocked_slots}"
        for category, config in slot_configurations.items()
        if category_counts[category] != config.unlocked_slots
    ]
    if values.status == "validated" and incomplete:
        return render(
            request,
            "partials/build_form.html",
            "builds",
            status_code=422,
            build=build,
            values=raw,
            errors={
                "associations": "A validated build must configure every unlocked rune slot. " + "; ".join(incomplete)
            },
            selected=selected,
            **build_form_options(db),
        )
    if build is None:
        build = Build()
        db.add(build)
    build.name = values.name
    build.purpose = values.purpose
    build.hero_id = values.hero_id
    build.notes = values.notes
    build.status = values.status
    build.confidence = values.confidence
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


def import_session_query():
    return select(ImportSession).options(
        joinedload(ImportSession.candidates).joinedload(ImportCandidate.rune_definition),
        joinedload(ImportSession.account),
    )


@app.get("/imports", response_class=HTMLResponse)
def imports_page(request: Request, db: Session = Depends(get_db)):
    sessions = db.scalars(import_session_query().order_by(ImportSession.created_at.desc())).unique().all()
    return render(request, "imports.html", "imports", sessions=sessions)


@app.get("/imports/{session_id}", response_class=HTMLResponse)
def import_review(session_id: int, request: Request, db: Session = Depends(get_db)):
    session = db.scalars(import_session_query().where(ImportSession.id == session_id)).unique().first()
    if not session:
        raise HTTPException(status_code=404)
    definitions = db.scalars(select(RuneDefinition).where(RuneDefinition.active.is_(True)).order_by(RuneDefinition.category, RuneDefinition.canonical_name)).all()
    return render(request, "import_review.html", "imports", session=session, definitions=definitions)


@app.put("/imports/candidates/{candidate_id}", response_class=HTMLResponse)
async def review_candidate(candidate_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    candidate = db.get(ImportCandidate, candidate_id)
    if not candidate:
        raise HTTPException(status_code=404)
    form = await request.form()
    equipped_value = form.get("detected_equipped")
    raw = {
        "rune_definition_id": form.get("rune_definition_id"),
        "detected_rarity": form.get("detected_rarity"),
        "detected_enhancement_level": form.get("detected_enhancement_level"),
        "detected_equipped": True if equipped_value == "yes" else False if equipped_value == "no" else None,
        "status": form.get("status"),
        "reviewer_notes": form.get("reviewer_notes"),
    }
    definitions = db.scalars(select(RuneDefinition).where(RuneDefinition.active.is_(True)).order_by(RuneDefinition.category, RuneDefinition.canonical_name)).all()
    try:
        values = ImportCandidateReviewInput.model_validate(raw)
    except ValidationError as exc:
        return render(request, "partials/import_candidate_form.html", "imports", status_code=422, candidate=candidate, definitions=definitions, values=raw, errors=validation_errors(exc))
    if values.status == "accepted" and (values.rune_definition_id is None or not values.detected_rarity):
        return render(request, "partials/import_candidate_form.html", "imports", status_code=422, candidate=candidate, definitions=definitions, values=raw, errors={"status": "Accepted candidates require a catalog match and rarity."})
    if values.rune_definition_id and not db.get(RuneDefinition, values.rune_definition_id):
        return render(request, "partials/import_candidate_form.html", "imports", status_code=422, candidate=candidate, definitions=definitions, values=raw, errors={"rune_definition_id": "Selected catalog rune no longer exists."})
    for key, value in values.model_dump().items():
        setattr(candidate, key, value)
    db.commit()
    db.refresh(candidate)
    return render(request, "partials/import_candidate_form.html", "imports", candidate=candidate, definitions=definitions, values={}, errors={}, success="Candidate review saved.")


@app.post("/imports/{session_id}/apply", response_class=HTMLResponse)
def apply_import_candidates(session_id: int, request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    session = db.scalars(import_session_query().where(ImportSession.id == session_id)).unique().first()
    if not session:
        raise HTTPException(status_code=404)
    applied = 0
    skipped = 0
    for candidate in session.candidates:
        if candidate.status != "accepted" or not candidate.rune_definition_id or not candidate.detected_rarity:
            skipped += 1
            continue
        level = candidate.detected_enhancement_level or 0
        account_rune = db.scalar(
            select(AccountRune).where(
                AccountRune.account_id == session.account_id,
                AccountRune.rune_definition_id == candidate.rune_definition_id,
                AccountRune.rarity == candidate.detected_rarity,
                AccountRune.enhancement_level == level,
            )
        )
        if account_rune is None:
            account_rune = AccountRune(
                account_id=session.account_id,
                rune_definition_id=candidate.rune_definition_id,
                rarity=candidate.detected_rarity,
                enhancement_level=level,
                quantity=1,
                equipped=bool(candidate.detected_equipped),
                detection_confidence=candidate.confidence,
            )
            db.add(account_rune)
            applied += 1
        else:
            if candidate.detected_equipped is not None:
                account_rune.equipped = candidate.detected_equipped
            if candidate.confidence is not None:
                account_rune.detection_confidence = candidate.confidence
            skipped += 1
    session.status = "accepted"
    session.completed_at = datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    session = db.scalars(import_session_query().where(ImportSession.id == session_id)).unique().first()
    definitions = db.scalars(select(RuneDefinition).where(RuneDefinition.active.is_(True)).order_by(RuneDefinition.category, RuneDefinition.canonical_name)).all()
    return render(request, "partials/import_review_workspace.html", "imports", session=session, definitions=definitions, flash=f"Applied {applied} candidate(s); {skipped} unchanged or skipped.")


@app.get("/relics", response_class=HTMLResponse)
def relics_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "simple_inventory.html", "relics", title="Relics", items=db.scalars(select(Relic).order_by(Relic.name)).all())


@app.get("/pets", response_class=HTMLResponse)
def pets_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "simple_inventory.html", "pets", title="Pets", items=db.scalars(select(Pet).order_by(Pet.name)).all())


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db)):
    profile = db.scalar(select(AccountProfile).order_by(AccountProfile.id).limit(1))
    return render(request, "settings.html", "settings", database_label=settings.safe_database_label, host=settings.host, port=settings.port, profile=profile, catalog_admin=settings.catalog_admin_enabled)


@app.post("/settings/export-snapshot", response_class=HTMLResponse)
def export_snapshot_ui(request: Request, db: Session = Depends(get_db)):
    same_origin_write(request)
    try:
        changed = write_snapshot(db, DEFAULT_SNAPSHOT_PATH)
    except SnapshotValidationError as exc:
        return render(request, "partials/snapshot_status.html", "settings", status_code=422, error=str(exc), snapshot_path="shared/account_snapshot.json")
    return render(request, "partials/snapshot_status.html", "settings", changed=changed, error=None, snapshot_path="shared/account_snapshot.json")
