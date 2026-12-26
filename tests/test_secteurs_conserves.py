"""Modifier une fiche ne change pas son secteur quand il a été désactivé.

Une liste déroulante qui ne contient pas la valeur actuelle en envoie une
autre : rien, ou le premier secteur venu. Corriger un téléphone retirait alors
un partenaire de son secteur, et cocher une case dans un atelier intersecteur
envoyait ses statistiques ailleurs. Chaque test ouvre la page et renvoie le
formulaire tel qu'un navigateur le ferait, sans toucher à rien.
"""
import datetime as dt
import re
import uuid
from html.parser import HTMLParser

import pytest
from test_secteurs_partout import _creer
from test_selecteur_ateliers import _client_role


class _Formulaires(HTMLParser):
    """Ce que le navigateur enverrait pour chaque formulaire de la page."""

    def __init__(self, html):
        super().__init__()
        self.formulaires, self.ouvert, self.select, self.texte = [], None, None, None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.ouvert = []
            self.formulaires.append(self.ouvert)
        if self.ouvert is None or "disabled" in a:
            return
        if tag == "input" and a.get("name"):
            genre = a.get("type", "text")
            if genre in ("checkbox", "radio") and "checked" not in a or genre in ("file", "submit"):
                return
            valeur = a.get("value") or ("on" if genre == "checkbox" else "")
            if genre == "number" and not re.fullmatch(r"-?\d+(\.\d+)?", valeur):
                valeur = ""  # comme un navigateur : un nombre illisible part vide
            self.ouvert.append((a["name"], valeur))
        elif tag == "textarea" and a.get("name"):
            self.texte = [a["name"], ""]
        elif tag == "select" and a.get("name"):
            self.select = {"nom": a["name"], "multiple": "multiple" in a, "options": []}
        elif tag == "option" and self.select:
            self.select["options"].append((a.get("value", ""), "selected" in a))

    def handle_data(self, data):
        if self.texte:
            self.texte[1] += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.ouvert = None
        elif tag == "textarea" and self.texte:
            self.ouvert.append(tuple(self.texte))
            self.texte = None
        elif tag == "select" and self.select:
            s, self.select = self.select, None
            choisies = [v for v, coche in s["options"] if coche]
            if not s["multiple"]:
                # Rien de sélectionné : le navigateur prend la première option.
                choisies = choisies[-1:] or [v for v, _ in s["options"][:1]]
            self.ouvert.extend((s["nom"], v) for v in choisies)


def _renvoyer(client, url, champ, **changements):
    """Ouvre la page, prend le formulaire qui contient « champ », le renvoie."""
    r = client.get(url)
    assert r.status_code == 200, url
    formulaires = [f for f in _Formulaires(r.get_data(as_text=True)).formulaires if champ in dict(f)]
    assert formulaires, f"{champ} absent de {url}"
    donnees = {}
    for nom, valeur in formulaires[0]:
        donnees.setdefault(nom, []).append(valeur)
    donnees.update({k: [v] for k, v in changements.items()})
    r = client.post(url, data=donnees)
    assert r.status_code == 302, (url, r.status_code)


@pytest.fixture()
def ferme(app, request):
    """Un secteur désactivé, rangé à la fin : la liste est commune à la session."""
    nom = f"Ludothèque {uuid.uuid4().hex[:6]}"
    sid = _creer(app, "Secteur", code=uuid.uuid4().hex[:10], label=nom, is_active=False)

    def _ranger():
        with app.app_context():
            from app.extensions import db
            from app.models import Secteur
            Secteur.query.filter_by(id=sid).delete()
            db.session.commit()
    request.addfinalizer(_ranger)
    return nom


def _lire(app, modele, champ, **filtre):
    with app.app_context():
        from app import models
        return [getattr(o, champ) for o in getattr(models, modele).query.filter_by(**filtre).order_by("id")]


def test_partenaire(app, admin_client, ferme):
    pid = _creer(app, "Partenaire", nom=f"Asso {ferme}")
    for nom in (ferme, "Numérique"):
        _creer(app, "PartenaireSecteur", partenaire_id=pid, secteur=nom)
    _renvoyer(admin_client, f"/partenaires/{pid}/edit", "nom", tel_general="0102030405")
    assert _lire(app, "Partenaire", "tel_general", id=pid) == ["0102030405"]
    assert sorted(_lire(app, "PartenaireSecteur", "secteur", partenaire_id=pid)) == sorted([ferme, "Numérique"])


