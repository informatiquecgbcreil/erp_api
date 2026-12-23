"""Un secteur se souvient de ses anciens noms.

Renommer un secteur renomme désormais ses fiches, sauf les arrêtés de
répartition, qui restent tels qu'ils ont été écrits. Sans mémoire de l'ancien
nom, un responsable ne verrait plus les arrêtés de son propre secteur.

Ajoute une colonne vide ; aucune donnée n'est modifiée. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "a6d0f4c8b3e5"
down_revision = "f5c9e3b7a2d4"
branch_labels = None
depends_on = None


def _colonnes(bind):
    insp = sa.inspect(bind)
    return {c["name"] for c in insp.get_columns("secteur")} if insp.has_table("secteur") else None


def upgrade():
    colonnes = _colonnes(op.get_bind())
    if colonnes is not None and "anciens_noms" not in colonnes:
        op.add_column("secteur", sa.Column("anciens_noms", sa.Text(), nullable=True))


def downgrade():
    if "anciens_noms" in (_colonnes(op.get_bind()) or ()):
        op.drop_column("secteur", "anciens_noms")
