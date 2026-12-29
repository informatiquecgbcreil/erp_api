"""Caisse : état théorique, comptage, dépôts.

Vocabulaire (repris dans le glossaire) :
- fond de caisse : la somme permanente laissée dans la boîte pour rendre
  la monnaie — elle ne se dépose jamais à la banque ;
- théorique : ce qu'il DEVRAIT y avoir dans la boîte d'après les saisies
  (fond + encaissements − dépôts ± ajustements) ;
- arrêté de caisse (comptage) : on compte physiquement et on compare au
  théorique ; l'écart éventuel est tracé et le théorique réaligné ;
- dépôt : la recette part à la banque, le fond reste.

Les encaissements sont LUS depuis les écritures d'encaissement (espèces /
chèque, y compris les sommes reçues sur un bulletin avant la fiche et les
règlements de location) et les dons en numéraire non annulés : la caisse
n'exige aucune re-saisie. Un montant non fini (NaN, infini) hérité d'une
ancienne version est exclu du calcul et signalé (Contrôle -> Anomalies de
montants) au lieu de rendre toute la caisse incalculable.
"""
from __future__ import annotations

import json
from datetime import date

from app.extensions import db
from app.models import CaisseMouvement, Don, Encaissement


# Clé du verrou transactionnel PostgreSQL qui sérialise les écritures de caisse.
VERROU_CAISSE = 724001


def verrouiller_caisse() -> None:
    """Sérialise fond, comptage et dépôt jusqu'à la fin de la transaction.

    Sans lui, deux dépôts envoyés en même temps (double clic) lisaient le même
    théorique et passaient tous les deux : caisse négative. À appeler AVANT de
    lire l'état de la caisse ; le verrou tombe au commit ou au rollback.
    SQLite (tests, poste isolé) sérialise déjà les écritures.
    """
    if db.session.get_bind().dialect.name == "postgresql":
        db.session.execute(db.text("SELECT pg_advisory_xact_lock(:cle)"), {"cle": VERROU_CAISSE})


def _somme(query) -> float:
    return round(float(query.scalar() or 0.0), 2)


BORNE = 1_000_000


def _fini(colonne):
    """Exclut NaN et l'infini : NaN est « plus grand que tout » pour
    PostgreSQL, et stocké NULL par SQLite (déjà ignoré par SUM)."""
    return colonne.between(-BORNE, BORNE)


def encaissements(canal: str) -> float:
    """Total des encaissements du canal (especes|cheque) depuis l'origine."""
    regl = _somme(
        db.session.query(db.func.sum(Encaissement.montant)).filter(
            Encaissement.mode == canal,
            Encaissement.hors_caisse.is_(False),
            _fini(Encaissement.montant),
        )
    )
    dons = _somme(
        db.session.query(db.func.sum(Don.montant)).filter(
            Don.mode_versement == canal,
            Don.forme_don == "numeraire",
            # Un don annulé AVEC correction de caisse reste compté : la
            # correction datée du jour l'équilibre, l'historique ne bouge pas.
            # (Les annulations antérieures, sans correction, restent exclues.)
            db.or_(Don.est_annule.is_(False), Don.annulation_mouvement_id.isnot(None)),
            _fini(Don.montant),
        )
    )
    return round(regl + dons, 2)


def fond_de_caisse() -> float:
    """Le dernier fond de caisse défini (0 si jamais défini)."""
    dernier = (
        CaisseMouvement.query
        .filter(CaisseMouvement.type_mouvement == "fond", _fini(CaisseMouvement.montant))
        .order_by(CaisseMouvement.date_mouvement.desc(), CaisseMouvement.id.desc())
        .first()
    )
    return round(float(dernier.montant), 2) if dernier else 0.0


def _mouvements_somme(type_mouvement: str, canal: str) -> float:
    return _somme(
        db.session.query(db.func.sum(CaisseMouvement.montant)).filter(
            CaisseMouvement.type_mouvement == type_mouvement,
            CaisseMouvement.canal == canal,
            _fini(CaisseMouvement.montant),
        )
    )