def test_questionnaire(app, admin_client, ferme):
    """Vidé de son secteur, il s'ouvrait à tous les autres."""
    qid = _creer(app, "Questionnaire", nom=f"Quest {ferme}")
    _creer(app, "QuestionnaireSecteur", questionnaire_id=qid, secteur=ferme)
    _renvoyer(admin_client, f"/questionnaires/{qid}/edit", "nom", description="Relu")
    assert _lire(app, "Questionnaire", "description", id=qid) == ["Relu"]
    assert _lire(app, "QuestionnaireSecteur", "secteur", questionnaire_id=qid) == [ferme]


def test_modele_d_emargement(app, admin_client, ferme):
    with app.app_context():
        from app.activite.services.emargement_models import upsert_model
        cle = upsert_model({"label": f"Feuille {ferme}", "secteur": ferme, "is_active": True})["key"]
    _renvoyer(admin_client, f"/activite/modeles-emargement/{cle}/edit", "label", description="Relu")
    with app.app_context():
        from app.activite.services.emargement_models import delete_model, get_model
        modele = get_model(cle)
        delete_model(cle)
    assert (modele["secteur"], modele["description"]) == (ferme, "Relu")


def test_bulletin_d_inscription(app, admin_client, ferme):
    """Son secteur reçoit la participation quand la personne n'est pas venue."""
    iid = _creer(app, "InscriptionAnnuelle", annee_scolaire=2026, nom=f"Nom {ferme}", prenom="Ada",
                 secteur_orienteur=ferme)
    _renvoyer(admin_client, f"/inscriptions-annuelles/{iid}/modifier", "secteur_orienteur", telephone="0102030405")
    assert _lire(app, "InscriptionAnnuelle", "telephone", id=iid) == ["0102030405"]
    assert _lire(app, "InscriptionAnnuelle", "secteur_orienteur", id=iid) == [ferme]


def test_fiche_participant(app, admin_client, ferme):
    pid = _creer(app, "Participant", nom=f"Nom {ferme}", prenom="Ada", created_secteur=ferme)
    _renvoyer(admin_client, f"/participants/{pid}/edit", "created_secteur", telephone="0102030405")
    assert _lire(app, "Participant", "telephone", id=pid) != [None]
    assert _lire(app, "Participant", "created_secteur", id=pid) == [ferme]


def test_atelier_intersecteur(app, admin_client, ferme):
    """Le premier secteur de la liste récupérait les statistiques."""
    aid = _creer(app, "AtelierActivite", nom=f"Fête {ferme}", secteur=ferme, est_intersecteur=True)
    _renvoyer(admin_client, f"/activite/atelier/{aid}/edit", "secteur_stats", description="Relu")
    assert _lire(app, "AtelierActivite", "description", id=aid) == ["Relu"]
    assert _lire(app, "AtelierActivite", "secteur", id=aid) == [ferme]


def test_seance_imputee_a_un_autre_secteur(app, admin_client, ferme):
    """Corriger sa date déplaçait ses présences dans un autre secteur."""
    autre = _creer(app, "AtelierActivite", nom=f"Autre {ferme}", secteur="Numérique")
    sid = _creer(app, "SessionActivite", atelier_id=autre, secteur=ferme, session_type="COLLECTIF",
                 date_session=dt.date(2026, 3, 4), heure_debut="10:00", heure_fin="11:00")
    url = f"/activite/session/{sid}/edit-schedule"
    _renvoyer(admin_client, url, "secteur_impute", date_session="2026-03-05",
              edit_reason="Mauvaise date saisie")
    assert _lire(app, "SessionActivite", "date_session", id=sid) == [dt.date(2026, 3, 5)]
    assert _lire(app, "SessionActivite", "secteur", id=sid) == [ferme]


# ---------------------------------------------------------------------------
# Voir n'est pas modifier
# ---------------------------------------------------------------------------

@pytest.fixture()
def lecteur(app):
    """Un compte qui voit les bilans et la pédagogie de tout le centre, sans rien pouvoir écrire."""
    code = f"lecteur_{uuid.uuid4().hex[:6]}"
    with app.app_context():
        from app.extensions import db
        from app.models import Permission, Role
        role = Role(code=code, label=code)
        role.permissions = Permission.query.filter(
            Permission.code.in_(["bilans:view", "pedagogie:view", "scope:all_secteurs"])).all()
        assert len(role.permissions) == 3
        db.session.add(role)
        db.session.commit()
    return _client_role(app, code, "Numérique")[0]


