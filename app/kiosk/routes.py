import os
import re
from datetime import date, datetime

from app.utils.dates import utcnow

from flask import (
    render_template,
    request,
    redirect,
    url_for,
    abort,
    current_app,
    jsonify,
    flash,
    session as browser_session,
)

from app.extensions import db, csrf
from app.models import (
    ORIGINE_KIOSQUE,
    SessionActivite,
    AtelierActivite,
    Participant,
    PresenceActivite,
    Quartier,
    AtelierCapaciteMois,
    Questionnaire,
    QuestionnaireResponseGroup,
)

from . import bp
from app.activite.services.docx_utils import generate_individuel_mensuel_docx
from app.services.programme_public import label_date_fr
from app.services.quartiers import normalize_quartier_for_ville
from app.utils.limiteur import Limiteur


def _ensure_month_capacity(atelier: AtelierActivite, session: SessionActivite):
    if atelier.type_atelier != "INDIVIDUEL_MENSUEL":
        return
    if not session.rdv_date:
        return
    annee, mois = session.rdv_date.year, session.rdv_date.month
    cap = AtelierCapaciteMois.query.filter_by(atelier_id=atelier.id, annee=annee, mois=mois).first()
    if cap:
        return
    heures = float(atelier.heures_dispo_defaut_mois or 0.0)
    db.session.add(AtelierCapaciteMois(atelier_id=atelier.id, annee=annee, mois=mois, heures_dispo=heures, locked=False))
    db.session.commit()


# Détection d'homonymes : logique partagée avec la création manuelle
# (/participants/new). Les alias conservent les noms historiques du module.
from app.services.doublons import (  # noqa: E402
    candidats_doublons as _candidats_doublons,
    normaliser_nom as _normaliser_nom,
    squelette_nom as _squelette_nom,
)
from app.questionnaires.saisie import (  # noqa: E402
    MESSAGE_VIDE,
    REFUS,
    avis_rempli,
    enregistrer_reponses,
    lire_reponses,
    message_oublis,
    questions_et_options,
    rien_de_rempli,
)


# Freins anti-automates des pages publiques (voir app/utils/limiteur.py).
# PIN : 10 codes faux par adresse en 10 minutes, puis attente.
# Recherche : 120 requêtes par adresse et par minute (une personne qui
# tape son nom en déclenche une dizaine ; un aspirateur, des milliers).
_ECHECS_PIN = Limiteur(maximum=10, fenetre_secondes=600)
# Plafond commun à tous les visiteurs arrivés par Internet : un attaquant qui
# change d'adresse (IPv6 temporaires) ne multiplie pas ses essais.
_ECHECS_PIN_TOTAL = Limiteur(maximum=60, fenetre_secondes=600)
_RECHERCHES = Limiteur(maximum=120, fenetre_secondes=60)
# Inscriptions : 30 fiches en 10 minutes par appareil et par séance, de quoi
# absorber l'arrivée d'un groupe (fête de quartier, rentrée) sur une tablette.
_CREATIONS = Limiteur(maximum=30, fenetre_secondes=600)
# Derrière un tunnel qui ne transmet pas l'adresse du visiteur, tout Internet
# partage un même compteur : plafond plus large pour qu'une poignée d'erreurs
# ne bloque pas tous les participants hors les murs (PIN à 6 chiffres et
# séances fermées après 12 h : 50 essais par 10 minutes restent négligeables).
_ECHECS_PIN_PARTAGE = Limiteur(maximum=50, fenetre_secondes=600)
# Regarder si l'on est déjà connu, avant de créer sa fiche.
_VERIFICATIONS = Limiteur(maximum=60, fenetre_secondes=600)
_POINTAGES = Limiteur(maximum=60, fenetre_secondes=60)
_AVIS = Limiteur(maximum=30, fenetre_secondes=600)
# Réponses au questionnaire d'une séance : deux par personne émargée, au
# moins vingt (groupe venu sans émarger, fête de quartier).
_AVIS_PLANCHER = 20


_BOUCLE_LOCALE = {"127.0.0.1", "::1", ""}


