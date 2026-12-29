"""Un dépôt en banque enregistré par erreur s'annule.

``caisse_mouvement.origine_id`` relie l'écriture inverse au dépôt qu'elle
annule. L'index unique garantit qu'un dépôt ne s'annule qu'une fois, même si
deux postes cliquent ensemble. Colonne vide partout au départ. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "f2c7a9e4b6d1"
down_revision = "e6b1d4a8f3c2"
branch_labels = None
depends_on = None

TABLE, INDEX = "caisse_mouvement", "uq_caisse_mouvement_origine"


def _colonnes():
    inspecteur = sa.inspect(op.get_bind())
    return {c["name"] for c in inspecteur.get_columns(TABLE)} if inspecteur.has_table(TABLE) else None


def upgrade():
    colonnes = _colonnes()
    if colonnes is None or "origine_id" in colonnes:
        return
    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(sa.Column("origine_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_caisse_mouvement_origine", TABLE, ["origine_id"], ["id"], ondelete="RESTRICT")
        batch.create_index(INDEX, ["origine_id"], unique=True)


def downgrade():
    if "origine_id" not in (_colonnes() or ()):
        return
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_index(INDEX)
        batch.drop_constraint("fk_caisse_mouvement_origine", type_="foreignkey")
        batch.drop_column("origine_id")
