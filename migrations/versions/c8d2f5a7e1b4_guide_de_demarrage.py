"""Guide de démarrage : « commencez par ici ».

Deux colonnes vides : où en est le guide du centre, et celui de chaque compte.
Vide veut dire « pas concerné » : un centre déjà en route ne voit rien changer.

Un centre installé mais encore sans aucune donnée reçoit le guide : avant cette
version, l'installateur Windows lui donnait d'office les secteurs d'un autre
centre et aucune ville. Rejouable : on ne regarde qu'en ajoutant la colonne.
"""
import sqlalchemy as sa
from alembic import op

revision = "c8d2f5a7e1b4"
down_revision = "b6e3f1a8c4d2"
branch_labels = None
depends_on = None

COLONNES = (("instance_settings", "guide_depart", 120), ("user_dashboard_preference", "guide", 120))

#: Copie figée de mode_entrainement.TEMOINS_ACTIVITE : une migration ne dépend pas du code.
TEMOINS = ("participant", "atelier_activite", "session_activite", "presence_activite", "inscription_annuelle",
           "cotisation", "encaissement", "caisse_mouvement", "don", "depense", "subvention", "projet", "reservation",
           "salarie")


def _colonnes(insp, table):
    return {c["name"] for c in insp.get_columns(table)} if insp.has_table(table) else None


def _a_une_ligne(table):
    return op.get_bind().execute(sa.select(sa.literal(1)).select_from(sa.table(table)).limit(1)).first() is not None


def _encore_vide(insp) -> bool:
    """Installé (un compte existe), mais rien de réel : au plus des données d'entraînement."""
    if not insp.has_table("user") or not _a_une_ligne("user"):
        return False
    if "entrainement_actif" in (_colonnes(insp, "instance_settings") or ()):
        reglages = sa.table("instance_settings", sa.column("entrainement_actif", sa.Boolean()))
        if op.get_bind().execute(sa.select(sa.literal(1)).select_from(reglages)
                                 .where(reglages.c.entrainement_actif.is_(True)).limit(1)).first():
            return True
    return not any(insp.has_table(t) and _a_une_ligne(t) for t in TEMOINS)


def upgrade():
    insp = sa.inspect(op.get_bind())
    ajoutees = set()
    for table, colonne, taille in COLONNES:
        presentes = _colonnes(insp, table)
        if presentes is not None and colonne not in presentes:
            op.add_column(table, sa.Column(colonne, sa.String(taille), nullable=True))
            ajoutees.add(colonne)
    if "guide_depart" in ajoutees and _encore_vide(insp):
        reglages = sa.table("instance_settings", sa.column("guide_depart", sa.String()))
        op.execute(reglages.update().values(guide_depart="ouvert"))


def downgrade():
    insp = sa.inspect(op.get_bind())
    for table, colonne, _taille in COLONNES:
        if colonne in (_colonnes(insp, table) or ()):
            with op.batch_alter_table(table) as lot:
                lot.drop_column(colonne)
