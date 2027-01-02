"""Export CSAT : retenir les personnes déjà envoyées

Revision ID: f6c9e4a8b3d7
Revises: e5b8d3f7a2c6
Create Date: 2027-01-02

La colonne est vide pour tout le monde : l'application ne peut pas deviner qui
est déjà dans CSAT. Ces personnes se marquent en important l'export CSV de CSAT
(Participants > Exporter pour CSAT). Aucune autre donnée n'est touchée.
"""
import sqlalchemy as sa
from alembic import op

revision = "f6c9e4a8b3d7"
down_revision = "e5b8d3f7a2c6"
branch_labels = None
depends_on = None


def _colonnes(insp):
    return {c["name"] for c in insp.get_columns("participant")} if insp.has_table("participant") else None


def upgrade():
    colonnes = _colonnes(sa.inspect(op.get_bind()))
    if colonnes is not None and "exported_csat_at" not in colonnes:
        op.add_column("participant", sa.Column("exported_csat_at", sa.DateTime(), nullable=True))


def downgrade():
    if "exported_csat_at" in (_colonnes(sa.inspect(op.get_bind())) or ()):
        op.drop_column("participant", "exported_csat_at")
