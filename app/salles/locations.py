"""Écrans des mises à disposition : preneurs, grille tarifaire, réservations.

Séparé de ``routes.py`` qui gère le référentiel des lieux : ce sont deux
métiers différents, et le fichier commençait à ressembler à un grenier.
"""
from __future__ import annotations

import os
from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.services.recherche_texte import filtre_mots
from app.nouvelle_interface import locations as simple
from app.rbac import can
from app.models import (
    CONDITIONS_MAJORATION,
    CONDITIONS_MAJORATION_LABELS,
    STATUTS_RESERVATION,
    STATUTS_RESERVATION_LABELS,
    UNITES_PRESTATION,
    UNITES_PRESTATION_LABELS,
    UNITES_TARIF,
    UNITES_TARIF_LABELS,
    CategoriePreneur,
    Espace,
    MajorationSalle,
    Preneur,
    PrestationSalle,
    Reservation,
    ReservationPrestation,
    RessourceMobile,
    Site,
    TarifSalle,
)
from app.rbac import require_perm
from app.services.audit import journaliser
from app.services.reservations import (
    appliquer_dates,
    bloquants,
    controles,
    dates_recurrentes,
    purger_options_expirees,
    recalculer,
    reference_unique,
    synchroniser_statut_occupations,
)
from app.services.salles import (
    SalleErreur,
    appliquer_ressources,
    espaces_louables,
    normaliser_plage,
)
from app.services.tarifs_salles import grille_en_vigueur
from app.utils.delete_guard import commit_delete

from . import bp
from app.utils.montants import MontantIllisible

from .routes import _case, _date, _entier, _montant, _nombre, _texte

#: Catégories proposées à l'installation. Point de départ discutable et
#: modifiable — chaque structure a les siennes.
CATEGORIES_DEPART = [
    ("asso_territoire", "Association du territoire", False),
    ("asso_exterieure", "Association hors territoire", False),
    ("entreprise", "Entreprise", False),
    ("particulier", "Particulier", False),
    ("service_municipal", "Service municipal", False),
    ("partenaire", "Partenaire conventionné", True),
    ("interne", "Usage interne", True),
]


# ---------------------------------------------------------------------------
# Catégories de preneurs
# ---------------------------------------------------------------------------

@bp.route("/categories", methods=["GET", "POST"])
@login_required
@require_perm("salles:tarifs")
def categories():
    """Le second axe de la grille : qui loue, et donc à quel prix."""
    if request.method == "POST":
        libelle = _texte("libelle")
        if not libelle:
            flash("Le libellé est obligatoire.", "danger")
        else:
            import re
            import unicodedata

            base = unicodedata.normalize("NFKD", libelle)
            base = "".join(c for c in base if not unicodedata.combining(c))
            code = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_")[:40] or "categorie"
            n, candidat = 1, code
            while CategoriePreneur.query.filter_by(code=candidat).first():
                n += 1
                candidat = f"{code}_{n}"[:40]

            db.session.add(CategoriePreneur(
                code=candidat, libelle=libelle,
                description=_texte("description") or None,
                gratuit_par_defaut=_case("gratuit_par_defaut"),
                ordre=(CategoriePreneur.query.count() + 1) * 10,
            ))
            db.session.commit()
            journaliser("salles.categorie", cible=libelle)
            flash(f"Catégorie « {libelle} » ajoutée.", "success")
        return redirect(url_for("salles.categories"))

    return render_template(
        "salles/categories.html",
        categories=CategoriePreneur.query.order_by(CategoriePreneur.ordre, CategoriePreneur.libelle).all(),
        depart=CATEGORIES_DEPART,
    )


@bp.route("/categories/installer", methods=["POST"])
@login_required
@require_perm("salles:tarifs")
def categories_installer():
    if CategoriePreneur.query.count():
        flash("Des catégories existent déjà : rien n'a été ajouté.", "warning")
        return redirect(url_for("salles.categories"))
    for rang, (code, libelle, gratuit) in enumerate(CATEGORIES_DEPART):
        db.session.add(CategoriePreneur(
            code=code, libelle=libelle, gratuit_par_defaut=gratuit, ordre=rang * 10,
        ))
    db.session.commit()
    journaliser("salles.categories_depart", details={"nombre": len(CATEGORIES_DEPART)})
    flash(f"{len(CATEGORIES_DEPART)} catégories créées. Retirez celles qui ne vous servent pas.", "success")
    return redirect(url_for("salles.categories"))


@bp.route("/categories/<int:categorie_id>/basculer", methods=["POST"])
@login_required
@require_perm("salles:tarifs")
def categorie_basculer(categorie_id: int):
    categorie = CategoriePreneur.query.get_or_404(categorie_id)
    categorie.actif = not categorie.actif
    db.session.commit()
    flash(f"« {categorie.libelle} » {'réactivée' if categorie.actif else 'désactivée'}.", "success")
    return redirect(url_for("salles.categories"))


@bp.route("/categories/<int:categorie_id>/supprimer", methods=["POST"])
@login_required
@require_perm("salles:tarifs")
def categorie_supprimer(categorie_id: int):
    categorie = CategoriePreneur.query.get_or_404(categorie_id)
    libelle = categorie.libelle
    db.session.delete(categorie)
    commit_delete(
        "cette catégorie",
        f"Catégorie « {libelle} » supprimée, avec ses tarifs.",
        blocked_message=f"« {libelle} » est utilisée par des réservations : désactivez-la plutôt.",
    )
    return redirect(url_for("salles.categories"))


# ---------------------------------------------------------------------------
# Grille tarifaire
# ---------------------------------------------------------------------------

