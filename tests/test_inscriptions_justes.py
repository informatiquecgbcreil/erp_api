"""Inscriptions : compter chaque personne une fois, et n'activer que ce qui a eu lieu.

Constats 01 à 04 de l'audit fonctionnel de décembre 2026 :
- un enfant inscrit avec sa famille recevait un second bulletin ;
- un membre ajouté après coup n'était jamais facturé ;
- l'export lisait des règlements périmés ;
- une absence excusée ou une séance annulée activait l'inscription, et
  corriger le pointage ne revenait pas en arrière.
"""
import uuid
from datetime import date, timedelta
from io import BytesIO

import pytest

ANNEE = 2013  # campagne dédiée, et passée : les séances à venir ne comptent pas
BASE = "/inscriptions-annuelles"


def _suf():
    return uuid.uuid4().hex


@pytest.fixture(autouse=True)
def bareme(app):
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
        for code, montant in (("adhesion_individuelle", 7.0), ("adhesion_familiale", 10.0), ("participation", 30.0)):
            db.session.add(TarifBareme(annee_scolaire=ANNEE, type_tarif=code, montant=montant,
                                       date_debut=date(ANNEE - 1, 1, 1)))
        db.session.commit()


@pytest.fixture()
def ctx(app):
    with app.app_context():
        yield


def _donnees(nom, membres=(), *, ids=None, prenom="Élodie", **extra):
    """``membres`` : (prénom, date de naissance)."""
    return {
        "annee": ANNEE, "nom": nom, "prenom": prenom, "secteur_orienteur": "Adultes",
        "date_inscription": f"{ANNEE}-09-10",
        "type_inscription": "familiale" if membres else "individuelle",
        "membre_id": [str(x) for x in (ids or [""] * len(membres))],
        "membre_prenom": [m[0] for m in membres], "membre_nom": ["" for _ in membres],
        "membre_date_naissance": [m[1] for m in membres], "membre_lien": ["" for _ in membres], **extra,
    }


def _inscrire(c, nom, membres=(), *, fiche=True, **extra):
    from app.models import InscriptionAnnuelle

    assert c.post(f"{BASE}/nouvelle", data=_donnees(nom, membres, **extra)).status_code == 302
    i = InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE, nom=nom).one()
    if fiche:
        c.post(f"{BASE}/{i.id}/creer-participant", data={})
    return _relire(i.id)


def _relire(numero):
    from app.extensions import db
    from app.models import InscriptionAnnuelle

    db.session.expire_all()
    return db.session.get(InscriptionAnnuelle, numero)


def _seance(jour=date(ANNEE, 10, 3), **champs):
    from app.extensions import db
    from app.models import AtelierActivite, SessionActivite

    a = AtelierActivite(nom=f"Justes{_suf()}", secteur="Adultes", type_atelier="COLLECTIF")
    db.session.add(a)
    db.session.flush()
    s = SessionActivite(atelier_id=a.id, secteur="Adultes", session_type="COLLECTIF", date_session=jour,
                        heure_debut="14:00", heure_fin="16:00", statut="realisee", **champs)
    db.session.add(s)
    db.session.commit()
    return s


def _pointer(c, seance_id, participant_id, etat="present"):
    from app.models import PresenceActivite

    r = c.post(f"/activite/session/{seance_id}/emargement",
               data={"action": "emarger", "participant_id": participant_id, "presence_type": etat})
    assert r.status_code == 302
    return PresenceActivite.query.filter_by(session_id=seance_id, participant_id=participant_id).one().id


def _corps(r):
    return r.get_data(as_text=True)


# ------------------------------------------------ 01 : l'enfant de la famille

