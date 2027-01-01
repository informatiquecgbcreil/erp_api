"""La liste et l'export des inscriptions restent rapides quand le centre grossit.

Chaque bulletin relisait seul ses tarifs, sa famille, ses cotisations et ses
versements : environ six questions à la base par famille, 3 à 4 secondes
d'attente pour 600 inscriptions. Tout est désormais lu en une fois, et les
montants doivent rester les mêmes au centime.
"""
import uuid
from contextlib import contextmanager
from datetime import date

import pytest
from sqlalchemy import event

ANNEE = 2011  # campagne qu'aucune autre suite n'utilise
BASE = "/inscriptions-annuelles"


@pytest.fixture(autouse=True)
def campagne_vide(app):
    with app.app_context():
        from app.extensions import db
        from app.models import Cotisation, Encaissement, InscriptionAnnuelle, TarifBareme

        for i in InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE):
            # SQLite redonne les numéros libérés : l'argent d'un test passerait au suivant.
            Encaissement.query.filter_by(inscription_annuelle_id=i.id).update({"inscription_annuelle_id": None})
            db.session.delete(i)
        for c in Cotisation.query.filter_by(annee_scolaire=ANNEE):
            db.session.delete(c)
        TarifBareme.query.filter_by(annee_scolaire=ANNEE).delete()
        # Deux tarifs dans l'année : le second ne vaut qu'à partir de janvier.
        for debut, montants in ((date(ANNEE, 7, 1), (7, 10, 30)), (date(ANNEE + 1, 1, 1), (5, 8, 20))):
            for code, montant in zip(("adhesion_individuelle", "adhesion_familiale", "participation"), montants):
                db.session.add(TarifBareme(annee_scolaire=ANNEE, type_tarif=code, montant=montant, date_debut=debut))
        db.session.commit()


def _famille(rang, *, tag):
    """Dix situations différentes, reprises en boucle."""
    from app.extensions import db
    from app.models import (AtelierActivite, Cotisation, Encaissement, Foyer, InscriptionAnnuelle, InscriptionAnnuelleDispo,
                            InscriptionAnnuelleMembre, Paiement, Participant)

    cas, nom = rang % 10, f"Rapide{tag}-{rang:03d}"
    familiale, fiche = cas in (3, 4, 5, 6), cas not in (0, 1, 9)
    jour = date(ANNEE + 1, 1, 15) if cas in (1, 4) else date(ANNEE, 9, 10)
    atelier = AtelierActivite(nom=f"Atelier {nom}", secteur="Adultes")
    i = InscriptionAnnuelle(
        annee_scolaire=ANNEE, nom=nom, prenom="Zoé", date_inscription=jour, secteur_orienteur="Adultes", ateliers=[atelier],
        type_inscription="familiale" if familiale else "individuelle", statut="annulee" if cas == 9 else "saisie",
        benevolat_souhaite=True, disponibilites=[InscriptionAnnuelleDispo(jour="lundi", demi_journee="matin")])
    db.session.add(i)
    personnes = [Participant(nom=nom, prenom="Zoé")] if fiche else []
    if familiale:
        enfants = [Participant(nom=nom, prenom=p) for p in ("Léa", "Noé")]
        foyer = Foyer(nom=nom)
        db.session.add_all([foyer, *enfants])
        db.session.flush()
        personnes += enfants
        i.foyer_id = foyer.id
        i.membres = [InscriptionAnnuelleMembre(nom=nom, prenom=p.prenom, participant_id=p.id, ordre=n)
                     for n, p in enumerate(enfants)]
    db.session.add_all(personnes)
    db.session.flush()
    if fiche:
        i.participant_id = personnes[0].id

    def recu(montant, **champs):
        e = Encaissement(montant=montant, mode="especes", date_encaissement=jour, inscription_annuelle_id=i.id, **champs)
        db.session.add(e)
        db.session.flush()
        return e

    if cas == 0:  # payé au guichet, pas encore de fiche
        recu(20)
    if cas == 1:  # une erreur annulée par une écriture inverse
        e = recu(25)
        recu(-25, origine_id=e.id)
    if fiche and cas != 8:  # le 8 a une fiche mais rien de facturé
        reel = recu(200 if cas == 5 else 15)
        lignes = [Cotisation(annee_scolaire=ANNEE, type_cotisation="participation", participant_id=p.id, montant_du=30,
                             date_reference=jour) for p in personnes]
        # Le 6 : une adhésion portée à la fois par la personne et par le foyer.
        lignes.append(Cotisation(
            annee_scolaire=ANNEE, date_reference=jour, montant_du=10 if familiale else 7,
            type_cotisation="adhesion_familiale" if familiale else "adhesion_individuelle",
            participant_id=personnes[0].id if not familiale or cas == 6 else None,
            foyer_id=i.foyer_id if familiale else None))
        for c in lignes:
            if cas == 5 or c is lignes[0]:
                c.paiements = [Paiement(montant=c.montant_du if cas == 5 else 15, date_paiement=jour, mode="especes",
                                        encaissement=reel)]
        # Le même foyer, une autre année : ne doit jamais se mélanger.
        lignes.append(Cotisation(annee_scolaire=ANNEE - 1, type_cotisation="participation", montant_du=99,
                                 participant_id=personnes[0].id, date_reference=date(ANNEE - 1, 9, 10)))
        db.session.add_all(lignes)
    return i