def _adresse_client() -> str:
    """Clé des compteurs anti-abus.

    Par Tailscale Funnel, la requête arrive de tailscaled sur la boucle locale :
    toutes les adresses se confondraient. tailscaled réécrit lui-même
    X-Forwarded-For (le visiteur ne peut pas y glisser une valeur), et le Caddy
    de la distribution Windows, qui fait confiance à la boucle locale, ajoute
    derrière l'adresse de tailscaled (« visiteur, 127.0.0.1 »). On retient donc
    la dernière adresse de la chaîne qui n'est pas la boucle locale. Sans
    elle (proxy qui l'a effacée) : compteur commun « funnel:? », au plafond
    élargi.
    """
    adresse = request.remote_addr or "?"
    if "Tailscale-Funnel-Request" in request.headers and adresse in _BOUCLE_LOCALE:
        chaine = [x.strip() for x in (request.headers.get("X-Forwarded-For") or "").split(",") if x.strip()]
        externes = [x for x in chaine if x not in _BOUCLE_LOCALE]
        return "funnel:" + (externes[-1] if externes else "?")
    return adresse


def _compteur_pin(cle: str):
    return _ECHECS_PIN_PARTAGE if cle == "funnel:?" else _ECHECS_PIN


def _via_facade_publique() -> bool:
    """La requête arrive-t-elle par le nom d'hôte PUBLIC (tunnel) ?

    Dans ce cas, la liste des séances ouvertes n'est pas affichée : elle
    donnerait à n'importe qui sur internet l'accès à chaque séance, donc à
    la recherche dans l'annuaire. On entre alors par le lien/QR code
    transmis par l'équipe, ou par le code PIN.
    """
    from app.services.public_ingress import is_public_ingress
    return is_public_ingress()


def _active_kiosks():
    return SessionActivite.query.filter(
        SessionActivite.kiosk_open.is_(True), SessionActivite.is_deleted.is_(False),
        SessionActivite.kiosk_opened_at >= utcnow() - SessionActivite.KIOSQUE_DUREE)


def _participants_for_session(s):
    """Personnes qu'une séance ouverte peut retrouver et faire émarger.

    Choix du centre : TOUT l'annuaire, quel que soit le secteur. Un habitant
    connu d'un autre secteur doit se retrouver au lieu de recevoir une nouvelle
    fiche (« Celine michu » à côté de « Céline Michut ») ; l'analyse des
    doublons après coup ne rattrape pas ces variantes. Le kiosque n'affiche
    que le nom et le prénom ; les fiches anonymisées sont exclues.
    """
    return Participant.query.filter(~Participant.nom.like("ANONYME%"))


_OFFERTS = "kiosk_offerts"


def _marquer_offerts(s, ids) -> None:
    """Retient les personnes proposées à CE navigateur pour cette séance.

    Seules elles peuvent être émargées depuis ce navigateur : sans cela,
    n'importe qui ayant le lien d'une séance faisait émarger n'importe quel
    identifiant de l'annuaire (identifiants séquentiels).
    """
    ids = [int(i) for i in ids if i is not None]
    if not ids:
        return
    offerts = dict(browser_session.get(_OFFERTS) or {})
    cle = str(s.id)
    liste = list(dict.fromkeys((offerts.pop(cle, None) or []) + ids))[-200:]
    offerts[cle] = liste
    # Trois séances au plus (une tablette sert plusieurs ateliers dans la journée).
    browser_session[_OFFERTS] = dict(list(offerts.items())[-3:])


def _est_offert(s, participant_id) -> bool:
    return int(participant_id) in ((browser_session.get(_OFFERTS) or {}).get(str(s.id)) or [])


def _candidats_a_proposer(s, nom: str, prenom: str) -> list:
    """Les fiches qui ressemblent à ce nom, retenues pour ce navigateur."""
    candidats = [p for p in _candidats_doublons(nom, prenom)
                 if not (p.nom or "").upper().startswith("ANONYME")]
    _marquer_offerts(s, [c.id for c in candidats])
    return candidats


def _filtre_nom(query, texte):
    """Chaque mot tapé doit apparaître dans le nom ou le prénom (voir
    ``recherche_texte.filtre_mots`` : accents, apostrophes, ligatures)."""
    from app.services.recherche_texte import filtre_mots
    return filtre_mots(query, texte, [Participant.nom, Participant.prenom])