@bp.route("/tarifs", methods=["GET", "POST"])
@login_required
@require_perm("salles:tarifs")
def tarifs():
    """Salle × unité × catégorie, historisé par date d'effet."""
    salles = espaces_louables()
    categories = CategoriePreneur.query.filter_by(actif=True).order_by(
        CategoriePreneur.ordre, CategoriePreneur.libelle
    ).all()

    if request.method == "POST":
        espace_id = _entier("espace_id")
        categorie_id = _entier("categorie_id")
        date_debut = _date("date_debut") or date.today()
        # Tout est lu avant d'enregistrer : un tarif illisible était sauté, et
        # l'ancien prix continuait de s'appliquer sans que rien ne le dise.
        try:
            montants = {unite: _montant(f"montant_{unite}", f"Le tarif « {UNITES_TARIF_LABELS[unite]} »")
                        for unite in UNITES_TARIF}
        except MontantIllisible as erreur:
            flash(f"{erreur} Aucun tarif n'a été enregistré.", "danger")
            return redirect(url_for("salles.tarifs", espace_id=espace_id, categorie_id=categorie_id))
        enregistres = 0
        for unite, montant in montants.items():
            if montant is None:
                continue
            db.session.add(TarifSalle(
                espace_id=espace_id, categorie_id=categorie_id, unite=unite,
                montant=montant, date_debut=date_debut,
                commentaire=_texte("commentaire") or None,
                created_by_user_id=getattr(current_user, "id", None),
            ))
            enregistres += 1
        if not (espace_id and categorie_id and enregistres):
            flash("Choisissez une salle, une catégorie et au moins un montant.", "danger")
        else:
            db.session.commit()
            journaliser("salles.tarifs", details={"espace": espace_id, "lignes": enregistres})
            flash(
                f"{enregistres} tarif(s) enregistré(s) à effet du {date_debut.strftime('%d/%m/%Y')}. "
                "Les réservations déjà calculées ne bougent pas.",
                "success",
            )
        return redirect(url_for("salles.tarifs", espace_id=espace_id, categorie_id=categorie_id))

    espace_id = request.args.get("espace_id", type=int) or (salles[0].id if salles else None)
    jour = _date_reference()

    # La grille du jour, lisible d'un coup d'œil : une ligne par catégorie.
    lignes = []
    if espace_id:
        for categorie in categories:
            lignes.append({
                "categorie": categorie,
                "montants": grille_en_vigueur(espace_id, categorie.id, jour),
            })

    historique = []
    if espace_id:
        historique = (
            TarifSalle.query
            .filter(TarifSalle.espace_id == espace_id)
            .order_by(TarifSalle.date_debut.desc(), TarifSalle.id.desc())
            .limit(60).all()
        )

    return render_template(
        "salles/tarifs.html",
        salles=salles, categories=categories, espace_id=espace_id,
        espace=Espace.query.get(espace_id) if espace_id else None,
        lignes=lignes, historique=historique, jour=jour,
        unites=UNITES_TARIF, unites_labels=UNITES_TARIF_LABELS,
        aujourdhui=date.today(),
    )


def _date_reference():
    brut = (request.args.get("au") or "").strip()
    if brut:
        try:
            return date.fromisoformat(brut)
        except ValueError:
            pass
    return date.today()


@bp.route("/tarifs/<int:tarif_id>/supprimer", methods=["POST"])
@login_required
@require_perm("salles:tarifs")
def tarif_supprimer(tarif_id: int):
    tarif = TarifSalle.query.get_or_404(tarif_id)
    espace_id = tarif.espace_id
    db.session.delete(tarif)
    db.session.commit()
    flash("Ligne de tarif supprimée.", "success")
    return redirect(url_for("salles.tarifs", espace_id=espace_id))


# ---------------------------------------------------------------------------
# Prestations annexes et majorations
# ---------------------------------------------------------------------------

@bp.route("/prestations", methods=["GET", "POST"])
@login_required
@require_perm("salles:tarifs")
def prestations():
    """Vidéoprojecteur, sono, ménage, mise en place des tables, café."""
    if request.method == "POST":
        cible = _texte("cible")
        montant = pourcentage = montant_fixe = None
        try:
            if cible == "prestation":
                montant = _montant("montant", "Le montant de la prestation")
            elif cible == "majoration":
                pourcentage = _nombre("pourcentage", "Le pourcentage")
                montant_fixe = _montant("montant_fixe", "Le montant de la majoration")
        except MontantIllisible as erreur:
            flash(f"{erreur} Rien n'a été ajouté.", "danger")
            return redirect(url_for("salles.prestations"))
        if cible == "prestation":
            libelle = _texte("libelle")
            if not libelle:
                flash("Le libellé est obligatoire.", "danger")
            else:
                db.session.add(PrestationSalle(
                    libelle=libelle, description=_texte("description") or None,
                    montant=montant or 0.0,
                    unite=_texte("unite", "forfait"),
                    ressource_id=_entier("ressource_id"),
                    ordre=(PrestationSalle.query.count() + 1) * 10,
                ))
                db.session.commit()
                flash(f"Prestation « {libelle} » ajoutée.", "success")
        elif cible == "majoration":
            libelle = _texte("libelle_majoration")
            if not libelle:
                flash("Le libellé de la majoration est obligatoire.", "danger")
            elif not pourcentage and not montant_fixe:
                flash("Une majoration sans pourcentage ni montant ne majore rien.", "danger")
            elif pourcentage and montant_fixe:
                flash(
                    "Choisissez un pourcentage OU un montant fixe, pas les deux : "
                    "une règle qu'on ne sait pas dire en une phrase finit en litige.",
                    "danger",
                )
            else:
                db.session.add(MajorationSalle(
                    libelle=libelle, condition=_texte("condition", "soiree"),
                    seuil_minute=_heure_en_minutes("seuil_heure"),
                    pourcentage=pourcentage, montant_fixe=montant_fixe,
                ))
                db.session.commit()
                flash(f"Majoration « {libelle} » ajoutée.", "success")
        return redirect(url_for("salles.prestations"))

    return render_template(
        "salles/prestations.html",
        prestations=PrestationSalle.query.order_by(PrestationSalle.ordre, PrestationSalle.libelle).all(),
        majorations=MajorationSalle.query.order_by(MajorationSalle.condition).all(),
        unites=UNITES_PRESTATION, unites_labels=UNITES_PRESTATION_LABELS,
        conditions=CONDITIONS_MAJORATION, conditions_labels=CONDITIONS_MAJORATION_LABELS,
        materiel=RessourceMobile.query.filter_by(actif=True).order_by(
            RessourceMobile.ordre, RessourceMobile.nom
        ).all(),
    )


def _heure_en_minutes(champ: str):
    from app.models import minutes_depuis_texte

    return minutes_depuis_texte(_texte(champ))


@bp.route("/prestations/<int:prestation_id>/supprimer", methods=["POST"])
@login_required
@require_perm("salles:tarifs")
def prestation_supprimer(prestation_id: int):
    prestation = PrestationSalle.query.get_or_404(prestation_id)
    db.session.delete(prestation)
    db.session.commit()
    flash("Prestation supprimée. Les réservations qui l'utilisaient gardent leur prix.", "success")
    return redirect(url_for("salles.prestations"))