def test_voir_les_bilans_ne_permet_pas_d_en_reecrire_les_notes(app, admin_client, lecteur):
    from app.models import BilanLourdNarratif
    _creer(app, "Subvention", nom="Pour ouvrir 2026", secteur="Numérique", annee_exercice=2026)
    url, texte = "/bilans/lourds?year=2026", f"Une belle année {uuid.uuid4().hex[:6]}"
    with app.app_context():
        avant = BilanLourdNarratif.query.filter_by(annee=2026, secteur="__ALL__").first()
        avant = avant.faits_marquants if avant else ""
    assert admin_client.post(url, data={"action": "save_notes", "faits_marquants": texte}).status_code == 302
    page = lecteur.get(url)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert texte in html and "consulter ces notes" in html
    assert "save_notes" not in html and "<textarea" not in html
    assert lecteur.post(url, data={"action": "save_notes", "faits_marquants": "Effacé"}).status_code == 403
    assert _lire(app, "BilanLourdNarratif", "faits_marquants", annee=2026, secteur="__ALL__") == [texte]
    assert "save_notes" in admin_client.get(url).get_data(as_text=True)
    admin_client.post(url, data={"action": "save_notes", "faits_marquants": avant or ""})


@pytest.mark.parametrize("role,attendu", [("direction", 302), ("finance", 302), ("responsable_secteur", 302),
                                          ("accueil", 403), ("admin_tech", 403)])
def test_qui_redige_les_bilans(app, role, attendu):
    secteur = f"S-{uuid.uuid4().hex[:6]}"
    _creer(app, "Subvention", nom="Pour ouvrir 2026", secteur=secteur, annee_exercice=2026)
    client, _ = _client_role(app, role, secteur)
    assert client.get("/bilans/lourds?year=2026").status_code == 200
    # Action inconnue : le droit est contrôlé, rien n'est écrit.
    assert client.post("/bilans/lourds?year=2026", data={"action": "rien"}).status_code == attendu


def test_une_base_existante_recoit_le_nouveau_droit(app):
    """Sans quoi plus personne ne rédigerait après la mise à jour."""
    with app.app_context():
        from app.extensions import db
        from app.models import Permission, Role
        from app.rbac import bootstrap_rbac
        droit = Permission.query.filter_by(code="bilans:edit").one()
        for role in Role.query.all():
            role.permissions = [p for p in role.permissions if p.code != "bilans:edit"]
        db.session.flush()
        db.session.delete(droit)
        db.session.commit()
        bootstrap_rbac()
        ont = {r.code for r in Role.query.all() if any(p.code == "bilans:edit" for p in r.permissions)}
    assert {"direction", "finance", "responsable_secteur"} <= ont
    assert not {"accueil", "admin_tech", "animateur"} & ont


def test_voir_la_pedagogie_ne_permet_pas_d_ajouter_un_apprentissage(app, admin_client, lecteur):
    aid = _creer(app, "AtelierActivite", nom=f"Atelier {uuid.uuid4().hex[:6]}", secteur="Numérique")
    sid = _creer(app, "SessionActivite", atelier_id=aid, secteur="Numérique", date_session=dt.date(2026, 3, 4))
    source = _creer(app, "Objectif", titre="Utiliser la souris", type="operationnel")
    url = f"/pedagogie/parcours?session_id={sid}"
    html = lecteur.get(url).get_data(as_text=True)
    assert "add_apprentissage" not in html and "attach_suggestion" not in html
    for donnees in ({"action": "add_apprentissage", "titre": "Envoyer un mail"},
                    {"action": "attach_suggestion", "source_objectif_id": source}):
        assert lecteur.post("/pedagogie/parcours", data={"session_id": sid, **donnees}).status_code == 403
    assert _lire(app, "Objectif", "titre", session_id=sid) == []
    assert "add_apprentissage" in admin_client.get(url).get_data(as_text=True)
    admin_client.post("/pedagogie/parcours",
                      data={"session_id": sid, "action": "add_apprentissage", "titre": "Envoyer un mail"})
    assert _lire(app, "Objectif", "titre", session_id=sid) == ["Envoyer un mail"]