def etat_caisse() -> dict:
    """L'état complet de la caisse pour l'écran."""
    enc_especes = encaissements("especes")
    enc_cheques = encaissements("cheque")
    depots_especes = _mouvements_somme("depot", "especes")
    depots_cheques = _mouvements_somme("depot", "cheque")
    ajust_especes = _mouvements_somme("ajustement", "especes")
    fond = fond_de_caisse()

    theorique_especes = round(fond + enc_especes - depots_especes + ajust_especes, 2)
    ajust_cheques = _mouvements_somme("ajustement", "cheque")
    # Un chèque parti à la banque puis revenu impayé se contre-passe : la somme
    # est annulée, mais il n'était plus dans la caisse. Sans ceci, l'annulation
    # retirait la même somme aux chèques qui, eux, attendent encore.
    cheques_en_attente = round(enc_cheques - depots_cheques + ajust_cheques + _annules_apres_depot(), 2)

    dernier_comptage = (
        CaisseMouvement.query
        .filter(CaisseMouvement.type_mouvement == "comptage")
        .order_by(CaisseMouvement.date_mouvement.desc(), CaisseMouvement.id.desc())
        .first()
    )

    return {
        "fond": fond,
        "encaissements_especes": enc_especes,
        "encaissements_cheques": enc_cheques,
        "depots_especes": depots_especes,
        "depots_cheques": depots_cheques,
        "ajustements_especes": ajust_especes,
        "theorique_especes": theorique_especes,
        "recette_deposable": round(max(0.0, theorique_especes - fond), 2),
        "cheques_en_attente": cheques_en_attente,
        "dernier_comptage": dernier_comptage,
        # Sommes anciennes dont le mode ou la prise en compte reste à trancher.
        # (Une somme annulée par contre-passation n'est plus à trancher.)
        "a_qualifier": _somme(db.session.query(db.func.sum(Encaissement.montant)).filter(
            Encaissement.a_qualifier.is_(True), Encaissement.origine_id.is_(None),
            ~Encaissement.contre_passations.any(), _fini(Encaissement.montant))),
        "nb_a_qualifier": Encaissement.query.filter(
            Encaissement.a_qualifier.is_(True), Encaissement.origine_id.is_(None),
            ~Encaissement.contre_passations.any()).count(),
        "nb_a_rapprocher": _nb_a_rapprocher(),
        "nb_anomalies": nombre_anomalies(),
    }


def _nb_a_rapprocher() -> int:
    from app.models import RapprochementBulletin
    try:
        return RapprochementBulletin.query.filter(db.or_(
            db.and_(RapprochementBulletin.classement == "a_rapprocher", RapprochementBulletin.decision.is_(None)),
            RapprochementBulletin.controle.in_(("doublon_a_annuler", "a_verifier")))).count()
    except Exception:  # noqa: BLE001 — table pas encore migrée
        db.session.rollback()
        return 0


# ---------------------------------------------------------------------------
# Chèques : un par un
# ---------------------------------------------------------------------------

def _annules_apres_depot() -> float:
    """Chèques dont on sait qu'ils sont partis à la banque, puis annulés."""
    origine = db.aliased(Encaissement)
    reglements = _somme(
        db.session.query(db.func.sum(Encaissement.montant))
        .join(origine, origine.id == Encaissement.origine_id)
        .filter(Encaissement.mode == "cheque", Encaissement.hors_caisse.is_(False),
                origine.depot_id.isnot(None), _fini(Encaissement.montant)))
    dons = _somme(db.session.query(db.func.sum(Don.montant)).filter(
        Don.depot_id.isnot(None), Don.annulation_mouvement_id.isnot(None), _fini(Don.montant)))
    return round(dons - reglements, 2)


def _payeur(encaissement: Encaissement) -> str:
    """Le nom écrit sur l'écran à côté du chèque, pour le reconnaître."""
    p, bulletin = encaissement.participant, encaissement.inscription_annuelle
    if p is not None:
        return f"{p.prenom or ''} {p.nom or ''}".strip()
    if bulletin is not None:
        return bulletin.nom_complet
    return encaissement.libelle or "Payeur non précisé"