def _get_open_session_by_pin(pin: str):
    if not pin:
        return None
    pin = pin.strip()
    if not pin:
        return None
    return (
        _active_kiosks()
        .filter_by(kiosk_pin=pin)
        .filter(SessionActivite.is_deleted.is_(False))
        .order_by(SessionActivite.created_at.desc())
        .first()
    )


def _get_open_session_by_token(token: str):
    if not token:
        return None
    token = token.strip()
    if not token:
        return None
    return (
        _active_kiosks()
        .filter_by(kiosk_token=token)
        .filter(SessionActivite.is_deleted.is_(False))
        .first()
    )


def _heure(brut: str | None) -> str:
    """« 09:30 » s'écrit « 9 h 30 » : ce que les gens lisent sur une affiche."""
    heures, _, minutes = (brut or "").strip().partition(":")
    if not heures.isdigit():
        return (brut or "").strip()
    # Espaces insécables : « 9 h 30 » ne se coupe pas en bout de ligne.
    return f"{int(heures)}\u00a0h" + (f"\u00a0{minutes[:2]}" if minutes[:2].strip("0") else "")


def _horaires(s: SessionActivite) -> tuple[str, str]:
    """Début et fin, que la séance soit collective ou sur rendez-vous."""
    if s.session_type == "COLLECTIF":
        return _heure(s.heure_debut), _heure(s.heure_fin)
    return _heure(s.rdv_debut), _heure(s.rdv_fin)


def _plage(debut: str, fin: str) -> str:
    if debut and fin:
        return f"de {debut} à {fin}"
    return f"à {debut}" if debut else ""


def _majuscule(texte: str) -> str:
    return texte[:1].upper() + texte[1:]


def _quand(s: SessionActivite) -> str:
    """« Aujourd'hui, de 14 h à 16 h », sous le nom de l'atelier ; la date en
    toutes lettres pour une séance d'un autre jour, restée ouverte."""
    jour = s.date_session or s.rdv_date
    dit = "aujourd'hui" if jour == date.today() else f"le {label_date_fr(jour)}" if jour else ""
    morceaux = [
        "rendez-vous" if s.session_type != "COLLECTIF" else "",
        dit,
        _plage(*_horaires(s)),
    ]
    return _majuscule(", ".join(m for m in morceaux if m))


def _questionnaires_for_session(session: SessionActivite) -> list[Questionnaire]:
    q = Questionnaire.query.filter_by(is_active=True).order_by(Questionnaire.nom.asc()).all()
    result = []
    for questionnaire in q:
        secteurs = {s.secteur for s in questionnaire.secteurs}
        ateliers = {a.atelier_id for a in questionnaire.ateliers}
        if secteurs and session.secteur not in secteurs:
            continue
        if ateliers and session.atelier_id not in ateliers:
            continue
        result.append(questionnaire)
    return result


def _open_sessions_today() -> list[dict]:
    """Liste des ateliers actuellement ouverts au kiosque.

    La source de vérité est ``kiosk_open`` : une session peut être ouverte
    pour émargement même si sa date métier n'est pas exactement la date du
    serveur (préparation la veille, PC serveur en UTC, rattrapage, etc.).
    Restreindre strictement à ``date.today()`` masquait donc des ateliers
    pourtant ouverts et accessibles par PIN/token.
    """
    sessions = (
        _active_kiosks()
        .filter(SessionActivite.is_deleted.is_(False))
        .order_by(
            SessionActivite.date_session.asc(),
            SessionActivite.rdv_date.asc(),
            SessionActivite.heure_debut.asc(),
            SessionActivite.rdv_debut.asc(),
            SessionActivite.created_at.desc(),
        )
        .limit(300)
        .all()
    )

    entries = []
    for s in sessions:
        atelier = db.session.get(AtelierActivite, s.atelier_id)
        debut, fin = _horaires(s)
        jour = s.date_session or s.rdv_date
        # Une séance d'un autre jour peut rester ouverte : le dire, sinon on
        # pointe la veille en croyant pointer aujourd'hui.
        autre_jour = f"le {label_date_fr(jour)}" if jour and jour != date.today() else ""
        rdv = "sur rendez-vous" if s.session_type != "COLLECTIF" else ""

        def _dire(*morceaux):
            return _majuscule(", ".join(m for m in morceaux if m))

        entries.append({
            "token": s.kiosk_token,
            "atelier": atelier.nom if atelier else "Atelier",
            "heure": debut,
            "quand": _dire(autre_jour, _plage(debut, fin), f"secteur {s.secteur}" if s.secteur else "", rdv),
            "suite": _dire(s.secteur, rdv, autre_jour, f"jusqu'à {fin}" if fin else ""),
        })
    return entries


