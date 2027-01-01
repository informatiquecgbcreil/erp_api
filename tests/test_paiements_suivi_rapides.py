"""La recherche de paiement et « À traiter » restent rapides quand le centre grossit.

La recherche repart à chaque pause de frappe : elle relisait le tarif et les
versements de chaque inscription sans fiche (329 questions à la base pour 100
inscriptions). « À traiter » relisait chaque orientation et chaque projet un
par un (près de 1 000 questions).
"""
import re
import uuid
from datetime import date, timedelta

from test_impayes_qualite_rapides import _questions
from test_nouvelle_interface import _essayer, comptes_fermes_ensuite  # noqa: F401

ANNEE = 2007  # année scolaire qu'aucune autre suite n'utilise


def _bulletins(app, nombre, tag):
    """Des inscriptions sans fiche à 15 €, la première réglée à moitié, la deuxième en entier."""
    from app.extensions import db
    from app.models import AtelierActivite, Encaissement, InscriptionAnnuelle, TarifBareme
    from app.services.inscriptions_annuelles import appliquer_ateliers

    with app.app_context():
        if not TarifBareme.query.filter_by(annee_scolaire=ANNEE).first():
            for code, montant in (("adhesion_individuelle", 5), ("participation", 10)):
                db.session.add(TarifBareme(annee_scolaire=ANNEE, type_tarif=code, montant=montant, date_debut=date(2000, 1, 1)))
        atelier = AtelierActivite(nom="Couture " + tag, secteur=tag)
        db.session.add(atelier)
        db.session.flush()
        for n in range(nombre):
            b = InscriptionAnnuelle(annee_scolaire=ANNEE, prenom="Lea", nom=f"{tag}n{n}", date_inscription=date.today(),
                                    type_inscription="individuelle", created_secteur=tag, secteur_orienteur=tag)
            db.session.add(b)
            appliquer_ateliers(b, [str(atelier.id)])
            db.session.flush()
            if n < 2:
                db.session.add(Encaissement(inscription_annuelle_id=b.id, montant=(7.5, 15)[n], mode="especes", date_encaissement=date.today()))
        db.session.commit()


def test_chercher_un_paiement_sans_question_par_inscription(app):
    accueil = _essayer(app, "accueil", None)[0]
    petit, grand = "Peu" + uuid.uuid4().hex[:8], "Gros" + uuid.uuid4().hex[:8]

    def chercher(q):
        r = accueil.get("/paiements/chercher", query_string={"annee": ANNEE, "q": q}, headers={"X-Appel": "1"})
        assert r.status_code == 200
        return r.get_data(as_text=True)

    _bulletins(app, 3, petit)
    chercher(petit)
    with _questions(app) as peu:
        page = chercher(petit)
    # Les sommes ne bougent pas : 7,50 € restent, celui qui a tout réglé n'y est plus.
    assert f"{petit}n0" in page and "7,50" in page
    assert f"{petit}n1" not in page
    assert f"{petit}n2" in page and re.search(r"\b15\s€", page)

    _bulletins(app, 40, grand)
    with _questions(app) as beaucoup:
        page = chercher(grand)
    assert f"{grand}n39" in page
    assert len(beaucoup) <= len(peu) + 3, (len(peu), len(beaucoup))