def test_un_enfant_inscrit_en_famille_nest_pas_a_regulariser(admin_client, ctx):
    from app.models import InscriptionAnnuelle
    from app.services.inscriptions_annuelles import participants_sans_bulletin, synthese

    nom = f"Fam{_suf()}"
    i = _inscrire(admin_client, nom, [("Léa", "2003-03-04")])
    enfant = i.membres[0].participant_id
    _pointer(admin_client, _seance().id, enfant)

    assert enfant not in {ligne["participant"].id for ligne in participants_sans_bulletin(ANNEE)}
    r = admin_client.post(f"{BASE}/a-regulariser/creer?annee={ANNEE}", data={"pid": [enfant]}, follow_redirects=True)
    assert "inscription familiale de Élodie" in _corps(r)
    assert InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE).count() == 1
    chiffres = synthese(ANNEE)
    assert (chiffres["personnes_couvertes"], chiffres["montant_du"]) == (2, 70.0)


def test_inscrire_depuis_la_fiche_de_lenfant_ouvre_le_bulletin_familial(admin_client, ctx):
    i = _inscrire(admin_client, f"Fam{_suf()}", [("Léa", "2003-03-04")])
    r = admin_client.get(f"{BASE}/nouvelle?annee={ANNEE}&participant_id={i.membres[0].participant_id}")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"{BASE}/{i.id}")


def test_un_membre_sans_fiche_se_reconnait_au_nom_sauf_homonyme(admin_client, ctx):
    from app.extensions import db
    from app.models import Participant
    from app.services.inscriptions_annuelles import bulletin_existant

    nom = f"Fam{_suf()}"
    i = _inscrire(admin_client, nom, [("Étienne", "2003-03-04")], fiche=False)
    meme = Participant(nom=nom.upper(), prenom="ETIENNE", date_naissance=date(2003, 3, 4))
    autre = Participant(nom=nom, prenom="Étienne", date_naissance=date(1960, 1, 1))
    db.session.add_all([meme, autre])
    db.session.commit()
    assert bulletin_existant(meme, ANNEE).id == i.id
    assert bulletin_existant(autre, ANNEE) is None, "le grand-père du même nom est une autre personne"


def test_un_nom_en_majuscule_accentuee_est_reconnu(admin_client, ctx):
    from app.extensions import db
    from app.models import Participant
    from app.services.inscriptions_annuelles import bulletin_existant

    nom = f"Évrard{_suf()}"
    i = _inscrire(admin_client, nom, fiche=False)
    p = Participant(nom=nom, prenom="Élodie")
    db.session.add(p)
    db.session.commit()
    assert bulletin_existant(p, ANNEE).id == i.id


def test_une_famille_desistee_ne_bloque_pas_lenfant(admin_client, ctx):
    from app.extensions import db
    from app.models import Participant
    from app.services.inscriptions_annuelles import bulletin_existant, participants_sans_bulletin

    i = _inscrire(admin_client, f"Fam{_suf()}", [("Léa", "2003-03-04")])
    enfant = i.membres[0].participant_id
    _pointer(admin_client, _seance().id, enfant)
    admin_client.post(f"{BASE}/{i.id}/statut", data={"action": "annuler"})
    db.session.expire_all()
    assert bulletin_existant(db.session.get(Participant, enfant), ANNEE) is None
    assert enfant in {ligne["participant"].id for ligne in participants_sans_bulletin(ANNEE)}


def test_une_personne_seulement_excusee_nest_pas_venue_sans_bulletin(admin_client, ctx):
    from app.extensions import db
    from app.models import Participant
    from app.services.inscriptions_annuelles import participants_sans_bulletin

    p = Participant(nom=f"Exc{_suf()}", prenom="Noé", created_secteur="Adultes")
    db.session.add(p)
    db.session.commit()
    _pointer(admin_client, _seance().id, p.id, "absent_excuse")
    assert p.id not in {ligne["participant"].id for ligne in participants_sans_bulletin(ANNEE)}


def test_le_guichet_reconnait_un_enfant_tape_a_la_main(admin_client, ctx):
    from app.models import InscriptionAnnuelle


    nom = f"Fam{_suf()}"
    _inscrire(admin_client, nom, [("Léa", "2003-03-04")])
    r = admin_client.post(f"{BASE}/nouvelle", data=_donnees(nom, prenom="LEA", ecran="simple", mode="plus_tard"))
    assert r.status_code == 200
    assert "inscription de Élodie" in _corps(r)
    assert InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE).count() == 1