@bp.route("/majorations/<int:majoration_id>/supprimer", methods=["POST"])
@login_required
@require_perm("salles:tarifs")
def majoration_supprimer(majoration_id: int):
    majoration = MajorationSalle.query.get_or_404(majoration_id)
    db.session.delete(majoration)
    db.session.commit()
    flash("Majoration supprimée.", "success")
    return redirect(url_for("salles.prestations"))


# ---------------------------------------------------------------------------
# Preneurs
# ---------------------------------------------------------------------------

@bp.route("/preneurs")
@login_required
@require_perm("locations:view")
def preneurs():
    recherche = (request.args.get("q") or "").strip()
    q = Preneur.query
    if recherche:
        q = filtre_mots(q, recherche, [Preneur.nom, Preneur.contact_nom])
    return render_template(
        "salles/preneurs.html",
        preneurs=q.order_by(Preneur.actif.desc(), Preneur.nom).limit(200).all(),
        recherche=recherche, aujourdhui=date.today(),
    )


@bp.route("/preneur/<int:preneur_id>/anonymiser", methods=["POST"])
@login_required
@require_perm("locations:edit")
def preneur_anonymiser(preneur_id: int):
    """Locataire qui ne loue plus (audit 3.8) : coordonnées effacées. Refusé
    tant qu'une réservation est en cours ou qu'un solde reste dû. Les
    factures et avoirs déjà émis sont des copies figées : ils restent
    intacts, comme la loi l'exige pour les pièces comptables."""
    preneur = Preneur.query.get_or_404(preneur_id)
    reservations = Reservation.query.filter_by(preneur_id=preneur.id).all()
    en_cours = [r for r in reservations if r.statut in ("option", "confirmee")]
    dues = [r for r in reservations if r.statut != "annulee" and (r.montant_du or 0) - (r.montant_regle or 0) > 0.005]
    if en_cours or dues:
        flash("Anonymisation impossible : ce locataire a encore une réservation en cours ou un solde dû.", "danger")
        return redirect(url_for("salles.preneur_form", preneur_id=preneur.id))
    preneur.nom = f"Locataire anonymisé #{preneur.id}"
    for champ in ("contact_nom", "representant", "email", "telephone", "adresse", "code_postal", "ville",
                  "siret", "assurance_reference", "notes", "assurance_rc_fin"):
        setattr(preneur, champ, None)
    preneur.actif = False
    db.session.commit()
    journaliser("salles.preneur_anonymise", cible=f"preneur #{preneur.id}")
    flash("Locataire anonymisé. Les factures déjà émises restent inchangées.", "success")
    return redirect(url_for("salles.preneurs"))


@bp.route("/preneur/nouveau", methods=["GET", "POST"])
@bp.route("/preneur/<int:preneur_id>/modifier", methods=["GET", "POST"])
@login_required
@require_perm("locations:edit")
def preneur_form(preneur_id: int | None = None):
    preneur = Preneur.query.get_or_404(preneur_id) if preneur_id else None
    categories = CategoriePreneur.query.filter_by(actif=True).order_by(
        CategoriePreneur.ordre, CategoriePreneur.libelle
    ).all()

    if request.method == "POST":
        nom = _texte("nom")
        if not nom:
            flash("Le nom du preneur est obligatoire.", "danger")
        else:
            if preneur is None:
                preneur = Preneur(created_by_user_id=getattr(current_user, "id", None))
                db.session.add(preneur)
            preneur.nom = nom
            preneur.categorie_id = _entier("categorie_id")
            preneur.contact_nom = _texte("contact_nom") or None
            preneur.representant = _texte("representant") or None
            preneur.email = _texte("email") or None
            preneur.telephone = _texte("telephone") or None
            preneur.adresse = _texte("adresse") or None
            preneur.code_postal = _texte("code_postal") or None
            preneur.ville = _texte("ville") or None
            preneur.siret = _texte("siret") or None
            preneur.assurance_rc_fin = _date("assurance_rc_fin")
            preneur.assurance_reference = _texte("assurance_reference") or None
            preneur.notes = _texte("notes") or None
            preneur.actif = _case("actif")
            db.session.commit()
            journaliser("salles.preneur", cible=f"preneur #{preneur.id}")
            flash(f"Preneur « {preneur.nom} » enregistré.", "success")
            return redirect(url_for("salles.preneurs"))

    return render_template(
        "salles/preneur_form.html", preneur=preneur, categories=categories,
        aujourdhui=date.today(),
    )


# ---------------------------------------------------------------------------
# Réservations
# ---------------------------------------------------------------------------

def _dossier(reservation: Reservation) -> str:
    """Le dossier d'où l'on vient : celui de la nouvelle interface, ou le complet."""
    if simple.vient_d_ici():
        return url_for("salles.reservations", i=reservation.id)
    return url_for("salles.reservation_fiche", reservation_id=reservation.id)


@bp.route("/reservations")
@login_required
@require_perm("locations:view")
def reservations():
    """La liste de l'accueil. La purge des options passées se fait ici :
    ouvrir cet écran suffit à nettoyer les fantômes, sans tâche planifiée."""
    liberees = purger_options_expirees()
    if liberees:
        flash(f"{liberees} option(s) arrivée(s) à échéance ont été libérées.", "info")
    if simple.demandee():
        return simple.montrer_liste()

    statut = (request.args.get("statut") or "").strip()
    q = Reservation.query
    if statut in STATUTS_RESERVATION:
        q = q.filter(Reservation.statut == statut)
    lignes = q.order_by(Reservation.created_at.desc()).limit(200).all()

    return render_template(
        "salles/reservations.html",
        reservations=lignes, statut=statut,
        statuts=STATUTS_RESERVATION, statuts_labels=STATUTS_RESERVATION_LABELS,
        aujourdhui=date.today(),
    )