def _a_traiter(app, nombre, tag):
    """Un peu de tout ce que « À traiter » surveille, ``nombre`` fois."""
    from app.extensions import db
    from app.models import (ChargeProjet, Depense, LigneBudget, OrientationAccesDroit, Partenaire, Participant, ProduitProjet,
                            Projet, ProjetAction, ProjetJalon, Subvention, SubventionProjet, SuiviRappel, User)

    hier = date.today() - timedelta(days=1)
    with app.app_context():
        for n in range(nombre):
            nom = f"{tag}-{n}"
            auteur = User(email=f"{nom}@ex.org".lower(), nom="Auteur " + nom, password_hash="x")
            p = Participant(nom="Nom" + nom, prenom="Ana", created_secteur=tag)
            part = Partenaire(nom="Partenaire " + nom)
            projet = Projet(nom="Projet " + nom, secteur=tag)
            sub = Subvention(nom="Sub " + nom, secteur=tag, annee_exercice=date.today().year)
            db.session.add_all([auteur, p, part, projet, sub])
            db.session.flush()
            charge = ChargeProjet(projet_id=projet.id, libelle="Charge " + nom, montant_previsionnel=10)
            db.session.add_all([
                charge, SubventionProjet(projet_id=projet.id, subvention_id=sub.id),
                LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle="L", montant_base=1, montant_reel=1),
                ProduitProjet(projet_id=projet.id, financeur="Financeur " + nom, montant_accorde=6, montant_recu=2),
                ProjetJalon(projet_id=projet.id, libelle="Jalon " + nom, date_echeance=hier),
                ProjetAction(projet_id=projet.id, titre="Action " + nom, statut="en_cours", date_fin=hier),
                OrientationAccesDroit(participant_id=p.id, partenaire_id=part.id, domaine="autre", demande="Aide",
                                      date_orientation=hier, secteur=tag, statut="a_rappeler"),
                SuiviRappel(titre="Rappel " + nom, secteur=tag, echeance=hier, created_by_user_id=auteur.id)])
            db.session.flush()
            db.session.add_all([Depense(libelle="D1 " + nom, montant=12, charge_projet_id=charge.id, statut="valide"),
                                Depense(libelle="D2 " + nom, montant=50, charge_projet_id=charge.id, statut="valide", est_supprimee=True)])
        db.session.commit()


def test_a_traiter_dit_tout_sans_question_par_ligne(app, admin_client):
    petit, grand = "Suivi" + uuid.uuid4().hex[:8], "Suivi" + uuid.uuid4().hex[:8]
    _a_traiter(app, 2, petit)
    _a_traiter(app, 20, grand)
    admin_client.get(f"/suivi-rappels?secteur={petit}")
    with _questions(app) as peu:
        page = admin_client.get(f"/suivi-rappels?secteur={petit}").get_data(as_text=True)
    with _questions(app) as beaucoup:
        assert admin_client.get(f"/suivi-rappels?secteur={grand}").status_code == 200
    assert len(beaucoup) <= len(peu) + 3, (len(peu), len(beaucoup))
    for n in (0, 1):
        nom = f"{petit}-{n}"
        for attendu in (f"Rappel {nom}", f"Créé par : Auteur {nom}", f"Suivi orientation : Nom{nom}", f"Partenaire {nom}",
                        f"Action {nom}", f"Jalon {nom}", f"Charge {nom}", f"Financeur {nom}"):
            assert attendu in page, attendu
    # La dépense mise à la corbeille ne compte pas dans l'engagé (12 €, pas 62 €).
    assert re.search(r"Engagé : 12", page) and not re.search(r"Engagé : 62", page)
    assert "Reste à financer sur projet" in page


def test_a_traiter_signale_encore_les_indicateurs(app, admin_client):
    """Seuls les projets sans indicateur actif sont sautés."""
    from app.extensions import db
    from app.models import Projet, ProjetIndicateur

    tag = "Suivi" + uuid.uuid4().hex[:8]
    with app.app_context():
        for nom, actif in (("Suivi", True), ("Eteint", False)):
            projet = Projet(nom=f"{nom} {tag}", secteur=tag)
            db.session.add(projet)
            db.session.flush()
            db.session.add(ProjetIndicateur(projet_id=projet.id, code="participants_uniques", label=f"Indicateur {nom} {tag}", is_active=actif))
        db.session.commit()
    page = admin_client.get(f"/suivi-rappels?secteur={tag}").get_data(as_text=True)
    assert f"Indicateur Suivi {tag}" in page and f"Indicateur Eteint {tag}" not in page