# --------------------------------------------- 02 : le membre ajouté après coup

def _modifier(c, i, membres, ids, **extra):
    r = c.post(f"{BASE}/{i.id}/modifier", data=_donnees(i.nom, membres, ids=ids, **extra), follow_redirects=True)
    assert r.status_code == 200
    return _relire(i.id), _corps(r)


def test_un_membre_ajoute_recoit_sa_fiche_et_sa_participation(admin_client, ctx):
    from app.services.inscriptions_annuelles import encaisser, etat_reglement

    i = _inscrire(admin_client, f"Fam{_suf()}", [("Léa", "2003-03-04")])
    encaisser(i, 70.0)
    assert etat_reglement(_relire(i.id))["statut"] == "complet"

    i, _ = _modifier(admin_client, i, [("Léa", "2003-03-04"), ("Tom", "2006-01-02")], [i.membres[0].id, ""])
    tom = next(m for m in i.membres if m.prenom == "Tom").participant
    assert tom is not None and tom.foyer_id == i.foyer_id and tom.attend_premiere_participation
    etat = etat_reglement(i)
    assert (etat["du"], etat["regle"], etat["reste"], etat["statut"]) == (100.0, 70.0, 30.0, "partiel")

    # Réenregistrer sans rien ajouter ne facture rien de plus.
    i, _ = _modifier(admin_client, i, [(m.prenom, m.date_naissance.isoformat()) for m in i.membres],
                     [m.id for m in i.membres])
    assert etat_reglement(i)["du"] == 100.0 and len(i.membres) == 2


@pytest.mark.parametrize("deja_paye", [0.0, 37.0])
def test_une_inscription_qui_devient_familiale_na_quune_adhesion(admin_client, ctx, deja_paye):
    """7 + 30 seule, puis 10 + 2 x 30 en famille : jamais les deux adhésions."""
    from app.models import Cotisation
    from app.services.inscriptions_annuelles import encaisser, etat_reglement

    i = _inscrire(admin_client, f"Seule{_suf()}")
    if deja_paye:
        encaisser(i, deja_paye)
    titulaire = i.participant_id
    i, _ = _modifier(admin_client, _relire(i.id), [("Léa", "2003-03-04")], [""])
    etat = etat_reglement(i)
    assert (etat["du"], etat["regle"]) == (70.0, deja_paye), "ce qui est versé reste versé"
    assert sorted(c.type_cotisation for c in etat["cotisations"]) == ["adhesion_familiale", "participation", "participation"]
    assert not Cotisation.query.filter_by(participant_id=titulaire, type_cotisation="adhesion_individuelle").count()


def test_un_tarif_reduit_nest_pas_recalcule(admin_client, ctx):
    from app.extensions import db
    from app.services.inscriptions_annuelles import etat_reglement

    i = _inscrire(admin_client, f"Seule{_suf()}")
    next(c for c in etat_reglement(i)["cotisations"] if c.type_cotisation == "adhesion_individuelle").montant_du = 2.0
    db.session.commit()
    i, corps = _modifier(admin_client, _relire(i.id), [("Léa", "2003-03-04")], [""])
    assert etat_reglement(i)["du"] == 62.0
    assert "son montant reste à 2.00" in corps


def test_sans_fiche_rien_nest_cree_avant_lheure(admin_client, ctx):
    i = _inscrire(admin_client, f"Fam{_suf()}", [("Léa", "2003-03-04")], fiche=False)
    i, _ = _modifier(admin_client, i, [("Léa", "2003-03-04"), ("Tom", "")], [i.membres[0].id, ""])
    assert i.participant_id is None and [m.participant_id for m in i.membres] == [None, None]


# --------------------------------------------------- 03 : l'export à jour

