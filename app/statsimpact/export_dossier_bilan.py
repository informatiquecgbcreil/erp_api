"""Rendus du Dossier bilan : classeur pour l'équipe, Markdown pour l'assistant.

Les deux fichiers sortent du MÊME calcul (app/services/dossier_bilan.py) :
un chiffre ne peut pas différer de l'un à l'autre. Le Markdown commence par
un mode d'emploi destiné à un assistant d'IA (définitions, règles de
prudence) : sans lui, l'assistant confond personnes et venues, ou prend une
projection pour un réalisé.
"""
from __future__ import annotations

from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.services.dossier_bilan import GENRES

AVERTISSEMENT = ("Données agrégées : comptes et sommes uniquement, sans nom, code personne, date de "
                 "naissance ni commentaire sur une personne. Un tableau croise au plus deux critères.")

DEFINITIONS = (
    ("Personne différente", "Une personne venue au moins une fois sur la période, comptée une seule fois "
                            "même si elle fréquente plusieurs ateliers."),
    ("Venue", "Une présence réelle à une séance (présent ou en retard). Une absence excusée n’est pas une venue. "
              "Une personne venue 10 fois compte pour 1 personne et 10 venues."),
    ("Séance tenue", "Séance ni annulée ni encore à venir à la date d’arrêt."),
    ("Date d’arrêt", "Fin de la période, ou date du jour si la période n’est pas terminée. Tout le réalisé "
                     "s’arrête à cette date."),
    ("Âge", "Âge exact au dernier jour de la période (le 31 décembre pour une année civile, comme le SENACS), "
             "même si la période n’est pas terminée. Tranches d’âge du SENACS."),
    ("Sexe", "Femmes / Hommes / Autre ou non renseigné, d’après la fiche ; les mineurs sont comptés avec "
             "leur sexe (filles avec les femmes)."),
    ("Provenance", "Lieu de résidence selon les règles du territoire réglé dans l’ERP (mêmes lignes que "
                   "le bilan SENACS)."),
    ("Résident QPV", "Personne dont le quartier de résidence est en quartier prioritaire (QPV). Le détail "
                     "par QPV reprend le nom du QPV saisi sur le quartier."),
    ("Types de public déclarés", "Cochés par l’équipe sur la fiche de l’atelier : c’est l’intention de "
                                 "l’action, à reprendre dans les bilans."),
    ("Types de public suggérés", "Calcul indicatif d’après les venues (plus de la moitié de moins de 26 ans "
                                 "= jeunes ; plus de la moitié de 60 ans et plus = personnes âgées ; au moins "
                                 "20 % de chaque = intergénération ; deux personnes d’un même foyer = "
                                 "familles). Ce n’est pas une déclaration."),
    ("Projection", "Séances programmées et non annulées d’ici au 31 décembre ; les venues estimées "
                   "appliquent la moyenne de venues par séance observée. C’est une estimation, pas un réalisé."),
    ("Finances", "Montants saisis dans l’ERP sur les subventions du périmètre : prévu = budget, réalisé = "
                 "montant réel saisi, dépenses imputées = dépenses rattachées à la ligne."),
    ("Bénévolat", "Heures de bénévolat saisies pour le secteur sur la période, valorisées au taux horaire "
                  "réglé dans l’ERP (contributions volontaires, compte 87)."),
)

CONSIGNES_ASSISTANT = (
    "Reprends les chiffres tels quels ; ne les arrondis pas et n’en invente aucun.",
    "Ne confonds jamais « personnes » (personnes différentes) et « venues » (présences).",
    "Une projection est une estimation : présente-la comme telle, jamais comme un réalisé.",
    "Si une rubrique demandée par le financeur n’a pas de chiffre ici, écris « à compléter » au lieu de deviner.",
    "Signale les points de la rubrique « Qualité des données » qui fragilisent un chiffre.",
    "Un montant marqué « À vérifier » dans les finances ne se reprend pas tel quel : recopie l’alerte et "
    "demande à l’équipe de compléter les charges dans l’ERP.",
    "Les rubriques qualitatives (objectifs atteints, difficultés, perspectives) se rédigent avec l’équipe : "
    "propose une trame, n’affirme rien qui ne figure pas ici.",
)


def _fmt(valeur) -> str:
    if valeur is None:
        return "—"
    if isinstance(valeur, date):
        return valeur.strftime("%d/%m/%Y")
    if isinstance(valeur, float):
        texte = f"{valeur:,.2f}".replace(",", " ").replace(".", ",")
        return texte[:-3] if texte.endswith(",00") else texte
    return str(valeur)