@bp.route("/reservation/nouvelle", methods=["GET", "POST"])
@login_required
@require_perm("locations:edit")
def reservation_nouvelle():
    """Une seule page : qui, quelle salle, quelles dates, quelles options.

    Le prix se calcule tout seul et s'affiche ligne par ligne à la
    validation — la secrétaire n'a aucun barème à connaître.
    """
    salles = espaces_louables()
    liste_preneurs = Preneur.query.filter_by(actif=True).order_by(Preneur.nom).all()
    catalogue = PrestationSalle.query.filter_by(actif=True).order_by(
        PrestationSalle.ordre, PrestationSalle.libelle
    ).all()

    ici = simple.vient_d_ici()
    if ici:
        manque = simple.refus(request.form)
        if manque:
            return simple.montrer_saisie(request.form, probleme=manque)
    elif request.method == "GET" and simple.saisie_demandee():
        return simple.montrer_saisie(request.args)

    if request.method == "POST":
        preneur = simple.nouveau_preneur(request.form) if ici else None
        preneur = preneur or Preneur.query.get(_entier("preneur_id") or 0)
        espace = Espace.query.get(_entier("espace_id") or 0)
        titre = _texte("titre")
        debut = _texte("heure_debut", "09:00")
        fin = _texte("heure_fin", "12:00")
        date_debut = _date("date_debut")
        date_fin = _date("date_fin") or date_debut
        if ici:
            debut, fin = simple.heures(request.form)
            titre = titre or preneur.nom

        erreurs = []
        if preneur is None:
            erreurs.append("Choisissez un preneur.")
        if espace is None:
            erreurs.append("Choisissez une salle.")
        if not titre:
            erreurs.append("L'intitulé est obligatoire.")
        if not date_debut:
            erreurs.append("Il faut au moins une date.")
        try:
            normaliser_plage(debut, fin)
        except SalleErreur as exc:
            erreurs.append(str(exc))
        caution = acompte = None
        quantites = {}
        try:
            caution = _montant("caution_montant", "La caution")
            acompte = _montant("acompte_montant", "L'acompte")
            quantites = {p.id: _nombre(f"prestation_{p.id}", f"La quantité de « {p.libelle} »", mini=0)
                         for p in catalogue}
        except MontantIllisible as exc:
            erreurs.append(str(exc))

        if erreurs and ici:
            return simple.montrer_saisie(request.form, probleme=erreurs[0])
        if erreurs:
            for message in erreurs:
                flash(message, "danger")
            return render_template(
                "salles/reservation_form.html", salles=salles, preneurs=liste_preneurs,
                catalogue=catalogue, aujourdhui=date.today(), reservation=None,
            )

        jours = {int(j) for j in request.form.getlist("jour_semaine") if str(j).isdigit()}
        if ici:
            jours = simple.jours_retenus(request.form, date_debut, date_fin)
        dates = dates_recurrentes(
            date_debut, date_fin, jours or None,
            # Une seule date, choisie exprès : un jour férié se loue aussi.
            sauter_feries=_case("sauter_feries") and not (ici and date_fin == date_debut),
        )
        if not dates and ici:
            return simple.montrer_saisie(request.form, probleme="Aucune date ne correspond à ces jours.")
        if not dates:
            flash("Aucune date ne correspond à ces critères.", "danger")
            return render_template(
                "salles/reservation_form.html", salles=salles, preneurs=liste_preneurs,
                catalogue=catalogue, aujourdhui=date.today(), reservation=None,
            )

        if preneur.id is None:
            preneur.created_by_user_id = getattr(current_user, "id", None)
            db.session.add(preneur)
            db.session.flush()
        reservation = Reservation(
            reference=reference_unique(date_debut),
            preneur_id=preneur.id, espace_id=espace.id,
            categorie_id=preneur.categorie_id,
            titre=titre, effectif=_entier("effectif"),
            statut="option" if _case("poser_option") else "confirmee",
            option_expire_le=_date("option_expire_le") or (
                simple.fin_option(date_debut) if ici and _case("poser_option") else None),
            gratuite=_case("gratuite"),
            motif_gratuite=_texte("motif_gratuite") or None,
            caution_montant=caution,
            acompte_montant=acompte,
            referent=_texte("referent") or None,
            conditions_particulieres=_texte("conditions_particulieres") or None,
            notes=_texte("notes") or None,
            created_by_user_id=getattr(current_user, "id", None),
        )
        # Une catégorie gratuite par principe : on pré-coche, le motif reste dû.
        if preneur.categorie is not None and preneur.categorie.gratuit_par_defaut:
            reservation.gratuite = True
            if not reservation.motif_gratuite:
                reservation.motif_gratuite = f"Catégorie « {preneur.categorie.libelle} » : gratuité de principe."
        db.session.add(reservation)
        db.session.flush()

        for prestation in catalogue:
            quantite = quantites[prestation.id]
            if not quantite:
                continue
            db.session.add(ReservationPrestation(
                reservation=reservation, prestation_id=prestation.id,
                libelle=prestation.libelle, montant_unitaire=prestation.montant,
                unite=prestation.unite, quantite=quantite,
            ))

        appliquer_dates(reservation, dates, debut, fin)
        db.session.flush()
        recalculer(reservation)

        # Les prestations adossées à un matériel partagé le retiennent sur
        # chacune des dates : sinon on facturerait un vidéoprojecteur déjà
        # promis à quelqu'un d'autre.
        besoins = {}
        for ligne in reservation.prestations:
            ressource_id = getattr(ligne.prestation, "ressource_id", None)
            if ressource_id:
                besoins[ressource_id] = besoins.get(ressource_id, 0) + max(1, int(ligne.quantite or 1))
        alertes = []
        if besoins:
            for occupation in reservation.occupations:
                alertes.extend(appliquer_ressources(occupation, besoins))

        # Confirmer dès la saisie passe par les mêmes contrôles que le bouton
        # « Confirmée » du dossier. Sans cela, décocher « Poser une option »
        # réservait une salle déjà prise.
        empechements = bloquants(reservation) if reservation.statut == "confirmee" else []
        if empechements:
            reservation.statut = "option"
            reservation.option_expire_le = simple.fin_option(date_debut) if ici else None

        db.session.commit()
        if empechements:
            flash(
                "La demande est gardée en option, elle n'est pas confirmée : " + empechements[0]["message"]
                + (f" (et {len(empechements) - 1} autre(s) point(s))" if len(empechements) > 1 else "")
                + " Réglez ce point, puis confirmez depuis le dossier.",
                "warning",
            )
        for alerte in list(dict.fromkeys(alertes))[:3]:
            flash(f"⚠️ {alerte}", "warning")

        journaliser("salles.reservation", cible=reservation.reference,
                    details={"preneur": preneur.id, "dates": len(dates)})
        if ici:
            if not empechements:
                flash(simple.phrase_creation(reservation), "success")
            return redirect(_dossier(reservation))
        flash(
            f"Réservation {reservation.reference} créée : {len(dates)} date(s), "
            f"{reservation.montant_du:.2f} €.",
            "success",
        )
        return redirect(_dossier(reservation))

    return render_template(
        "salles/reservation_form.html", salles=salles, preneurs=liste_preneurs,
        catalogue=catalogue, aujourdhui=date.today(), reservation=None,
        espace_prefere=request.args.get("espace_id", type=int),
        jour_prefere=(request.args.get("jour") or date.today().isoformat()),
    )


