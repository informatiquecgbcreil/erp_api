"""Recette du fichier de travail séparé de l'export classique."""
from datetime import date, timedelta
from io import BytesIO
import os
import shutil
import subprocess
import uuid

import pytest
from openpyxl import load_workbook


@pytest.fixture
def scenario(app, admin_client):
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, Quartier, SessionActivite

    tag = uuid.uuid4().hex[:6]
    secteur = "Dynamique-" + tag
    today = date.today()
    with app.app_context():
        q = Quartier(nom="Jardin " + tag, ville="Ville test", qpv="QPV outil")
        q2 = Quartier(nom="Centre " + tag, ville="Ville test")
        a = AtelierActivite(nom="NPT " + tag, secteur=secteur)
        b = AtelierActivite(nom="Numérique Autrement " + tag, secteur=secteur)
        c = AtelierActivite(nom="Autre secteur " + tag, secteur="Autre-" + tag)
        ans = Participant(nom="Aubin", prenom="Alice", quartier=q2, date_naissance=date(1990, 5, 5), genre="Femme")
        ben = Participant(nom="Bernard", prenom="Boris", quartier=q, genre="Homme")
        cel = Participant(nom="=NOM_DE_TEST()", prenom="Célia", genre=None)
        excluded = Participant(nom="Hors périmètre", prenom="TEST")
        db.session.add_all([q, q2, a, b, c, ans, ben, cel, excluded])
        db.session.flush()
        ss = []
        for atelier, date_, status in [(a,today-timedelta(days=60),"realisee"),
            (b,today-timedelta(days=30),"realisee"),(c,today-timedelta(days=30),"realisee"),
            (b,today-timedelta(days=10),"annulee"),(a,today+timedelta(days=2),"realisee")]:
            s = SessionActivite(atelier_id=atelier.id, secteur=atelier.secteur, date_session=date_, statut=status)
            db.session.add(s); ss.append(s)
        db.session.flush()
        for p,s,kind in [(ans,ss[0],"present"),(ben,ss[0],"retard"),(ans,ss[1],"absent_excuse"),
                         (cel,ss[1],"present"),*( (excluded,s,"present") for s in ss[2:] )]:
            db.session.add(PresenceActivite(participant_id=p.id,session_id=s.id,presence_type=kind))
        db.session.commit()
        first,second,other,qlabel,who=(a.id,b.id,c.id,f"{q.nom} · {q.ville}",a.nom)
    args={"secteur":secteur,"date_from":(today-timedelta(days=65)).isoformat(),
          "date_to":(today+timedelta(days=2)).isoformat(),"atelier_ids":[first,second]}
    route="/stats-impact/magatomatique-dynamique.xlsx"
    return admin_client, route, args, qlabel, other, who


def test_classeur_et_perimetre(scenario):
    c,route,args,qlabel,other,who=scenario
    r=c.get(route,query_string=args)
    assert r.status_code==200
    assert "private" in r.headers["Cache-Control"] and "no-store" in r.headers["Cache-Control"]
    w=load_workbook(BytesIO(r.data))
    assert w.sheetnames[:3]==["Général","Synthèse","Référentiel"]
    assert len(w.sheetnames)==5
    g=w["Général"]
    assert g["F4"].value==2
    inputs={x[0]:x[1] for x in g.iter_rows(min_row=8,max_col=2,values_only=True) if x[0]}
    assert inputs=={"Aubin":"Alice","Bernard":"Boris","=NOM_DE_TEST()":"Célia"}
    assert next(row[0] for row in g.iter_rows(min_row=8,max_col=1) if row[0].value=="=NOM_DE_TEST()").data_type=="s"
    assert g["B4"].data_type == "f"
    assert w[who]["B3"].data_type == "f"
    assert w[who]["H8"].data_type == "f"
    assert g.data_validations.count==3
    assert c.get(route,query_string={**args,"date_from":"oops"}).status_code==400
    assert c.get(route,query_string={**args,"date_from":"2090-10-10"}).status_code==400
    assert c.get(route,query_string={**args,"atelier_ids":"oops"}).status_code==400
    other_resp=c.get(route,query_string={**args,"atelier_ids":str(other)})
    assert other_resp.status_code==200
    other_w=load_workbook(BytesIO(other_resp.data))
    assert len(other_w.sheetnames)==3 and other_w["Général"]["F4"].value==0


def test_export_sans_session_est_lisible(scenario):
    c,route,args,*_=scenario
    r=c.get(route,query_string={**args,"date_from":"2000-01-01","date_to":"2000-01-02"})
    assert r.status_code==200
    assert load_workbook(BytesIO(r.data))["Général"]["F4"].value==0


