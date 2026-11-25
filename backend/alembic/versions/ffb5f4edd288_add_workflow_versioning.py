
"""add workflow versioning

Revision ID: ffb5f4edd288
Revises: a4d23fc61101
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "ffb5f4edd288"
down_revision: Union[str, Sequence[str], None] = "a4d23fc61101"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workflow_versions",
        sa.Column("workflow_id", sa.UUID(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("graph_snapshot", sa.JSON(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workflow_id",
            "version_number",
            name="uq_workflow_version_number",
        ),
    )

    op.create_index(
        "ix_workflow_versions_workflow_id",
        "workflow_versions",
        ["workflow_id"],
    )

    op.add_column(
        "workflow_executions",
        sa.Column("workflow_version_id", sa.UUID(), nullable=True),
    )

    op.create_index(
        "ix_workflow_executions_workflow_version_id",
        "workflow_executions",
        ["workflow_version_id"],
    )

    op.add_column(
        "workflows",
        sa.Column("published_version", sa.Integer(), nullable=True),
    )

    # Backfill one legacy version for every existing workflow.
    op.execute(
        """
        INSERT INTO workflow_versions (
            id,
            workflow_id,
            version_number,
            graph_snapshot,
            created_at,
            updated_at
        )
        SELECT
            gen_random_uuid(),
            w.id,
            1,
            json_build_object(
                'nodes',
                COALESCE(
                    (
                        SELECT json_agg(
                            json_build_object(
                                'id', n.id,
                                'node_type', n.node_type,
                                'name', n.name,
                                'config', n.config
                            )
                            ORDER BY n.created_at, n.id
                        )
                        FROM workflow_nodes n
                        WHERE n.workflow_id = w.id
                    ),
                    '[]'::json
                ),
                'edges',
                COALESCE(
                    (
                        SELECT json_agg(
                            json_build_object(
                                'id', e.id,
                                'source_node_id', e.source_node_id,
                                'target_node_id', e.target_node_id,
                                'branch', e.branch
                            )
                            ORDER BY e.created_at, e.id
                        )
                        FROM workflow_edges e
                        WHERE e.workflow_id = w.id
                    ),
                    '[]'::json
                )
            ),
            now(),
            now()
        
        FROM workflows w
        """
    )

    op.execute(
        """
        UPDATE workflows
        SET published_version = 1
        """
    )

    op.execute(
        """
        UPDATE workflow_executions e
        SET workflow_version_id = v.id
        FROM workflow_versions v
        WHERE v.workflow_id = e.workflow_id
          AND v.version_number = 1
        """
    )

    op.alter_column(
        "workflow_executions",
        "workflow_version_id",
        existing_type=sa.UUID(),
        nullable=False,
    )

    op.create_foreign_key(
        "fk_workflow_executions_workflow_version_id",
        "workflow_executions",
        "workflow_versions",
        ["workflow_version_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_workflow_executions_workflow_version_id",
        "workflow_executions",
        type_="foreignkey",
    )

    op.drop_index(
        "ix_workflow_executions_workflow_version_id",
        table_name="workflow_executions",
    )

    op.drop_column(
        "workflow_executions",
        "workflow_version_id",
    )

    op.drop_column("workflows", "published_version")

    op.drop_index(
        "ix_workflow_versions_workflow_id",
        table_name="workflow_versions",
    )

    op.drop_table("workflow_versions")