@bp.route("/reservation/<int:reservation_id>")
@login_required
@require_perm("locations:view")
def reservation_fiche(reservation_id: int):
    reservation = Reservation.query.get_or_404(reservation_id)
    return render_template(
        "salles/reservation_fiche.html",
        r=reservation, controles=controles(reservation),
        statuts=STATUTS_RESERVATION, statuts_labels=STATUTS_RESERVATION_LABELS,
        aujourdhui=date.today(),
    )


@bp.route("/reservation/<int:reservation_id>/statut", methods=["POST"])
@login_required
@require_perm("locations:edit")
def reservation_statut(reservation_id: int):
    """Confirmer, annuler, clore. La confirmation refuse de passer tant
    qu'un contrôle bloquant n'est pas levé — trop de monde, conflit de
    dates, gratuité sans motif."""
    reservation = Reservation.query.get_or_404(reservation_id)
    vers = _texte("statut")
    if vers not in STATUTS_RESERVATION:
        flash("Statut inconnu.", "danger")
        return redirect(_dossier(reservation))

    if vers in ("confirmee", "realisee"):
        empechements = bloquants(reservation)
        if empechements:
            flash(
                "Impossible de confirmer : " + empechements[0]["message"]
                + (f" (et {len(empechements) - 1} autre(s) point(s))" if len(empechements) > 1 else ""),
                "danger",
            )
            return redirect(_dossier(reservation))

    ancien = reservation.statut
    if reservation.avoir_numero and vers != "annulee":
        flash("Cette réservation a été annulée par un avoir : créez une nouvelle réservation "
              "plutôt que de la réactiver (la facture et l'avoir restent au registre).", "danger")
        return redirect(_dossier(reservation))
    if vers == "annulee" and reservation.facture_numero and not reservation.avoir_numero:
        _emettre_avoir(reservation, _texte("motif") or "Annulation de la mise à disposition")
    reservation.statut = vers
    if vers != "option":
        reservation.option_expire_le = None
    synchroniser_statut_occupations(reservation)
    recalculer(reservation)
    db.session.commit()
    journaliser("salles.reservation_statut", cible=reservation.reference,
                details={"de": ancien, "vers": vers})
    flash(f"{reservation.reference} : {STATUTS_RESERVATION_LABELS[vers].lower()}.", "success")
    return redirect(_dossier(reservation))


@bp.route("/reservation/<int:reservation_id>/reglements", methods=["POST"])
@login_required
@require_perm("locations:edit")
def reservation_reglements(reservation_id: int):
    """Caution, acompte, solde, clés : le suivi du quotidien."""
    reservation = Reservation.query.get_or_404(reservation_id)
    try:
        caution = _montant("caution_montant", "La caution")
        acompte = _montant("acompte_montant", "L'acompte demandé")
        montant_manuel = _montant("montant_manuel", "Le prix imposé")
    except MontantIllisible as erreur:
        flash(f"{erreur} Le suivi n'a pas été modifié.", "danger")
        return redirect(_dossier(reservation))
    reservation.caution_montant = caution
    reservation.caution_encaissee = _case("caution_encaissee")
    reservation.caution_restituee_le = _date("caution_restituee_le")
    # Montant d'acompte DEMANDÉ ; l'argent reçu s'enregistre en encaissements
    # (route « encaissement » ci-dessous), jamais par une simple date.
    reservation.acompte_montant = acompte
    reservation.cles_remises_le = _date("cles_remises_le")
    reservation.cles_rendues_le = _date("cles_rendues_le")

    # Prix imposé à la main : possible, mais jamais muet.
    motif = _texte("motif_montant_manuel") or None
    if reservation.facture_numero and (montant_manuel != reservation.montant_manuel):
        flash("La facture est émise : son montant ne change plus. Annulez la réservation "
              "(un avoir est émis) puis refaites-en une au bon prix.", "danger")
    elif montant_manuel is not None and not motif:
        flash("Un prix saisi à la main doit être motivé : la raison de l'écart sera imprimée.", "danger")
    else:
        reservation.montant_manuel = montant_manuel
        reservation.motif_montant_manuel = motif

    db.session.commit()
    journaliser("salles.reservation_reglements", cible=reservation.reference)
    flash("Suivi mis à jour.", "success")
    return redirect(_dossier(reservation))


@bp.route("/reservation/<int:reservation_id>/encaissement", methods=["POST"])
@login_required
@require_perm("locations:edit")
def reservation_encaisser(reservation_id: int):
    """Enregistre un règlement de location : il entre aussitôt en caisse
    (espèces, chèques) et dans le montant réglé de la réservation."""
    from app.services.encaissements import EncaissementErreur, enregistrer, verrouiller
    reservation = Reservation.query.get_or_404(reservation_id)
    try:
        verrouiller("reservation", reservation.id)
        encaissement = enregistrer(
            request.form.get("montant"), (request.form.get("mode") or "").strip(),
            date_encaissement=_date("date_encaissement") or date.today(),
            reservation=reservation, libelle=f"Location {reservation.reference}",
            commentaire=_texte("commentaire") or None,
            user_id=getattr(current_user, "id", None), jeton=request.form.get("jeton"),
            numero_cheque=_texte("numero_cheque") or None,
        )
        if simple.vient_d_ici():
            db.session.flush()
            db.session.refresh(reservation, ["encaissements"])
            simple.clore_si_fini(reservation)
        db.session.commit()
    except EncaissementErreur as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(_dossier(reservation))
    journaliser("salles.reservation_encaissement", cible=reservation.reference,
                details={"encaissement": encaissement.id, "montant": encaissement.montant, "mode": encaissement.mode})
    flash(f"Règlement de {encaissement.montant:.2f} € enregistré.", "success")
    return redirect(_dossier(reservation))