def test_hors_authentification(scenario,client):
    _,route,args,*_=scenario
    assert client.get(route,query_string=args).status_code in (302, 401)


def test_refuse_classeur_trop_volumineux(scenario, monkeypatch):
    from app.statsimpact import export_dynamique
    c,route,args,*_=scenario
    monkeypatch.setattr(export_dynamique,"MAX_COST",1)
    assert c.get(route,query_string=args).status_code==422


@pytest.mark.skipif(not (os.getenv("MCS_TEST_RECALCUL_XLSX") == "1" and shutil.which("soffice")),
                    reason="LibO : activer MCS_TEST_RECALCUL_XLSX=1")
def test_corrections_recalculees_dans_le_classeur(scenario, tmp_path):
    c,route,args,qlabel,_,who=scenario
    data=c.get(route,query_string=args).data
    normal=load_workbook(BytesIO(data))
    mod=load_workbook(BytesIO(data))
    g=mod["Général"]
    p=next(i for i in range(8,12) if g.cell(i,1).value=="Aubin")
    g.cell(p,1,"Nom corrigé")
    g.cell(p,4,date(2000,1,1))
    g.cell(p,7,qlabel)
    col_b=next(i for i in range(10,12) if "Autrement" in str(g.cell(6,i).value))
    g.cell(p,col_b,"P") # Alice déjà venue à NPT : +1 présence mais 0 unique au total.
    next_person=next(i for i in range(8,22) if g.cell(i,1).value is None)
    g.cell(next_person,1,"Nouvelle fiche");g.cell(next_person,2,"Dana")
    g.cell(next_person,col_b,"R")
    src=tmp_path/"src"; dst=tmp_path/"rendu"
    src.mkdir();dst.mkdir()
    normal.save(src/"avant.xlsx");mod.save(src/"apres.xlsx")
    for n in ("avant","apres"):
        subprocess.run([shutil.which("soffice"),"-env:UserInstallation="+(tmp_path/("profil-"+n)).as_uri(),
                        "--headless","--convert-to","xlsx","--outdir",str(dst),
                        str(src/(n+".xlsx"))], check=True, timeout=45,capture_output=True)
    bles=[load_workbook(dst/(n+".xlsx"),data_only=True) for n in ("avant","apres")]
    b0,b1=bles
    assert (b0["Général"]["B4"].value,b0["Général"]["D4"].value)==(3,3)
    assert (b1["Général"]["B4"].value,b1["Général"]["D4"].value)==(4,5)
    assert [b1["Synthèse"][cell].value for cell in ("B5","C5","D5")]==[4,5,2]
    atelier_b=next(n for n in b1.sheetnames if n.startswith("Numérique Autrement"))
    assert [b0[atelier_b]["B3"].value,b1[atelier_b]["B3"].value]==[1,3]
    for sheet in (who,atelier_b):
        row=next(row for row in b1[sheet].iter_rows(min_row=8,max_col=8,values_only=True) if row[0]=="Nom corrigé")
        assert row[3]==date.fromisoformat(args["date_to"]).year-2000 and row[4]==qlabel and row[5]=="QPV"
    for w in bles:
        assert not [(s.title,x.coordinate,x.value) for s in w for row in s for x in row if x.data_type=="e"]


def test_responsable_ne_peut_pas_elargir_son_secteur(scenario,app):
    from app.extensions import db
    from app.models import Role, User
    _, route, args, _, other, _=scenario
    with app.app_context():
        email="responsable-dyn@example.invalid"
        u=User(email=email,nom="Rôle test",secteur_assigne=args["secteur"])
        u.set_password("test-secteur-du-dynamique")
        u.roles.append(Role.query.filter_by(code="responsable_secteur").one())
        db.session.add(u)
        db.session.commit()
    c=app.test_client()
    assert c.post("/",data={"email":email,"password":"test-secteur-du-dynamique"}).status_code==302
    assert c.get(route,query_string={**args,"atelier_ids":str(other)}).status_code in (403,200)
    # Qu'il soit refusé ou borné à son secteur, le fichier ne doit pas exporter
    # la personne de l'autre secteur, même en modifiant l'URL.
    r=c.get(route,query_string={**args,"secteur":"Autre","atelier_ids":str(other)})
    if r.status_code==200:
        g=load_workbook(BytesIO(r.data))["Général"]
        assert g["F4"].value==0
        assert not any(x[0]=="Hors périmètre" for x in g.iter_rows(min_row=8,max_col=1,values_only=True))
    else:
        assert r.status_code==403
    r=c.get(route,query_string=args)
    assert r.status_code==200
    assert load_workbook(BytesIO(r.data))["Général"]["F4"].value==2
