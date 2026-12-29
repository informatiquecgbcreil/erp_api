"""Deux portes laissées ouvertes dans « Comptes » et « Droits d'accès » :

- « gérer les utilisateurs » sans « gérer les droits » permettait de changer le
  mot de passe d'un compte plus puissant (direction), de le fermer ou de le
  supprimer ;
- la page des droits acceptait en direct deux enregistrements qui sautaient le
  garde-fou du dernier administrateur et ne laissaient aucune trace.
"""
import uuid

import pytest

MDP = "motdepasse-de-test"
ADMIN_EMAIL = "admin@example.org"


def _s():
    return uuid.uuid4().hex[:8]


def _role(app, *codes):
    from app.extensions import db
    from app.models import Permission, Role
    with app.app_context():
        role = Role(code=f"role_{_s()}", label="Rôle du centre")
        role.permissions = Permission.query.filter(Permission.code.in_(codes)).all()
        assert len(role.permissions) == len(codes)
        db.session.add(role)
        db.session.commit()
        return role.code


def _compte(app, role_code, actif=True):
    from app.extensions import db
    from app.models import Role, User
    with app.app_context():
        u = User(email=f"v{_s()}@ex.org", nom=f"Compte {_s()}", actif=actif)
        u.set_password(MDP)
        u.roles.append(Role.query.filter_by(code=role_code).one())
        db.session.add(u)
        db.session.commit()
        return u.id, u.email


def _client(app, email):
    c = app.test_client()
    assert c.post("/", data={"email": email, "password": MDP}).status_code == 302
    return c


def _lire(app, uid):
    from app.extensions import db
    from app.models import User
    with app.app_context():
        u = db.session.get(User, uid)
        return None if u is None else (u.actif, u.check_password(MDP), u.nom, list(u.role_codes))


@pytest.fixture()
def gestionnaire(app):
    """Un compte qui gère les utilisateurs, sans gérer les droits."""
    code = _role(app, "admin:users", "dashboard:view", "participants:view")
    uid, email = _compte(app, code)
    yield _client(app, email), uid, code
    from app.extensions import db
    from app.models import User
    with app.app_context():
        db.session.get(User, uid).actif = False
        db.session.commit()


@pytest.fixture()
def cible_direction(app):
    """Un compte direction de passage, refermé ensuite : laissé actif, il
    fausserait le garde-fou « dernier administrateur » des autres tests."""
    uid, email = _compte(app, "direction")
    yield uid, email
    from app.extensions import db
    from app.models import User
    with app.app_context():
        u = db.session.get(User, uid)
        if u:
            u.actif = False
            db.session.commit()


def test_mot_de_passe_direction_hors_de_portee(app, gestionnaire, cible_direction):
    client, _, _ = gestionnaire
    uid, _ = cible_direction
    avant = _lire(app, uid)
    r = client.post(f"/admin/users/{uid}/edit",
                    data={"nom": "Piraté", "password": "nouveau-mot-de-passe"}, follow_redirects=True)
    assert "Ce compte a accès aux salaires" in r.get_data(as_text=True)
    assert _lire(app, uid) == avant
    assert client.get(f"/admin/users/{uid}/edit").status_code == 302


def test_fermer_ou_supprimer_direction_hors_de_portee(app, gestionnaire, cible_direction):
    client, _, _ = gestionnaire
    uid, _ = cible_direction
    client.post(f"/admin/users/{uid}/toggle-actif")
    client.post(f"/admin/delete/{uid}")
    assert _lire(app, uid)[0] is True


def test_un_compte_plus_puissant_ferme_ne_se_rouvre_pas(app, gestionnaire):
    """has_perm() répond toujours non pour un compte fermé : le contrôle
    doit regarder ses rôles, sinon il passerait pour un compte sans droits."""
    client, _, _ = gestionnaire
    uid, _ = _compte(app, "direction", actif=False)
    client.post(f"/admin/users/{uid}/toggle-actif")
    client.post(f"/admin/users/{uid}/edit", data={"password": "nouveau-mot-de-passe"})
    assert _lire(app, uid)[:2] == (False, True)


