"""Module Inscriptions annuelles — saisie, suivi, règlement, fiche, export.

Portée secteur : sans ``scope:all_secteurs`` ni ``inscriptions_annuelles:tous_secteurs``
(accueil), on ne voit que les bulletins de son propre secteur — ceux qu'on a
saisis (``created_secteur``) et ceux dont on est le secteur qui fait venir
(``secteur_orienteur``). Les bulletins sans secteur forment une file à
affecter, réservée aux comptes qui voient tous les secteurs.
"""
from __future__ import annotations

from datetime import date, datetime

from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import (
    DEMI_JOURNEES,
    DEMI_JOURNEES_LABELS,
    JOURS_SEMAINE,
    JOURS_SEMAINE_LABELS,
    MODES_PAIEMENT,
    MODES_PAIEMENT_LABELS,
    STATUTS_INSCRIPTION_ANNUELLE,
    STATUTS_INSCRIPTION_ANNUELLE_LABELS,
    TYPES_INSCRIPTION_ANNUELLE,
    TYPES_INSCRIPTION_ANNUELLE_LABELS,
    InscriptionAnnuelle,
    Participant,
    Quartier,
)
from app.rbac import can, require_perm
from app.secteurs import get_secteur_labels
from app.services.audit import journaliser
from app.services.cotisations import annee_scolaire_courante, libelle_annee_scolaire
from app.services.genre import normaliser as normaliser_genre
from app.services.inscriptions_a_verifier import a_verifier
from app.services.premieres_venues import premieres_venues, recaler
from app.services.villes import normaliser as normaliser_ville
from app.services.inscriptions_annuelles import (
    InscriptionAnnuelleErreur,
    annees_disponibles,
    annuler_reglement,
    appliquer_ateliers,
    appliquer_disponibilites,
    appliquer_membres,
    ateliers_proposables,
    bulletin_existant,
    calculer_cout,
    completer_famille,
    creer_participant,
    doublons_possibles,
    encaisser,
    etat_reglement,
    export_xlsx,
    generer_cotisations,
    participants_sans_bulletin,
    personnes_couvertes,
    prefill_depuis_participant,
    regulariser_depuis_les_fiches,
    rafraichir_reglements,
    rafraichir_statuts,
    rattacher_participant,
    synthese,
)

from . import bp
from app.utils.montants import parse_montant


# ---------------------------------------------------------------------------
# Helpers de portée et de saisie
# ---------------------------------------------------------------------------

def _secteur_utilisateur() -> str:
    return (getattr(current_user, "secteur_assigne", "") or "").strip()


def _portee_globale() -> bool:
    # L'accueil traite toute la rentrée sans recevoir la portée structure
    # (qui ouvrirait aussi le pilotage financier) : permission dédiée.
    return can("scope:all_secteurs") or can("inscriptions_annuelles:tous_secteurs")


def _secteur_requis() -> str:
    """Secteur d'un compte borné ; une absence de configuration ferme l'accès."""
    secteur = _secteur_utilisateur()
    if not secteur:
        abort(
            403,
            description=(
                "Votre compte possède un accès sectoriel, mais aucun secteur ne lui est "
                "attribué. Demandez à l’administration de compléter votre compte."
            ),
        )
    return secteur


def _restreindre_a_mon_secteur(query):
    """Applique le cloisonnement par secteur (sans effet en portée globale)."""
    if _portee_globale():
        return query
    secteur = _secteur_requis()
    return query.filter(
        db.or_(
            InscriptionAnnuelle.created_secteur == secteur,
            InscriptionAnnuelle.secteur_orienteur == secteur,
        )
    )


def _accessible(inscription: InscriptionAnnuelle) -> bool:
    if _portee_globale():
        return True
    secteur = _secteur_requis()
    return secteur in {inscription.created_secteur, inscription.secteur_orienteur}


def _participant_accessible(participant: Participant) -> bool:
    """Inscrire une personne, c'est agir sur sa fiche : fiche créée par le
    secteur, ou présence posée ou validée par l'équipe. Une présence posée au
    kiosque et pas encore validée ouvre la lecture, pas l'inscription (règle
    métier : présence kiosque = lecture ; validation/inscription = modification)."""
    if _portee_globale():
        return True
    from app.services.access_scope import participant_filter
    secteur = _secteur_requis()
    return db.session.query(Participant.id).filter(
        Participant.id == participant.id, participant_filter(secteur, valide=True)
    ).first() is not None


def _refuser_participant_hors_perimetre(participant: Participant | None) -> None:
    if participant is not None and not _participant_accessible(participant):
        abort(
            403,
            description=(
                "Cette fiche habitant existe, mais elle n’est pas accessible depuis votre "
                "secteur. Demandez au secteur concerné ou à la direction de la rattacher."
            ),
        )


def _charger(inscription_id: int) -> InscriptionAnnuelle:
    inscription = db.get_or_404(InscriptionAnnuelle, inscription_id)
    if not _accessible(inscription):
        abort(403)
    return inscription


def _apres(inscription: InscriptionAnnuelle) -> str:
    """Après un geste : le bulletin, ou l'écran simple d'où l'on vient (nouvelle interface)."""
    from app.nouvelle_interface.inscriptions import retour
    return retour(inscription) or url_for("inscriptions_annuelles.detail", inscription_id=inscription.id)