def _euros(valeur) -> str:
    return "—" if valeur is None else f"{_fmt(float(valeur))} €"


def _pct(valeur) -> str:
    return "—" if valeur is None else f"{_fmt(float(valeur))} %"


# --------------------------------------------------------------------------
# Tables communes aux deux rendus : (titre, entêtes, lignes)
# --------------------------------------------------------------------------

def _tables_publics(d):
    p = d["publics"]
    ligne = lambda l: [l["libelle"], *(l[g] for g in GENRES), l["total"]]
    entetes = ["Catégorie", *GENRES, "Total"]
    return [
        ("Personnes différentes par sexe", entetes,
         [["Personnes différentes", *(p[g] for g in GENRES), p["personnes"]],
          ["Venues", *(p["venues_par_genre"][g] for g in GENRES), p["venues"]]]),
        ("Tranches d’âge × sexe (personnes différentes)", entetes, [ligne(l) for l in p["tranches_age"]]),
        ("Provenance × sexe (personnes différentes)", entetes, [ligne(l) for l in p["provenance"]]),
        ("Résidents QPV par QPV × sexe", entetes,
         [ligne(l) for l in p["par_qpv"]] + [ligne(p["residents_qpv"])]),
    ]


def _table_ateliers(d):
    entetes = ["Atelier", "Modalité", "Séances tenues", "Séances annulées", "Séances à venir (période)",
               "Heures réalisées", "Première séance", "Dernière séance", "Personnes", *GENRES, "Venues",
               "Venues / séance", "Remplissage (collectif)", "Lieux (séances)", "Types de public déclarés",
               "Types de public suggérés"]
    lignes = []
    for a in d["ateliers"]:
        lignes.append([
            a["atelier"], a["modalite"], a["seances_tenues"], a["seances_annulees"],
            a["seances_a_venir_dans_periode"], a["heures_realisees"], a["premiere_seance"],
            a["derniere_seance"], a["personnes"], *(a[g] for g in GENRES), a["venues"],
            a["moyenne_venues_par_seance"], _pct(a["taux_remplissage_pct"]),
            " ; ".join([f"{l['lieu']} ({l['seances']} séances)" for l in a["lieux"]]
                       + ([f"sans lieu ({a['seances_sans_lieu']} séances)"] if a["seances_sans_lieu"] else [])),
            ", ".join(a["types_public_declares"]) or "non déclaré",
            ", ".join(a["types_public_suggeres"]) or "—",
        ])
    return entetes, lignes


def _table_projection(d):
    pr = d["projection"]
    entetes = ["Atelier", "Séances prévues", "Heures prévues", "Venues / séance observées", "Venues estimées"]
    lignes = [[a["atelier"], a["seances_prevues"], a["heures_prevues"], a["moyenne_venues_par_seance"],
               a["venues_estimees"]] for a in pr["ateliers"]]
    lignes.append(["Total", pr["seances_prevues"], pr["heures_prevues"], None, pr["venues_estimees"]])
    return entetes, lignes


def _lignes_identification(d):
    i = d["identification"]
    lignes = [
        ["Structure", i["structure"] or "—"],
        ["Secteur", i["secteur"]],
        ["Ateliers", ", ".join(i["ateliers_selection"]) or "Tous les ateliers du secteur"],
        ["Période", f"du {_fmt(i['date_debut'])} au {_fmt(i['date_fin'])}"],
        ["Date d’arrêt du réalisé", _fmt(i["date_arret"])],
        ["Dossier produit le", _fmt(i["genere_le"])],
        ["Source", f"ERP {i['application']}"],
    ]
    return lignes


def _lignes_synthese(d):
    s, p = d["synthese"], d["publics"]
    return [
        ["Ateliers ayant tenu au moins une séance", s["ateliers_avec_seance_tenue"]],
        ["Séances tenues", s["seances_tenues"]],
        ["Séances annulées", s["seances_annulees"]],
        ["Heures d’activité réalisées", s["heures_realisees"]],
        ["Personnes différentes", s["personnes"]],
        ["dont femmes", p["Femmes"]],
        ["dont hommes", p["Hommes"]],
        ["dont autre / non renseigné", p["Autre / non renseigné"]],
        ["Venues", s["venues"]],
        ["Venues par personne (moyenne)", p["venues_par_personne"]],
        ["Âge moyen (âges connus)", p["age_moyen"]],
        ["Résidents QPV", p["residents_qpv"]["total"]],
    ]