def _fiche_encaissement(e: Encaissement) -> dict:
    return {"cle": f"e{e.id}", "ligne": e, "nom": _payeur(e), "numero": e.numero_cheque or "", "date": e.date_encaissement}


def _fiche_don(d: Don) -> dict:
    nom = f"{d.donateur_prenom or ''} {d.donateur_nom or ''}".strip()
    return {"cle": f"d{d.id}", "ligne": d, "nom": f"{nom} (don)", "numero": "", "date": d.date_don}


def cheques_a_deposer() -> dict:
    """Les chèques qui attendent la banque, un par un.

    ``liste`` : ceux qui sont dans la caisse. ``anciens`` : ceux qui sont déjà
    partis, d'après les dépôts qui ne disaient pas quels chèques ils
    contenaient (avant ce suivi, ou depuis l'écran complet). On suppose alors
    que les plus anciens sont partis d'abord. C'est une déduction : ``anciens``
    reste consultable, pour qui aurait encore un de ces chèques en main.
    ``attente`` est le total de la caisse, le seul qui fasse foi ; ``ecart`` ce
    que la liste compte en plus (positif) ou en moins (négatif).
    """
    attente = etat_caisse()["cheques_en_attente"]
    annules = dict(db.session.query(Encaissement.origine_id, db.func.sum(Encaissement.montant))
                   .filter(Encaissement.origine_id.isnot(None), Encaissement.mode == "cheque",
                           _fini(Encaissement.montant)).group_by(Encaissement.origine_id))
    lignes = []
    for e in (Encaissement.query.options(db.joinedload(Encaissement.participant),
                                         db.joinedload(Encaissement.inscription_annuelle))
              .filter(Encaissement.mode == "cheque", Encaissement.hors_caisse.is_(False), Encaissement.depot_id.is_(None),
                      Encaissement.origine_id.is_(None), Encaissement.montant > 0, _fini(Encaissement.montant))):
        reste = round(float(e.montant) + float(annules.get(e.id) or 0), 2)
        if reste > 0.009:
            lignes.append({**_fiche_encaissement(e), "montant": reste})
    for d in Don.query.filter(Don.mode_versement == "cheque", Don.forme_don == "numeraire", Don.est_annule.is_(False),
                              Don.depot_id.is_(None), Don.montant > 0, _fini(Don.montant)):
        lignes.append({**_fiche_don(d), "montant": round(float(d.montant), 2)})
    lignes.sort(key=lambda c: (c["date"], c["ligne"].created_at, c["cle"]))

    deja_partis = round(sum(c["montant"] for c in lignes) - attente, 2)
    liste, anciens = [], []
    for c in lignes:
        if c["montant"] <= deja_partis + 0.009:
            anciens.append(c)
            deja_partis = round(deja_partis - c["montant"], 2)
        else:
            liste.append(c)
    return {"liste": liste, "anciens": anciens, "attente": attente, "ecart": deja_partis}


def cheques_du_depot(lignes_depot) -> list[dict]:
    """Les chèques cochés dans ce dépôt (vide pour un dépôt global). Annulé, il
    les a rendus à la caisse : la liste se relit alors dans l'annulation."""
    lignes = []
    for m in lignes_depot:
        if m.canal != "cheque":
            continue
        if m.annulation is None:
            du_depot = (Encaissement.depot_id == m.id, Don.depot_id == m.id)
        else:
            cles = json.loads(m.annulation.detail or "[]")
            du_depot = tuple(modele.id.in_([int(c[1:]) for c in cles if c[0] == lettre])
                             for modele, lettre in ((Encaissement, "e"), (Don, "d")))
        lignes += [{**_fiche_encaissement(e), "montant": round(float(e.montant), 2)}
                   for e in Encaissement.query.filter(du_depot[0], Encaissement.origine_id.is_(None))]
        lignes += [{**_fiche_don(d), "montant": round(float(d.montant), 2)} for d in Don.query.filter(du_depot[1])]
    return sorted(lignes, key=lambda c: (c["date"], c["cle"]))


