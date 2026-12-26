"""Efface les « None » enregistrés à la place d'un champ vide.

Un champ vide s'affichait « None » dans le formulaire, et repartait tel quel
à l'enregistrement : partenaires joignables auprès de « None », ateliers
décrits « None ». Seules les valeurs exactement égales à ce mot sont vidées,
dans les seules colonnes que ces formulaires écrivaient. Rejouable.

Rien à défaire au retour : le mot n'était pas une donnée.
"""
import sqlalchemy as sa
from alembic import op

revision = "b7e1a5d9c4f6"
down_revision = "a6d0f4c8b3e5"
branch_labels = None
depends_on = None

COLONNES = {
    "partenaire": ("contact_nom", "contact_prenom", "adresse", "email_contact", "email_general",
                   "tel_contact", "tel_general", "description", "territoire_couvert",
                   "modalites_orientation"),
    "atelier_activite": ("description",),
    "questionnaire": ("description",),
    "bilan_lourd_narratif": ("faits_marquants", "difficultes", "perspectives"),
}


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for nom, colonnes in COLONNES.items():
        presentes = {c["name"] for c in insp.get_columns(nom)} if insp.has_table(nom) else set()
        for colonne in colonnes:
            if colonne in presentes:
                table = sa.table(nom, sa.column(colonne))
                bind.execute(table.update().where(table.c[colonne] == "None").values({colonne: None}))


def downgrade():
    pass
