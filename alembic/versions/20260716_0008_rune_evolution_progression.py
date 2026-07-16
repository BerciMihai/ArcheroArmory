"""Make rune evolution stage the canonical progression model.

Revision ID: 20260716_0008
Revises: 20260716_0007
"""

from collections.abc import Sequence
import json
import re

from alembic import op
import sqlalchemy as sa


revision: str = "20260716_0008"
down_revision: str | None = "20260716_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


STAGES = (
    (1, "normal", "Normal", "Normal", 0, "fine"),
    (2, "fine", "Fine", "Fine", 0, "rare"),
    (3, "rare", "Rare", "Rare", 0, "epic"),
    (4, "epic", "Epic", "Epic", 0, "epic-plus-1"),
    (5, "epic-plus-1", "Epic +1", "Epic", 1, "epic-plus-2"),
    (6, "epic-plus-2", "Epic +2", "Epic", 2, "legendary"),
    (7, "legendary", "Legendary", "Legendary", 0, "legendary-plus-1"),
    (8, "legendary-plus-1", "Legendary +1", "Legendary", 1, "legendary-plus-2"),
    (9, "legendary-plus-2", "Legendary +2", "Legendary", 2, "legendary-plus-3"),
    (10, "legendary-plus-3", "Legendary +3", "Legendary", 3, "mythic"),
    (11, "mythic", "Mythic", "Mythic", 0, None),
)


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def requirements(stage_key: str, next_stage_key: str | None) -> str | None:
    if next_stage_key is None:
        return None
    return json.dumps(
        {
            "fodder": {"match": "exact_duplicate", "quantity": 2, "stage_key": stage_key},
            "result_stage_key": next_stage_key,
        },
        sort_keys=True,
    )


def legacy_display_name(rarity: str, enhancement_level: int) -> str:
    normalized = re.sub(r"\s+", " ", rarity.strip())
    if enhancement_level:
        if re.search(r"\+\d+$", normalized):
            raise RuntimeError(f"Ambiguous legacy rune progression: {rarity} +{enhancement_level}")
        normalized = f"{normalized} +{enhancement_level}"
    return normalized