def _annee_demandee() -> int:
    brut = (request.args.get("annee") or request.form.get("annee") or "").strip()
    try:
        return max(2000, min(2100, int(brut)))
    except (TypeError, ValueError):
        return annee_scolaire_courante()


def _date_form(nom: str, defaut: date | None = None) -> date | None:
    brut = (request.form.get(nom) or "").strip()
    if not brut:
        return defaut
    try:
        return datetime.strptime(brut, "%Y-%m-%d").date()
    except ValueError:
        return defaut


def _montant_form(nom: str) -> float | None:
    return parse_montant(request.form.get(nom), negatif=True)


def _texte(nom: str, maxi: int | None = None) -> str | None:
    valeur = (request.form.get(nom) or "").strip()
    if not valeur:
        return None
    return valeur[:maxi] if maxi else valeur


def _email_invalide(email: str | None) -> bool:
    if not email:
        return False
    return "@" not in email or "." not in email.rsplit("@", 1)[-1]


def _lignes_membres() -> list[dict]:
    """Lit les lignes « membre du foyer » du formulaire.

    Les champs arrivent en tableaux parallèles (``membre_prenom[]``…), un
    index par ligne : la famille en ajoute autant qu'elle veut, le navigateur
    les envoie dans l'ordre. Une ligne sans prénom est une ligne vide, elle
    sera ignorée en aval."""
    ids = request.form.getlist("membre_id")
    prenoms = request.form.getlist("membre_prenom")
    noms = request.form.getlist("membre_nom")
    naissances = request.form.getlist("membre_date_naissance")
    liens = request.form.getlist("membre_lien")

    lignes = []
    for i, prenom in enumerate(prenoms):
        brut_date = (naissances[i] if i < len(naissances) else "").strip()
        try:
            naissance = datetime.strptime(brut_date, "%Y-%m-%d").date() if brut_date else None
        except ValueError:
            naissance = None
        lignes.append({
            "id": ids[i] if i < len(ids) else None,
            "prenom": prenom,
            "nom": noms[i] if i < len(noms) else "",
            "date_naissance": naissance,
            "lien_filiation": liens[i] if i < len(liens) else "",
        })
    return lignes


def _appliquer_formulaire(inscription: InscriptionAnnuelle) -> list[str]:
    """Recopie le formulaire sur le bulletin. Retourne les erreurs bloquantes."""
    erreurs: list[str] = []

    inscription.nom = (request.form.get("nom") or "").strip()
    inscription.prenom = (request.form.get("prenom") or "").strip()
    if not inscription.nom or not inscription.prenom:
        erreurs.append("Le nom et le prénom sont obligatoires.")

    email = _texte("email", 180)
    if _email_invalide(email):
        erreurs.append("Adresse e-mail invalide (ex. nom@domaine.fr).")
    inscription.email = email

    inscription.adresse = _texte("adresse", 255)
    inscription.code_postal = _texte("code_postal", 10)
    # Forme d'état civil à la saisie : la liste des quartiers est filtrée
    # par égalité de chaîne avec la ville, et une variante la vide en silence.
    inscription.ville = normaliser_ville(request.form.get("ville"))
    inscription.telephone = _texte("telephone", 60)
    # Le référentiel décide : « F », « Fille », « Féminin » et « FEMME »
    # sont la même chose, et c'est le code qui est enregistré.
    inscription.genre = normaliser_genre(request.form.get("genre"))
    inscription.date_naissance = _date_form("date_naissance", None)
    inscription.secteur_orienteur = _texte("secteur_orienteur", 80)

    type_inscription = (request.form.get("type_inscription") or "individuelle").strip()
    inscription.type_inscription = (
        type_inscription if type_inscription in TYPES_INSCRIPTION_ANNUELLE else "individuelle"
    )
    if inscription.est_familiale:
        appliquer_membres(inscription, _lignes_membres())
    else:
        # Repasser en individuelle vide la composition du foyer — sauf les
        # membres qui ont déjà une fiche : on ne fait pas disparaître une
        # personne de l'application d'un coup de case à cocher.
        appliquer_membres(inscription, [])

    inscription.ateliers_libre = _texte("ateliers_libre")
    inscription.commentaire = _texte("commentaire")
    inscription.date_inscription = _date_form("date_inscription", inscription.date_inscription or date.today())

    inscription.benevolat_souhaite = (request.form.get("benevolat_souhaite") or "") == "1"
    if inscription.benevolat_souhaite:
        inscription.benevolat_mission = _texte("benevolat_mission")
        inscription.benevolat_dispo_inconnue = (request.form.get("benevolat_dispo_inconnue") or "") == "1"
        appliquer_disponibilites(inscription, request.form.getlist("creneaux"))
    else:
        # L'envie retirée, on ne garde pas des créneaux orphelins qui
        # feraient remonter la personne dans la grille des bénévoles.
        inscription.benevolat_mission = None
        inscription.benevolat_dispo_inconnue = False
        appliquer_disponibilites(inscription, [])

    appliquer_ateliers(inscription, request.form.getlist("ateliers"))
    return erreurs


def _tarifs_annee(annee: int, a_la_date: date | None = None) -> dict:
    """Les trois tarifs en vigueur, en euros ou None si absents du barème."""
    from app.services.cotisations import tarif_en_vigueur

    tarifs = {}
    for code in ("adhesion_individuelle", "adhesion_familiale", "participation"):
        ligne = tarif_en_vigueur(annee, code, a_la_date or date.today())
        tarifs[code] = round(float(ligne.montant), 2) if ligne else None
    return tarifs