@bp.route("/reservation/<int:reservation_id>/encaissement/<int:encaissement_id>/contrepasser", methods=["POST"])
@login_required
@require_perm("locations:edit")
def reservation_contrepasser(reservation_id: int, encaissement_id: int):
    from app.models import Encaissement
    from app.services.encaissements import EncaissementErreur, contre_passer
    reservation = Reservation.query.get_or_404(reservation_id)
    encaissement = db.session.get(Encaissement, encaissement_id)
    if encaissement is None or encaissement.reservation_id != reservation.id:
        abort(404)
    motif = _texte("motif") or ""
    try:
        inverse = contre_passer(encaissement, motif, user_id=getattr(current_user, "id", None),
                                jeton=request.form.get("jeton"))
        db.session.commit()
    except EncaissementErreur as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(_dossier(reservation))
    journaliser("encaissement.contre_passation", cible=f"encaissement #{encaissement.id}",
                details={"reservation": reservation.reference, "contre_passation": inverse.id, "motif": motif})
    flash("Règlement contre-passé.", "success")
    return redirect(_dossier(reservation))


@bp.route("/reservation/<int:reservation_id>/supprimer", methods=["POST"])
@login_required
@require_perm("locations:edit")
def reservation_supprimer(reservation_id: int):
    reservation = Reservation.query.get_or_404(reservation_id)
    if reservation.encaissements:
        flash("Des règlements ont été reçus pour cette réservation : elle ne peut pas être supprimée. "
              "Annulez-la (et contre-passez les règlements si besoin).", "danger")
        return redirect(_dossier(reservation))
    if reservation.facture_numero:
        flash("Cette réservation est facturée : conservez-la au registre et utilisez l'annulation.", "danger")
        return redirect(_dossier(reservation))
    reference = reservation.reference
    db.session.delete(reservation)
    if commit_delete("cette réservation", f"Réservation {reference} supprimée, dates comprises."):
        journaliser("salles.reservation_suppression", cible=reference)
    return redirect(url_for("salles.reservations"))


# ---------------------------------------------------------------------------
# Documents : contrat, convention, état des lieux, facture, attestation
# ---------------------------------------------------------------------------

#: Ce que chaque document exige avant d'être édité, et le verbe qui va avec.
DOCUMENTS = {
    "contrat": ("Contrat / convention", True),
    "etat_lieux_entree": ("État des lieux d'entrée", False),
    "etat_lieux_sortie": ("État des lieux de sortie", False),
    "facture": ("Facture", True),
    "attestation": ("Attestation d'occupation", False),
    "avoir": ("Avoir", False),
}


def _nom_structure() -> str:
    from app.services.instance_settings import resolve_identity
    from flask import current_app

    try:
        _, organisation, _, _ = resolve_identity(
            current_app.config.get("APP_NAME", ""),
            current_app.config.get("ORGANIZATION_NAME", "Votre structure"),
        )
        return organisation or ""
    except Exception:  # noqa: BLE001 - un contrat ne doit pas tomber pour ça
        return ""


def _emettre_avoir(reservation: Reservation, motif: str) -> None:
    """Avoir numéroté qui annule une facture émise, figé comme elle."""
    import json

    from app.services import documents_salles as docs
    from app.services.financial_sequence import next_number
    _figer_facture(reservation)
    jour = date.today()
    prefixe = f"AV-{jour.year}-"
    existants = [r[0] for r in db.session.query(Reservation.avoir_numero)
                 .filter(Reservation.avoir_numero.like(prefixe + "%")).all()]
    numero = f"{prefixe}{next_number(f'avoir:{jour.year}', existants):04d}"
    reservation.avoir_numero = numero
    reservation.avoir_emis_le = jour
    reservation.avoir_snapshot_json = json.dumps(docs.instantane_avoir(reservation, numero, jour, motif[:255]),
                                                 ensure_ascii=False)
    journaliser("salles.avoir", cible=reservation.reference,
                details={"avoir": numero, "facture": reservation.facture_numero, "motif": motif[:255]})


def _figer_facture(reservation: Reservation, *, reconstitue: bool = False) -> None:
    import json

    from app.services import documents_salles as docs
    if reservation.facture_snapshot_json or not reservation.facture_numero:
        return
    reservation.facture_snapshot_json = json.dumps(docs.instantane_facture(
        reservation, reservation.facture_numero, reservation.facture_emise_le or date.today(),
        _nom_structure(), reconstitue=reconstitue), ensure_ascii=False)


def _numero_facture(jour: date) -> str:
    """Numérotation séquentielle par année, sans trou volontaire.

    Une facture annulée garde son numéro : c'est la règle comptable, et
    réutiliser un numéro est bien pire qu'en sauter un.
    """
    prefixe = f"FAC-{jour.year}-"
    existing = (
        db.session.query(Reservation.facture_numero)
        .filter(Reservation.facture_numero.like(prefixe + "%"))
        .all()
    )
    from app.services.financial_sequence import next_number
    numero = next_number(f"facture:{jour.year}", [r[0] for r in existing])
    return f"{prefixe}{numero:04d}"