def _lignes_contributions(d):
    c = d["contributions"]
    return [
        ["Heures de bénévolat (secteur, période)", c["benevolat_heures"]],
        ["Bénévoles différents", c["benevoles"]],
        ["Taux horaire de valorisation", _euros(c["taux_horaire"])],
        ["Valorisation du bénévolat (87)", _euros(c["valorisation"])],
    ]


LIBELLES_QUALITE = (
    ("personnes_genre_non_renseigne", "Personnes sans sexe renseigné"),
    ("personnes_age_inconnu", "Personnes sans âge connu"),
    ("personnes_provenance_inconnue", "Personnes sans lieu de résidence exploitable"),
    ("personnes_hors_qpv_a_verifier",
     "Personnes comptées hors QPV alors qu'aucun quartier prioritaire n'est déclaré dans l'application"),
    ("seances_tenues_sans_pointage", "Séances tenues sans aucun émargement"),
    ("seances_tenues_sans_lieu", "Séances tenues sans lieu renseigné"),
    ("seances_tenues_sans_duree", "Séances tenues sans horaire ni durée"),
    ("ateliers_sans_type_public", "Ateliers sans type de public déclaré"),
    ("subventions_a_verifier", "Subventions dont les charges saisies sont à vérifier"),
)


def _lignes_qualite(d):
    # La ligne des subventions n'existe que pour qui voit les finances.
    return [[libelle, d["qualite"][cle]] for cle, libelle in LIBELLES_QUALITE if cle in d["qualite"]]


ALERTE = "⚠ À vérifier"
ROUGE = Font(bold=True, color="B42318")


def _alertes_finances(s) -> list[str]:
    """Phrases d'alerte d'une subvention, avec ses montants."""
    phrases = {
        "charges_absentes": (f"Aucune charge réalisée n’est saisie pour {_euros(s['montant_recu'])} perçus : "
                             "le taux de couverture ne peut pas être calculé. Complétez les charges dans l’ERP."),
        "charges_incompletes": (f"Le montant perçu ({_euros(s['montant_recu'])}) dépasse les charges réalisées "
                                f"saisies ({_euros(s['total_charges_realise'])}) : les charges de l’action sont "
                                "probablement incomplètes dans l’ERP. Ne reprenez pas ce pourcentage sans vérifier."),
        "realise_en_retard": (f"Les dépenses imputées ({_euros(s['depenses_imputees'])}) dépassent le réalisé "
                              f"saisi ({_euros(s['total_charges_realise'])}) : le réalisé n’est peut-être pas à jour."),
    }
    return [phrases[code] for code in s["alertes"]]


def _tables_finances(d):
    """(titre, lignes clé/valeur, entêtes lignes, lignes budgétaires) par subvention."""
    blocs = []
    for s in d["finances"]["subventions"]:
        resume = [
            ["Financeur", s["financeur"]], ["Exercice", s["exercice"]], ["Statut", s["statut"]],
            ["Montant demandé", _euros(s["montant_demande"])],
            ["Montant attribué", _euros(s["montant_attribue"])],
            ["Montant perçu", _euros(s["montant_recu"])],
            ["Charges prévues", _euros(s["total_charges_prevu"])],
            ["Charges réalisées", _euros(s["total_charges_realise"])],
            ["Dépenses imputées", _euros(s["depenses_imputees"])],
            ["Part des charges réalisées couverte par le montant perçu",
             _pct(s["part_recu_sur_charges_realisees"])
             + (" (à vérifier)" if "charges_incompletes" in s["alertes"] else "")],
        ]
        resume += [[ALERTE, phrase] for phrase in _alertes_finances(s)]
        entetes = ["Nature", "Compte", "Libellé", "Prévu", "Réalisé", "Dépenses imputées"]
        lignes = [["Charge", l["compte"], l["libelle"], l["prevu"], l["realise"], l["depenses_imputees"]]
                  for l in s["charges"]]
        lignes += [["Produit", l["compte"], l["libelle"], l["prevu"], l["realise"], None] for l in s["produits"]]
        blocs.append((f"{s['nom']} ({s['exercice']})", resume, entetes, lignes))
    return blocs


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------

