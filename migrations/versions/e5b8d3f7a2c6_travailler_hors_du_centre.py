"""Travailler hors du centre : portables entrés par le VPN, sessions coupées

Revision ID: e5b8d3f7a2c6
Revises: d4a7c2e9b6f1
Create Date: 2027-01-02

Rien n'est repris : la liste commence vide et se remplit à la première entrée
par le VPN. Aucune session ouverte n'est coupée par la mise à jour.
"""
import sqlalchemy as sa
from alembic import op

revision = "e5b8d3f7a2c6"
down_revision = "d4a7c2e9b6f1"
branch_labels = None
depends_on = None

COLONNES = (("user", "sessions_coupees_le", sa.DateTime()), ("instance_settings", "adresse_vpn", sa.String(64)))


def upgrade():
    insp = sa.inspect(op.get_bind())
    for table, colonne, genre in COLONNES:
        if insp.has_table(table) and colonne not in {c["name"] for c in insp.get_columns(table)}:
            op.add_column(table, sa.Column(colonne, genre, nullable=True))
    if insp.has_table("user") and not insp.has_table("acces_dehors"):
        op.create_table(
            "acces_dehors",
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True, autoincrement=False),
            sa.Column("premiere_le", sa.DateTime(), nullable=True),
            sa.Column("derniere_le", sa.DateTime(), nullable=True),
            sa.Column("perdu_le", sa.DateTime(), nullable=True),
        )


def downgrade():
    insp = sa.inspect(op.get_bind())
    if insp.has_table("acces_dehors"):
        op.drop_table("acces_dehors")
    for table, colonne, _genre in COLONNES:
        if insp.has_table(table) and colonne in {c["name"] for c in insp.get_columns(table)}:
            op.drop_column(table, colonne)
