"""Chèques suivis un par un, et détail du comptage de caisse.

- ``encaissement.numero_cheque`` : facultatif, noté au moment du paiement ;
- ``encaissement.depot_id`` / ``don.depot_id`` : le dépôt avec lequel le chèque
  est parti à la banque ;
- ``caisse_mouvement.detail`` : combien de billets et de pièces de chaque.

Rien n'est rempli d'office. Les dépôts déjà faits ne disaient pas QUELS
chèques partaient : l'écran le déduit (les plus anciens d'abord, à hauteur du
montant déposé) sans jamais l'écrire comme une certitude. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "e6b1d4a8f3c2"
down_revision = "d9a3c7f1e5b8"
branch_labels = None
depends_on = None


def _colonnes(table):
    inspecteur = sa.inspect(op.get_bind())
    if not inspecteur.has_table(table):
        return None
    return {c["name"] for c in inspecteur.get_columns(table)}


def _ajouter_depot(table):
    colonnes = _colonnes(table)
    if colonnes is None or "depot_id" in colonnes:
        return
    with op.batch_alter_table(table) as batch:
        batch.add_column(sa.Column("depot_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(f"fk_{table}_depot", "caisse_mouvement", ["depot_id"], ["id"], ondelete="SET NULL")
        batch.create_index(f"ix_{table}_depot_id", ["depot_id"])


def upgrade():
    colonnes = _colonnes("encaissement")
    if colonnes is not None and "numero_cheque" not in colonnes:
        op.add_column("encaissement", sa.Column("numero_cheque", sa.String(length=40), nullable=True))
    colonnes = _colonnes("caisse_mouvement")
    if colonnes is None:
        return
    if "detail" not in colonnes:
        op.add_column("caisse_mouvement", sa.Column("detail", sa.Text(), nullable=True))
    _ajouter_depot("encaissement")
    _ajouter_depot("don")


def downgrade():
    for table in ("don", "encaissement"):
        if "depot_id" in (_colonnes(table) or ()):
            with op.batch_alter_table(table) as batch:
                batch.drop_index(f"ix_{table}_depot_id")
                batch.drop_constraint(f"fk_{table}_depot", type_="foreignkey")
                batch.drop_column("depot_id")
    if "numero_cheque" in (_colonnes("encaissement") or ()):
        with op.batch_alter_table("encaissement") as batch:
            batch.drop_column("numero_cheque")
    if "detail" in (_colonnes("caisse_mouvement") or ()):
        with op.batch_alter_table("caisse_mouvement") as batch:
            batch.drop_column("detail")
