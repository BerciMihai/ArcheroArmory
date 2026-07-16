"""Add Rune Workshop transitions and stage-aware catalog details.

Revision ID: 20260716_0009
Revises: 20260716_0008
"""

from collections.abc import Sequence
import re

from alembic import op
import sqlalchemy as sa


revision: str = "20260716_0009"
down_revision: str | None = "20260716_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _stage_name(value: str) -> str:
    return re.sub(r"\s*\+\s*", " +", re.sub(r"\s+", " ", value.strip())).casefold()


def upgrade() -> None:
    op.create_table(
        "rune_evolution_transitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("from_stage_id", sa.Integer(), sa.ForeignKey("rune_evolution_stages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_stage_id", sa.Integer(), sa.ForeignKey("rune_evolution_stages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("required_copy_count", sa.Integer(), nullable=True),
        sa.Column("required_materials_json", sa.Text(), nullable=True),
        sa.Column("gold_cost", sa.Integer(), nullable=True),
        sa.Column("other_costs_json", sa.Text(), nullable=True),
        sa.Column("requirements_text", sa.Text(), nullable=True),
        sa.Column("source_section", sa.String(160), nullable=False),
        sa.Column("source_revision", sa.String(100), nullable=False),
        sa.Column("verification_status", sa.String(30), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("required_copy_count IS NULL OR required_copy_count >= 0", name="ck_rune_evolution_transitions_copy_count"),
        sa.CheckConstraint("gold_cost IS NULL OR gold_cost >= 0", name="ck_rune_evolution_transitions_gold_cost"),
        sa.UniqueConstraint("from_stage_id", "to_stage_id", name="uq_rune_evolution_transitions_pair"),
    )
    op.create_index("ix_rune_evolution_transitions_from_stage_id", "rune_evolution_transitions", ["from_stage_id"])
    op.create_index("ix_rune_evolution_transitions_to_stage_id", "rune_evolution_transitions", ["to_stage_id"])

    with op.batch_alter_table("rune_tiers") as batch:
        batch.add_column(sa.Column("source_effect_text", sa.Text(), nullable=True))
        batch.add_column(sa.Column("source_section", sa.String(200), nullable=True))
        batch.add_column(sa.Column("source_cell_id", sa.String(240), nullable=True))
        batch.add_column(sa.Column("source_revision", sa.String(100), nullable=True))
        batch.add_column(sa.Column("verification_status", sa.String(30), server_default="single_source", nullable=False))
        batch.add_column(sa.Column("parsing_confidence", sa.String(20), server_default="medium", nullable=False))
        batch.add_column(sa.Column("effect_semantics", sa.String(30), server_default="ambiguous", nullable=False))
        batch.create_index("ix_rune_tiers_source_cell_id", ["source_cell_id"])

    with op.batch_alter_table("rune_base_stats") as batch:
        batch.add_column(sa.Column("evolution_stage_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("stat_key", sa.String(100), nullable=True))
        batch.add_column(sa.Column("display_name", sa.String(100), nullable=True))
        batch.add_column(sa.Column("source_value_text", sa.String(120), nullable=True))
        batch.add_column(sa.Column("source_section", sa.String(200), nullable=True))
        batch.add_column(sa.Column("source_revision", sa.String(100), nullable=True))
        batch.add_column(sa.Column("verification_status", sa.String(30), server_default="single_source", nullable=False))

    connection = op.get_bind()
    stages = {
        _stage_name(row.display_name): (row.id, row.evolution_level)
        for row in connection.execute(sa.text("SELECT id, evolution_level, display_name FROM rune_evolution_stages"))
    }
    ordered = sorted(stages.values(), key=lambda value: value[1])
    for (from_id, from_level), (to_id, to_level) in zip(ordered[:-1], ordered[1:], strict=True):
        if to_level != from_level + 1:
            raise RuntimeError("Rune Workshop stages are not consecutive")
        connection.execute(
            sa.text("""INSERT INTO rune_evolution_transitions
                (from_stage_id,to_stage_id,required_copy_count,requirements_text,source_section,source_revision,verification_status)
                VALUES (:from_id,:to_id,2,:text,'Rune Workshop','1848','single_source')"""),
            {"from_id": from_id, "to_id": to_id, "text": "2 exact duplicate runes at the current evolution stage"},
        )

    for row in connection.execute(sa.text("SELECT id, category, rarity, stat_name, value, unit FROM rune_base_stats")):
        stage = stages.get(_stage_name(row.rarity))
        if stage is None:
            raise RuntimeError(f"Cannot map RuneBaseStat {row.id} rarity {row.rarity!r}")
        stat_key = re.sub(r"[^a-z0-9]+", "-", row.stat_name.casefold()).strip("-")
        source_value = f"{row.value:g}{row.unit or ''}"
        connection.execute(
            sa.text("""UPDATE rune_base_stats SET evolution_stage_id=:stage_id, stat_key=:stat_key,
                display_name=:display_name, source_value_text=:source_value, source_section='Rune Base Stats',
                source_revision='1848' WHERE id=:id"""),
            {"stage_id": stage[0], "stat_key": stat_key, "display_name": row.stat_name, "source_value": source_value, "id": row.id},
        )

    source_records = {
        row.rune_tier_id: row
        for row in connection.execute(sa.text("""SELECT rune_tier_id, source_effect_text, source_rarity,
            source_revision, external_id, normalized_payload_json FROM catalog_source_records
            WHERE entity_type='rune_tier' AND rune_tier_id IS NOT NULL ORDER BY id"""))
    }
    for row in connection.execute(sa.text("SELECT id, effect_text, rarity FROM rune_tiers")):
        source = source_records.get(row.id)
        text = (source.source_effect_text if source else None) or row.effect_text
        lowered = (text or "").casefold()
        if "initial ability" in lowered or lowered.startswith("unlocks "):
            semantics = "unlock_delta"
        elif any(word in lowered for word in (" increases ", " increase ", "additional", " stronger", " more ")):
            semantics = "upgrade_delta"
        elif row.rarity in ("Fine", "Rare") and text:
            semantics = "absolute_state"
        else:
            semantics = "ambiguous"
        connection.execute(
            sa.text("""UPDATE rune_tiers SET source_effect_text=:source_text, source_section=:section,
                source_cell_id=:cell_id, source_revision=:revision, effect_semantics=:semantics
                WHERE id=:id"""),
            {
                "source_text": text,
                "section": "Rune ability tables",
                "cell_id": source.external_id if source else None,
                "revision": (source.source_revision if source else None) or "1848",
                "semantics": semantics,
                "id": row.id,
            },
        )

    with op.batch_alter_table("rune_base_stats") as batch:
        batch.alter_column("evolution_stage_id", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("stat_key", existing_type=sa.String(100), nullable=False)
        batch.alter_column("display_name", existing_type=sa.String(100), nullable=False)
        batch.drop_constraint("uq_rune_base_stats_identity", type_="unique")
        batch.create_unique_constraint("uq_rune_base_stats_stage_identity", ["category", "evolution_stage_id", "stat_key"])
        batch.create_foreign_key("fk_rune_base_stats_evolution_stage_id", "rune_evolution_stages", ["evolution_stage_id"], ["id"], ondelete="RESTRICT")
        batch.create_index("ix_rune_base_stats_evolution_stage_id", ["evolution_stage_id"])


def downgrade() -> None:
    with op.batch_alter_table("rune_base_stats") as batch:
        batch.drop_index("ix_rune_base_stats_evolution_stage_id")
        batch.drop_constraint("fk_rune_base_stats_evolution_stage_id", type_="foreignkey")
        batch.drop_constraint("uq_rune_base_stats_stage_identity", type_="unique")
        batch.create_unique_constraint("uq_rune_base_stats_identity", ["category", "rarity", "stat_name"])
        for name in ("verification_status", "source_revision", "source_section", "source_value_text", "display_name", "stat_key", "evolution_stage_id"):
            batch.drop_column(name)
    with op.batch_alter_table("rune_tiers") as batch:
        batch.drop_index("ix_rune_tiers_source_cell_id")
        for name in ("effect_semantics", "parsing_confidence", "verification_status", "source_revision", "source_cell_id", "source_section", "source_effect_text"):
            batch.drop_column(name)
    op.drop_index("ix_rune_evolution_transitions_to_stage_id", table_name="rune_evolution_transitions")
    op.drop_index("ix_rune_evolution_transitions_from_stage_id", table_name="rune_evolution_transitions")
    op.drop_table("rune_evolution_transitions")
