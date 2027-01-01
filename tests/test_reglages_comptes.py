"""Comptes dans la nouvelle interface : quelqu'un arrive, a oublié, s'en va.

Deux règles du centre : le mot de passe provisoire s'affiche une seule fois et
la personne choisit le sien à la première connexion ; un départ ferme l'accès
sans rien supprimer.
"""
import re
import uuid

import pytest
from test_nouvelle_interface import _client_droits, _essayer, comptes_fermes_ensuite  # noqa: F401
from test_nouvelle_interface_finances import _lire, _vu
from test_verrou_comptes import MDP, _client, _compte, _role

pytestmark = pytest.mark.usefixtures("comptes_fermes_ensuite")
MOT_DE_PASSE = re.compile(r'ni-carton__mdp">([a-z]+-[a-z]+-[a-z]+-\d\d)<')


def _s():
    return uuid.uuid4().hex[:8]


@pytest.fixture(scope="module")
def direction(app):
    return _essayer(app, "direction")[0]


def _u(app, uid=None, email=None):
    from app.extensions import db
    from app.models import User
    with app.app_context():
        u = db.session.get(User, uid) if uid else User.query.filter_by(email=email).first()
        return u and {"id": u.id, "nom": u.nom, "actif": u.actif, "roles": list(u.role_codes), "secteur": u.secteur_assigne,
                      "provisoire": u.mdp_provisoire}


def _ouvrir(client, **champs):
    s = _s()
    donnees = {"nom": f"Fatou {s}", "email": f"fatou.{s}@ex.org", "metier": "animateur", "secteur": "Numérique"} | champs
    return donnees, client.post("/reglages/comptes/ouvrir", data=donnees)


# ------------------------------------------------------------- quelqu'un arrive

def test_ouvrir_un_acces_affiche_un_mot_de_passe_une_seule_fois(app, direction):
    d, reponse = _ouvrir(direction)
    assert "no-store" in reponse.headers["Cache-Control"]
    page = _lire(reponse)
    mdp = MOT_DE_PASSE.search(page).group(1)
    assert f"À remettre à {d['nom']}, en main propre" in _vu(page) and "Il s'affiche une seule fois." in _vu(page)
    u = _u(app, email=d["email"])
    assert u["roles"] == ["animateur"] and u["secteur"] == "Numérique" and u["provisoire"] is True
    encore = _lire(direction.get(f"/admin/users?i={u['id']}"))
    assert mdp not in encore and "n'a pas encore choisi son mot de passe" in _vu(encore)


def test_le_mot_de_passe_provisoire_n_est_ecrit_nulle_part(app, direction):
    from app.models import AuditLog
    d, reponse = _ouvrir(direction)
    mdp = MOT_DE_PASSE.search(_lire(reponse)).group(1)
    with app.app_context():
        lignes = AuditLog.query.filter_by(action="user.create", cible=d["email"]).all()
        assert lignes and all(mdp not in (x.details or "") for x in lignes)


def test_a_la_premiere_connexion_on_choisit_son_mot_de_passe(app, direction):
    d, reponse = _ouvrir(direction)
    mdp = MOT_DE_PASSE.search(_lire(reponse)).group(1)
    c = app.test_client()
    c.post("/", data={"email": d["email"], "password": mdp})
    # Toute page ramène au choix.
    assert c.get("/dashboard").headers["Location"].endswith("/mon-mot-de-passe")
    refus = c.post("/mon-mot-de-passe", data={"password": mdp, "password_confirm": mdp})
    assert _u(app, email=d["email"])["provisoire"] is True and refus.status_code != 302
    assert c.post("/mon-mot-de-passe", data={"password": "mes-trois-mots-a-moi", "password_confirm": "mes-trois-mots-a-moi"}).status_code == 302
    assert c.get("/dashboard", follow_redirects=True).status_code == 200
    assert _u(app, email=d["email"])["provisoire"] is False
    # Celui qui l'a remis ne peut plus s'en servir.
    ancien = app.test_client()
    ancien.post("/", data={"email": d["email"], "password": mdp})
    assert ancien.get("/dashboard").status_code == 302


@pytest.mark.parametrize("champs,phrase", [
    ({"nom": ""}, "Indiquez le prénom et le nom."), ({"email": "fatou"}, "Vérifiez l'adresse de courriel."),
    ({"email": "admin@example.org"}, "Cette adresse a déjà un accès."), ({"metier": "inconnu"}, "Choisissez son métier."),
    ({"secteur": "Secteur jamais vu"}, "n'est plus proposé"), ({"secteur": None}, "Choisissez son secteur")])