@bp.after_request
def _rien_sur_la_tablette(reponse):
    """Ces pages portent des noms : sans cela, le navigateur de la tablette en
    garde une copie sur son disque, lisible après un vol."""
    reponse.headers["Cache-Control"] = "private, no-store"
    return reponse


@bp.errorhandler(429)
def _trop_de_demandes(_erreur):
    """Frein anti-automate atteint : message en français, pas la page
    anglaise par défaut (audit, mineur kiosque)."""
    token = (request.view_args or {}).get("token")
    retour = url_for("kiosk.kiosk_session", token=token) if token else url_for("kiosk.kiosk_home")
    return render_template("kiosk/limite.html", retour=retour), 429


@bp.route("/", methods=["GET", "POST"])
@csrf.exempt
def kiosk_home():
    """Page publique: saisie PIN + liste des sessions ouvertes."""
    if request.method == "POST":
        cle = _adresse_client()
        public = _via_facade_publique()
        # Plafond commun aux visiteurs venus d'Internet : changer d'adresse
        # (IPv6 temporaires) ne multiplie pas les essais. Les tablettes du
        # réseau local n'y sont jamais soumises : une attaque depuis Internet
        # ne bloque pas l'accueil (audit, mineur sécurité).
        if _compteur_pin(cle).depasse(cle) or (public and _ECHECS_PIN_TOTAL.depasse("*")):
            flash("Trop de codes erronés. Patientez quelques minutes ou demandez à l'animateur.", "danger")
            return redirect(url_for("kiosk.kiosk_home", code=1))
        pin = (request.form.get("pin") or "").strip()
        s = _get_open_session_by_pin(pin)
        if not s:
            _compteur_pin(cle).noter(cle)
            if public:
                _ECHECS_PIN_TOTAL.noter("*")
            flash("Code invalide ou atelier fermé. Vérifiez les chiffres, ou demandez le code à l'animateur.", "danger")
            return redirect(url_for("kiosk.kiosk_home", code=1))
        return redirect(url_for("kiosk.kiosk_session", token=s.kiosk_token))

    masquee = _via_facade_publique()
    sessions = [] if masquee else _open_sessions_today()
    return render_template("kiosk/index.html", sessions=sessions, liste_masquee=masquee,
                           par_code=masquee or request.args.get("code") == "1")


@bp.route("/programme")
def kiosk_programme():
    """Programme en direct (lecture seule) : les ateliers ouverts du jour,
    consultables sans émarger. Pratique aussi en affichage mural dans le hall."""
    masquee = _via_facade_publique()
    sessions = [] if masquee else _open_sessions_today()
    return render_template("kiosk/programme.html", sessions=sessions, liste_masquee=masquee)


def _prenom_nom(p: Participant) -> str:
    return " ".join(x for x in (p.prenom, p.nom) if x)


def _lire_date_naissance(brut: str | None) -> date | None:
    """« 24/03/1962 », « 24-3-1962 » ou « 1962-03-24 ». ``ValueError`` sinon :
    une date mal tapée était oubliée sans un mot, et la personne restait « sans
    âge » dans les bilans."""
    brut = (brut or "").strip()
    if not brut:
        return None
    propre = re.sub(r"[\s./-]+", "/", brut)
    for forme in ("%d/%m/%Y", "%Y/%m/%d"):
        try:
            lue = datetime.strptime(propre, forme).date()
        except ValueError:
            continue
        if 1900 <= lue.year and lue <= date.today():
            return lue
    raise ValueError(brut)