def _cellule_md(valeur) -> str:
    texte = _fmt(valeur) if not isinstance(valeur, str) else valeur
    return " ".join(texte.split()).replace("|", "\\|") or "—"


def _table_md(entetes, lignes) -> list[str]:
    sortie = ["| " + " | ".join(_cellule_md(e) for e in entetes) + " |",
              "|" + "|".join(" --- " for _ in entetes) + "|"]
    sortie += ["| " + " | ".join(_cellule_md(v) for v in ligne) + " |" for ligne in lignes]
    return sortie + [""]


def _cle_valeur_md(lignes) -> list[str]:
    return [f"- **{_cellule_md(k)}** : {_cellule_md(v)}" for k, v in lignes] + [""]


def rendre_markdown(d) -> str:
    i = d["identification"]
    md = [f"# Dossier bilan — {_cellule_md(i['structure'] or i['application'])}", "",
          f"> {AVERTISSEMENT}", "",
          "## Mode d’emploi (à lire avant d’utiliser les chiffres)", "",
          "Ce dossier est extrait de l’ERP du centre social pour préparer des bilans de financeurs et des "
          "rapports d’activité. Consignes :", ""]
    md += [f"{n}. {c}" for n, c in enumerate(CONSIGNES_ASSISTANT, 1)] + ["", "Définitions :", ""]
    md += [f"- **{k}** : {v}" for k, v in DEFINITIONS] + [""]

    md += ["## 1. Identification", ""] + _cle_valeur_md(_lignes_identification(d))
    md += ["## 2. Synthèse du réalisé", ""] + _cle_valeur_md(_lignes_synthese(d))
    md += ["## 3. Mise en œuvre par atelier", ""] + _table_md(*_table_ateliers(d))
    md += ["## 4. Publics", ""]
    for titre, entetes, lignes in _tables_publics(d):
        md += [f"### {titre}", ""] + _table_md(entetes, lignes)
    tp = d["types_public"]
    md += ["## 5. Types de public", "",
           f"- **Déclarés par l’équipe** : {', '.join(tp['declares']) or 'aucun déclaré'}",
           "- **Suggérés d’après les venues (indicatif)** : "
           + ("; ".join(f"{k} ({v})" for k, v in tp["suggeres"].items()) or "aucune suggestion"), ""]
    md += ["## 6. Projection jusqu’au 31 décembre", ""]
    if d["projection"]:
        pr = d["projection"]
        md += [f"Séances programmées du {_fmt(pr['du'])} au {_fmt(pr['jusqu_au'])} (estimation).", ""]
        md += _table_md(*_table_projection(d))
    else:
        md += ["Période close : pas de projection.", ""]
    md += ["## 7. Finances", ""]
    if d["finances"] is None:
        md += ["Non incluses : la personne qui a produit ce dossier n’a pas accès aux subventions.", ""]
    elif not d["finances"]["subventions"]:
        md += ["Aucune subvention de l’exercice rattachée à ce périmètre dans l’ERP.", ""]
    else:
        for titre, resume, entetes, lignes in _tables_finances(d):
            md += [f"### {_cellule_md(titre)}", ""] + _cle_valeur_md(resume)
            md += _table_md(entetes, lignes) if lignes else ["Aucune ligne budgétaire saisie.", ""]
        md += ["### Toutes subventions, par compte", ""]
        md += _table_md(["Compte", "Prévu", "Réalisé"],
                        [[c["compte"], c["prevu"], c["realise"]] for c in d["finances"]["par_compte"]])
    md += ["## 8. Contributions volontaires", ""] + _cle_valeur_md(_lignes_contributions(d))
    md += ["Mises à disposition de locaux : valorisation tenue à l’échelle de la structure (module Salles), "
           "non répartie par secteur dans ce dossier.", ""]
    md += ["## 9. Qualité des données", ""] + _cle_valeur_md(_lignes_qualite(d))
    return "\n".join(md)


# --------------------------------------------------------------------------
# Classeur
# --------------------------------------------------------------------------

FOND_TITRE = PatternFill("solid", fgColor="17534A")
GRAS = Font(bold=True)


def _titre(ws, ligne, texte) -> int:
    cellule = ws.cell(ligne, 1, texte)
    cellule.font = Font(bold=True, size=12)
    return ligne + 1