def test_une_erreur_garde_la_saisie_et_n_ouvre_rien(app, direction, champs, phrase):
    d = {"nom": f"Fatou {_s()}", "email": f"fatou.{_s()}@ex.org", "metier": "animateur", "secteur": "Numérique"} | champs
    page = _lire(direction.post("/reglages/comptes/ouvrir", data={k: v for k, v in d.items() if v is not None}), 400)
    assert phrase in _vu(page) and "Rien n'a été enregistré." in _vu(page)
    assert not d["nom"] or f'value="{d["nom"]}"' in page
    assert not MOT_DE_PASSE.search(page)
    if d["email"] != "admin@example.org":
        assert _u(app, email=d["email"]) is None


def test_une_adresse_deja_prise_en_majuscules_est_reconnue(app, direction):
    d, _ = _ouvrir(direction)
    page = _lire(_ouvrir(direction, email=d["email"].upper())[1], 400)
    assert "Cette adresse a déjà un accès." in _vu(page)


def test_un_metier_du_centre_entier_n_a_pas_de_secteur(direction):
    part = _lire(direction.post("/reglages/comptes/relire", data={"metier": "direction"}))
    assert "Ce métier voit tous les secteurs." in part and 'name="secteur"' not in part
    part = _lire(direction.post("/reglages/comptes/relire", data={"metier": "animateur", "secteur": "Numérique"}))
    assert 'value="Numérique" checked' in part and "Avec ce métier, cette personne" in part


def test_on_ne_donne_pas_un_metier_plus_puissant_que_le_sien(app):
    """« Gérer les comptes » sans « gérer les droits » : la direction n'est pas proposée, ni acceptée."""
    client = _client_droits(app, "admin:users", "participants:view")
    page = _lire(client.get("/admin/users?nouveau=1"))
    assert 'value="direction"' not in page
    d, reponse = _ouvrir(client, metier="direction")
    assert reponse.status_code == 400 and _u(app, email=d["email"]) is None


# -------------------------------------------------------------- mot de passe

def test_redonner_un_mot_de_passe(app, direction):
    uid, email = _compte(app, "accueil")
    page = _lire(direction.post(f"/reglages/comptes/{uid}/mot-de-passe"))
    mdp = MOT_DE_PASSE.search(page).group(1)
    assert _u(app, uid)["provisoire"] is True
    ancien = app.test_client()
    assert ancien.post("/", data={"email": email, "password": MDP}).status_code != 302 or ancien.get("/dashboard").status_code == 302
    c = app.test_client()
    c.post("/", data={"email": email, "password": mdp})
    assert c.get("/dashboard").headers["Location"].endswith("/mon-mot-de-passe")


def test_pas_de_nouveau_mot_de_passe_pour_plus_puissant_que_soi(app):
    client = _client_droits(app, "admin:users")
    uid, email = _compte(app, "direction")
    page = _lire(client.get(f"/admin/users?i={uid}"))
    assert "Nouveau mot de passe" not in _vu(page) and "Ce compte a accès aux salaires" in _vu(page)
    for geste in ("mot-de-passe", "enregistrer", "fermer"):
        _lire(client.post(f"/reglages/comptes/{uid}/{geste}", data={"nom": "Pirate"}), 400)
    assert _u(app, uid)["actif"] and _u(app, uid)["nom"] != "Pirate" and _client(app, email)


# ------------------------------------------------------------ métier, secteur

def test_changer_de_metier_et_de_secteur(app, direction):
    uid, _ = _compte(app, "accueil")
    r = direction.post(f"/reglages/comptes/{uid}/enregistrer", data={"nom": "Nadia K.", "metier": "animateur", "secteur": "Familles"})
    assert r.status_code == 302, _vu(_lire(r, 400))
    assert _u(app, uid) == {"id": uid, "nom": "Nadia K.", "actif": True, "roles": ["animateur"], "secteur": "Familles", "provisoire": False}


def test_sans_les_droits_d_acces_le_metier_ne_change_pas(app):
    client = _client_droits(app, "admin:users", "participants:view")
    uid, _ = _compte(app, _role(app, "participants:view"))
    avant = _u(app, uid)["roles"]
    page = _lire(client.get(f"/admin/users?i={uid}"))
    assert 'name="metier"' not in page
    client.post(f"/reglages/comptes/{uid}/enregistrer", data={"nom": "Paul N.", "metier": "direction", "secteur": ""})
    assert _u(app, uid)["roles"] == avant and _u(app, uid)["nom"] == "Paul N."


