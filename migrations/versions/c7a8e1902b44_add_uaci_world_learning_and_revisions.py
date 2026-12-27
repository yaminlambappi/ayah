"""Add UACI persistent world, learning, acts, versions, and whole-film reviews.

Revision ID: c7a8e1902b44
Revises: 94c2f8a1b301
Create Date: 2026-12-26 23:05:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "c7a8e1902b44"
down_revision = "94c2f8a1b301"
branch_labels = None
depends_on = None


def _col_exists(insp: sa.Inspector, table: str, col: str) -> bool:
    return any(c["name"] == col for c in insp.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = set(insp.get_table_names())

    for col_name, col_def in [
        ("universe_id", sa.Column("universe_id", sa.String(36), nullable=True)),
        ("episode_number", sa.Column("episode_number", sa.Integer(), nullable=True)),
        ("cycle_stage", sa.Column("cycle_stage", sa.String(32), server_default="understand", nullable=False)),
        ("current_version", sa.Column("current_version", sa.Integer(), server_default="1", nullable=False)),
        ("autonomous_authorized", sa.Column("autonomous_authorized", sa.Boolean(), server_default=sa.text("0"), nullable=False)),
        ("background_worker_status", sa.Column("background_worker_status", sa.String(32), server_default="idle", nullable=False)),
        ("source_document_path", sa.Column("source_document_path", sa.String(512), nullable=True)),
    ]:
        if not _col_exists(insp, "production_runs", col_name):
            op.add_column("production_runs", col_def)

    for col_name, col_def in [
        ("act_index", sa.Column("act_index", sa.Integer(), server_default="1", nullable=False)),
        ("locked", sa.Column("locked", sa.Boolean(), server_default=sa.text("0"), nullable=False)),
        ("importance_tier", sa.Column("importance_tier", sa.String(32), server_default="standard", nullable=False)),
        ("character_ids_json", sa.Column("character_ids_json", sa.JSON(), nullable=True)),
        ("location_id", sa.Column("location_id", sa.String(64), nullable=True)),
        ("defect_history_json", sa.Column("defect_history_json", sa.JSON(), nullable=True)),
    ]:
        if not _col_exists(insp, "shots", col_name):
            op.add_column("shots", col_def)

    from ayah.persistence.database import Base
    import ayah.persistence.models  # noqa: F401

    for tbl_name in [
        "cinematic_universes",
        "world_entities",
        "world_chronology_states",
        "creative_treatments",
        "production_acts",
        "production_versions",
        "asset_locks",
        "complete_film_reviews",
        "creative_learning_memories",
    ]:
        if tbl_name not in existing and tbl_name in Base.metadata.tables:
            Base.metadata.tables[tbl_name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    pass