def _table_xlsx(ws, ligne, entetes, lignes) -> int:
    for col, e in enumerate(entetes, 1):
        c = ws.cell(ligne, col, e)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = FOND_TITRE
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for decalage, valeurs in enumerate(lignes, 1):
        for col, v in enumerate(valeurs, 1):
            c = ws.cell(ligne + decalage, col, v)
            if isinstance(v, date):
                c.number_format = "DD/MM/YYYY"
    return ligne + len(lignes) + 2


def _cle_valeur_xlsx(ws, ligne, lignes) -> int:
    for k, v in lignes:
        ws.cell(ligne, 1, k).font = ROUGE if k == ALERTE else GRAS
        c = ws.cell(ligne, 2, v)
        if k == ALERTE:
            c.font = ROUGE
            c.alignment = Alignment(wrap_text=True, vertical="top")
        ligne += 1
    return ligne + 1


def _largeurs(ws, largeurs):
    from openpyxl.utils import get_column_letter
    for i, l in enumerate(largeurs, 1):
        ws.column_dimensions[get_column_letter(i)].width = l


def rendre_xlsx(d) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Synthèse"
    ligne = _titre(ws, 1, f"Dossier bilan — {d['identification']['structure'] or d['identification']['application']}")
    ws.cell(ligne, 1, AVERTISSEMENT)
    ligne = _cle_valeur_xlsx(ws, ligne + 2, _lignes_identification(d))
    ligne = _titre(ws, ligne, "Synthèse du réalisé")
    ligne = _cle_valeur_xlsx(ws, ligne, _lignes_synthese(d))
    tp = d["types_public"]
    ligne = _titre(ws, ligne, "Types de public")
    ligne = _cle_valeur_xlsx(ws, ligne, [
        ["Déclarés par l’équipe", ", ".join(tp["declares"]) or "aucun déclaré"],
        ["Suggérés d’après les venues (indicatif)",
         "; ".join(f"{k} ({v})" for k, v in tp["suggeres"].items()) or "aucune suggestion"]])
    ligne = _titre(ws, ligne, "Contributions volontaires")
    ligne = _cle_valeur_xlsx(ws, ligne, _lignes_contributions(d))
    ligne = _titre(ws, ligne, "Qualité des données")
    _cle_valeur_xlsx(ws, ligne, _lignes_qualite(d))
    _largeurs(ws, (52, 60))

    ws = wb.create_sheet("Ateliers")
    _table_xlsx(ws, 1, *_table_ateliers(d))
    _largeurs(ws, (34, 12) + (11,) * 13 + (40, 28, 28))
    ws.freeze_panes = "B2"

    ws = wb.create_sheet("Publics")
    ligne = 1
    for titre, entetes, lignes in _tables_publics(d):
        ligne = _table_xlsx(ws, _titre(ws, ligne, titre), entetes, lignes)
    _largeurs(ws, (34, 12, 12, 22, 12))

    ws = wb.create_sheet("Projection")
    if d["projection"]:
        pr = d["projection"]
        ligne = _titre(ws, 1, f"Séances programmées du {_fmt(pr['du'])} au {_fmt(pr['jusqu_au'])} — estimation")
        _table_xlsx(ws, ligne, *_table_projection(d))
    else:
        ws.cell(1, 1, "Période close : pas de projection.")
    _largeurs(ws, (34, 14, 14, 18, 14))

    ws = wb.create_sheet("Finances")
    if d["finances"] is None:
        ws.cell(1, 1, "Non incluses : vous n’avez pas accès aux subventions.")
    elif not d["finances"]["subventions"]:
        ws.cell(1, 1, "Aucune subvention de l’exercice rattachée à ce périmètre dans l’ERP.")
    else:
        ligne = 1
        for titre, resume, entetes, lignes in _tables_finances(d):
            ligne = _cle_valeur_xlsx(ws, _titre(ws, ligne, titre), resume)
            ligne = _table_xlsx(ws, ligne, entetes, lignes) if lignes else ligne + 1
        ligne = _titre(ws, ligne, "Toutes subventions, par compte")
        _table_xlsx(ws, ligne, ["Compte", "Prévu", "Réalisé"],
                    [[c["compte"], c["prevu"], c["realise"]] for c in d["finances"]["par_compte"]])
    _largeurs(ws, (44, 22, 36, 14, 14, 16))

    ws = wb.create_sheet("Définitions")
    _table_xlsx(ws, 1, ["Terme", "Définition"], [list(x) for x in DEFINITIONS])
    _largeurs(ws, (28, 110))
    return wb
