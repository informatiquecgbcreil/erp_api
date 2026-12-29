"""Financements : chaque versement avec sa date, et le mot au financeur.

Une table neuve et une colonne vide. Le total déjà reçu n'est pas touché, et
aucune date n'est inventée pour lui. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "d8e3a6b1f4c7"
down_revision = "c7d2f5a9e1b6"
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("subvention"):
        return
    if "mot_financeur" not in {c["name"] for c in insp.get_columns("subvention")}:
        op.add_column("subvention", sa.Column("mot_financeur", sa.Text(), nullable=True))
    if not insp.has_table("subvention_versement"):
        op.create_table(
            "subvention_versement",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("subvention_id", sa.Integer(), sa.ForeignKey("subvention.id", ondelete="CASCADE"), nullable=False),
            sa.Column("recu_le", sa.Date(), nullable=False),
            sa.Column("montant", sa.Float(), nullable=False),
            sa.Column("deja_compte", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_subvention_versement_subvention_id", "subvention_versement", ["subvention_id"])


def downgrade():
    insp = sa.inspect(op.get_bind())
    if insp.has_table("subvention_versement"):
        op.drop_table("subvention_versement")
    if insp.has_table("subvention") and "mot_financeur" in {c["name"] for c in insp.get_columns("subvention")}:
        with op.batch_alter_table("subvention") as lot:
            lot.drop_column("mot_financeur")