def _contexte_formulaire(
    inscription: InscriptionAnnuelle | None,
    annee: int,
    *,
    participant: Participant | None = None,
) -> dict:
    secteur = None if _portee_globale() else (_secteur_utilisateur() or None)
    return {
        "inscription": inscription,
        "pending": None,
        # Fiche d'origine quand le bulletin part d'une personne déjà connue :
        # le gabarit la rappelle et la repasse en champ caché pour que le
        # rattachement soit fait tout seul à l'enregistrement.
        "participant_source": participant,
        "annee": annee,
        "libelle_annee": libelle_annee_scolaire(annee),
        "annees": annees_disponibles(),
        "secteurs": get_secteur_labels(active_only=True),
        "ateliers": ateliers_proposables(secteur),
        "jours": JOURS_SEMAINE,
        "jours_labels": JOURS_SEMAINE_LABELS,
        "demi_journees": DEMI_JOURNEES,
        "demi_journees_labels": DEMI_JOURNEES_LABELS,
        "secteur_defaut": _secteur_utilisateur(),
        "types_inscription": TYPES_INSCRIPTION_ANNUELLE,
        "types_inscription_labels": TYPES_INSCRIPTION_ANNUELLE_LABELS,
        # Barème de l'année, pour l'estimation du coût pendant la saisie.
        # Le montant qui fait foi reste celui calculé au serveur.
        "tarifs_json": _tarifs_annee(annee),
    }


# ---------------------------------------------------------------------------
# Liste / tableau de bord de la campagne
# ---------------------------------------------------------------------------

@bp.route("/")
@login_required
@require_perm("inscriptions_annuelles:view")
def index():
    from app.nouvelle_interface import inscriptions as nouvelle_vue
    if nouvelle_vue.liste_demandee():
        from app.aide.contenu import AIDE_PAGES
        return render_template("nouvelle/inscriptions.html", page=nouvelle_vue.page(),
                               AIDE_PAGE=AIDE_PAGES["nouvelle.inscriptions_chercher"])

    annee = _annee_demandee()

    # Filets de sécurité avant d'afficher les compteurs : les bulletins dont
    # la personne est déjà venue, et les règlements saisis ailleurs (une fiche
    # participant peut encaisser sans passer par ce module).
    synchronisation_ok = True
    try:
        rafraichir_statuts(annee)
        rafraichir_reglements(annee)
    except Exception:  # noqa: BLE001 — l'affichage ne dépend pas du rattrapage
        db.session.rollback()
        synchronisation_ok = False
        current_app.logger.exception(
            "Échec de la resynchronisation des inscriptions annuelles %s-%s",
            annee, annee + 1,
        )

    q = _restreindre_a_mon_secteur(
        InscriptionAnnuelle.query.filter(InscriptionAnnuelle.annee_scolaire == annee)
    )

    statut = (request.args.get("statut") or "").strip()
    if statut in STATUTS_INSCRIPTION_ANNUELLE:
        q = q.filter(InscriptionAnnuelle.statut == statut)

    secteur = (request.args.get("secteur") or "").strip()
    if secteur == "__sans_secteur__" and _portee_globale():
        q = q.filter(
            InscriptionAnnuelle.created_secteur.is_(None),
            InscriptionAnnuelle.secteur_orienteur.is_(None),
        )
    elif secteur:
        q = q.filter(InscriptionAnnuelle.secteur_orienteur == secteur)

    reglement = (request.args.get("reglement") or "").strip()
    if reglement in ("complet", "partiel", "rien"):
        q = q.filter(InscriptionAnnuelle.reglement_statut == reglement)
    elif reglement == "a_regler":
        q = q.filter(InscriptionAnnuelle.reglement_statut != "complet")

    type_inscription = (request.args.get("type_inscription") or "").strip()
    if type_inscription in TYPES_INSCRIPTION_ANNUELLE:
        q = q.filter(InscriptionAnnuelle.type_inscription == type_inscription)

    if (request.args.get("benevolat") or "") == "1":
        q = q.filter(InscriptionAnnuelle.benevolat_souhaite.is_(True))

    recherche = (request.args.get("q") or "").strip()
    if recherche:
        motif = f"%{recherche}%"
        q = q.filter(db.or_(
            InscriptionAnnuelle.nom.ilike(motif),
            InscriptionAnnuelle.prenom.ilike(motif),
            InscriptionAnnuelle.email.ilike(motif),
            InscriptionAnnuelle.telephone.ilike(motif),
        ))

    inscriptions = q.order_by(
        InscriptionAnnuelle.nom.asc(), InscriptionAnnuelle.prenom.asc(), InscriptionAnnuelle.id.asc()
    ).all()

    # Les compteurs portent sur la campagne entière (périmètre visible),
    # pas sur le filtre en cours : on veut savoir où en est la rentrée.
    toutes = _restreindre_a_mon_secteur(
        InscriptionAnnuelle.query.filter(InscriptionAnnuelle.annee_scolaire == annee)
    ).all()

    return render_template(
        "inscriptions_annuelles/index.html",
        annee=annee,
        libelle_annee=libelle_annee_scolaire(annee),
        annees=annees_disponibles(),
        # Combien de personnes sont venues sans bulletin : le compteur porte
        # sur le bouton, sinon on ne va jamais voir l'écran.
        nb_a_regulariser=len(participants_sans_bulletin(
            annee, secteur=(None if _portee_globale() else (_secteur_utilisateur() or None))
        )),
        nb_a_verifier=a_verifier(annee, toutes)["nb"],
        inscriptions=inscriptions,
        data=synthese(annee, toutes),
        secteurs=get_secteur_labels(active_only=True),
        statuts=STATUTS_INSCRIPTION_ANNUELLE,
        statuts_labels=STATUTS_INSCRIPTION_ANNUELLE_LABELS,
        types_inscription=TYPES_INSCRIPTION_ANNUELLE,
        types_inscription_labels=TYPES_INSCRIPTION_ANNUELLE_LABELS,
        filtres={
            "statut": statut, "secteur": secteur, "reglement": reglement,
            "q": recherche, "benevolat": (request.args.get("benevolat") or ""),
            "type_inscription": type_inscription,
        },
        peut_editer=can("inscriptions_annuelles:edit"),
        peut_regler=can("inscriptions_annuelles:reglement"),
        peut_exporter=can("inscriptions_annuelles:export"),
        portee_globale=_portee_globale(),
        synchronisation_ok=synchronisation_ok,
    )


