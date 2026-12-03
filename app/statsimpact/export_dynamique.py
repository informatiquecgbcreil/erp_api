"""Magatomatique éditable : une seule grille de saisie ; vues par formules.

Ne dépend ni de macros, ni d'un moteur de tableaux croisés, ni de liens externes.
Le périmètre est celui de l'export ; le classeur ne réécrit jamais dans l'ERP.
"""
from collections import defaultdict
from datetime import date
from types import SimpleNamespace

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter, quote_sheetname
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.datavalidation import DataValidation

from app.extensions import db
from app.utils.xlsx_safe import Formule
from app.models import Participant, PresenceActivite, Quartier, SessionActivite
from app.services.presences_comptees import seance_tenue
from .common import _continuity_group_key, _safe_sheet_title, _export_period_label
from .engine import _query_sessions_for_period, _resolve_secteur_scope, _participant_genre_bucket

FIRST, HEAD, SESSION_COL = 8, 7, 10
EXTRA_PEOPLE = 15
MAX_COST = 1_200_000
MAX_SESSIONS = 16_000
UNKNOWN = "Non renseigné"
GENRES = ("Femmes", "Hommes", "Autre / non renseigné")
AREAS = ("QPV", "Hors QPV", UNKNOWN)
MARKS = {"present": "P", "retard": "R", "absent_excuse": "E"}
DARK = PatternFill("solid", fgColor="17534A")
EDIT = PatternFill("solid", fgColor="EAF5FF")


class ExportDynamiqueTropGrand(ValueError):
    pass


def _text(cell, value):
    """Les textes issus de l'ERP restent du texte, même s'ils commencent par =."""
    if value is not None:
        cell.value = str(value)
        cell.data_type = "s"


def _head(ws, row, labels, start=1):
    for col, value in enumerate(labels, start):
        c = ws.cell(row, col)
        _text(c, value)
        c.fill = DARK
        c.font = Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[row].height = 30


def _validation(ws, target, formula):
    d = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=True)
    d.errorTitle = "Valeur non reconnue"
    d.error = "Choisis une valeur de la liste, ou efface la cellule."
    ws.add_data_validation(d)
    d.add(target)


def _literal(s):
    return '"' + s.replace('"', '""') + '"'


def _nb_venues(range_):
    return f'COUNTIF({range_},"P")+COUNTIF({range_},"R")'