def _page_session(s, atelier, token, *, ecran="nom", **variables):
    """La page de pointage, ouverte sur l'écran voulu (un seul à la fois)."""
    valeurs = {"highlight": None, "highlight_label": None, "doublons_candidats": None, "saisie": {}}
    valeurs.update(variables)
    return render_template(
        "kiosk/session.html",
        session=s,
        atelier=atelier,
        quand=_quand(s),
        motifs=atelier.motifs() or [],
        quartiers=Quartier.query.order_by(Quartier.ville.asc(), Quartier.nom.asc()).all(),
        avis_possible=bool(_questionnaires_for_session(s)),
        token=token,
        # Adresse propre : sans elle, un formulaire repart avec « ?highlight=… ».
        adresse=url_for("kiosk.kiosk_session", token=token),
        ecran=ecran,
        **valeurs,
    )


def _page_deja(s, atelier, token):
    return render_template("kiosk/deja.html", atelier=atelier, quand=_quand(s), token=token,
                           avis_possible=bool(_questionnaires_for_session(s)))


@bp.route("/session/<token>/search")
def kiosk_search(token: str):
    """Recherche participants (protégée par token de session kiosque)."""
    # Clé = adresse ET séance : derrière le tunnel « hors les murs », tout
    # internet arrive avec la même adresse ; un abus sur une séance ne doit
    # pas bloquer la recherche des participants des autres séances.
    s = _get_open_session_by_token(token)
    if not s:
        return jsonify({"results": []})
    if not _RECHERCHES.autoriser(f"{_adresse_client()}|{s.id}"):
        return jsonify({"results": [], "limite": True}), 429
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"results": []})

    q_norm = q.replace("%", "").replace("_", "")
    if len(q_norm.strip()) < 2:
        return jsonify({"results": []})

    candidates = (
        _filtre_nom(_participants_for_session(s), q_norm)
        .order_by(Participant.nom.asc(), Participant.prenom.asc())
        .limit(12)
        .all()
    )

    _marquer_offerts(s, [p.id for p in candidates])
    # Nom et prénom seulement : rien d'autre de la fiche n'est affiché.
    # « dit » : comme on se présente, « Prénom Nom ».
    res = [{"id": p.id, "label": f"{p.nom} {p.prenom}", "dit": _prenom_nom(p)} for p in candidates]
    return jsonify({"results": res})