def test_lexport_voit_un_paiement_saisi_ailleurs(admin_client, ctx):
    """Sans avoir rouvert la liste entre-temps."""
    from openpyxl import load_workbook

    from app.services.encaissements import enregistrer, ventiler
    from app.extensions import db
    from app.services.inscriptions_annuelles import etat_reglement

    nom = f"Exp{_suf()}"
    i = _inscrire(admin_client, nom)
    participation = next(c for c in etat_reglement(i)["cotisations"] if c.type_cotisation == "participation")
    e = enregistrer(30.0, "especes", date_encaissement=date.today(), libelle="Depuis la fiche",
                    participant_id=i.participant_id)
    ventiler(e, [participation])
    db.session.commit()
    assert _relire(i.id).reglement_statut == "rien", "le miroir est bien en retard : c'est le cas à tester"

    r = admin_client.get(f"{BASE}/export.xlsx?annee={ANNEE}")
    classeur = load_workbook(BytesIO(r.data))
    ligne = next(v for f in classeur for v in f.iter_rows(values_only=True) if nom in v)
    assert 30 in ligne and 7 in ligne, ligne


def test_lexport_refuse_de_sortir_des_chiffres_perimes(admin_client, ctx, monkeypatch):
    from app.inscriptions_annuelles import routes

    def panne(_annee):
        raise RuntimeError("base occupée")

    monkeypatch.setattr(routes, "rafraichir_reglements", panne)
    r = admin_client.get(f"{BASE}/export.xlsx?annee={ANNEE}")
    assert r.status_code == 302 and "export" not in r.headers["Location"]


# ------------------------------------------------- 04 : la première venue

def _etat(i):
    i = _relire(i.id)
    return i.statut, i.premiere_participation_le, i.participant.attend_premiere_participation


ATTENTE = ("en_attente", None, True)


def test_une_absence_excusee_nactive_rien(admin_client, ctx):
    i = _inscrire(admin_client, f"Abs{_suf()}")
    s = _seance()
    _pointer(admin_client, s.id, i.participant_id, "absent_excuse")
    assert _etat(i) == ATTENTE
    _pointer(admin_client, s.id, i.participant_id, "retard")
    assert _etat(i) == ("active", date(ANNEE, 10, 3), False)


@pytest.mark.parametrize("geste", ["excuser", "retirer", "annuler", "corbeille"])
def test_corriger_le_pointage_remet_en_attente(admin_client, ctx, geste):
    from app.extensions import db
    from app.models import SessionActivite

    i = _inscrire(admin_client, f"Cor{_suf()}")
    s = _seance()
    numero, atelier = s.id, s.atelier_id
    presence = _pointer(admin_client, numero, i.participant_id)
    assert _etat(i)[0] == "active"
    if geste in ("excuser", "retirer"):
        donnees = ({"action": "update_presence_type", "presence_type": "absent_excuse"} if geste == "excuser"
                   else {"action": "delete_presence"})
        admin_client.post(f"/activite/session/{numero}/emargement", data={**donnees, "presence_id": presence})
    else:
        s = db.session.get(SessionActivite, numero)
        s.statut, s.is_deleted = ("annulee", False) if geste == "annuler" else ("realisee", True)
        db.session.commit()
    assert _etat(i) == ATTENTE, f"{geste} : jamais venue (atelier {atelier})"

    if geste in ("annuler", "corbeille"):  # finalement elle a eu lieu
        s = db.session.get(SessionActivite, numero)
        s.statut, s.is_deleted = "realisee", False
        db.session.commit()
        assert _etat(i) == ("active", date(ANNEE, 10, 3), False)


def test_une_autre_venue_garde_linscription_active(admin_client, ctx):
    i = _inscrire(admin_client, f"Deux{_suf()}")
    premiere, seconde = _seance(), _seance(date(ANNEE, 11, 5))
    presence = _pointer(admin_client, premiere.id, i.participant_id)
    _pointer(admin_client, seconde.id, i.participant_id)
    admin_client.post(f"/activite/session/{premiere.id}/emargement",
                      data={"action": "delete_presence", "presence_id": presence})
    assert _etat(i) == ("active", date(ANNEE, 11, 5), False)