def _campagne(app, nombre, depuis=0):
    from app.extensions import db

    with app.app_context():
        tag = uuid.uuid4().hex[:8]
        for rang in range(depuis, depuis + nombre):
            _famille(rang, tag=tag)
        db.session.commit()


@contextmanager
def _questions(app):
    """Compte les questions posées à la base."""
    from app.extensions import db

    compte = []

    def noter(*args):
        compte.append(args[2])

    with app.app_context():
        moteur = db.engine
    event.listen(moteur, "before_cursor_execute", noter)
    try:
        yield compte
    finally:
        event.remove(moteur, "before_cursor_execute", noter)


def test_les_montants_sont_les_memes_au_centime(app):
    from app.models import InscriptionAnnuelle
    from app.services.inscriptions_annuelles import ReglementsDeLAnnee, calculer_cout, etat_reglement

    _campagne(app, 20)
    with app.app_context():
        lectures, vus = ReglementsDeLAnnee(ANNEE), set()
        for i in InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE):
            seul, groupe = etat_reglement(i), etat_reglement(i, lectures)
            assert groupe == seul, i.nom
            assert calculer_cout(i, lectures=lectures) == calculer_cout(i), i.nom
            vus.add((seul["source"], seul["statut"], seul["du"], seul["trop_percu"] > 0))
        # La comparaison n'a de valeur que si les situations sont vraiment différentes.
        assert len(vus) >= 6, vus


def test_la_liste_recopie_les_bons_montants(app):
    from app.extensions import db
    from app.models import InscriptionAnnuelle
    from app.services.inscriptions_annuelles import rafraichir_reglements

    _campagne(app, 10)
    with app.app_context():
        assert rafraichir_reglements(ANNEE) == 9  # tous sauf l'inscription annulée
        assert rafraichir_reglements(ANNEE) == 0  # rien à refaire
        db.session.expire_all()
        lus = [(i.reglement_statut, i.reglement_du, i.reglement_montant) for i in
               InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE).order_by(InscriptionAnnuelle.nom)]
    assert lus == [
        ("partiel", 37, 20), ("rien", 25, 0), ("partiel", 37, 15), ("partiel", 100, 15), ("partiel", 100, 15),
        ("complet", 100, 100), ("partiel", 100, 15), ("partiel", 37, 15), ("rien", 37, 0), ("rien", None, None)]


@pytest.mark.parametrize("adresse", [f"{BASE}/?annee={ANNEE}&vue=complete", f"{BASE}/export.xlsx?annee={ANNEE}"])
def test_dix_fois_plus_dinscrits_autant_de_questions(app, admin_client, adresse):
    _campagne(app, 10)
    admin_client.get(adresse)  # premier passage : il écrit les montants
    with _questions(app) as peu:
        assert admin_client.get(adresse).status_code == 200
    _campagne(app, 60, depuis=10)
    admin_client.get(adresse)
    with _questions(app) as beaucoup:
        assert admin_client.get(adresse).status_code == 200
    assert len(beaucoup) <= len(peu) + 5, (len(peu), len(beaucoup))


def test_la_nouvelle_liste_aussi(app):
    """Même règle pour la nouvelle interface."""
    from app.extensions import db
    from app.models import Role, User, UserDashboardPreference

    email = f"rapide-{uuid.uuid4().hex[:8]}@ex.org"
    with app.app_context():
        u = User(email=email, nom="Accueil rapide", roles=[Role.query.filter_by(code="direction").one()])
        u.set_password("mot-de-passe-long")
        db.session.add(u)
        db.session.flush()
        db.session.add(UserDashboardPreference(user_id=u.id, interface="nouvelle"))
        db.session.commit()
    c, adresse = app.test_client(), f"{BASE}/?annee={ANNEE}"
    c.post("/", data={"email": email, "password": "mot-de-passe-long"})
    _campagne(app, 10)
    assert 'data-interface="nouvelle"' in c.get(adresse).get_data(as_text=True)
    with _questions(app) as peu:
        c.get(adresse)
    _campagne(app, 60, depuis=10)
    c.get(adresse)
    with _questions(app) as beaucoup:
        assert c.get(adresse).status_code == 200
    assert len(beaucoup) <= len(peu) + 5, (len(peu), len(beaucoup))