@bp.route("/session/<token>", methods=["GET", "POST"])
@csrf.exempt
def kiosk_session(token: str):
    """Page publique d'émargement d'une session précise."""
    s = _get_open_session_by_token(token)
    if not s:
        # Lien d'une séance fermée ou expirée (12 h) : l'expliquer au
        # participant plutôt qu'une page « Not Found » en anglais.
        return render_template("kiosk/ferme.html"), 404

    atelier = db.get_or_404(AtelierActivite, s.atelier_id)

    if request.method == "POST":
        action = request.form.get("action")

        if action == "add_participant" and request.form.get("etape") == "nom":
            # Premier écran : rien n'est créé, on regarde seulement si la
            # personne est déjà connue. Compteur à part : une inscription passe
            # par ici puis par la création, elle ne doit pas compter double.
            if not _VERIFICATIONS.autoriser(f"{_adresse_client()}|{s.id}"):
                abort(429)
            nom = (request.form.get("nom") or "").strip()
            prenom = (request.form.get("prenom") or "").strip()
            if not nom or not prenom:
                flash("Écrivez votre nom et votre prénom.", "danger")
                return _page_session(s, atelier, token, ecran="creer", saisie=request.form)
            candidats = _candidats_a_proposer(s, nom, prenom)
            return _page_session(s, atelier, token, ecran="doublon" if candidats else "plus",
                                 doublons_candidats=candidats, saisie={"nom": nom, "prenom": prenom})

        if action == "add_participant":
            if not _CREATIONS.autoriser(f"{_adresse_client()}|{s.id}"):
                abort(429)
            nom = (request.form.get("nom") or "").strip()
            prenom = (request.form.get("prenom") or "").strip()
            from app.services.villes import normaliser as normaliser_ville

            ville = normaliser_ville(request.form.get("ville"))
            email = (request.form.get("email") or "").strip() or None
            telephone = (request.form.get("telephone") or "").strip() or None
            type_public = (request.form.get("type_public") or "").strip() or "H"
            from app.services.genre import normaliser as normaliser_genre

            genre = normaliser_genre(request.form.get("genre"))
            date_naissance = request.form.get("date_naissance")
            quartier_id = request.form.get("quartier_id") or None
            if request.form.get("passer"):  # « Passer » : le nom et le prénom, rien d'autre
                ville = email = telephone = genre = date_naissance = quartier_id = None
                type_public = "H"

            if not nom or not prenom:
                flash("Pour créer votre fiche, indiquez au moins votre nom et votre prénom.", "danger")
                return redirect(url_for("kiosk.kiosk_session", token=token))

            # Anti-doublons : avant de créer, proposer les personnes proches
            # (sauf si la personne a confirmé « créer quand même »).
            if request.form.get("force_creation") != "1":
                candidats = _candidats_a_proposer(s, nom, prenom)
                if candidats:
                    return _page_session(s, atelier, token, ecran="doublon", doublons_candidats=candidats,
                                         saisie=request.form)

            try:
                dn = _lire_date_naissance(date_naissance)
            except ValueError:
                flash("Nous ne comprenons pas la date de naissance. Écrivez-la comme ceci : 24/03/1962. "
                      "Vous pouvez aussi l'effacer.", "danger")
                return _page_session(s, atelier, token, ecran="plus", saisie=request.form)

            qid = normalize_quartier_for_ville(ville, quartier_id)

            p = Participant(
                nom=nom,
                prenom=prenom,
                ville=ville,
                email=email,
                telephone=telephone,
                type_public=type_public,
                genre=genre,
                date_naissance=dn,
                quartier_id=qid,
                created_secteur=s.secteur,
            )
            db.session.add(p)
            db.session.commit()
            browser_session["kiosk_highlight"] = [s.id, p.id]
            _marquer_offerts(s, [p.id])
            return redirect(url_for("kiosk.kiosk_session", token=token, highlight=p.id))

        if action == "emarger":
            if not _POINTAGES.autoriser(f"{_adresse_client()}|{s.id}"):
                abort(429)
            participant_id = request.form.get("participant_id")
            motif = request.form.get("motif") or None
            motif_autre = (request.form.get("motif_autre") or "").strip() or None
            signature_data = request.form.get("signature_data")

            if not participant_id or str(participant_id).lower() in {"null", "undefined"}:
                flash("Cherchez votre nom, puis touchez-le dans la liste avant de signer.", "danger")
                return redirect(url_for("kiosk.kiosk_session", token=token))

            try:
                participant_id = int(participant_id)
            except (TypeError, ValueError):
                abort(400)
            if not _est_offert(s, participant_id):
                current_app.logger.warning(
                    "Kiosque : émargement refusé pour une personne non proposée à ce navigateur "
                    "(séance #%s, participant #%s).", s.id, participant_id)
                flash("Cherchez votre nom, puis touchez-le dans la liste avant de signer.", "danger")
                return redirect(url_for("kiosk.kiosk_session", token=token))
            participant = _participants_for_session(s).filter(Participant.id == participant_id).first()
            if not participant:
                flash("Nous ne retrouvons pas cette personne. Cherchez à nouveau votre nom dans la liste.", "danger")
                return redirect(url_for("kiosk.kiosk_session", token=token))

            existante = PresenceActivite.query.filter_by(session_id=s.id, participant_id=participant.id).first()
            if existante is not None and existante.signature_path:
                return _page_deja(s, atelier, token)

            if not signature_data:
                flash("Signez dans le cadre avant de valider.", "danger")
                return redirect(url_for("kiosk.kiosk_session", token=token, highlight=participant.id))

            from app.services.signatures import save_signature
            try:
                sig_path = save_signature(signature_data,
                    os.path.join(current_app.instance_path, "signatures_tmp"),
                    f"sig_kiosk_s{s.id}_p{participant.id}")
            except ValueError as error:
                flash(str(error), "danger")
                return redirect(url_for("kiosk.kiosk_session", token=token, highlight=participant.id))

            try:
                if existante is not None:
                    # Pointée à l'avance par l'animateur : on ajoute la signature
                    # à SA présence (qui reste une présence du personnel).
                    pr = existante
                    pr.signature_path = sig_path
                    if pr.presence_type == "absent_excuse":  # finalement venue : elle signe
                        pr.presence_type = "present"
                    if motif and not pr.motif:
                        pr.motif = motif
                        pr.motif_autre = motif_autre
                else:
                    pr = PresenceActivite(
                        session_id=s.id,
                        participant_id=participant.id,
                        motif=motif,
                        motif_autre=motif_autre,
                        signature_path=sig_path,
                        origine=ORIGINE_KIOSQUE,
                    )
                    db.session.add(pr)
                db.session.commit()
            except Exception as error:
                db.session.rollback()
                if sig_path:
                    from pathlib import Path
                    Path(sig_path).unlink(missing_ok=True)
                from sqlalchemy.exc import IntegrityError
                if isinstance(error, IntegrityError) and PresenceActivite.query.filter_by(session_id=s.id, participant_id=participant.id).first():
                    return _page_deja(s, atelier, token)
                current_app.logger.warning("Pointage kiosque interrompu (%s).", type(error).__name__)
                abort(503)

            # Actions post (individuel mensuel)
            if s.session_type == "INDIVIDUEL_MENSUEL":
                _ensure_month_capacity(atelier, s)
                generate_individuel_mensuel_docx(app=current_app, atelier=atelier, annee=s.rdv_date.year, mois=s.rdv_date.month)

            return render_template("kiosk/fini.html", atelier=atelier, quand=_quand(s), token=token,
                                   prenom=participant.prenom or participant.nom, recu=pr.id,
                                   avis_possible=bool(_questionnaires_for_session(s)))

    highlight = request.args.get("highlight", type=int)
    if highlight is not None and browser_session.get("kiosk_highlight") != [s.id, highlight] \
            and not _est_offert(s, highlight):
        highlight = None
    highlight_label = None
    if highlight:
        try:
            hp = db.session.get(Participant, int(highlight))
            if hp:
                highlight_label = _prenom_nom(hp)
        except Exception:
            highlight = None

    ecran = "nom"
    if highlight_label:
        ecran = "motif" if atelier.motifs() else "signer"
    return _page_session(s, atelier, token, ecran=ecran, highlight=highlight, highlight_label=highlight_label)