def test_outil_eteint_ne_rend_pas_le_compte_ordinaire(app, gestionnaire, monkeypatch):
    """Équipe décochée dans « Outils du centre » : le compte garde ses droits en
    réserve et les retrouverait en rallumant l'outil."""
    from app.services import modules
    normal = modules.permission_enabled
    monkeypatch.setattr(modules, "permission_enabled",
                        lambda code: code != "salaires:gerer" and normal(code))
    client, _, _ = gestionnaire
    code = _role(app, "salaires:gerer")
    uid, _ = _compte(app, code)
    client.post(f"/admin/users/{uid}/edit", data={"password": "nouveau-mot-de-passe"})
    assert _lire(app, uid)[1] is True
    from app.extensions import db
    from app.models import User
    with app.app_context():
        db.session.get(User, uid).actif = False
        db.session.commit()


def test_le_gestionnaire_garde_la_main_sur_ses_egaux(app, gestionnaire):
    """Le garde-fou ne doit pas lui retirer son travail ordinaire."""
    client, moi, code = gestionnaire
    uid, email = _compte(app, code)
    client.post(f"/admin/users/{uid}/edit", data={"nom": "Nouveau nom", "password": "nouveau-mot-de-passe"})
    actif, ancien, nom, _ = _lire(app, uid)
    assert (actif, ancien, nom) == (True, False, "Nouveau nom")
    client.post(f"/admin/users/{uid}/toggle-actif")
    assert _lire(app, uid)[0] is False
    client.post(f"/admin/delete/{uid}")
    assert _lire(app, uid) is None
    # Et sur son propre compte.
    client.post(f"/admin/users/{moi}/edit", data={"nom": "Moi autrement"})
    assert _lire(app, moi)[2] == "Moi autrement"


def test_liste_sans_boutons_pour_les_comptes_hors_de_portee(app, gestionnaire, cible_direction, admin_client):
    client, moi, _ = gestionnaire
    uid, _ = cible_direction
    page = client.get("/admin/users").get_data(as_text=True)
    assert f"/admin/users/{uid}/edit" not in page
    assert f"/admin/delete/{uid}" not in page
    assert f"/admin/users/{moi}/edit" in page
    assert "Géré par la direction" in page
    # Qui gère les droits garde tous ses boutons.
    page = admin_client.get("/admin/users").get_data(as_text=True)
    assert f"/admin/users/{uid}/edit" in page and "Géré par la direction" not in page


# --- L'administrateur technique ne touche pas au compte de la direction -----

@pytest.fixture()
def technique(app):
    """Gère les comptes et les droits, mais pas les salaires."""
    uid, email = _compte(app, "admin_tech")
    yield _client(app, email), uid
    from app.extensions import db
    from app.models import User
    with app.app_context():
        db.session.get(User, uid).actif = False
        db.session.commit()


def _gestes(uid, role):
    """Toutes les façons de toucher à un compte, anciens écrans et nouveaux."""
    return (
        (f"/admin/users/{uid}/edit", {"nom": "Piraté", "password": "nouveau-mot-de-passe"}),
        (f"/admin/users/{uid}/edit", {"role": role}),
        (f"/admin/users/{uid}/toggle-actif", {}),
        (f"/admin/delete/{uid}", {}),
        ("/admin/set_user_roles", {"user_id": uid, "role_code": role}),
        ("/admin/droits", {"action": "set_user_roles", "user_id": uid, "role_code": role}),
        (f"/reglages/comptes/{uid}/enregistrer", {"nom": "Piraté", "metier": role}),
        (f"/reglages/comptes/{uid}/mot-de-passe", {}),
        (f"/reglages/comptes/{uid}/fermer", {}),
        (f"/reglages/comptes/{uid}/rouvrir", {}),
    )


@pytest.mark.parametrize("actif", [True, False])
def test_technique_ne_touche_pas_au_compte_de_la_direction(app, technique, cible_direction, actif):
    """Un nouveau mot de passe suffirait à entrer à sa place et à lire les
    salaires. Même un métier de rechange qui garde les salaires est refusé."""
    from app.extensions import db
    from app.models import User
    client, _ = technique
    uid, _ = cible_direction
    if not actif:
        uid, _ = _compte(app, "direction", actif=False)
    with app.app_context():
        assert db.session.get(User, uid).actif is actif
    avant = _lire(app, uid)
    for metier in (_role(app, "salaires:gerer", "dashboard:view"), "accueil"):
        for adresse, champs in _gestes(uid, metier):
            assert client.post(adresse, data=champs).status_code in (302, 400), adresse
            assert _lire(app, uid) == avant, adresse


