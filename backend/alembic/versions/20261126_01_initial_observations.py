"""Create source, document, variable, and observation tables.

Revision ID: 20261126_01
Revises:
Create Date: 2026-11-26
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261126_01"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "data_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("code", name="uq_data_sources_code"),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "data_source_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("data_sources.id"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=True),
        sa.Column("document_status", sa.String(length=30), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_documents_sha256", "documents", ["sha256"])
    op.create_table(
        "ingestion_batches",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "data_source_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("data_sources.id"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id"),
            nullable=False,
        ),
        sa.Column("mechanism", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
    )
    op.create_table(
        "variables",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("physical_dimension", sa.String(length=50), nullable=False),
        sa.Column("canonical_unit", sa.String(length=30), nullable=False),
        sa.UniqueConstraint("code", name="uq_variables_code"),
    )
    op.create_table(
        "variable_aliases",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "data_source_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("data_sources.id"),
            nullable=False,
        ),
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("period_kind", sa.String(length=30), nullable=False),
        sa.Column(
            "variable_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("variables.id"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=30), nullable=False),
    )
    op.create_index(
        "ix_variable_aliases_source_name",
        "variable_aliases",
        ["data_source_id", "source_name"],
    )
    op.create_table(
        "observations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("identity_key", sa.String(length=64), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "previous_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("observations.id"),
            nullable=True,
        ),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column(
            "data_source_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("data_sources.id"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id"),
            nullable=False,
        ),
        sa.Column(
            "ingestion_batch_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("ingestion_batches.id"),
            nullable=False,
        ),
        sa.Column(
            "variable_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("variables.id"),
            nullable=True,
        ),
        sa.Column(
            "variable_alias_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("variable_aliases.id"),
            nullable=True,
        ),
        sa.Column("source_site_code", sa.String(length=100), nullable=True),
        sa.Column("source_site_name", sa.Text(), nullable=True),
        sa.Column("source_context", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_variable_name", sa.Text(), nullable=False),
        sa.Column("period_kind", sa.String(length=30), nullable=False),
        sa.Column("period_label", sa.String(length=100), nullable=True),
        sa.Column("observation_date", sa.Date(), nullable=True),
        sa.Column("value", sa.Numeric(precision=20, scale=8), nullable=True),
        sa.Column("raw_value", sa.Text(), nullable=True),
        sa.Column("value_status", sa.String(length=30), nullable=False),
        sa.Column("normalization_status", sa.String(length=30), nullable=False),
        sa.Column("raw_unit", sa.String(length=30), nullable=True),
        sa.Column("canonical_unit", sa.String(length=30), nullable=True),
        sa.Column("source_location", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "identity_key",
            "version_number",
            name="uq_observations_identity_version",
        ),
    )
    op.create_index(
        "uq_observations_current_identity",
        "observations",
        ["identity_key"],
        unique=True,
        postgresql_where=sa.text("is_current = true"),
    )
    op.create_index(
        "ix_observations_public_query",
        "observations",
        ["normalization_status", "period_kind", "observation_date"],
    )
    op.create_index(
        "ix_observations_source_site_date",
        "observations",
        ["data_source_id", "source_site_code", "observation_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_observations_source_site_date", table_name="observations")
    op.drop_index("ix_observations_public_query", table_name="observations")
    op.drop_index("uq_observations_current_identity", table_name="observations")
    op.drop_table("observations")
    op.drop_index("ix_variable_aliases_source_name", table_name="variable_aliases")
    op.drop_table("variable_aliases")
    op.drop_table("variables")
    op.drop_table("ingestion_batches")
    op.drop_index("ix_documents_sha256", table_name="documents")
    op.drop_table("documents")
    op.drop_table("data_sources")