@bp.route("/session/<token>/feedback", methods=["GET", "POST"])
@csrf.exempt
def kiosk_feedback(token: str):
    """Questionnaire public post-séance (ressenti participant)."""
    s = _get_open_session_by_token(token)
    if not s:
        abort(404)

    atelier = db.session.get(AtelierActivite, s.atelier_id)
    questionnaires = _questionnaires_for_session(s)

    presences = (
        db.session.query(Participant)
        .join(PresenceActivite, PresenceActivite.participant_id == Participant.id)
        .filter(PresenceActivite.session_id == s.id)
        .order_by(Participant.nom.asc(), Participant.prenom.asc())
        .all()
    )

    selected_questionnaire = None
    selected_qid = request.values.get("questionnaire_id", type=int)
    if selected_qid:
        selected_questionnaire = next((q for q in questionnaires if q.id == selected_qid), None)
    if not selected_questionnaire and questionnaires:
        selected_questionnaire = questionnaires[0]

    questions = []
    options_map = {}
    if selected_questionnaire:
        questions, options_map = questions_et_options(selected_questionnaire)

    # « pointage » : la personne vient de signer, l'écran y retournera.
    suite = "pointage" if request.values.get("suite") == "pointage" else ""
    vers = {"questionnaire_id": selected_questionnaire.id if selected_questionnaire else None, "suite": suite or None}

    def _page(participant_id=None, saisies=None, oubliees=()):
        return render_template(
            "kiosk/feedback.html",
            token=token,
            atelier=atelier,
            quand=_quand(s),
            suite=suite,
            questionnaires=questionnaires,
            selected_questionnaire=selected_questionnaire,
            questions=questions,
            options_map=options_map,
            presences=presences,
            selected_participant_id=participant_id,
            saisies=saisies or {},
            oubliees=[q.id for q in oubliees],
            refus=REFUS,
            merci=request.method == "GET" and request.args.get("merci") == "1" and selected_questionnaire is not None,
        )

    if request.method == "POST":
        if not selected_questionnaire:
            flash("Aucun questionnaire disponible pour cette séance.", "danger")
            return redirect(url_for("kiosk.kiosk_feedback", token=token))

        participant_id = request.form.get("participant_id", type=int)

        if participant_id is not None and participant_id not in {p.id for p in presences}:
            abort(403)
        # Avant le compteur d'envois : un oubli n'est pas un avis de plus.
        saisies, oubliees = lire_reponses(questions, options_map, request.form)
        if oubliees:
            flash(message_oublis(oubliees), "warning")
            return _page(participant_id, saisies, oubliees), 422
        if rien_de_rempli(saisies):
            flash(MESSAGE_VIDE, "warning")
            return _page(participant_id, saisies), 422
        if not _AVIS.autoriser(f"{s.id}:{_adresse_client()}"):
            abort(429)
        # Avis comptés dans les bilans : une personne nommée répond une fois
        # par questionnaire et par séance, et le total des réponses d'une
        # séance reste à la mesure du groupe (audit, mineur kiosque : le
        # questionnaire se remplissait en boucle sans participant).
        deja = QuestionnaireResponseGroup.query.filter_by(
            questionnaire_id=selected_questionnaire.id, session_id=s.id).filter(avis_rempli())
        if participant_id is not None and deja.filter_by(participant_id=participant_id).first():
            flash("Votre avis sur ce questionnaire est déjà enregistré. Merci !", "info")
            return redirect(url_for("kiosk.kiosk_feedback", token=token, **vers))
        if deja.count() >= max(_AVIS_PLANCHER, 2 * len(presences)):
            flash("Le nombre de réponses prévu pour cette séance est atteint. "
                  "Si vous souhaitez encore donner votre avis, adressez-vous à l'animateur.", "warning")
            return redirect(url_for("kiosk.kiosk_feedback", token=token, **vers))

        group = QuestionnaireResponseGroup(
            questionnaire_id=selected_questionnaire.id,
            participant_id=participant_id,
            session_id=s.id,
            atelier_id=s.atelier_id,
            secteur=s.secteur,
            created_by_user_id=None,
        )
        db.session.add(group)
        db.session.flush()

        enregistrer_reponses(group, questions, saisies)
        db.session.commit()
        return redirect(url_for("kiosk.kiosk_feedback", token=token, merci=1, **vers))

    return _page()