def lignes_du_depot(mouvement: CaisseMouvement) -> list[CaisseMouvement]:
    """Espèces et chèques partis ensemble : ils portent le même horodatage."""
    return (CaisseMouvement.query
            .filter(CaisseMouvement.type_mouvement == "depot", CaisseMouvement.origine_id.is_(None),
                    CaisseMouvement.date_mouvement == mouvement.date_mouvement,
                    CaisseMouvement.created_at == mouvement.created_at)
            .order_by(CaisseMouvement.id).all()) or [mouvement]


def comptage_depuis(mouvement: CaisseMouvement) -> CaisseMouvement | None:
    """Le premier comptage saisi après ce mouvement (l'ordre de saisie, pas la
    date : un comptage s'aligne sur tout ce qui est déjà noté)."""
    return (CaisseMouvement.query.filter(CaisseMouvement.type_mouvement == "comptage", CaisseMouvement.id > mouvement.id)
            .order_by(CaisseMouvement.id).first())


def annuler_depot(mouvement: CaisseMouvement, motif: str, *, user_id: int | None = None) -> dict:
    """Annule tout le dépôt par écriture inverse : rien ne s'efface du journal.

    Les chèques attendent de nouveau la banque. Les espèces reviennent dans le
    théorique, SAUF si la caisse a été comptée depuis : le comptage a déjà
    aligné le théorique sur le contenu réel de la boîte. Les rajouter les
    compterait deux fois, et réclamerait de l'argent qui n'y est pas.
    """
    motif = (motif or "").strip()
    if len(motif) < 3:
        raise ValueError("Dites pourquoi ce dépôt est annulé : c'est ce qui restera au journal. Rien n'est changé.")
    if mouvement.type_mouvement != "depot" or mouvement.origine_id:
        raise ValueError("Ce mouvement n'est pas un dépôt.")
    verrouiller_caisse()
    lignes = lignes_du_depot(mouvement)
    ids = [m.id for m in lignes]
    if CaisseMouvement.query.filter(CaisseMouvement.origine_id.in_(ids)).first():
        raise ValueError("Ce dépôt est déjà annulé.")
    comptage = comptage_depuis(lignes[-1])
    from app.utils.dates import utcnow
    commun = {"date_mouvement": date.today(), "created_at": utcnow(), "created_by_user_id": user_id}
    for m in lignes:
        cles = []
        if m.canal == "cheque":
            for modele, lettre in ((Encaissement, "e"), (Don, "d")):
                for ligne in modele.query.filter(modele.depot_id == m.id).order_by(modele.id):
                    cles.append(f"{lettre}{ligne.id}")
                    ligne.depot_id = None
        db.session.add(CaisseMouvement(
            type_mouvement="depot", canal=m.canal, montant=-round(float(m.montant), 2), nb_cheques=m.nb_cheques,
            origine_id=m.id, commentaire=motif[:255], detail=json.dumps(cles) if cles else None, **commun))
        if m.canal == "especes" and comptage is not None:
            db.session.add(CaisseMouvement(
                type_mouvement="ajustement", canal="especes", montant=-round(float(m.montant), 2),
                commentaire=f"Dépôt annulé : espèces déjà prises en compte au comptage du {comptage.date_mouvement:%d/%m/%Y}",
                **commun))
    db.session.commit()
    return {"especes": round(sum(m.montant for m in lignes if m.canal == "especes"), 2),
            "cheques": round(sum(m.montant for m in lignes if m.canal == "cheque"), 2), "comptage": comptage}


# ---------------------------------------------------------------------------
# Comptage
# ---------------------------------------------------------------------------

#: Valeurs en centimes : on n'additionne jamais des centimes en nombres à virgule.
BILLETS = (5000, 2000, 1000, 500)
PIECES = (200, 100, 50, 20, 10, 5, 2, 1)
#: Rares dans une caisse de centre social : demandés à part.
GROS_BILLETS = (20000, 10000)
VALEURS = GROS_BILLETS + BILLETS + PIECES
MAX_QUANTITE = 9999