@bp.route("/reservation/<int:reservation_id>/document/<genre>", methods=["GET", "POST"])
@login_required
@require_perm("locations:view")
def reservation_document(reservation_id: int, genre: str):
    """Édite le document et le renvoie en téléchargement.

    Rien n'est stocké : un document se régénère à l'identique depuis les
    données. Un fichier archivé finirait par diverger de la base, et
    personne ne saurait plus lequel fait foi.
    """
    from tempfile import mkdtemp

    from flask import send_file

    from app.services import documents_salles as docs

    if genre not in DOCUMENTS:
        abort(404)
    if request.method == "POST" and not can("locations:edit"):
        abort(403)
    reservation = Reservation.query.filter_by(id=reservation_id).with_for_update().first_or_404()
    libelle, exige_confirmation = DOCUMENTS[genre]

    # Réimprimer une facture ou un avoir déjà émis ne dépend plus des contrôles
    # de confirmation : le document est figé.
    if genre == "facture" and reservation.facture_numero:
        exige_confirmation = False
    if exige_confirmation:
        empechements = bloquants(reservation)
        if empechements:
            flash(
                f"{libelle} non édité : {empechements[0]['message']}",
                "danger",
            )
            return redirect(_dossier(reservation))

    structure = _nom_structure()
    aujourdhui = date.today()

    if genre == "contrat":
        document = docs.contrat(reservation, structure)
        if request.method == "POST":
            reservation.contrat_edite_le = aujourdhui
        suffixe = reservation.type_document
    elif genre == "etat_lieux_entree":
        document = docs.etat_des_lieux(reservation, sortie=False)
        suffixe = "etat-des-lieux-entree"
    elif genre == "etat_lieux_sortie":
        document = docs.etat_des_lieux(reservation, sortie=True)
        suffixe = "etat-des-lieux-sortie"
    elif genre == "attestation":
        document = docs.attestation(reservation, structure)
        suffixe = "attestation"
    elif genre == "facture":
        if reservation.gratuite:
            flash("Une mise à disposition gratuite ne se facture pas.", "warning")
            return redirect(_dossier(reservation))
        if not reservation.facture_numero:
            if request.method != "POST":
                flash("Utilisez le bouton Émettre la facture pour lui attribuer son numéro.", "info")
                return redirect(_dossier(reservation))
            reservation.facture_numero = _numero_facture(aujourdhui)
            reservation.facture_emise_le = aujourdhui
            _figer_facture(reservation)
        else:
            # Facture émise avant le figeage : l'instantané est reconstitué une
            # fois, avec une mention, puis ne bouge plus.
            _figer_facture(reservation, reconstitue=True)
        document = docs.facture(reservation, reservation.facture_numero, structure)
        suffixe = "facture"
    elif genre == "avoir":
        if not reservation.avoir_numero:
            abort(404)
        document = docs.avoir(reservation)
        suffixe = "avoir"

    db.session.commit()
    journaliser("salles.document", cible=reservation.reference, details={"genre": genre})

    dossier = mkdtemp(prefix="doc-salles-")
    chemin_docx, chemin_pdf = docs.ecrire(
        document, dossier, docs.nom_fichier(reservation, suffixe),
    )
    chemin = chemin_pdf or chemin_docx
    return send_file(chemin, as_attachment=True, download_name=os.path.basename(chemin))


@bp.route("/reservation/<int:reservation_id>/etat-lieux", methods=["POST"])
@login_required
@require_perm("locations:edit")
def reservation_etat_lieux(reservation_id: int):
    """Consigne les états des lieux réellement faits et les dégradations."""
    reservation = Reservation.query.get_or_404(reservation_id)
    reservation.etat_lieux_entree_le = _date("etat_lieux_entree_le")
    reservation.etat_lieux_sortie_le = _date("etat_lieux_sortie_le")
    reservation.degradations_constatees = _texte("degradations_constatees") or None
    reservation.contrat_signe_le = _date("contrat_signe_le")
    db.session.commit()
    journaliser("salles.etat_lieux", cible=reservation.reference)

    if reservation.degradations_constatees and not reservation.caution_restituee_le:
        flash(
            "Dégradations consignées : pensez au sort du dépôt de garantie "
            "avant de le restituer.",
            "warning",
        )
    else:
        flash("États des lieux enregistrés.", "success")
    return redirect(_dossier(reservation))


# ---------------------------------------------------------------------------
# Impayés et cautions à rendre
# ---------------------------------------------------------------------------

@bp.route("/impayes")
@login_required
@require_perm("locations:view")
def impayes():
    """Ce qui reste à encaisser, et l'argent qui n'est pas à nous.

    Les deux colonnes vont ensemble : une caution qu'on garde alors que
    tout est réglé, c'est une réclamation qui arrive ; un solde jamais
    encaissé, c'est une recette perdue.
    """
    candidates = (
        Reservation.query
        .filter(Reservation.statut.in_(["confirmee", "realisee"]))
        .filter(Reservation.gratuite.is_(False))
        .order_by(Reservation.created_at.desc())
        .limit(500).all()
    )
    a_encaisser = [r for r in candidates if r.impayee]
    cautions = [
        r for r in Reservation.query.filter(Reservation.caution_encaissee.is_(True)).all()
        if r.caution_a_restituer
    ]
    return render_template(
        "salles/impayes.html",
        impayes=a_encaisser, cautions=cautions,
        total=round(sum(r.reste_du for r in a_encaisser), 2),
        total_cautions=round(sum(float(r.caution_montant or 0) for r in cautions), 2),
        aujourdhui=date.today(),
    )


# ---------------------------------------------------------------------------
# Ressources mobiles
# ---------------------------------------------------------------------------

@bp.route("/ressources", methods=["GET", "POST"])
@login_required
@require_perm("salles:edit")
def ressources():
    """Le vidéoprojecteur unique pour quatre salles."""
    from app.models import RessourceMobile
    from app.services.salles import ressources_disponibles

    if request.method == "POST":
        nom = _texte("nom")
        if not nom:
            flash("Le nom du matériel est obligatoire.", "danger")
        else:
            db.session.add(RessourceMobile(
                nom=nom, description=_texte("description") or None,
                quantite=max(1, _entier("quantite") or 1),
                ordre=(RessourceMobile.query.count() + 1) * 10,
            ))
            db.session.commit()
            flash(f"« {nom} » ajouté au matériel partagé.", "success")
        return redirect(url_for("salles.ressources"))

    jour = _date_arg_local("jour") or date.today()
    debut = (request.args.get("debut") or "09:00").strip()
    fin = (request.args.get("fin") or "12:00").strip()
    etats = []
    try:
        etats = ressources_disponibles(jour, debut, fin)
    except SalleErreur as exc:
        flash(str(exc), "warning")

    return render_template(
        "salles/ressources.html",
        ressources=RessourceMobile.query.order_by(
            RessourceMobile.ordre, RessourceMobile.nom
        ).all(),
        etats=etats, jour=jour, debut=debut, fin=fin,
    )


def _date_arg_local(nom: str):
    brut = (request.args.get(nom) or "").strip()
    if not brut:
        return None
    try:
        return date.fromisoformat(brut)
    except ValueError:
        return None


