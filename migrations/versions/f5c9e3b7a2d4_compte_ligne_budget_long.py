"""Comptes au nom complet sur les lignes de budget.

« 62 - Autres services extérieurs » (31 caractères) ne tenait pas dans les
20 de ligne_budget.compte : sur PostgreSQL, choisir une « ligne type » ou
créer une subvention depuis le prévisionnel finissait en page d'erreur, pour
15 des 17 comptes livrés. La révision 29a0b1c2d3e4 avait élargi la colonne du
prévisionnel, sans celle des subventions.

200 caractères couvrent le plus long compte que le référentiel accepte
(code de 20, libellé de 160). Aucune donnée n'est modifiée. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "f5c9e3b7a2d4"
down_revision = "e4b8d2a6c1f3"
branch_labels = None
depends_on = None

LONGUEUR = 200
TABLES = ("ligne_budget", "budget_previsionnel_ligne")


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        # SQLite n'applique pas les longueurs : rien à réparer. Et y changer un
        # type oblige à recréer la table, donc à supprimer un instant celle
        # dont dépendent les dépenses.
        return
    insp = sa.inspect(bind)
    for table in TABLES:
        if not insp.has_table(table):
            continue
        colonne = next((c for c in insp.get_columns(table) if c["name"] == "compte"), None)
        longueur = getattr(colonne["type"], "length", None) if colonne else None
        if longueur is not None and longueur < LONGUEUR:
            op.alter_column(table, "compte", existing_type=sa.String(length=longueur),
                            type_=sa.String(length=LONGUEUR), existing_nullable=colonne["nullable"])


def downgrade():
    """Rien : raccourcir la colonne couperait des comptes déjà enregistrés, et
    l'ancienne version fonctionne avec une colonne plus large."""