def lire_quantites(saisie) -> dict[int, int]:
    """Combien de chaque, depuis les champs ``nb_5000``… ``ValueError`` : message à afficher."""
    quantites, rempli = {}, False
    for valeur in VALEURS:
        brut = (saisie.get(f"nb_{valeur}") or "").strip()
        if not brut:
            continue
        # « ² » est un chiffre pour isdigit(), pas pour int().
        if not (brut.isascii() and brut.isdigit()) or int(brut) > MAX_QUANTITE:
            raise ValueError(f"« {brut[:20]} » n'est pas un nombre de billets ou de pièces. Rien n'est enregistré.")
        rempli = True
        if int(brut):
            quantites[valeur] = int(brut)
    if not rempli:
        raise ValueError("Indiquez combien il y a de billets et de pièces. Caisse vide : écrivez 0 dans une case.")
    return quantites


def total_quantites(quantites: dict[int, int]) -> float:
    return round(sum(valeur * nombre for valeur, nombre in quantites.items()) / 100, 2)


def detail_du_comptage(mouvement: CaisseMouvement) -> list[tuple[int, int]]:
    """[(valeur en centimes, quantité)], du plus gros au plus petit."""
    try:
        brut = json.loads(mouvement.detail or "{}")
        return sorted(((int(v), int(n)) for v, n in brut.items()), reverse=True)
    except (ValueError, TypeError, AttributeError):
        return []


def enregistrer_comptage(montant_constate: float, *, commentaire: str | None = None,
                         user_id: int | None = None, jour: date | None = None,
                         jeton: str | None = None, quantites: dict[int, int] | None = None) -> CaisseMouvement:
    """Arrêté de caisse : compare le constaté au théorique, trace l'écart,
    et réaligne le théorique via un ajustement automatique si besoin."""
    jour = jour or date.today()
    verrouiller_caisse()
    theorique = etat_caisse()["theorique_especes"]
    ecart = round(montant_constate - theorique, 2)

    comptage = CaisseMouvement(
        type_mouvement="comptage", canal="especes",
        montant=montant_constate, ecart=ecart,
        date_mouvement=jour, commentaire=commentaire,
        created_by_user_id=user_id, jeton=jeton,
        detail=json.dumps(quantites) if quantites else None,
    )
    db.session.add(comptage)
    if abs(ecart) >= 0.01:
        db.session.add(CaisseMouvement(
            type_mouvement="ajustement", canal="especes",
            montant=ecart, date_mouvement=jour,
            commentaire=f"Écart constaté à l'arrêté de caisse du {jour.strftime('%d/%m/%Y')}",
            created_by_user_id=user_id,
        ))
    db.session.commit()
    return comptage


def journal(limite: int = 100) -> list[CaisseMouvement]:
    return (
        CaisseMouvement.query
        .order_by(CaisseMouvement.date_mouvement.desc(), CaisseMouvement.id.desc())
        .limit(limite)
        .all()
    )


def nombre_anomalies() -> int:
    """Montants non finis restant dans les tables d'argent (voir anomalies)."""
    from app.services.anomalies_montants import compter
    try:
        return compter()
    except Exception:
        return 0


def ajuster(montant: float, motif: str, *, user_id: int | None = None, jour: date | None = None) -> CaisseMouvement:
    """Ajustement manuel du théorique d'espèces, motivé (audit 2.2).

    Pour ce que le comptage ne couvre pas : erreur de rendu de monnaie
    constatée, achat payé en espèces sur la caisse. Jamais pour corriger un
    règlement : celui-ci se contre-passe là où il a été saisi.
    """
    motif = (motif or "").strip()
    if len(motif) < 3:
        raise ValueError("Le motif de l'ajustement est obligatoire.")
    if abs(montant) < 0.01:
        raise ValueError("Un ajustement de 0 € n'a pas de sens.")
    verrouiller_caisse()
    mouvement = CaisseMouvement(
        type_mouvement="ajustement", canal="especes", montant=round(montant, 2),
        date_mouvement=jour or date.today(), commentaire=f"Ajustement manuel : {motif}"[:255],
        created_by_user_id=user_id,
    )
    db.session.add(mouvement)
    db.session.commit()
    return mouvement