@bp.route("/ressource/<int:ressource_id>/supprimer", methods=["POST"])
@login_required
@require_perm("salles:edit")
def ressource_supprimer(ressource_id: int):
    from app.models import RessourceMobile

    ressource = RessourceMobile.query.get_or_404(ressource_id)
    nom = ressource.nom
    db.session.delete(ressource)
    db.session.commit()
    flash(f"« {nom} » retiré du matériel partagé.", "success")
    return redirect(url_for("salles.ressources"))


# ---------------------------------------------------------------------------
# Bilan : taux d'occupation et valorisation
# ---------------------------------------------------------------------------

def _periode_demandee():
    """La période analysée : l'année scolaire en cours par défaut.

    Un centre social raisonne en année scolaire, pas en année civile — un
    bilan de septembre à juin parle à tout le monde, un bilan de janvier à
    décembre coupe les activités en deux.
    """
    aujourdhui = date.today()
    debut = _date_arg_local("debut")
    fin = _date_arg_local("fin")
    if debut and fin:
        return (debut, fin) if debut <= fin else (fin, debut)
    rentree = aujourdhui.year if aujourdhui.month >= 9 else aujourdhui.year - 1
    return date(rentree, 9, 1), date(rentree + 1, 8, 31)


@bp.route("/bilan")
@login_required
@require_perm("salles:view")
def bilan():
    """« Vos locaux sont-ils utilisés ? » et « que valent-ils ? »"""
    from app.services.bilan_salles import (
        FAMILLES_LABELS,
        FAMILLES_OCCUPANTES,
        PERIMETRES,
        PERIMETRES_AIDE,
        PERIMETRES_LABELS,
        phrase_pour_dossier,
        synthese,
    )

    sites = Site.query.filter(Site.actif.is_(True)).order_by(Site.nom).all()
    site_id = request.args.get("site_id", type=int) or (sites[0].id if sites else None)
    site = Site.query.get(site_id) if site_id else None
    if site is None:
        flash("Créez d'abord un site pour établir un bilan.", "warning")
        return redirect(url_for("salles.index"))

    debut, fin = _periode_demandee()
    donnees = synthese(site.id, debut, fin, _texte_arg("perimetre", "activite"))

    return render_template(
        "salles/bilan.html",
        site=site, sites=sites, **donnees,
        familles_labels=FAMILLES_LABELS,
        familles_occupantes=FAMILLES_OCCUPANTES,
        couleurs=COULEURS_FAMILLES,
        perimetres=PERIMETRES, perimetres_labels=PERIMETRES_LABELS,
        perimetres_aide=PERIMETRES_AIDE,
        phrase=phrase_pour_dossier(site, donnees),
    )


def _texte_arg(nom: str, defaut: str = "") -> str:
    return (request.args.get(nom) or defaut).strip()


#: Mêmes couleurs que le planning : l'équipe n'a pas deux codes à retenir.
#: Validées pour les daltonismes (écart minimal 25,2 en deutan), avec
#: libellés chiffrés systématiques pour compenser le faible contraste du
#: vert sur fond clair.
COULEURS_FAMILLES = {
    "activites": "#3b82f6",
    "equipe": "#10b981",
    "tiers": "#8b5cf6",
    "indisponible": "#ef4444",
}


@bp.route("/bilan/export.xlsx")
@login_required
@require_perm("salles:view")
def bilan_export():
    """Le même bilan en tableur, pour le coller dans un dossier."""
    from io import BytesIO

    from flask import send_file
    from openpyxl import Workbook

    from app.services.bilan_salles import FAMILLES_LABELS, phrase_pour_dossier, synthese

    site_id = request.args.get("site_id", type=int)
    site = (
        Site.query.get_or_404(site_id) if site_id
        else Site.query.filter(Site.actif.is_(True)).order_by(Site.id).first()
    )
    if site is None:
        abort(404)
    debut, fin = _periode_demandee()
    donnees = synthese(site.id, debut, fin, _texte_arg("perimetre", "activite"))

    classeur = Workbook()
    feuille = classeur.active
    feuille.title = "Occupation"
    feuille.append([f"{site.nom} — du {debut.strftime('%d/%m/%Y')} au {fin.strftime('%d/%m/%Y')}"])
    feuille.append([f"Périmètre : {donnees['perimetre_label']} ({donnees['nb_salles']} espace(s))"])
    feuille.append([])
    feuille.append(["Salle", "Heures occupées", "Potentiel (h)", "Taux (%)"]
                   + list(FAMILLES_LABELS.values()))
    for ligne in donnees["lignes"]:
        feuille.append(
            [ligne["espace"].nom, ligne["heures"], ligne["potentiel"], ligne["taux"]]
            + [ligne["familles"].get(f, 0) for f in FAMILLES_LABELS]
        )
    feuille.append([])
    feuille.append(["TOTAL", donnees["total_heures"], donnees["total_potentiel"],
                    donnees["taux_global"]])

    valeurs = donnees["valorisation"]
    bilan_feuille = classeur.create_sheet("Valorisation")
    bilan_feuille.append(["Contributions volontaires en nature", "Montant (€)"])
    bilan_feuille.append(["Reçu — locaux mis à disposition (prorata période)",
                          valeurs.get("recu_periode", 0)])
    bilan_feuille.append(["Donné — gratuités et rabais consentis", valeurs.get("donne", 0)])
    bilan_feuille.append(["Convenu — prix des mises à disposition payantes de la période", valeurs.get("convenu", 0)])
    bilan_feuille.append(["Encaissé — argent reçu pendant la période", valeurs.get("encaisse", 0)])
    bilan_feuille.append([])
    bilan_feuille.append(["Structures accueillies", valeurs.get("structures_accueillies", 0)])
    bilan_feuille.append(["Heures mises à disposition gratuitement",
                          valeurs.get("heures_gratuites", 0)])
    bilan_feuille.append([])
    bilan_feuille.append(["Phrase pour un dossier de subvention"])
    bilan_feuille.append([phrase_pour_dossier(site, donnees)])

    for f in (feuille, bilan_feuille):
        for colonne in f.columns:
            largeur = max((len(str(c.value or "")) for c in colonne), default=10)
            f.column_dimensions[colonne[0].column_letter].width = min(60, max(12, largeur + 2))

    tampon = BytesIO()
    classeur.save(tampon)
    tampon.seek(0)
    journaliser("salles.bilan_export", cible=site.code)
    return send_file(
        tampon, as_attachment=True,
        download_name=f"occupation_{site.code}_{debut.year}-{fin.year}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