def construire_magatomatique_dynamique(flt):
    # Même règle d'imputation et même sélection d'ateliers que Stats Impact.
    if _resolve_secteur_scope(flt) == "__restricted__":
        raise PermissionError("Périmètre nominatif non autorisé")
    rows = (_query_sessions_for_period(flt, flt.date_from, flt.date_to)
            .filter(seance_tenue())
            .order_by(SessionActivite.atelier_id, SessionActivite.id)
            .limit(MAX_SESSIONS + 1).all())
    if len(rows) > MAX_SESSIONS or len(rows) * EXTRA_PEOPLE > MAX_COST:
        raise ExportDynamiqueTropGrand("Réduis la période ou sélectionne moins d’ateliers.")
    groups = defaultdict(list)
    for seance, atelier in rows:
        # seance_tenue() admet l'historique sans date ; le classeur a une
        # période et n'invente pas de date de colonne pour une séance.
        if seance.rdv_date or seance.date_session:
            groups[_continuity_group_key(atelier)].append((seance, atelier))
    unified = []
    slices = []
    for group in sorted(groups.values(), key=lambda xs: min(a.nom.casefold() for _, a in xs)):
        label = " / ".join(sorted({a.nom for _, a in group}, key=str.casefold))
        sessions = sorted((s for s, _ in group), key=lambda s:
                          (s.rdv_date or s.date_session, s.rdv_debut or s.heure_debut or "", s.id))
        start = SESSION_COL + len(unified)
        unified.extend(sessions)
        slices.append((label, start, sessions))
    # Ne sortir que les personnes pointées dans le périmètre, excusés compris.
    session_ids = [s.id for s in unified]
    pres = (db.session.query(PresenceActivite.session_id, PresenceActivite.participant_id, PresenceActivite.presence_type)
            .join(SessionActivite, SessionActivite.id == PresenceActivite.session_id)
            .filter(PresenceActivite.session_id.in_(session_ids),
                    PresenceActivite.presence_type.in_(MARKS))
            .limit(MAX_COST + 1).all() if session_ids else [])
    pids = {p for _, p, _ in pres}
    n = len(pids) + EXTRA_PEOPLE
    if n * (len(unified) + 13 * len(slices) + 12) > MAX_COST:
        raise ExportDynamiqueTropGrand("Classeur dynamique trop volumineux. Réduis la période ou choisis moins d’ateliers. L’export classique reste disponible.")
    people = (Participant.query.filter(Participant.id.in_(pids))
              .order_by(Participant.nom, Participant.prenom, Participant.id).all()) if pids else []
    # Pas de nom ni d'identifiant d'usager dans le référentiel de quartiers.
    quartiers = Quartier.query.order_by(Quartier.ville, Quartier.nom).all()
    qlabels = {}
    wb = Workbook()
    wb.calculation = CalcProperties(calcMode="auto", fullCalcOnLoad=True)
    ws = wb.active
    ws.title = "Général"
    synth = wb.create_sheet("Synthèse")
    ref = wb.create_sheet("Référentiel")
    for a in (ws, synth, ref):
        a.sheet_view.showGridLines = False
    _head(ref, 1, ["Quartier · commune", "Résidence"])
    qvalues = set()
    for i, q in enumerate(quartiers, 2):
        label = f"{q.nom} · {q.ville}"
        while label.casefold() in qvalues:
            label += f" ({i-1})"
        qvalues.add(label.casefold())
        qlabels[q.id] = label
        person = SimpleNamespace(quartier=q, ville=q.ville)
        # Rejoue aussi les règles historiques du référentiel ERP.
        qpv = Participant.is_qpv.fget(person)
        _text(ref.cell(i, 1), label)
        _text(ref.cell(i, 2), "QPV" if qpv else "Hors QPV")
    ref.column_dimensions["A"].width = 38
    ref.column_dimensions["B"].width = 20

    def session_label(s):
        return " · ".join(filter(None, ((s.rdv_date or s.date_session).strftime("%d/%m/%Y"),
                                       s.rdv_debut or s.heure_debut or "", f"#{cols[s.id]-SESSION_COL+1}")))
    cols = {s.id:SESSION_COL+i for i,s in enumerate(unified)}
    last = FIRST + n - 1
    endcol = get_column_letter(SESSION_COL + len(unified) - 1)
    g = quote_sheetname(ws.title)
    _text(ws["A1"], "Magatomatique dynamique · Général")
    ws["A1"].font = Font(size=16,bold=True,color="17534A")
    _text(ws["A2"], f"Secteur : {_resolve_secteur_scope(flt) or 'Tous'} · Période : {_export_period_label(flt)}")
    _text(ws["A3"], "Saisir ici uniquement : identité et pointages (P présent, R retard, E excusé ; vide = non pointé). Ne pas déplacer ni trier des cellules seules.")
    _text(ws["A6"], f"Classeur nominatif interne · {EXTRA_PEOPLE} lignes libres pour ajouter des personnes · aucun retour dans l’ERP.")
    _text(ws["A4"], "Personnes différentes")
    ws["B4"] = Formule(f'=COUNTIF(I{FIRST}:I{last},">0")')
    _text(ws["C4"], "Présences")
    ws["D4"] = Formule(f"=SUM(I{FIRST}:I{last})")
    _text(ws["E4"], "Séances tenues")
    ws["F4"] = len(unified)
    _text(ws["A5"], "Âge calculé au")
    ws["B5"] = flt.date_to or date.today()
    ws["B5"].number_format = "dd/mm/yyyy"
    _head(ws, HEAD, ["Nom","Prénom","Genre","Naissance","Année seule","Âge","Quartier · commune","Résidence QPV","Présences"])
    for label,start,ses in slices:
        _text(ws.cell(6,start), label)
        _head(ws, HEAD,[session_label(s) for s in ses],start=start)
    for col,w in zip("ABCDEFGHI",(23,21,23,15,12,10,37,18,12)):
        ws.column_dimensions[col].width=w
    ws.freeze_panes = "J8"
    ws.sheet_view.zoomScale = 85
    for i in range(SESSION_COL,SESSION_COL+len(unified)):
        ws.column_dimensions[get_column_letter(i)].width=15
    _validation(ws,f"C{FIRST}:C{last}",_literal(",".join(GENRES)))
    if quartiers:
        # INDIRECT accepté par les validations de liste inter-onglets.
        _validation(ws,f"G{FIRST}:G{last}",f'INDIRECT("\'Référentiel\'!$A$2:$A${len(quartiers)+1}")')
    if unified:
        _validation(ws,f"J{FIRST}:{endcol}{last}",'"P,R,E"')
    for i in range(FIRST, last+1):
        p = people[i-FIRST] if i-FIRST<len(people) else None
        for j,value in ((1,p.nom if p else None),(2,p.prenom if p else None),
                        (3,_participant_genre_bucket(p,ws["B5"].value) if p else None),
                        (7,qlabels.get(p.quartier_id) if p else None)):
            c=ws.cell(i,j)
            c.fill=EDIT
            _text(c,value)
        if p:
            ws.cell(i,4,p.date_naissance)
            ws.cell(i,5,p.annee_naissance)
        ws.cell(i,4).number_format="dd/mm/yyyy"
        ws.cell(i,4).fill=EDIT
        ws.cell(i,5).fill=EDIT
        ws.cell(i,6,Formule(f'=IF(ISNUMBER(D{i}),IF(D{i}>$B$5,"",YEAR($B$5)-YEAR(D{i})-IF(MONTH($B$5)*100+DAY($B$5)<MONTH(D{i})*100+DAY(D{i}),1,0)),IF(AND(ISNUMBER(E{i}),E{i}>=1900,E{i}<=YEAR($B$5),MONTH($B$5)=12,DAY($B$5)=31),YEAR($B$5)-E{i},""))'))
        ref_range=f"'Référentiel'!$A$2:$B${max(2,len(quartiers)+1)}"
        ws.cell(i,8,Formule(f'=IF(G{i}="","{UNKNOWN}",IFERROR(VLOOKUP(SUBSTITUTE(SUBSTITUTE(SUBSTITUTE(G{i},"~","~~"),"*","~*"),"?","~?"),{ref_range},2,FALSE),"{UNKNOWN}"))'))
        count=_nb_venues(f"J{i}:{endcol}{i}") if unified else "0"
        ws.cell(i,9,Formule(f'=IF(AND(A{i}="",B{i}=""),0,{count})'))
    for j in range(SESSION_COL, SESSION_COL+len(unified)):
        col = get_column_letter(j)
        src = f"{col}{FIRST}:{col}{last}"
        ws.cell(5,j,Formule(f'=COUNTIFS({src},"P",$I{FIRST}:$I{last},">0")+COUNTIFS({src},"R",$I{FIRST}:$I{last},">0")'))
    people_rows={p.id:i for i,p in enumerate(people,FIRST)}
    for sid,pid,stat in pres:
        if pid in people_rows:
            _text(ws.cell(people_rows[pid],cols[sid]),MARKS[stat])

    _text(synth["A1"],"Synthèse · se recalcule après une correction dans Général")
    _text(synth["A2"],f"Secteur : {_resolve_secteur_scope(flt) or 'Tous'} · Période : {_export_period_label(flt)}")
    _head(synth,4,["Périmètre","Personnes différentes","Présences","Séances tenues"])
    synth["A5"]="Ensemble de la sélection"
    for j,c in enumerate(("B4","D4","F4"),2):
        synth.cell(5,j,Formule(f"={g}!{c}"))
    for index,(label,start,ses) in enumerate(slices,6):
        w=wb.create_sheet(_safe_sheet_title(label))
        w.sheet_view.showGridLines=False
        _text(w["A1"],label)
        _text(w["A2"],"Vue calculée : modifier la fiche ou le pointage dans Général.")
        w["A3"]="Personnes différentes";w["A4"]="Présences";w["A5"]="Présences par séance"
        for j in range(len(ses)):
            w.cell(5,8+j,Formule(f"={g}!{get_column_letter(start+j)}5"))
        _head(w,HEAD,["Nom","Prénom","Genre","Âge","Quartier · commune","Résidence QPV","Présences"] + [session_label(s) for s in ses])
        w.freeze_panes="H8"
        w.protection.sheet=True
        for col,width in zip("ABCDEFG",(23,21,24,10,38,19,12)):
            w.column_dimensions[col].width=width
        # Blocs contigus de séances dans Général. Cols d'aide : venues par
        # fiche, compteur cumulatif, rang si venu et ligne de source de la vue.
        helper=8+len(ses)
        h,k,m,idx=(get_column_letter(helper+w_) for w_ in range(4))
        for letter in (h,k,m,idx):
            w.column_dimensions[letter].hidden=True
        c1,c2=get_column_letter(start),get_column_letter(start+len(ses)-1)
        w["B3"]=Formule(f"={k}{last}")
        w["B4"]=Formule(f"=SUM({h}{FIRST}:{h}{last})")
        for i in range(FIRST,last+1):
            count=_nb_venues(f"{g}!{c1}{i}:{c2}{i}")
            w[f"{h}{i}"]=Formule(f'=IF({g}!I{i}=0,0,{count})')
            w[f"{k}{i}"]=Formule(f'={k}{i-1}+IF({h}{i}>0,1,0)') if i>FIRST else Formule(f'=IF({h}{i}>0,1,0)')
            w[f"{m}{i}"]=Formule(f'=IF({h}{i}>0,{k}{i},"")')
            w[f"{idx}{i}"]=Formule(f'=IF(ROW()-{FIRST-1}>$B$3,0,MATCH(ROW()-{FIRST-1},${m}${FIRST}:${m}${last},0))')
            for j, source in enumerate(["A","B","C","F","G","H",h]+[get_column_letter(start+t) for t in range(len(ses))],1):
                prefix = "" if j==7 else g+"!"
                value=f"INDEX({prefix}${source}${FIRST}:${source}${last},${idx}{i})"
                w.cell(i,j,Formule(f'=IF(${idx}{i}=0,"",IF({value}="","",{value}))'))
        _text(synth.cell(index,1),label)
        wq=quote_sheetname(w.title)
        synth.cell(index,2,Formule(f"={wq}!B3"));synth.cell(index,3,Formule(f"={wq}!B4"));synth.cell(index,4,len(ses))
    r=7+len(slices)
    _head(synth,r,["Répartition des personnes différentes","Effectif"])
    universe=f"{g}!$I${FIRST}:$I${last}"
    for source, labels in (("C",GENRES),("H",AREAS)):
        for label in labels:
            r+=1
            _text(synth.cell(r,1),label)
            source_range=f"{g}!${source}${FIRST}:${source}${last}"
            if label==GENRES[2]:
                synth.cell(r,2,Formule(f'=B5-COUNTIFS({universe},">0",{source_range},"Femmes")-COUNTIFS({universe},">0",{source_range},"Hommes")'))
            else:
                synth.cell(r,2,Formule(f'=COUNTIFS({universe},">0",{source_range},{_literal(label)})'))
    _head(synth,r+2,["Âge au terme de la période","Effectif"])
    r+=2
    age_range=f"{g}!$F${FIRST}:$F${last}"
    for lo,hi,label in [(0,10,"0–10"),(11,17,"11–17"),(18,25,"18–25"),(26,59,"26–59"),(60,200,"60 et plus")]:
        r+=1
        _text(synth.cell(r,1),label)
        synth.cell(r,2,Formule(f'=COUNTIFS({universe},">0",{age_range},"<>",{age_range},">={lo}",{age_range},"<={hi}")'))
    synth.cell(r+1,1,"Âge non renseigné")
    synth.cell(r+1,2,Formule(f"=B5-SUM(B{r-4}:B{r})"))
    for key,width in zip("ABCD",(66,29,17,20)):
        synth.column_dimensions[key].width=width
    synth.freeze_panes="B5"
    synth.protection.sheet=True
    ref.protection.sheet=True
    return wb
