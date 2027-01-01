"""Dix index sur les liens les plus parcourus.

Retrouver les présences d'une personne, les séances d'un atelier ou les
dépenses d'une ligne obligeait la base à relire toute la table, un peu plus
lentement chaque année. Aucune donnée n'est touchée. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "a4c7e2b9d1f5"
down_revision = "f2d8a5c1e7b3"
branch_labels = None
depends_on = None

LIENS = (
    ("presence_activite", "participant_id"),
    ("session_activite", "atelier_id"),
    ("depense", "ligne_budget_id"),
    ("depense", "charge_projet_id"),
    ("depense_document", "depense_id"),
    ("facture_ligne", "facture_id"),
    ("ligne_budget", "subvention_id"),
    ("charge_projet", "projet_id"),
    ("question_response", "response_group_id"),
    ("questionnaire_response_group", "participant_id"),
)


def upgrade():
    insp = sa.inspect(op.get_bind())
    for table, colonne in LIENS:
        if not insp.has_table(table) or colonne not in {c["name"] for c in insp.get_columns(table)}:
            continue
        # Un index qui commence par cette colonne rend déjà le service, quel que soit son nom.
        if any((i["column_names"] or [None])[0] == colonne for i in insp.get_indexes(table)):
            continue
        op.create_index(f"ix_{table}_{colonne}", table, [colonne])


def downgrade():
    insp = sa.inspect(op.get_bind())
    for table, colonne in LIENS:
        nom = f"ix_{table}_{colonne}"
        if insp.has_table(table) and nom in {i["name"] for i in insp.get_indexes(table)}:
            op.drop_index(nom, table_name=table)
