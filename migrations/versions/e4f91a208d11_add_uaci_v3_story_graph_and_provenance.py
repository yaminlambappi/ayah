"""Add UACI V3 story graph, visual identity records, blind evaluation, and media provenance.

Revision ID: e4f91a208d11
Revises: c7a8e1902b44
Create Date: 2026-12-27 06:00:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "e4f91a208d11"
down_revision = "c7a8e1902b44"
branch_labels = None
depends_on = None


def _col_exists(insp: sa.Inspector, table: str, col: str) -> bool:
    return any(c["name"] == col for c in insp.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = set(insp.get_table_names())

    if "production_runs" in existing:
        if not _col_exists(insp, "production_runs", "media_provenance"):
            op.add_column(
                "production_runs",
                sa.Column("media_provenance", sa.String(48), server_default="OFFLINE_FIXTURE", nullable=False),
            )
        if not _col_exists(insp, "production_runs", "provenance_report_json"):
            op.add_column(
                "production_runs",
                sa.Column("provenance_report_json", sa.JSON(), nullable=True),
            )

    if "complete_film_reviews" in existing:
        if not _col_exists(insp, "complete_film_reviews", "blind_evaluation_json"):
            op.add_column(
                "complete_film_reviews",
                sa.Column("blind_evaluation_json", sa.JSON(), nullable=True),
            )

    from ayah.persistence.database import Base
    import ayah.persistence.models  # noqa: F401

    for tbl_name in ("story_graph_events", "entity_visual_identities"):
        if tbl_name not in existing and tbl_name in Base.metadata.tables:
            Base.metadata.tables[tbl_name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    pass