# ---------------------------------------------------------------------------
# Inscriptions à vérifier à la main
# ---------------------------------------------------------------------------

@bp.route("/a-verifier")
@login_required
@require_perm("inscriptions_annuelles:view")
def a_verifier_liste():
    """Erreurs laissées par d'anciens défauts : montrées, jamais corrigées d'office."""
    annee = _annee_demandee()
    bulletins = _restreindre_a_mon_secteur(
        InscriptionAnnuelle.query.filter(InscriptionAnnuelle.annee_scolaire == annee)).all()
    return render_template(
        "inscriptions_annuelles/a_verifier.html",
        annee=annee,
        libelle_annee=libelle_annee_scolaire(annee),
        annees=annees_disponibles(),
        listes=a_verifier(annee, bulletins),
        peut_editer=can("inscriptions_annuelles:edit"),
    )


@bp.route("/<int:inscription_id>/remettre-en-attente", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def remettre_en_attente(inscription_id: int):
    """Une inscription marquée « déjà venue » alors qu'aucune venue n'est notée."""
    inscription = _charger(inscription_id)
    if inscription.statut != "active" or not inscription.participant_id:
        flash("Cette inscription n'est pas notée comme « déjà venue » : rien à changer.", "warn")
    elif premieres_venues([inscription.participant_id]):
        flash(f"{inscription.nom_complet} est bien venu·e au moins une fois : rien à changer.", "warn")
    else:
        recaler([inscription.participant_id])
        db.session.commit()
        journaliser("inscription_annuelle.remise_en_attente", cible=f"inscription annuelle #{inscription.id}",
                    participant_id=inscription.participant_id)
        flash(f"{inscription.nom_complet} attend de nouveau sa première venue.", "ok")
    return redirect(url_for("inscriptions_annuelles.a_verifier_liste", annee=inscription.annee_scolaire))


# ---------------------------------------------------------------------------
# Saisie et modification d'un bulletin
# ---------------------------------------------------------------------------

@bp.route("/a-regulariser")
@login_required
@require_perm("inscriptions_annuelles:view")
def a_regulariser():
    """Qui est venu cette année sans avoir de bulletin d'inscription.

    Le module d'inscription est récent, les participations ne le sont pas.
    Rien ne disait LESQUELLES des personnes déjà fichées n'avaient pas de
    bulletin : il fallait ouvrir les fiches une par une. Cette liste
    transforme « je dois y penser » en « il m'en reste douze ».
    """
    annee = _annee_demandee()
    secteur = None if _portee_globale() else _secteur_requis()
    lignes = participants_sans_bulletin(annee, secteur=secteur)
    return render_template(
        "inscriptions_annuelles/a_regulariser.html",
        annee=annee,
        libelle_annee=libelle_annee_scolaire(annee),
        annees=annees_disponibles(),
        lignes=lignes,
        secteur=secteur,
    )


@bp.route("/a-regulariser/creer", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def regulariser():
    """Crée les bulletins manquants des personnes cochées.

    Rattrapage d'historique, et rien de plus : le bulletin reprend les
    coordonnées de la fiche et dit d'où il vient. Aucun règlement, aucune
    adhésion, aucune inscription d'atelier n'est fabriquée — ce sont des
    actes administratifs qui demandent une personne, pas un bouton.
    """
    annee = _annee_demandee()
    retour = request.form.get("retour") or url_for("inscriptions_annuelles.a_regulariser", annee=annee)

    ids: list[int] = []
    for brut in request.form.getlist("pid"):
        try:
            valeur = int(brut)
        except (TypeError, ValueError):
            continue
        if valeur not in ids:
            ids.append(valeur)

    fiches = [p for p in (db.session.get(Participant, i) for i in ids) if p is not None]
    if not fiches:
        flash("Cochez d'abord au moins une personne dans la liste.", "warning")
        return redirect(retour)
    for participant in fiches:
        _refuser_participant_hors_perimetre(participant)

    crees, avertissements = regulariser_depuis_les_fiches(
        annee, fiches,
        user_id=getattr(current_user, "id", None),
        secteur=_secteur_utilisateur() or None,
    )
    journaliser(
        "inscription_annuelle.regularisation",
        cible=f"{len(crees)} bulletin(s) · {libelle_annee_scolaire(annee)}",
    )
    if crees:
        flash(
            f"{len(crees)} bulletin(s) créé(s) pour {libelle_annee_scolaire(annee)}. "
            "Ils reprennent les coordonnées des fiches et portent la mention "
            "« créé après coup ». Le règlement et les ateliers restent à saisir.",
            "ok",
        )
    for message in avertissements[:5]:
        flash(message, "warn")
    return redirect(retour)


@bp.route("/nouvelle", methods=["GET", "POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def nouvelle():
    annee = _annee_demandee()
    if not _portee_globale():
        _secteur_requis()
    # Bulletin ouvert depuis une fiche participant (« Inscrire pour 2026-2027 ») :
    # tout ce que l'application sait déjà est prérempli, et la fiche est
    # rattachée au bulletin dès l'enregistrement.
    participant = db.session.get(Participant, request.values.get("participant_id", type=int) or 0)
    _refuser_participant_hors_perimetre(participant)

    from app.nouvelle_interface import inscriptions as nouvelle_vue

    def ecran_simple(**suite):
        from app.aide.contenu import AIDE_PAGES
        return render_template("nouvelle/inscrire.html", AIDE_PAGE=AIDE_PAGES["nouvelle.inscription_ressemblances"],
                               page=nouvelle_vue.page_saisie(annee, participant=participant, **suite))

    if request.method == "POST" and nouvelle_vue.vient_d_ici():
        return _inscrire_au_guichet(annee, participant, ecran_simple)

    if request.method == "POST":
        inscription = InscriptionAnnuelle(
            annee_scolaire=annee,
            date_inscription=date.today(),
            created_secteur=_secteur_utilisateur() or None,
            created_by_user_id=getattr(current_user, "id", None),
        )
        # Ajout AVANT la recopie du formulaire : cocher un atelier rattache le
        # bulletin à un objet déjà suivi par la session, et un objet encore
        # détaché déclencherait un avertissement SQLAlchemy au premier autoflush.
        db.session.add(inscription)

        erreurs = _appliquer_formulaire(inscription)
        if erreurs:
            db.session.rollback()
            for message in erreurs:
                flash(message, "err")
            contexte = _contexte_formulaire(None, annee, participant=participant)
            contexte["pending"] = request.form
            return render_template("inscriptions_annuelles/form.html", **contexte)

        db.session.commit()
        journaliser("inscription_annuelle.create", cible=f"inscription annuelle #{inscription.id} ({inscription.libelle_annee})",
                    participant_id=inscription.participant_id)
        flash(f"Inscription de {inscription.nom_complet} enregistrée.", "ok")

        if participant is not None:
            # Le rattachement fait le reste tout seul : statut, foyer,
            # inscriptions aux ateliers cochés, adhésion. Un échec métier ne
            # perd pas le bulletin — il est enregistré, on le dit et on
            # renvoie sur sa fiche où le rattachement reste proposé.
            try:
                avertissements = rattacher_participant(
                    inscription, participant, user_id=getattr(current_user, "id", None)
                )
            except InscriptionAnnuelleErreur as exc:
                flash(str(exc), "err")
            else:
                flash(
                    f"Bulletin rattaché à la fiche de {participant.prenom} {participant.nom}.",
                    "ok",
                )
                for message in avertissements:
                    flash(message, "warn")

        return redirect(_apres(inscription))

    if participant is not None:
        # Déjà inscrit cette année ? On ouvre son bulletin au lieu d'en créer
        # un second : à l'accueil on ne sait pas toujours si la personne est
        # passée en septembre, et le doublon se paie au moment du bilan.
        deja = bulletin_existant(participant, annee)
        if deja is not None and not _accessible(deja):
            flash(
                f"{participant.prenom} {participant.nom} est déjà sur une inscription "
                f"{libelle_annee_scolaire(annee)} suivie par un autre secteur. Voyez avec "
                "l'accueil avant d'en créer une seconde : elle compterait deux fois.",
                "warn",
            )
        elif deja is not None:
            en_famille = any(m.participant_id == participant.id for m in deja.membres)
            flash(
                f"{participant.prenom} {participant.nom} "
                + (f"est déjà sur l'inscription familiale de {deja.nom_complet} pour "
                   if en_famille else "a déjà un bulletin pour ")
                + f"{libelle_annee_scolaire(annee)} — le voici.",
                "warn",
            )
            if nouvelle_vue.saisie_demandee():
                return redirect(url_for("inscriptions_annuelles.index", annee=annee, i=deja.id))
            return redirect(url_for("inscriptions_annuelles.detail", inscription_id=deja.id))

    if nouvelle_vue.saisie_demandee():
        return ecran_simple()

    contexte = _contexte_formulaire(None, annee, participant=participant)
    if participant is not None:
        # MultiDict et non dict : le gabarit interroge « pending » comme un
        # formulaire posté, ``getlist`` compris (ateliers cochés, créneaux).
        contexte["pending"] = MultiDict(prefill_depuis_participant(participant))
    return render_template("inscriptions_annuelles/form.html", **contexte)


def _inscrire_au_guichet(annee: int, participant: Participant | None, ecran_simple):
    """Bulletin, fiche et paiement en un seul envoi (nouvelle interface).

    Rien n'est écrit tant qu'il reste une question : somme illisible, personne
    déjà inscrite. Une fois le bulletin enregistré, en revanche, plus rien ne
    peut le faire perdre : ce qui échoue ensuite se dit et se reprend."""
    from app.nouvelle_interface import inscriptions as nouvelle_vue

    user_id = getattr(current_user, "id", None)
    deja_paye = _deja_encaisse(request.form.get("jeton"))
    if deja_paye is not None:  # double clic, ou envoi répété après une coupure
        return redirect(url_for("nouvelle.inscription_faite", inscription_id=deja_paye.id))

    if request.form.get("meme_nom") != "1":
        deja = (bulletin_existant(participant, annee) if participant is not None else None) or nouvelle_vue.bulletin_du_meme_nom(
            request.form.get("nom") or "", request.form.get("prenom") or "", annee, _date_form("date_naissance"))
        if deja is not None and _accessible(deja):
            return ecran_simple(saisie=request.form, deja=deja)

    inscription = InscriptionAnnuelle(annee_scolaire=annee, date_inscription=date.today(),
                                      created_secteur=_secteur_utilisateur() or None, created_by_user_id=user_id)
    db.session.add(inscription)
    erreurs, somme = _appliquer_formulaire(inscription), 0.0
    if inscription.est_familiale and any(not (m["prenom"] or "").strip() and (m["nom"].strip() or m["date_naissance"])
                                         for m in _lignes_membres()):
        erreurs.append("Il manque un prénom dans la famille.")  # cette ligne serait ignorée sans rien dire
    if not erreurs:
        try:
            somme = nouvelle_vue.somme_recue(inscription, request.form)
        except ValueError as exc:
            erreurs = [str(exc)]
    if erreurs:
        db.session.rollback()
        return ecran_simple(saisie=request.form, probleme=" ".join(erreurs))
    db.session.commit()
    journaliser("inscription_annuelle.create", cible=f"inscription annuelle #{inscription.id} ({inscription.libelle_annee})")

    messages = []
    try:
        if participant is not None:
            messages += rattacher_participant(inscription, participant, user_id=user_id)
        elif not doublons_possibles(inscription):
            nouvelle_fiche, avertissements = creer_participant(
                inscription, user_id=user_id, secteur=(inscription.secteur_orienteur or _secteur_utilisateur() or None))
            journaliser("inscription_annuelle.participant",
                        cible=f"inscription annuelle #{inscription.id} · participant #{nouvelle_fiche.id}")
            messages += avertissements
    except InscriptionAnnuelleErreur as exc:
        messages.append(str(exc))
    if somme:
        try:
            encaisser(inscription, somme, mode=request.form.get("mode"), user_id=user_id, jeton=request.form.get("jeton"),
                      numero_cheque=request.form.get("numero_cheque"))
        except InscriptionAnnuelleErreur as exc:
            messages.append(f"L'inscription est enregistrée, mais pas le paiement : {exc}")
    for message in messages:
        flash(message, "warn")
    return redirect(url_for("nouvelle.inscription_faite", inscription_id=inscription.id))


def _deja_encaisse(jeton: str | None) -> InscriptionAnnuelle | None:
    from app.services.encaissements import deja_enregistre
    encaissement = deja_enregistre(jeton)
    return encaissement.inscription_annuelle if encaissement is not None else None


@bp.route("/<int:inscription_id>/modifier", methods=["GET", "POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def modifier(inscription_id: int):
    inscription = _charger(inscription_id)

    if request.method == "POST":
        erreurs = _appliquer_formulaire(inscription)
        if erreurs:
            # On annule la saisie invalide en base ; le formulaire se réaffiche
            # depuis ``pending``, donc la personne ne perd pas ce qu'elle a tapé.
            db.session.rollback()
            for message in erreurs:
                flash(message, "err")
            contexte = _contexte_formulaire(inscription, inscription.annee_scolaire)
            contexte["pending"] = request.form
            return render_template("inscriptions_annuelles/form.html", **contexte)

        db.session.commit()
        flash("Inscription mise à jour.", "ok")
        # Une personne ajoutée à la famille reçoit sa fiche et sa participation
        # tout de suite. La modification, elle, est déjà enregistrée : un
        # échec ici se dit, il ne la fait pas perdre.
        try:
            messages = completer_famille(inscription, user_id=getattr(current_user, "id", None))
        except InscriptionAnnuelleErreur as exc:
            db.session.rollback()
            messages = [str(exc)]
        for message in messages:
            flash(message, "warn")
        return redirect(_apres(inscription))

    return render_template(
        "inscriptions_annuelles/form.html",
        **_contexte_formulaire(inscription, inscription.annee_scolaire),
    )


@bp.route("/<int:inscription_id>")
@login_required
@require_perm("inscriptions_annuelles:view")
def detail(inscription_id: int):
    inscription = _charger(inscription_id)

    doublons = []
    if can("inscriptions_annuelles:edit") and not inscription.participant_id:
        doublons = doublons_possibles(inscription)

    quartiers = []
    if can("inscriptions_annuelles:edit"):
        quartiers = Quartier.query.order_by(Quartier.ville.asc(), Quartier.nom.asc()).all()

    return render_template(
        "inscriptions_annuelles/detail.html",
        inscription=inscription,
        doublons=doublons,
        quartiers=quartiers,
        modes_paiement=MODES_PAIEMENT,
        modes_paiement_labels=MODES_PAIEMENT_LABELS,
        cout=calculer_cout(inscription),
        etat=etat_reglement(inscription),
        personnes=personnes_couvertes(inscription),
        aujourdhui=date.today(),
        peut_editer=can("inscriptions_annuelles:edit"),
        peut_regler=can("inscriptions_annuelles:reglement"),
    )


@bp.route("/<int:inscription_id>/statut", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def changer_statut(inscription_id: int):
    """Annulation (désistement) et réactivation d'un bulletin.

    On n'efface jamais un bulletin annulé : il compte dans le bilan de la
    campagne (« combien de désistements ? ») et garde la trace du travail
    d'accueil déjà fait."""
    inscription = _charger(inscription_id)
    action = (request.form.get("action") or "").strip()

    if action == "annuler":
        inscription.statut = "annulee"
        flash(f"Inscription de {inscription.nom_complet} annulée.", "ok")
    elif action == "reactiver":
        if inscription.participant_id:
            inscription.statut = "active" if inscription.premiere_participation_le else "en_attente"
        else:
            inscription.statut = "saisie"
        flash(f"Inscription de {inscription.nom_complet} réactivée.", "ok")
    else:
        abort(400)

    db.session.commit()
    return redirect(_apres(inscription))


@bp.route("/<int:inscription_id>/supprimer", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def supprimer(inscription_id: int):
    """Suppression d'un bulletin saisi par erreur (doublon de saisie, test).

    Refusée dès qu'une fiche participant en dépend : dans ce cas, on annule
    (le bulletin garde sa trace) au lieu de faire disparaître l'historique."""
    inscription = _charger(inscription_id)
    if inscription.participant_id:
        flash(
            "Ce bulletin est rattaché à une fiche participant : annulez-le plutôt "
            "que de le supprimer, pour garder la trace de l'inscription.",
            "err",
        )
        return redirect(_apres(inscription))

    from app.models import Encaissement
    if Encaissement.query.filter_by(inscription_annuelle_id=inscription.id).first():
        flash(
            "De l'argent a été reçu sur ce bulletin : il ne peut pas être supprimé (la caisse "
            "perdrait la trace de l'encaissement). Annulez plutôt l'inscription, et le règlement "
            "par contre-passation si besoin.",
            "err",
        )
        return redirect(_apres(inscription))

    annee, nom = inscription.annee_scolaire, inscription.nom_complet
    ident, pid = inscription.id, inscription.participant_id
    db.session.delete(inscription)
    db.session.commit()
    journaliser("inscription_annuelle.delete", cible=f"inscription annuelle #{ident} ({libelle_annee_scolaire(annee)})",
                participant_id=pid)
    flash(f"Inscription de {nom} supprimée.", "ok")
    return redirect(url_for("inscriptions_annuelles.index", annee=annee))


# ---------------------------------------------------------------------------
# Transformation en fiche participant
# ---------------------------------------------------------------------------

@bp.route("/<int:inscription_id>/creer-participant", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def creer_fiche(inscription_id: int):
    inscription = _charger(inscription_id)

    quartier_id = None
    try:
        quartier_id = int(request.form.get("quartier_id") or 0) or None
    except (TypeError, ValueError):
        quartier_id = None

    try:
        participant, avertissements = creer_participant(
            inscription,
            user_id=getattr(current_user, "id", None),
            secteur=(inscription.secteur_orienteur or _secteur_utilisateur() or None),
            quartier_id=quartier_id,
            marquer_benevole=(request.form.get("marquer_benevole") or "") == "1",
            inscrire_ateliers=(request.form.get("inscrire_ateliers") or "1") == "1",
        )
    except InscriptionAnnuelleErreur as exc:
        flash(str(exc), "err")
        return redirect(_apres(inscription))

    journaliser("inscription_annuelle.participant", cible=f"inscription annuelle #{inscription.id} · participant #{participant.id}")
    flash(
        f"Fiche participant créée pour {inscription.nom_complet} — en attente de première participation.",
        "ok",
    )
    for message in avertissements:
        flash(message, "warn")
    return redirect(_apres(inscription))


@bp.route("/<int:inscription_id>/rattacher", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:edit")
def rattacher_fiche(inscription_id: int):
    inscription = _charger(inscription_id)
    participant = db.session.get(Participant, request.form.get("participant_id", type=int) or 0)
    if participant is None:
        flash("Fiche participant introuvable.", "err")
        return redirect(_apres(inscription))
    _refuser_participant_hors_perimetre(participant)

    try:
        avertissements = rattacher_participant(
            inscription, participant,
            user_id=getattr(current_user, "id", None),
            inscrire_ateliers=(request.form.get("inscrire_ateliers") or "1") == "1",
        )
    except InscriptionAnnuelleErreur as exc:
        flash(str(exc), "err")
        return redirect(_apres(inscription))

    flash(f"Inscription rattachée à la fiche de {participant.prenom} {participant.nom}.", "ok")
    for message in avertissements:
        flash(message, "warn")
    return redirect(_apres(inscription))


# ---------------------------------------------------------------------------
# Règlement
# ---------------------------------------------------------------------------

@bp.route("/<int:inscription_id>/reglement", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:reglement")
def reglement(inscription_id: int):
    """Encaisse une somme — totale ou partielle — ou remet le compteur à zéro."""
    inscription = _charger(inscription_id)
    action = (request.form.get("action") or "encaisser").strip()

    if action == "annuler":
        motif = _texte("motif", 255) or ""
        try:
            nombre = annuler_reglement(inscription, motif, user_id=getattr(current_user, "id", None),
                                       jeton=request.form.get("jeton"))
        except InscriptionAnnuelleErreur as exc:
            flash(str(exc), "err")
            return redirect(_apres(inscription))
        journaliser("encaissement.contre_passation", cible=f"inscription annuelle #{inscription.id}",
                    details={"nombre": nombre, "motif": motif})
        flash(f"{nombre} règlement(s) annulé(s) par contre-passation. La caisse en tient compte.", "ok")
        return redirect(_apres(inscription))

    mode = (request.form.get("mode") or "").strip()
    if mode not in MODES_PAIEMENT:
        mode = "especes"

    if (request.form.get("solder") or "") == "1":
        # Bouton « solder » : encaisse exactement ce qu'il reste.
        montant = etat_reglement(inscription)["reste"]
    else:
        montant = _montant_form("montant")

    from app.nouvelle_interface import inscriptions as nouvelle_vue
    simple = nouvelle_vue.retour(inscription) is not None
    if simple:
        # Écran simple : la somme due est sous les yeux, un surplus est de la monnaie à rendre.
        from app.nouvelle_interface.paiements import dire_paiement, lire_somme
        from app.services.encaissements import verrouiller
        verrouiller("bulletin", inscription.id)
        db.session.expire_all()
        try:
            if _deja_encaisse(request.form.get("jeton")) is None:
                montant = lire_somme(request.form, etat_reglement(inscription)["reste"])
        except ValueError as exc:
            flash(str(exc), "err")
            return redirect(_apres(inscription))

    try:
        _, message = encaisser(
            inscription,
            montant or 0,
            mode=mode,
            date_paiement=_date_form("date_reglement", date.today()),
            commentaire=_texte("reglement_commentaire", 255),
            user_id=getattr(current_user, "id", None),
            jeton=request.form.get("jeton"),
            numero_cheque=request.form.get("numero_cheque"),
        )
    except InscriptionAnnuelleErreur as exc:
        flash(str(exc), "err")
        return redirect(_apres(inscription))

    if simple:
        message = dire_paiement(montant, inscription.nom_complet, etat_reglement(inscription)["reste"])
    flash(message, "ok")
    return redirect(_apres(inscription))


@bp.route("/<int:inscription_id>/cotisations", methods=["POST"])
@login_required
@require_perm("inscriptions_annuelles:reglement")
def cotisations(inscription_id: int):
    """(Re)génère l'adhésion et les participations dans le module Adhésions.

    Utile quand un membre du foyer reçoit sa fiche après coup, ou quand le
    barème n'était pas encore saisi au moment de l'inscription."""
    inscription = _charger(inscription_id)
    try:
        creees, avertissements = generer_cotisations(
            inscription, user_id=getattr(current_user, "id", None)
        )
    except InscriptionAnnuelleErreur as exc:
        flash(str(exc), "err")
        return redirect(_apres(inscription))

    flash(
        f"{len(creees)} cotisation(s) créée(s) dans Adhésions & participation."
        if creees else "Les cotisations de cette inscription étaient déjà à jour.",
        "ok",
    )
    for message in avertissements:
        flash(message, "warn")
    return redirect(_apres(inscription))


# ---------------------------------------------------------------------------
# Fiche imprimable (à donner à l'accueil au moment du paiement)
# ---------------------------------------------------------------------------

@bp.route("/<int:inscription_id>/fiche")
@login_required
@require_perm("inscriptions_annuelles:view")
def fiche(inscription_id: int):
    inscription = _charger(inscription_id)
    return render_template(
        "inscriptions_annuelles/fiche.html",
        inscription=inscription,
        modes_paiement_labels=MODES_PAIEMENT_LABELS,
        cout=calculer_cout(inscription),
        etat=etat_reglement(inscription),
        personnes=personnes_couvertes(inscription),
        jours=JOURS_SEMAINE,
        jours_labels=JOURS_SEMAINE_LABELS,
        demi_journees=DEMI_JOURNEES,
        demi_journees_labels=DEMI_JOURNEES_LABELS,
    )


# ---------------------------------------------------------------------------
# Export XLSX
# ---------------------------------------------------------------------------

@bp.route("/export.xlsx")
@login_required
@require_perm("inscriptions_annuelles:export")
def export():
    annee = _annee_demandee()
    # Même recalage que la liste : sans lui, un paiement saisi depuis une fiche
    # participant manquait dans le fichier tant que personne n'avait rouvert la
    # liste. S'il échoue, pas de fichier : des totaux faux circuleraient.
    try:
        rafraichir_statuts(annee)
        rafraichir_reglements(annee)
    except Exception:  # noqa: BLE001
        db.session.rollback()
        current_app.logger.exception("Export des inscriptions %s-%s : recalage impossible", annee, annee + 1)
        flash("L'export n'a pas pu être préparé : les règlements n'ont pas pu être mis à jour. "
              "Réessayez dans un instant.", "err")
        return redirect(url_for("inscriptions_annuelles.index", annee=annee))

    inscriptions = _restreindre_a_mon_secteur(
        InscriptionAnnuelle.query.filter(InscriptionAnnuelle.annee_scolaire == annee)
    ).order_by(
        InscriptionAnnuelle.nom.asc(), InscriptionAnnuelle.prenom.asc(), InscriptionAnnuelle.id.asc()
    ).all()

    classeur = export_xlsx(annee, inscriptions)
    journaliser("inscription_annuelle.export", cible=libelle_annee_scolaire(annee),
                details={"lignes": len(inscriptions)})
    return send_file(
        classeur,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"inscriptions_{libelle_annee_scolaire(annee)}.xlsx",
    )
