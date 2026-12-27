"""Choix de l'interface, personne par personne.

« Essayer la nouvelle interface » se retient sur le compte : la personne la
retrouve sur tous ses postes. Vide = l'interface habituelle, donc rien ne
change pour personne à la mise à jour. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "d9a3c7f1e5b8"
down_revision = "c8f2b6e0d5a7"
branch_labels = None
depends_on = None

TABLE = "user_dashboard_preference"


def _colonnes():
    inspecteur = sa.inspect(op.get_bind())
    if not inspecteur.has_table(TABLE):
        return None
    return {c["name"] for c in inspecteur.get_columns(TABLE)}


def upgrade():
    colonnes = _colonnes()
    if colonnes is not None and "interface" not in colonnes:
        op.add_column(TABLE, sa.Column("interface", sa.String(length=20), nullable=True))


def downgrade():
    if "interface" in (_colonnes() or ()):
        op.drop_column(TABLE, "interface")