# ---------------------------------------------------------------------------
# Signature à distance : lien personnel à usage unique (/kiosk/signer/<jeton>)
# ---------------------------------------------------------------------------

@bp.route("/signer/<token>", methods=["GET", "POST"])
@csrf.exempt
def signer(token: str):
    """La personne ouvre SON lien (reçu par SMS/WhatsApp), voit sa présence
    (atelier, date) et signe sur son téléphone. Usage unique : le jeton est
    effacé dès que la signature est posée."""
    token = (token or "").strip()
    pr = (
        PresenceActivite.query.filter_by(signature_token=token).first()
        if token else None
    )
    if pr is None or pr.signature_path:
        return render_template("kiosk/signer.html", presence=None), 404

    s = pr.session
    atelier = s.atelier if s else None
    participant = pr.participant

    if request.method == "POST":
        signature_data = request.form.get("signature_data")
        from app.services.signatures import save_signature
        try:
            sig_path = save_signature(signature_data, os.path.join(current_app.instance_path, "signatures_tmp"),
                                      f"distance_s{s.id}_p{participant.id}")
        except ValueError:
            sig_path = None
        if not sig_path:
            flash("La signature est vide : signez dans le cadre, puis validez.", "danger")
            return redirect(url_for("kiosk.signer", token=token))

        pr.signature_path = sig_path
        pr.signature_token = None  # usage unique : le lien meurt ici
        db.session.commit()
        return render_template("kiosk/signer.html", presence=pr, session=s,
                               atelier=atelier, quand=_quand(s), participant=participant, signe=True)

    return render_template("kiosk/signer.html", presence=pr, session=s,
                           atelier=atelier, quand=_quand(s), participant=participant, signe=False)
