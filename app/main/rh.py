"""Module RH — réservé à la direction (permissions rh:view / rh:edit).

Salariés du centre : la direction affecte chaque salarié à son secteur et à
son poste dans le secteur. Nourrit le SENACS (emplois / ETP) et la masse
salariale. Peut être alimenté par import CSV/Excel depuis un outil RH externe
(la colonne « référence » sert de clé de rapprochement : réimporter met à
jour au lieu de dupliquer).

Chaque fiche se relie au compte de la personne (espace salarié : heures sup,
récupérations, frais km, documents). La page affiche en direct le solde
d'heures et les frais km de chacun ; les liens évidents (même nom des deux
côtés) se font tout seuls.
"""
from app.utils import spreadsheet_csv as csv
import io
from datetime import date

from flask import render_template, request, redirect, url_for, flash, Response
from flask_login import login_required

from app.rbac import require_perm, can
from app.secteurs import get_secteur_labels
from app.extensions import db
from app.models import Salarie, User, SENACS_TYPES_CONTRAT, SENACS_TYPES_CONTRAT_DICT
from app.services import espace_salarie as es
from app.services.audit import journaliser

from app.main.common import bp
from app.utils.montants import MontantIllisible, lire_montant_strict, lire_nombre_strict


def _parse_date(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            from datetime import datetime as _dt
            return _dt.strptime(raw, fmt).date()
        except Exception:
            continue
    return None


def _lire_etp(brut) -> float:
    return lire_nombre_strict(brut, nom="L'ETP (1 = temps plein)", mini=0, maxi=2)


def _lire_salaire(brut) -> float:
    return lire_montant_strict(brut, nom="Le salaire")


def _remplir_salarie(salarie: Salarie, form) -> None:
    """Remplit la fiche, ou lève ``MontantIllisible`` sans y avoir touché.

    Un salaire illisible effaçait celui déjà enregistré, et un ETP illisible
    devenait un temps plein, compté dans SENACS. Le salaire se vide toujours
    en effaçant le champ.
    """
    if (form.get("etp") or "").strip():
        etp = _lire_etp(form.get("etp"))
    else:
        etp = salarie.etp if salarie.etp is not None else 1.0
    salaire = _lire_salaire(form.get("salaire_brut_charge")) if (form.get("salaire_brut_charge") or "").strip() else None
    salarie.nom = (form.get("nom") or salarie.nom or "").strip()
    salarie.prenom = (form.get("prenom") or "").strip() or None
    salarie.poste = (form.get("poste") or "").strip() or None
    salarie.secteur = (form.get("secteur") or "").strip() or None
    contrat = (form.get("type_contrat") or "cdi").strip()
    salarie.type_contrat = contrat if contrat in SENACS_TYPES_CONTRAT_DICT else "autre"
    salarie.etp = etp
    salarie.salaire_brut_charge = salaire
    salarie.date_entree = _parse_date(form.get("date_entree"))
    salarie.date_sortie = _parse_date(form.get("date_sortie"))
    salarie.commentaire = (form.get("commentaire") or "").strip() or None


def stats_rh(annee: int) -> dict:
    """Effectif, ETP et masse salariale des salariés actifs, plus l'espace salarié en direct."""
    salaries = Salarie.query.order_by(Salarie.nom.asc(), Salarie.prenom.asc()).all()
    actifs = [s for s in salaries if s.actif_sur(annee)]
    par_secteur: dict[str, dict] = {}
    for s in actifs:
        sec = (s.secteur or "Non affecté").strip() or "Non affecté"
        d = par_secteur.setdefault(sec, {"nb": 0, "etp": 0.0, "masse": 0.0})
        d["nb"] += 1
        d["etp"] = round(d["etp"] + float(s.etp or 0), 2)
        d["masse"] = round(d["masse"] + float(s.salaire_brut_charge or 0), 2)
    frais_km = es.frais_km_par_salarie(annee)
    return {
        "salaries": salaries,
        "actifs": actifs,
        "sortis": [s for s in salaries if not s.actif_sur(annee)],
        "nb_actifs": len(actifs),
        "total_etp": round(sum(float(s.etp or 0) for s in actifs), 2),
        "masse_salariale": round(sum(float(s.salaire_brut_charge or 0) for s in actifs), 2),
        "non_affectes": sum(1 for s in actifs if not (s.secteur or "").strip()),
        "par_secteur": dict(sorted(par_secteur.items(), key=lambda kv: -kv[1]["etp"])),
        "soldes": es.soldes_par_salarie(),
        "frais_km": frais_km,
        "frais_km_total": sum(v["montant"] for v in frais_km.values()),
        "sans_compte": sum(1 for s in actifs if not s.user_id),
    }


def _annee_demandee() -> int:
    try:
        return int(request.args.get("annee") or date.today().year)
    except Exception:
        return date.today().year


@bp.route("/rh")
@login_required
@require_perm("rh:view")
def rh():
    annee = _annee_demandee()
    if can("rh:edit"):
        # Les liens évidents (même nom côté fiche et côté compte) se font seuls.
        bilan = es.lier_automatiquement()
        if bilan["liees"]:
            noms = ", ".join(f.nom_complet for f, _ in bilan["liees"])
            flash(f"Comptes reliés automatiquement à leur fiche : {noms}.", "success")
    from app.nouvelle_interface import equipe
    if equipe.demandee():
        return equipe.repondre()
    stats = stats_rh(annee)
    return render_template(
        "rh.html",
        stats=stats,
        annee=annee,
        secteurs=get_secteur_labels(active_only=True),
        types_contrat=SENACS_TYPES_CONTRAT,
        can_edit=can("rh:edit"),
        comptes_libres=es.comptes_disponibles() if can("rh:edit") else [],
        es=es,
    )


@bp.route("/rh/salaries/<int:salarie_id>/compte", methods=["POST"])
@login_required
@require_perm("rh:edit")
def rh_salarie_compte(salarie_id: int):
    """Relier (ou délier) la fiche au compte de connexion de la personne."""
    salarie = db.get_or_404(Salarie, salarie_id)
    user_id = request.form.get("user_id", type=int)
    if not user_id:
        ancien = salarie.user_id
        salarie.user_id = None
        db.session.commit()
        journaliser("rh.compte_delie", cible=f"salarie#{salarie.id}", details={"user_id": ancien})
        flash(f"Fiche « {salarie.nom_complet} » déliée de son compte.", "success")
        return redirect(url_for("main.rh"))
    user = db.get_or_404(User, user_id)
    deja = Salarie.query.filter(Salarie.user_id == user.id, Salarie.id != salarie.id).first()
    if deja is not None:
        flash(f"Ce compte est déjà relié à la fiche « {deja.nom_complet} ».", "danger")
        return redirect(url_for("main.rh"))
    salarie.user_id = user.id
    db.session.commit()
    journaliser("rh.compte_lie", cible=f"salarie#{salarie.id}", details={"user_id": user.id, "mode": "manuel"})
    flash(f"Fiche « {salarie.nom_complet} » reliée au compte {user.email}.", "success")
    return redirect(url_for("main.rh"))


@bp.route("/rh/salaries", methods=["POST"])
@login_required
@require_perm("rh:edit")
def rh_salarie_create():
    nom = (request.form.get("nom") or "").strip()
    if not nom:
        flash("Le nom du salarié est obligatoire.", "danger")
        return redirect(url_for("main.rh"))
    salarie = Salarie(nom=nom)
    try:
        _remplir_salarie(salarie, request.form)
    except MontantIllisible as erreur:
        flash(f"{erreur} Le salarié n'a pas été ajouté.", "danger")
        return redirect(url_for("main.rh"))
    db.session.add(salarie)
    db.session.commit()
    journaliser("rh.salarie_create", cible=f"salarie#{salarie.id}",
                details={"nom": salarie.nom, "secteur": salarie.secteur, "poste": salarie.poste})
    es.lier_automatiquement()
    flash(f"Salarié·e « {salarie.prenom or ''} {salarie.nom} » enregistré·e."
          + (" Relié·e à son compte." if salarie.user_id else ""), "success")
    return redirect(url_for("main.rh"))


@bp.route("/rh/salaries/<int:salarie_id>", methods=["POST"])
@login_required
@require_perm("rh:edit")
def rh_salarie_update(salarie_id: int):
    salarie = db.get_or_404(Salarie, salarie_id)
    try:
        _remplir_salarie(salarie, request.form)
    except MontantIllisible as erreur:
        flash(f"{erreur} La fiche n'a pas été modifiée.", "danger")
        return redirect(url_for("main.rh"))
    if not salarie.nom:
        flash("Le nom du salarié est obligatoire.", "danger")
        return redirect(url_for("main.rh"))
    db.session.commit()
    journaliser("rh.salarie_update", cible=f"salarie#{salarie.id}",
                details={"nom": salarie.nom, "secteur": salarie.secteur, "poste": salarie.poste})
    flash("Fiche salarié mise à jour.", "success")
    return redirect(url_for("main.rh"))


@bp.route("/rh/salaries/<int:salarie_id>/supprimer", methods=["POST"])
@login_required
@require_perm("rh:edit")
def rh_salarie_supprimer(salarie_id: int):
    from app.models import (DemandeRecuperation, DocumentRh, FraisKilometrique, HeureSupplementaire,
                            ProfilSalarial)

    salarie = db.get_or_404(Salarie, salarie_id)
    nom = f"{salarie.prenom or ''} {salarie.nom}".strip()
    # Un historique signé (heures, récupérations, frais, documents) ne se jette pas.
    for modele in (HeureSupplementaire, DemandeRecuperation, FraisKilometrique, ProfilSalarial, DocumentRh):
        if modele.query.filter_by(salarie_id=salarie.id).first() is not None:
            flash(f"La fiche « {nom} » a un historique (heures, récupérations, frais, documents ou profil "
                  "salarial) : elle ne peut pas être supprimée. Renseignez plutôt sa date de sortie.", "danger")
            return redirect(url_for("main.rh"))
    db.session.delete(salarie)
    db.session.commit()
    journaliser("rh.salarie_suppr", cible=f"salarie#{salarie_id}", details={"nom": nom})
    flash(f"Fiche « {nom} » supprimée. (Pour un départ, préférez renseigner la date de sortie.)", "warning")
    return redirect(url_for("main.rh"))


@bp.route("/rh/import", methods=["POST"])
@login_required
@require_perm("rh:edit")
def rh_import():
    """Import CSV depuis un outil RH externe.

    Colonnes reconnues (entêtes insensibles à la casse, ; ou ,) :
    reference, nom, prenom, poste, secteur, contrat, etp, salaire,
    date_entree, date_sortie. La « reference » sert de clé : une ligne déjà
    importée met à jour la fiche au lieu d'en créer une nouvelle.
    """
    fichier = request.files.get("fichier")
    if fichier is None or not fichier.filename:
        flash("Choisissez un fichier CSV à importer.", "danger")
        return redirect(url_for("main.rh"))

    try:
        brut = fichier.read().decode("utf-8-sig")
    except Exception:
        flash("Fichier illisible : encodage attendu UTF-8.", "danger")
        return redirect(url_for("main.rh"))

    delimiteur = ";" if brut.count(";") >= brut.count(",") else ","
    lecteur = csv.DictReader(io.StringIO(brut), delimiter=delimiteur)
    if not lecteur.fieldnames:
        flash("Fichier vide.", "danger")
        return redirect(url_for("main.rh"))
    colonnes = {(c or "").strip().lower(): c for c in lecteur.fieldnames}

    def val(ligne, *noms):
        for nom in noms:
            col = colonnes.get(nom)
            if col and ligne.get(col):
                return str(ligne[col]).strip()
        return ""

    crees, maj, ignores = 0, 0, 0
    refus = []
    for ligne in lecteur:
        nom = val(ligne, "nom", "name", "last_name")
        if not nom:
            ignores += 1
            continue
        reference = val(ligne, "reference", "ref", "id", "matricule") or None
        salarie = None
        if reference:
            salarie = Salarie.query.filter_by(source_ref=reference).first()
        if salarie is None:
            salarie = Salarie(nom=nom, source_ref=reference)
            db.session.add(salarie)
            crees += 1
        else:
            maj += 1
        salarie.nom = nom
        salarie.prenom = val(ligne, "prenom", "first_name") or salarie.prenom
        salarie.poste = val(ligne, "poste", "fonction", "emploi") or salarie.poste
        salarie.secteur = val(ligne, "secteur") or salarie.secteur
        contrat = val(ligne, "contrat", "type_contrat").lower()
        if contrat in SENACS_TYPES_CONTRAT_DICT:
            salarie.type_contrat = contrat
        for champ, brut_champ, lire in (
            ("etp", val(ligne, "etp", "quotite"), _lire_etp),
            ("salaire_brut_charge", val(ligne, "salaire", "salaire_brut_charge", "brut_charge"), _lire_salaire),
        ):
            if brut_champ:
                try:
                    setattr(salarie, champ, lire(brut_champ))
                except MontantIllisible as erreur:
                    refus.append(f"ligne {lecteur.line_num}, {erreur}")
        d_in = _parse_date(val(ligne, "date_entree", "entree", "embauche"))
        if d_in:
            salarie.date_entree = d_in
        d_out = _parse_date(val(ligne, "date_sortie", "sortie", "fin"))
        if d_out:
            salarie.date_sortie = d_out

    db.session.commit()
    journaliser("rh.import", cible="salaries", details={"crees": crees, "maj": maj, "ignores": ignores})
    es.lier_automatiquement()
    flash(f"Import terminé : {crees} salarié(s) créé(s), {maj} mis à jour, {ignores} ligne(s) ignorée(s).", "success")
    if refus:
        # L'import les passait sous silence : la masse salariale était fausse
        # sans qu'on sache quelles lignes reprendre.
        flash(f"{len(refus)} valeur(s) non reprise(s) : " + " ; ".join(refus[:5])
              + (" ; …" if len(refus) > 5 else "")
              + " Ces champs gardent leur valeur d'avant (1 ETP, sans salaire, pour une nouvelle fiche).", "warning")
    return redirect(url_for("main.rh"))


@bp.route("/rh/export.xlsx")
@login_required
@require_perm("rh:view")
def rh_export_xlsx():
    from io import BytesIO
    from openpyxl import Workbook

    annee = _annee_demandee()
    stats = stats_rh(annee)

    wb = Workbook()
    ws = wb.active
    ws.title = f"Salariés {annee}"
    ws.append(["Nom", "Prénom", "Poste", "Secteur", "Contrat", "ETP",
               "Salaire brut chargé (€)", "Entrée", "Sortie", "Référence externe"])
    for s in stats["actifs"]:
        ws.append([
            s.nom, s.prenom or "", s.poste or "", s.secteur or "",
            s.contrat_label, s.etp,
            s.salaire_brut_charge if s.salaire_brut_charge is not None else "",
            s.date_entree.strftime("%d/%m/%Y") if s.date_entree else "",
            s.date_sortie.strftime("%d/%m/%Y") if s.date_sortie else "",
            s.source_ref or "",
        ])
    ws.append([])
    ws.append(["TOTAL", f"{stats['nb_actifs']} salarié(s)", "", "", "",
               stats["total_etp"], stats["masse_salariale"]])
    for col, width in zip("ABCDEFGHIJ", (22, 16, 26, 16, 14, 8, 20, 12, 12, 16)):
        ws.column_dimensions[col].width = width

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return Response(
        buf.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=salaries_{annee}.xlsx"},
    )