def test_technique_voit_pourquoi_et_garde_son_travail(app, technique, cible_direction):
    client, _ = technique
    uid, _ = cible_direction
    page = client.get("/admin/users").get_data(as_text=True)
    assert f"/admin/users/{uid}/edit" not in page and "Géré par la direction" in page
    autre, _ = _compte(app, "accueil")
    client.post(f"/admin/users/{autre}/edit", data={"nom": "Autre", "password": "nouveau-mot-de-passe"})
    client.post(f"/admin/users/{autre}/toggle-actif")
    assert _lire(app, autre)[:3] == (False, False, "Autre")


def test_une_personne_qui_a_les_salaires_peut_depanner_l_autre(app, cible_direction, admin_client):
    uid, _ = cible_direction
    admin_client.post(f"/admin/users/{uid}/edit", data={"password": "nouveau-mot-de-passe"})
    admin_client.post(f"/admin/users/{uid}/toggle-actif")
    assert _lire(app, uid)[:2] == (False, False)


def test_plus_personne_aux_salaires_le_technique_depanne(app, technique):
    """La direction est partie, son accès est fermé : quelqu'un doit pouvoir
    rouvrir, sinon le centre reste à la porte."""
    from app.admin.routes import _compte_a_salaires
    from app.extensions import db
    from app.models import User
    client, _ = technique
    uid, _ = _compte(app, "direction", actif=False)
    with app.app_context():
        ouverts = [u.id for u in User.query.filter(User.actif.is_(True)) if _compte_a_salaires(u)]
        User.query.filter(User.id.in_(ouverts)).update({"actif": False})
        db.session.commit()
    try:
        client.post(f"/admin/users/{uid}/toggle-actif")
        assert _lire(app, uid)[0] is True
        # Rouvert, il est de nouveau protégé.
        client.post(f"/admin/users/{uid}/edit", data={"password": "nouveau-mot-de-passe"})
        assert _lire(app, uid)[1] is True
    finally:
        with app.app_context():
            User.query.filter(User.id.in_(ouverts)).update({"actif": True})
            db.session.get(User, uid).actif = False
            db.session.commit()


# --- La page des droits ne contourne plus rien -----------------------------

def test_droits_en_direct_garde_le_dernier_administrateur(admin_client, app):
    from app.admin.routes import _est_admin, _nb_admins_actifs
    from app.extensions import db
    from app.models import Role, User
    with app.app_context():
        moi = User.query.filter_by(email=ADMIN_EMAIL).one()
        uid = moi.id
        # Dans la suite complète, d'autres tests ont laissé des comptes de
        # direction : on les ferme le temps de se retrouver seul.
        for u in User.query.filter(User.id != uid, User.actif.is_(True)):
            if _est_admin(u):
                u.actif = False
        db.session.commit()
        assert _nb_admins_actifs(exclure_user_id=uid) == 0
    admin_client.post("/admin/droits", data={"action": "set_user_roles", "user_id": uid,
                                             "role_code": "responsable_secteur"})
    admin_client.post("/admin/droits", data={"action": "set_role_perms", "role_code": "direction",
                                             "perm_codes": ["dashboard:view", "salaires:gerer"]})
    assert _lire(app, uid)[3] == ["direction"]
    with app.app_context():
        codes = {p.code for p in Role.query.filter_by(code="direction").one().permissions}
        assert "admin:rbac" in codes


def test_droits_en_direct_laisse_une_trace(admin_client, app):
    from app.models import AuditLog
    code = _role(app, "dashboard:view")
    uid, email = _compte(app, code)
    admin_client.post("/admin/droits", data={"action": "set_user_roles", "user_id": uid,
                                             "role_code": "accueil"})
    admin_client.post("/admin/droits", data={"action": "set_role_perms", "role_code": code,
                                             "perm_codes": ["dashboard:view", "participants:view"]})
    assert _lire(app, uid)[3] == ["accueil"]
    with app.app_context():
        assert AuditLog.query.filter_by(action="user.role", cible=email).count() == 1
        assert AuditLog.query.filter_by(action="role.perms", cible=code).count() == 1
