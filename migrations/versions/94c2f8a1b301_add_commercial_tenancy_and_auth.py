"""add_commercial_tenancy_and_auth

Revision ID: 94c2f8a1b301
Revises: 51711e20c666
Create Date: 2026-12-26 19:15:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from ayah.persistence.models import (
    UserAccountRecord,
    UserSessionRecord,
    AuditLogRecord,
    CommercialAccessRequestRecord,
    CreativeStylePresetRecord,
)

revision: str = "94c2f8a1b301"
down_revision: Union[str, None] = "51711e20c666"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for model_cls in (
        UserAccountRecord,
        UserSessionRecord,
        AuditLogRecord,
        CommercialAccessRequestRecord,
        CreativeStylePresetRecord,
    ):
        model_cls.__table__.create(bind=bind, checkfirst=True)

    for tbl in ("projects", "production_runs"):
        cols = {c["name"] for c in insp.get_columns(tbl)}
        if "owner_user_id" not in cols:
            op.add_column(tbl, sa.Column("owner_user_id", sa.String(36), nullable=True))
            op.create_index(f"ix_{tbl}_owner_user_id", tbl, ["owner_user_id"])
        if "tenant_id" not in cols:
            op.add_column(
                tbl,
                sa.Column("tenant_id", sa.String(64), nullable=False, server_default="tenant_owner"),
            )
            op.create_index(f"ix_{tbl}_tenant_id", tbl, ["tenant_id"])


def downgrade() -> None:
    bind = op.get_bind()
    for tbl in ("production_runs", "projects"):
        op.drop_index(f"ix_{tbl}_tenant_id", table_name=tbl)
        op.drop_index(f"ix_{tbl}_owner_user_id", table_name=tbl)
        op.drop_column(tbl, "tenant_id")
        op.drop_column(tbl, "owner_user_id")
    for model_cls in (
        CreativeStylePresetRecord,
        CommercialAccessRequestRecord,
        AuditLogRecord,
        UserSessionRecord,
        UserAccountRecord,
    ):
        model_cls.__table__.drop(bind=bind, checkfirst=True)