def test_une_seance_a_venir_compte_le_jour_venu(admin_client, ctx):
    from app.extensions import db
    from app.models import PresenceActivite
    from app.services.inscriptions_annuelles import rafraichir_statuts

    i = _inscrire(admin_client, f"Fut{_suf()}", [("Léa", "2003-03-04")])
    enfant = i.membres[0].participant_id
    s = _seance(date.today() + timedelta(days=5))
    db.session.add_all([PresenceActivite(session_id=s.id, participant_id=p) for p in (i.participant_id, enfant)])
    db.session.commit()
    assert _etat(i) == ATTENTE
    rafraichir_statuts(ANNEE)
    assert _etat(i) == ATTENTE

    # Le jour venu, sans que personne retouche la séance.
    from app.models import SessionActivite
    db.session.execute(SessionActivite.__table__.update().where(SessionActivite.id == s.id)
                       .values(date_session=date(ANNEE, 12, 1)))
    db.session.commit()
    assert rafraichir_statuts(ANNEE) == 2
    assert _etat(i) == ("active", date(ANNEE, 12, 1), False)
    assert not _relire(i.id).membres[0].participant.attend_premiere_participation


def test_une_fiche_sans_inscription_nattend_rien(admin_client, ctx):
    from app.extensions import db
    from app.models import Participant

    p = Participant(nom=f"Libre{_suf()}", prenom="Ana", created_secteur="Adultes")
    db.session.add(p)
    db.session.commit()
    s, pid = _seance(), p.id
    presence = _pointer(admin_client, s.id, pid)
    admin_client.post(f"/activite/session/{s.id}/emargement", data={"action": "delete_presence", "presence_id": presence})
    db.session.expire_all()
    assert not db.session.get(Participant, pid).attend_premiere_participation


def test_rattacher_une_fiche_seulement_excusee_la_laisse_en_attente(admin_client, ctx):
    from app.extensions import db
    from app.models import Participant

    p = Participant(nom=f"Rat{_suf()}", prenom="Élodie", created_secteur="Adultes")
    db.session.add(p)
    db.session.commit()
    _pointer(admin_client, _seance().id, p.id, "absent_excuse")
    i = _inscrire(admin_client, p.nom, fiche=False, participant_id=p.id)
    assert i.participant_id == p.id and _etat(i) == ATTENTE


# ------------------------------------------------- la liste à vérifier

def _traces_anciennes():
    """Ce que les anciens défauts ont pu laisser dans une base."""
    from app.extensions import db
    from app.models import Cotisation, Foyer, InscriptionAnnuelle, InscriptionAnnuelleMembre, Participant

    suf = _suf()
    mere, enfant, excuse = (Participant(nom=f"{x}{suf}", prenom=x, created_secteur="Adultes") for x in ("Mere", "Enfant", "Excuse"))
    foyer = Foyer(nom="F")
    db.session.add_all([mere, enfant, excuse, foyer])
    db.session.flush()
    commun = {"annee_scolaire": ANNEE, "date_inscription": date(ANNEE, 9, 1), "secteur_orienteur": "Adultes"}
    famille = InscriptionAnnuelle(nom=mere.nom, prenom="Mere", type_inscription="familiale", participant_id=mere.id,
                                  foyer_id=foyer.id, statut="en_attente", **commun)
    famille.membres = [InscriptionAnnuelleMembre(prenom="Enfant", nom=enfant.nom, participant_id=enfant.id),
                       InscriptionAnnuelleMembre(prenom="Oublie", nom=f"Oublie{suf}", ordre=1)]
    double = InscriptionAnnuelle(nom=enfant.nom, prenom="Enfant", participant_id=enfant.id, statut="en_attente",
                                 **{**commun, "secteur_orienteur": "Jeunesse"})
    fausse = InscriptionAnnuelle(nom=excuse.nom, prenom="Excuse", participant_id=excuse.id, statut="active",
                                 premiere_participation_le=date(ANNEE, 10, 1), **commun)
    db.session.add_all([famille, double, fausse])
    db.session.add(Cotisation(annee_scolaire=ANNEE, type_cotisation="participation", participant_id=mere.id,
                              montant_du=30.0, date_reference=date(ANNEE, 9, 1)))
    db.session.commit()
    return suf, famille.id, double.id, fausse.id


