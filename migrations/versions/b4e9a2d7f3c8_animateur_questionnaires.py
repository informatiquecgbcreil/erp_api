"""Rôle Animateur : créer et modifier les questionnaires de son secteur.

L'animateur est devant le groupe, mais ne pouvait que lire et faire répondre.
Le gabarit du rôle ne vaut que pour un rôle neuf : cette migration accorde le
même droit au rôle déjà en place, une seule fois. Le retirer ensuite dans
l'écran des droits est respecté. Le droit ne dépasse pas le secteur : c'est
``scope:all_secteurs`` qui l'élargirait, et l'animateur ne l'a pas. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "b4e9a2d7f3c8"
down_revision = "a3d8f1c6e2b7"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not all(insp.has_table(t) for t in ("role", "permission", "role_permissions")):
        return
    role_id = bind.execute(sa.text("SELECT id FROM role WHERE code = 'animateur'")).scalar()
    perm_id = bind.execute(sa.text("SELECT id FROM permission WHERE code = 'questionnaires:edit'")).scalar()
    if role_id is None or perm_id is None:
        return  # base neuve : le gabarit s'applique à la création du rôle
    ids = {"r": role_id, "p": perm_id}
    if not bind.execute(sa.text("SELECT 1 FROM role_permissions WHERE role_id = :r AND permission_id = :p"), ids).scalar():
        bind.execute(sa.text("INSERT INTO role_permissions (role_id, permission_id) VALUES (:r, :p)"), ids)


def downgrade():
    # On ne sait pas si le rôle avait déjà ce droit : le retirer se fait dans l'écran des droits.
    pass