def test_un_secteur_ferme_depuis_reste_celui_du_compte(app, direction):
    from app.extensions import db
    from app.models import User
    uid, _ = _compte(app, "animateur")
    with app.app_context():
        db.session.get(User, uid).secteur_assigne = "Ancien secteur"
        db.session.commit()
    assert 'value="Ancien secteur" checked' in _lire(direction.get(f"/admin/users?i={uid}"))
    direction.post(f"/reglages/comptes/{uid}/enregistrer", data={"nom": "Léa", "metier": "animateur", "secteur": "Ancien secteur"})
    assert _u(app, uid)["secteur"] == "Ancien secteur" and _u(app, uid)["nom"] == "Léa"


# ------------------------------------------------------------------- un départ

def test_un_depart_ferme_l_acces_et_ne_supprime_rien(app, direction):
    from app.models import AuditLog
    uid, email = _compte(app, "animateur")
    page = _lire(direction.get(f"/admin/users?i={uid}&depart=1"))
    assert "Ses séances, ses heures et ses fiches restent." in _vu(page)
    assert direction.post(f"/reglages/comptes/{uid}/fermer").status_code == 302
    assert _u(app, uid)["actif"] is False
    with app.app_context():
        assert AuditLog.query.filter_by(action="user.disable", cible=email).count() == 1
    assert "Son accès est fermé." in _vu(_lire(direction.get(f"/admin/users?i={uid}")))
    direction.post(f"/reglages/comptes/{uid}/rouvrir")
    assert _u(app, uid)["actif"] is True and _client(app, email)


def test_qui_part_ne_recoit_plus_les_messages(app, direction):
    from app.models import NotificationReglage
    from app.services.notifications import enregistrer_reglage
    uid, email = _compte(app, "animateur")
    with app.app_context():
        enregistrer_reglage("rappels", actif=True, destinataires=f"{email}, reste@ex.org", frequence="quotidien", seuil_jours=None)
        enregistrer_reglage("frais_km", actif=True, destinataires=email, frequence="quotidien", seuil_jours=None)
    try:
        assert "messages automatiques ne lui seront plus" in _vu(_lire(direction.get(f"/admin/users?i={uid}&depart=1")))
        direction.post(f"/reglages/comptes/{uid}/fermer")
        with app.app_context():
            lus = {r.code: (r.destinataires, r.actif) for r in NotificationReglage.query.all()}
        assert lus["rappels"] == ("reste@ex.org", True) and lus["frais_km"] == (None, False)
    finally:
        with app.app_context():
            for code in ("rappels", "frais_km"):
                enregistrer_reglage(code, actif=False, destinataires="", frequence="quotidien", seuil_jours=None)


def test_une_recuperation_en_attente_previent_avant_le_depart(app, direction):
    from test_nouvelle_interface_equipe import _demande, _personne
    _, sid, _ = _personne(app)
    _demande(app, sid)
    with app.app_context():
        from app.extensions import db
        from app.models import Salarie
        uid = db.session.get(Salarie, sid).user_id
    assert "Une demande de récupération attend encore" in _vu(_lire(direction.get(f"/admin/users?i={uid}&depart=1")))


def test_on_ne_se_ferme_pas_dehors_soi_meme(app):
    client, email = _essayer(app, "direction")
    moi = _u(app, email=email)["id"]
    page = _lire(client.get(f"/admin/users?i={moi}&depart=1"))
    assert "Fermer son accès" not in _vu(page) and "C'est votre accès." in _vu(page)
    _lire(client.post(f"/reglages/comptes/{moi}/fermer"), 400)
    assert _u(app, moi)["actif"] is True


def test_l_ecran_complet_reste_et_on_y_revient(app, direction):
    page = _lire(direction.get("/admin/users?vue=complete"))
    assert "ni-reglages" not in page
    uid, _ = _compte(app, "accueil")
    r = direction.post(f"/admin/users/{uid}/toggle-actif", headers={"Referer": "http://localhost/admin/users?vue=complete"})
    assert "vue=complete" in r.headers["Location"]


def test_l_ancienne_interface_ne_change_pas(app):
    _, email = _compte(app, "direction")
    page = _client(app, email).get("/admin/users").get_data(as_text=True)
    assert "ni-reglages" not in page and 'name="password"' in page