def test_la_liste_montre_les_trois_erreurs_sans_rien_corriger(admin_client, ctx):
    suf, famille, double, fausse = _traces_anciennes()
    page = _corps(admin_client.get(f"{BASE}/a-verifier?annee={ANNEE}"))
    assert "Inscrites deux fois (1)" in page and f"Enfant Enfant{suf}" in page
    assert f"{BASE}/{famille}\"" in page and f"{BASE}/{double}\"" in page
    assert f"Oublie Oublie{suf}</strong>, sans fiche" in page
    assert f"Enfant Enfant{suf}</strong>, sans participation" in page
    assert "sans aucune venue (1)" in page
    assert (_relire(double).statut, _relire(fausse).statut) == ("en_attente", "active"), "rien ne change tout seul"
    assert "vérifier (3)" in _corps(admin_client.get(f"{BASE}/?annee={ANNEE}"))


def test_remettre_en_attente_a_la_main(admin_client, ctx):
    *_, fausse = _traces_anciennes()
    admin_client.post(f"{BASE}/{fausse}/remettre-en-attente")
    assert _etat(_relire(fausse)) == ATTENTE

    vraie = _inscrire(admin_client, f"Vraie{_suf()}")
    _pointer(admin_client, _seance().id, vraie.participant_id)
    r = admin_client.post(f"{BASE}/{vraie.id}/remettre-en-attente", follow_redirects=True)
    assert "rien à changer" in _corps(r) and _etat(vraie)[0] == "active"


def test_un_autre_secteur_est_signale_sans_etre_ouvert(app, admin_client, ctx):
    from app.inscriptions_annuelles import routes  # noqa: F401 — charge les écrans
    from app.models import InscriptionAnnuelle
    from app.services.inscriptions_a_verifier import a_verifier

    _, famille, double, _ = _traces_anciennes()
    listes = a_verifier(ANNEE, InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE, secteur_orienteur="Jeunesse").all())
    assert [(len(x["bulletins"]), x["bulletins"][0].id, x["ailleurs"]) for x in listes["deux_fois"]] == [(1, double, 1)]
    assert not listes["non_factures"] and not listes["jamais_venues"]


def test_une_campagne_saine_na_rien_a_verifier(admin_client, ctx):
    from app.models import InscriptionAnnuelle
    from app.services.inscriptions_a_verifier import a_verifier

    i = _inscrire(admin_client, f"Saine{_suf()}", [("Léa", "2003-03-04"), ("Tom", "")])
    _pointer(admin_client, _seance().id, i.participant_id)
    assert a_verifier(ANNEE, InscriptionAnnuelle.query.filter_by(annee_scolaire=ANNEE).all())["nb"] == 0
    assert "Rien à vérifier" in _corps(admin_client.get(f"{BASE}/a-verifier?annee={ANNEE}"))


def test_lemargement_connait_linscription_de_la_famille(admin_client, ctx):
    from app.services.emargement import situations

    i = _inscrire(admin_client, f"Fam{_suf()}", [("Léa", "2003-03-04")])
    enfant, s = i.membres[0].participant_id, _seance()
    _pointer(admin_client, s.id, enfant)
    assert situations(s, [enfant])[enfant]["bulletin"] is True
    assert "Pas de bulletin" not in _corps(admin_client.get(f"/activite/session/{s.id}/emargement?vue=complete"))