def upgrade() -> None:
    with op.batch_alter_table("account_rune_slot_configurations") as batch:
        batch.add_column(sa.Column("unlock_requirements_json", sa.Text(), nullable=True))
    op.create_table(
        "rune_evolution_stages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("evolution_level", sa.Integer(), nullable=False),
        sa.Column("stage_key", sa.String(80), nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("rarity_family", sa.String(50), nullable=False),
        sa.Column("plus_rank", sa.Integer(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("upgrade_cost_json", sa.Text(), nullable=True),
        sa.Column("upgrade_requirements_json", sa.Text(), nullable=True),
        sa.Column("source_revision", sa.String(100), nullable=False),
        sa.Column("verification_status", sa.String(30), nullable=False),
        *timestamps(),
        sa.CheckConstraint("evolution_level > 0", name="ck_rune_evolution_stages_level_positive"),
        sa.CheckConstraint(
            "plus_rank IS NULL OR plus_rank >= 0",
            name="ck_rune_evolution_stages_plus_rank_nonnegative",
        ),
        sa.UniqueConstraint("evolution_level", name="uq_rune_evolution_stages_level"),
        sa.UniqueConstraint("stage_key", name="uq_rune_evolution_stages_key"),
        sa.UniqueConstraint("sort_order", name="uq_rune_evolution_stages_sort_order"),
    )
    for column in ("evolution_level", "stage_key", "rarity_family", "sort_order"):
        op.create_index(f"ix_rune_evolution_stages_{column}", "rune_evolution_stages", [column])

    stage_table = sa.table(
        "rune_evolution_stages",
        sa.column("evolution_level", sa.Integer()),
        sa.column("stage_key", sa.String()),
        sa.column("display_name", sa.String()),
        sa.column("rarity_family", sa.String()),
        sa.column("plus_rank", sa.Integer()),
        sa.column("sort_order", sa.Integer()),
        sa.column("upgrade_cost_json", sa.Text()),
        sa.column("upgrade_requirements_json", sa.Text()),
        sa.column("source_revision", sa.String()),
        sa.column("verification_status", sa.String()),
    )
    op.bulk_insert(
        stage_table,
        [
            {
                "evolution_level": level,
                "stage_key": key,
                "display_name": display,
                "rarity_family": family,
                "plus_rank": plus,
                "sort_order": level,
                "upgrade_cost_json": None,
                "upgrade_requirements_json": requirements(key, next_key),
                "source_revision": "1848",
                "verification_status": "single_source",
            }
            for level, key, display, family, plus, next_key in STAGES
        ],
    )

    with op.batch_alter_table("rune_tiers") as batch:
        batch.add_column(sa.Column("evolution_stage_id", sa.Integer(), nullable=True))
    with op.batch_alter_table("account_runes") as batch:
        batch.add_column(sa.Column("evolution_stage_id", sa.Integer(), nullable=True))

    connection = op.get_bind()
    stage_ids = {
        row.display_name.casefold(): row.id
        for row in connection.execute(sa.text("SELECT id, display_name FROM rune_evolution_stages"))
    }
    for row in connection.execute(sa.text("SELECT id, rarity FROM rune_tiers")):
        stage_id = stage_ids.get(re.sub(r"\s+", " ", row.rarity.strip()).casefold())
        if stage_id is None:
            raise RuntimeError(f"Cannot map RuneTier {row.id} rarity {row.rarity!r} to Rune Workshop progression")
        connection.execute(
            sa.text("UPDATE rune_tiers SET evolution_stage_id=:stage_id WHERE id=:id"),
            {"stage_id": stage_id, "id": row.id},
        )
    for row in connection.execute(
        sa.text("SELECT id, rarity, enhancement_level FROM account_runes")
    ):
        display_name = legacy_display_name(row.rarity, row.enhancement_level)
        stage_id = stage_ids.get(display_name.casefold())
        if stage_id is None:
            raise RuntimeError(
                f"Cannot map AccountRune {row.id}: rarity={row.rarity!r}, enhancement_level={row.enhancement_level}"
            )
        connection.execute(
            sa.text("UPDATE account_runes SET evolution_stage_id=:stage_id WHERE id=:id"),
            {"stage_id": stage_id, "id": row.id},
        )

    with op.batch_alter_table("rune_tiers") as batch:
        batch.alter_column("evolution_stage_id", existing_type=sa.Integer(), nullable=False)
        batch.drop_constraint("uq_rune_tiers_definition_rarity", type_="unique")
        batch.create_unique_constraint(
            "uq_rune_tiers_definition_evolution_stage",
            ["rune_definition_id", "evolution_stage_id"],
        )
        batch.create_foreign_key(
            "fk_rune_tiers_evolution_stage_id",
            "rune_evolution_stages",
            ["evolution_stage_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_index("ix_rune_tiers_evolution_stage_id", ["evolution_stage_id"])
    with op.batch_alter_table("account_runes") as batch:
        batch.alter_column("evolution_stage_id", existing_type=sa.Integer(), nullable=False)
        batch.drop_constraint("uq_account_runes_identity", type_="unique")
        batch.create_unique_constraint(
            "uq_account_runes_evolution_identity",
            ["account_id", "rune_definition_id", "evolution_stage_id"],
        )
        batch.create_foreign_key(
            "fk_account_runes_evolution_stage_id",
            "rune_evolution_stages",
            ["evolution_stage_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_index("ix_account_runes_evolution_stage_id", ["evolution_stage_id"])


def downgrade() -> None:
    with op.batch_alter_table("account_runes") as batch:
        batch.drop_index("ix_account_runes_evolution_stage_id")
        batch.drop_constraint("fk_account_runes_evolution_stage_id", type_="foreignkey")
        batch.drop_constraint("uq_account_runes_evolution_identity", type_="unique")
        batch.create_unique_constraint(
            "uq_account_runes_identity",
            ["account_id", "rune_definition_id", "rarity", "enhancement_level"],
        )
        batch.drop_column("evolution_stage_id")
    with op.batch_alter_table("rune_tiers") as batch:
        batch.drop_index("ix_rune_tiers_evolution_stage_id")
        batch.drop_constraint("fk_rune_tiers_evolution_stage_id", type_="foreignkey")
        batch.drop_constraint("uq_rune_tiers_definition_evolution_stage", type_="unique")
        batch.create_unique_constraint(
            "uq_rune_tiers_definition_rarity",
            ["rune_definition_id", "rarity"],
        )
        batch.drop_column("evolution_stage_id")
    for column in ("sort_order", "rarity_family", "stage_key", "evolution_level"):
        op.drop_index(f"ix_rune_evolution_stages_{column}", table_name="rune_evolution_stages")
    op.drop_table("rune_evolution_stages")
    with op.batch_alter_table("account_rune_slot_configurations") as batch:
        batch.drop_column("unlock_requirements_json")
