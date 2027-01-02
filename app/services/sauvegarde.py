"""Création et inventaire des sauvegardes de l'instance.

La logique est partagée entre :
- le script en ligne de commande ``tools/backup_instance.py`` (tâche planifiée) ;
- la page d'administration « Sauvegardes » (bouton « Sauvegarder maintenant »).

Une sauvegarde produit, dans le dossier ``backups/`` à la racine du projet :
- une copie de la base de données (fichier ``.db`` pour SQLite, dump ``.sql`` via
  ``pg_dump`` pour PostgreSQL) ;
- une archive ``.zip`` des pièces jointes (dossier d'upload).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from flask import current_app


def _safe_name(valeur: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in valeur)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloc)
    return h.hexdigest()


def dossier_sauvegardes() -> Path:
    """Dossier de stockage des sauvegardes (créé si besoin)."""
    # Depuis ce fichier, et non current_app.root_path : tools/restore_instance.py
    # monte une application réduite dont la racine est le dossier courant, et
    # cherchait donc « backups » un cran trop haut.
    out_dir = Path(current_app.config.get("BACKUP_DIR") or (Path(__file__).resolve().parents[2] / "backups"))
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def _copy_sqlite(db_uri: str, cible: Path) -> None:
    src = Path(db_uri.replace("sqlite:///", "", 1))
    if not src.exists():
        raise RuntimeError(f"Base SQLite introuvable : {src}")
    # L'API backup donne un instantané cohérent même si SQLite est en cours d'écriture.
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(str(src))) as source, closing(sqlite3.connect(str(cible))) as target:
        with target:
            source.backup(target)


def _uri_libpq(db_uri: str) -> str:
    """Ramène une URI SQLAlchemy PostgreSQL (``postgresql+psycopg2://…``) à la
    forme ``postgresql://…`` attendue par ``pg_dump``."""
    for prefixe in ("postgresql+psycopg2://", "postgresql+psycopg://", "postgresql+pg8000://"):
        if db_uri.startswith(prefixe):
            return "postgresql://" + db_uri[len(prefixe):]
    return db_uri


def _trouver_pg_dump() -> str | None:
    """Localise l'exécutable pg_dump, sans exiger qu'il soit dans le PATH.

    Ordre de recherche :
    1. la variable PG_DUMP_PATH (config Flask ou variable d'environnement) ;
    2. le PATH du système ;
    3. les emplacements d'installation PostgreSQL courants sous Windows
       (``C:\\Program Files\\PostgreSQL\\<version>\\bin\\pg_dump.exe``),
       version la plus récente d'abord.
    """
    configure = (
        current_app.config.get("PG_DUMP_PATH") or os.environ.get("PG_DUMP_PATH") or ""
    ).strip()
    if configure and Path(configure).exists():
        return configure

    exe = shutil.which("pg_dump") or shutil.which("pg_dump.exe")
    if exe:
        return exe

    def _version(verdir: Path) -> int:
        m = re.match(r"(\d+)", verdir.name)
        return int(m.group(1)) if m else -1

    for base in (r"C:\Program Files\PostgreSQL", r"C:\Program Files (x86)\PostgreSQL"):
        racine = Path(base)
        if not racine.exists():
            continue
        for verdir in sorted(
            (d for d in racine.iterdir() if d.is_dir()), key=_version, reverse=True
        ):
            candidat = verdir / "bin" / "pg_dump.exe"
            if candidat.exists():
                return str(candidat)
    return None


def _pg_dump(db_uri: str, cible: Path) -> None:
    exe = _trouver_pg_dump()
    if not exe:
        raise RuntimeError(
            "La commande pg_dump est introuvable. Elle est normalement fournie avec "
            "PostgreSQL (dossier « bin »). Ajoutez ce dossier au PATH du serveur, ou "
            "définissez la variable PG_DUMP_PATH avec le chemin complet vers pg_dump.exe."
        )
    # --clean --if-exists : le dump recrée proprement les objets à la
    # restauration (DROP ... IF EXISTS puis CREATE), ce qui le rend rejouable
    # via psql même sur une base déjà peuplée.
    uri, pg_env = _private_pg_connection(db_uri)
    cmd = [exe, "--format=plain", "--clean", "--if-exists",
           "--no-owner", "--no-privileges", uri]
    try:
        with cible.open("wb") as f:
            proc = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, env=pg_env)
    except FileNotFoundError as exc:  # pg_dump introuvable malgré la détection
        raise RuntimeError(
            f"Impossible d'exécuter pg_dump ({exe}). Vérifiez l'installation de PostgreSQL."
        ) from exc
    if proc.returncode != 0:
        raise RuntimeError("La sauvegarde PostgreSQL (pg_dump) a échoué. Vérifiez les droits et l'espace disponible.")


def _zip_dossier(dossier: Path | None, zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if dossier and dossier.exists():
            for p in dossier.rglob("*"):
                if p.is_file():
                    zf.write(p, p.relative_to(dossier))


def creer_sauvegarde() -> dict:
    """Crée une sauvegarde complète (base + pièces jointes).

    Retourne un dict décrivant les fichiers produits.
    Lève ``RuntimeError`` avec un message lisible en cas d'échec.
    """
    org = current_app.config.get("ORGANIZATION_NAME", "structure")
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out_dir = dossier_sauvegardes()
    base = _safe_name(f"{org}_{stamp}")

    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "") or ""
    uploads_cfg = current_app.config.get("APP_UPLOAD_DIR")
    uploads = Path(uploads_cfg) if uploads_cfg else None

    if db_uri.startswith("sqlite:///"):
        db_artifact = out_dir / f"{base}.db"
        _copy_sqlite(db_uri, db_artifact)
    elif db_uri.startswith("postgresql"):
        db_artifact = out_dir / f"{base}.sql"
        _pg_dump(db_uri, db_artifact)
    else:
        type_base = db_uri.split(":", 1)[0] or "inconnu"
        raise RuntimeError(f"Type de base de données non pris en charge : {type_base}")

    uploads_zip = out_dir / f"{base}_uploads.zip"
    from app.services.instance_archive import create_archive
    excludes = [out_dir, Path(current_app.instance_path) / "logs"]
    if current_app.config.get("ERP_LOG_DIR"):
        excludes.append(Path(current_app.config["ERP_LOG_DIR"]))
    if db_uri.startswith("sqlite:///"):
        from sqlalchemy.engine import make_url
        database = make_url(db_uri).database
        excludes.extend(Path(database + suffix) for suffix in ("", "-wal", "-shm", "-journal"))
    create_archive(uploads_zip, {"uploads": uploads, "instance": current_app.instance_path}, excludes)

    # Empreintes d'intégrité (format compatible « sha256sum ») pour vérifier
    # plus tard qu'une sauvegarde n'est pas corrompue avant de la restaurer.
    sidecar = out_dir / f"{base}.sha256"
    try:
        lignes = [
            f"{_sha256(db_artifact)}  {db_artifact.name}",
            f"{_sha256(uploads_zip)}  {uploads_zip.name}",
        ]
        sidecar.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    except OSError:
        current_app.logger.warning("Empreinte d'intégrité non écrite pour %s", base)

    # Copie des registres (numéros émis, effacements RGPD) : elle suit le lot
    # hors serveur et se FUSIONNE à la restauration, sans jamais rien faire
    # reculer. Son absence ne rend pas le lot inutilisable ; elle est signalée.
    registres = None
    try:
        from app.services.registres_transfert import ecrire_pour_lot
        registres = ecrire_pour_lot(out_dir, base).name
    except Exception:  # noqa: BLE001
        current_app.logger.exception("Copie des registres non jointe au lot %s", base)

    return {
        "base": base,
        "db_fichier": db_artifact.name,
        "uploads_fichier": uploads_zip.name,
        "registres_fichier": registres,
        "horodatage": stamp,
    }


def _fichier_etat() -> Path:
    return dossier_sauvegardes() / "etat-sauvegarde-quotidienne.json"


def enregistrer_etat_sauvegarde(base: str, cree: bool, verification: dict, copies: list[dict]) -> dict:
    """Trace de la sauvegarde quotidienne (service Windows), lue par
    l'administration : lot vérifié ? copies hors serveur réussies ?"""
    import json
    etat = {
        "date": dt.datetime.now().isoformat(timespec="seconds"),
        "base": base, "nouveau_lot": cree,
        "lot_ok": bool(verification.get("ok")),
        "controles": verification.get("controles", []),
        "copies": copies,
        "hors_serveur_configure": bool(destinations_hors_serveur()),
    }
    etat["ok"] = etat["lot_ok"] and all(c.get("ok") for c in copies)
    try:
        _fichier_etat().write_text(json.dumps(etat, ensure_ascii=False, default=str), encoding="utf-8")
    except OSError:
        current_app.logger.warning("État de la sauvegarde quotidienne non écrit.")
    return etat


def lire_etat_sauvegarde() -> dict | None:
    import json
    try:
        return json.loads(_fichier_etat().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def humaniser_taille(octets: int) -> str:
    taille = float(octets)
    for unite in ("o", "Ko", "Mo", "Go", "To"):
        if taille < 1024 or unite == "To":
            return f"{int(taille)} {unite}" if unite == "o" else f"{taille:.1f} {unite}"
        taille /= 1024
    return f"{octets} o"


def lister_sauvegardes() -> list[dict]:
    """Inventaire des sauvegardes existantes, la plus récente d'abord."""
    out_dir = dossier_sauvegardes()
    items: list[dict] = []
    for p in out_dir.iterdir():
        if not p.is_file() or p.suffix.lower() not in (".db", ".sql", ".zip"):
            continue
        st = p.stat()
        items.append(
            {
                "nom": p.name,
                "taille": st.st_size,
                "taille_lisible": humaniser_taille(st.st_size),
                "modifie": dt.datetime.fromtimestamp(st.st_mtime),
                "type": "Pièces jointes" if p.name.endswith("_uploads.zip") else "Base de données",
            }
        )
    items.sort(key=lambda it: it["modifie"], reverse=True)
    return items


# --------------------------------------------------------------------------
# Lots (base + pièces jointes), intégrité, rétention et restauration.
# --------------------------------------------------------------------------
def verifier_integrite(base: str, dossier: Path | None = None):
    """Vérifie une sauvegarde via son empreinte ``.sha256``.

    ``dossier`` permet de contrôler un lot ailleurs que dans ``backups/``
    (destination hors serveur) ; par défaut, le dossier local.

    Retourne True (intègre), False (corrompue / fichier manquant) ou None
    (pas d'empreinte enregistrée — intégrité inconnue)."""
    out_dir = dossier if dossier is not None else dossier_sauvegardes()
    sidecar = out_dir / f"{_safe_name(base)}.sha256"
    if not sidecar.exists():
        return None
    try:
        checked = set()
        for ligne in sidecar.read_text(encoding="utf-8").splitlines():
            ligne = ligne.strip()
            if not ligne:
                continue
            attendu, _, nom = ligne.partition("  ")
            nom = nom.strip()
            if nom not in {f"{base}.sql", f"{base}.db", f"{base}_uploads.zip"} or nom in checked or not re.fullmatch(r"[a-fA-F0-9]{64}", attendu):
                return False
            checked.add(nom)
            cible = out_dir / nom
            if not cible.exists() or _sha256(cible) != attendu.strip():
                return False
    except OSError:
        return False
    return len(checked) == 2 and f"{base}_uploads.zip" in checked


def _lots_du_dossier(dossier: Path, controler: bool = True) -> list[dict]:
    """Regroupe les fichiers d'un dossier en « lots » (base + uploads).

    Tolère un dossier absent ou momentanément illisible (destination réseau
    débranchée) : on retourne alors une liste vide plutôt que de propager
    l'erreur, l'appelant décidant quoi en dire. ``controler=False`` ne recalcule
    pas les empreintes : relire des gigaoctets pour afficher une date ferait
    attendre pour rien.
    """
    out_dir = dossier
    lots: dict[str, dict] = {}
    try:
        entrees = list(out_dir.iterdir())
    except OSError:
        return []
    for p in entrees:
        try:
            if not p.is_file():
                continue
        except OSError:
            continue
        nom = p.name
        if nom.endswith("_uploads.zip"):
            base, role = nom[: -len("_uploads.zip")], "uploads"
        elif p.suffix.lower() in (".db", ".sql"):
            base, role = p.stem, "db"
        else:
            continue
        lot = lots.setdefault(
            base, {"base": base, "db_nom": None, "uploads_nom": None, "taille": 0, "modifie": None}
        )
        if role == "db":
            lot["db_nom"] = nom
        else:
            lot["uploads_nom"] = nom
        try:
            st = p.stat()
        except OSError:
            continue
        lot["taille"] += st.st_size
        m = dt.datetime.fromtimestamp(st.st_mtime)
        if lot["modifie"] is None or m > lot["modifie"]:
            lot["modifie"] = m
    res = list(lots.values())
    for lot in res:
        lot["taille_lisible"] = humaniser_taille(lot["taille"])
        lot["complet"] = bool(lot["db_nom"] and lot["uploads_nom"])
        lot["integre"] = verifier_integrite(lot["base"], out_dir) if controler else None
    res.sort(key=lambda l: l["modifie"] or dt.datetime.min, reverse=True)
    return res


def lister_lots() -> list[dict]:
    """Lots restaurables présents sur le serveur (dossier ``backups/``)."""
    return _lots_du_dossier(dossier_sauvegardes())


def derniere_sauvegarde() -> dt.datetime | None:
    lots = _lots_du_dossier(dossier_sauvegardes(), controler=False)
    return lots[0]["modifie"] if lots else None


def jours_depuis_derniere() -> int | None:
    d = derniere_sauvegarde()
    if d is None:
        return None
    return (dt.datetime.now() - d).days


def _nettoyer_dossier(dossier: Path, max_lots: int) -> int:
    """Conserve les ``max_lots`` lots les plus récents d'un dossier."""
    lots = _lots_du_dossier(dossier)
    if len(lots) <= max_lots:
        return 0
    supprimes = 0
    for lot in lots[max_lots:]:
        for nom in (lot["db_nom"], lot["uploads_nom"], f"{lot['base']}.sha256", f"{lot['base']}_registres.json"):
            if not nom:
                continue
            cible = dossier / nom
            try:
                if cible.exists():
                    cible.unlink()
                    supprimes += 1
            except OSError:
                pass
    return supprimes


def nettoyer_sauvegardes(max_lots: int | None = None) -> int:
    """Conserve les ``max_lots`` lots les plus récents, supprime les plus anciens."""
    if max_lots is None:
        max_lots = conservation_lots()
    return _nettoyer_dossier(dossier_sauvegardes(), max_lots)


def _trouver_psql() -> str | None:
    configure = (
        current_app.config.get("PSQL_PATH") or os.environ.get("PSQL_PATH") or ""
    ).strip()
    if configure and Path(configure).exists():
        return configure
    exe = shutil.which("psql") or shutil.which("psql.exe")
    if exe:
        return exe
    for base in (r"C:\Program Files\PostgreSQL", r"C:\Program Files (x86)\PostgreSQL"):
        racine = Path(base)
        if not racine.exists():
            continue
        for verdir in sorted((d for d in racine.iterdir() if d.is_dir()), reverse=True):
            candidat = verdir / "bin" / "psql.exe"
            if candidat.exists():
                return str(candidat)
    return None


def _restaurer_sqlite(src_db: Path, db_uri: str) -> None:
    from app.extensions import db

    dst = Path(db_uri.replace("sqlite:///", "", 1))
    dst.parent.mkdir(parents=True, exist_ok=True)
    db.session.remove()
    db.engine.dispose()  # libère les connexions avant d'écraser le fichier
    shutil.copy2(src_db, dst)


def _private_pg_connection(db_uri):
    from sqlalchemy.engine import make_url
    url = make_url(_uri_libpq(db_uri))
    env = os.environ.copy()
    if url.password is not None:
        env["PGPASSWORD"] = url.password
    return url._replace(password=None).render_as_string(hide_password=False), env


_CREATE_TABLE = re.compile(r'^CREATE (?:UNLOGGED )?TABLE public\.("?)([A-Za-z0-9_]+)\1 \(', re.M)


def _tables_du_dump(src_sql: Path) -> set[str]:
    with open(src_sql, encoding="utf-8", errors="replace") as fichier:
        return {m.group(2) for m in _CREATE_TABLE.finditer(fichier.read())}


def _sql_tables_plus_recentes(src_sql: Path) -> str:
    """SQL (exécuté par psql, dans la transaction de la restauration) qui
    supprime les tables de la base cible absentes du dump : créées par une
    version plus récente (ex. effacement_rgpd, rapprochement_bulletin sous un
    dump de la PR #59). Le --clean du dump ne les touche pas ; leurs clés
    étrangères empêcheraient de supprimer les tables du dump, et leurs
    données n'appartiennent pas à l'état restauré. Les migrations les
    recréent ensuite. Dump sans table métier reconnue : rien n'est supprimé.

    Les clés étrangères sont retirées d'abord, toutes : une clé ajoutée par
    une version plus récente sur une table que le dump connaît (ex.
    salarie.user_id → user) n'est pas supprimée par le --clean du dump et
    l'empêcherait de supprimer la table visée (« cannot drop constraint
    user_pkey … other objects depend on it »). Sans effet sur le résultat :
    toutes les tables sont ensuite supprimées puis recréées par le dump avec
    ses propres clés, et la transaction unique annule tout en cas d'erreur."""
    try:
        tables = _tables_du_dump(src_sql)
    except OSError:
        return ""
    if not set(TABLES_TEMOINS) <= tables:
        return ""
    liste = ", ".join("'" + nom.replace("'", "''") + "'" for nom in sorted(tables))
    return (
        "DO $restauration$ DECLARE t text; c record; BEGIN\n"
        "  FOR c IN SELECT conrelid::regclass AS tbl, conname FROM pg_constraint "
        "WHERE contype = 'f' AND connamespace = 'public'::regnamespace LOOP\n"
        "    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT IF EXISTS %I', c.tbl, c.conname);\n"
        "  END LOOP;\n"
        "  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
        f"AND tablename <> ALL (ARRAY[{liste}]) LOOP\n"
        "    EXECUTE format('DROP TABLE IF EXISTS public.%I CASCADE', t);\n"
        "  END LOOP;\nEND $restauration$;\n")


def _restaurer_postgres_brut(src_sql: Path, db_uri: str) -> None:
    """psql en une seule transaction : suppression des tables plus récentes que
    le dump, puis le dump. Une erreur annule TOUT (la base reste intacte)."""
    exe = _trouver_psql()
    if not exe:
        raise RuntimeError(
            "La commande psql est introuvable. Ajoutez le dossier « bin » de PostgreSQL "
            "au PATH, ou définissez PSQL_PATH avec le chemin complet vers psql.exe."
        )
    uri, pg_env = _private_pg_connection(db_uri)
    with tempfile.TemporaryDirectory(prefix="mcs-restauration-") as dossier:
        prealable = Path(dossier) / "tables-plus-recentes.sql"
        prealable.write_text(_sql_tables_plus_recentes(src_sql), encoding="utf-8")
        cmd = [exe, "-X", uri, "--single-transaction", "-v", "ON_ERROR_STOP=1",
               "-f", str(prealable), "-f", str(src_sql)]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=pg_env)
    if proc.returncode != 0:
        raise RuntimeError("La restauration PostgreSQL a échoué ; sa transaction a été annulée.")


def _restaurer_postgres(src_sql: Path, db_uri: str) -> None:
    from app.extensions import db

    db.session.remove()
    db.engine.dispose()
    _restaurer_postgres_brut(src_sql, db_uri)


def restaurer_a_blanc(base: str, uri_cible: str) -> dict:
    """Restauration COMPLÈTE d'un lot PostgreSQL dans une base vide jetable
    (jamais la base en service) : rejoue le dump avec psql en une
    transaction, compte les tables témoins, compare la révision du schéma et
    déballe l'archive des documents dans un dossier temporaire. Prouve qu'un
    lot se restaure réellement, pas seulement qu'il a l'air complet
    (demande de la consolidation : test de restauration complète)."""
    import tempfile
    from sqlalchemy import create_engine, text
    base = _safe_name(base)
    dossier = dossier_sauvegardes()
    dump, archive = dossier / f"{base}.sql", dossier / f"{base}_uploads.zip"
    if not dump.exists() or not archive.exists():
        raise RuntimeError("Lot incomplet : base ou documents manquants.")
    exe = _trouver_psql()
    if not exe:
        raise RuntimeError("psql introuvable pour l'essai de restauration.")
    uri, pg_env = _private_pg_connection(uri_cible)
    proc = subprocess.run([exe, "-X", uri, "--single-transaction", "-v", "ON_ERROR_STOP=1", "-q", "-f", str(dump)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=pg_env)
    if proc.returncode != 0:
        raise RuntimeError("Le dump ne se rejoue pas dans une base vide ; lot non restaurable.")
    rapport = {"base": base, "tables": {}}
    moteur = create_engine(uri_cible)
    try:
        with moteur.connect() as connexion:
            for table in TABLES_TEMOINS:
                rapport["tables"][table] = connexion.execute(text(f'SELECT count(*) FROM "{table}"')).scalar()
            rapport["revision"] = connexion.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        moteur.dispose()
    from app.services.instance_archive import stage_archive
    with tempfile.TemporaryDirectory(prefix="mcs-essai-restauration-") as temporaire:
        stage_archive(archive, temporaire)
        rapport["documents"] = sum(len(fichiers) for _d, _s, fichiers in os.walk(temporaire))
    rapport["ok"] = rapport["tables"].get("user", 0) > 0
    return rapport


def _zip_entrees_suspectes(zf: zipfile.ZipFile, dest: Path) -> list[str]:
    """Entrées de l'archive qui tenteraient d'écrire HORS du dossier cible
    (chemin absolu ou traversée « ../ ») — protection contre le zip-slip."""
    dest = dest.resolve()
    suspectes = []
    for info in zf.infolist():
        nom = info.filename
        chemin = Path(nom)
        if chemin.is_absolute() or (len(nom) > 1 and nom[1] == ":"):
            suspectes.append(nom)
            continue
        cible = (dest / chemin).resolve()
        try:
            cible.relative_to(dest)
        except ValueError:
            suspectes.append(nom)
    return suspectes


def extraire_zip_securisee(zip_file: Path, dest: Path) -> int:
    """Extrait une archive en refusant toute entrée qui sortirait du dossier
    cible. Retourne le nombre de fichiers extraits.

    Remplace ``ZipFile.extractall`` pour la restauration : une archive
    fabriquée avec des chemins « ../ » ne doit jamais pouvoir écraser un
    fichier du serveur (config, code, base…).
    """
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    extraits = 0
    with zipfile.ZipFile(zip_file, "r") as zf:
        from app.services.instance_archive import validate_members
        validate_members(zf)
        suspectes = _zip_entrees_suspectes(zf, dest)
        if suspectes:
            exemples = ", ".join(suspectes[:3])
            raise RuntimeError(
                "Archive refusée : elle contient des chemins qui sortiraient du "
                f"dossier de destination ({exemples}). Restauration annulée."
            )
        for info in zf.infolist():
            cible = (dest / Path(info.filename)).resolve()
            if info.is_dir():
                cible.mkdir(parents=True, exist_ok=True)
                continue
            cible.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, cible.open("wb") as out:
                shutil.copyfileobj(src, out)
            extraits += 1
    return extraits


def _restaurer_uploads(zip_file: Path, upload_dir: Path) -> None:
    from app.services.instance_archive import stage_archive, install_staged, remap_paths
    from app.extensions import db
    roots = {"uploads": upload_dir, "instance": current_app.instance_path}
    with tempfile.TemporaryDirectory(prefix="mcs-restore-") as temporary:
        manifest = stage_archive(zip_file, temporary)
        install_staged(temporary, roots)
        if manifest:
            with db.engine.begin() as connection:
                remap_paths(connection, manifest["roots"], roots)


# --------------------------------------------------------------------------
# Remise en service après restauration (consolidation après la PR #60)
#
# Une sauvegarde peut être plus ancienne que l'application : sa base revient
# à un schéma antérieur. Elle n'est remise en service qu'après les
# migrations. Pendant toute l'opération, une marque sur disque (dossier des
# sauvegardes, jamais restauré) met l'application en maintenance ; elle
# survit à un arrêt brutal. En cas d'échec, l'état d'avant la restauration
# est remis depuis la sauvegarde de sécurité ; si même cela échoue, la
# maintenance reste et indique la marche à suivre.
# --------------------------------------------------------------------------

def _fichier_restauration() -> Path:
    return dossier_sauvegardes() / "restauration-en-cours.json"


def restauration_inachevee() -> dict | None:
    """État d'une restauration non terminée ({etat, lot, securite, …}) ou None."""
    import json
    try:
        return json.loads(_fichier_restauration().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        # Marque illisible : on reste prudent, maintenance.
        return {"etat": "inconnu", "lot": None, "securite": None}


def _marquer_restauration(etat: dict) -> None:
    import json
    chemin = _fichier_restauration()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_name(chemin.name + ".part")
    provisoire.write_text(json.dumps({**etat, "date": dt.datetime.now().isoformat(timespec="seconds")},
                                     ensure_ascii=False), encoding="utf-8")
    provisoire.replace(chemin)


def _lever_la_maintenance() -> None:
    _fichier_restauration().unlink(missing_ok=True)


def _mettre_le_schema_a_jour() -> None:
    """Migrations jusqu'à la dernière version, puis les initialisations du
    démarrage (droits, secteurs). Vérifie que la base est bien à la tête."""
    from alembic.script import ScriptDirectory
    from flask_migrate import upgrade
    from sqlalchemy import text
    from app.extensions import db
    db.session.remove()
    db.engine.dispose()
    upgrade()
    tete = ScriptDirectory.from_config(current_app.extensions["migrate"].migrate.get_config()).get_current_head()
    with db.engine.connect() as connexion:
        version = connexion.execute(text("SELECT version_num FROM alembic_version")).scalar()
    if version != tete:
        raise RuntimeError(f"schéma à la révision {version}, attendue {tete}")
    from app.rbac import bootstrap_rbac
    from app.secteurs import bootstrap_secteurs_from_config
    bootstrap_rbac()
    bootstrap_secteurs_from_config()
    db.session.remove()


def _remplacer_base_et_fichiers(db_file: Path, uploads_file: Path) -> None:
    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "") or ""
    upload_cfg = current_app.config.get("APP_UPLOAD_DIR")
    if db_uri.startswith("sqlite:///") and db_file.suffix.lower() == ".db":
        _restaurer_sqlite(db_file, db_uri)
    elif db_uri.startswith("postgresql") and db_file.suffix.lower() == ".sql":
        _restaurer_postgres(db_file, db_uri)
    else:
        raise RuntimeError("Type de base courant incompatible avec le fichier de sauvegarde sélectionné.")
    if upload_cfg:
        _restaurer_uploads(uploads_file, Path(upload_cfg))


def _fichiers_de_base(base: str, dossier: Path) -> tuple[Path | None, Path]:
    for ext in (".sql", ".db"):
        cand = dossier / f"{base}{ext}"
        if cand.exists():
            return cand, dossier / f"{base}_uploads.zip"
    return None, dossier / f"{base}_uploads.zip"


def _revenir_a_la_securite(base: str, securite: str | None, cause: str) -> None:
    """Remet l'état d'avant la restauration (sauvegarde de sécurité, au
    schéma courant). Lève TOUJOURS RuntimeError : la restauration demandée
    n'a pas abouti. Maintenance levée seulement si le retour a réussi."""
    if not securite:
        _marquer_restauration({"etat": "echec", "lot": base, "securite": None, "erreur": cause})
        raise RuntimeError(f"La restauration de « {base} » a échoué ({cause}) et aucune sauvegarde de sécurité "
                           "n'est disponible. L'application reste en maintenance.")
    _marquer_restauration({"etat": "retour_en_cours", "lot": base, "securite": securite, "erreur": cause})
    try:
        db_file, uploads_file = _fichiers_de_base(securite, dossier_sauvegardes())
        if db_file is None:
            raise RuntimeError("sauvegarde de sécurité introuvable")
        _remplacer_base_et_fichiers(db_file, uploads_file)
        _mettre_le_schema_a_jour()
    except Exception as exc2:  # noqa: BLE001
        current_app.logger.exception("Restauration : retour à l'état précédent impossible")
        _marquer_restauration({"etat": "echec", "lot": base, "securite": securite,
                               "erreur": f"{cause} ; retour : {exc2}"})
        raise RuntimeError(
            f"La restauration de « {base} » a échoué ({cause}), et l'état d'avant la restauration n'a pas pu "
            f"être remis en place ({exc2}). L'application reste en maintenance : restaurez la sauvegarde de "
            f"sécurité « {securite} » depuis Administration → Sauvegardes (seule page accessible), ou faites "
            "appel à la DSI avec le journal de l'application.") from exc2
    _lever_la_maintenance()
    raise RuntimeError(
        f"La restauration de « {base} » a échoué ({cause}). L'état d'avant la restauration a été remis en "
        f"place depuis la sauvegarde de sécurité « {securite} » : rien n'a changé.")


def remettre_en_service(base: str, securite: str | None) -> None:
    """Base et fichiers du lot en place : schéma mis à jour ; sinon retour à
    la sauvegarde de sécurité (RuntimeError, message pour l'écran)."""
    try:
        _mettre_le_schema_a_jour()
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("Restauration : mise à jour du schéma impossible")
        _revenir_a_la_securite(base, securite, f"base non mise à jour : {exc}")


def restaurer_lot(base: str) -> dict:
    """Restaure une sauvegarde (base + pièces jointes).

    - Vérifie l'intégrité (refuse si corrompue).
    - Crée d'ABORD une sauvegarde de sécurité de l'état courant.
    - Remplace ensuite la base et les pièces jointes.
    Lève ``RuntimeError`` avec un message lisible en cas de problème.
    """
    base = _safe_name(base)
    out_dir = dossier_sauvegardes()

    db_file = None
    for ext in (".sql", ".db"):
        cand = out_dir / f"{base}{ext}"
        if cand.exists():
            db_file = cand
            break
    uploads_file = out_dir / f"{base}_uploads.zip"
    if db_file is None or not uploads_file.exists():
        raise RuntimeError("Sauvegarde introuvable ou incomplète (base + pièces jointes requises).")

    if verifier_integrite(base) is False:
        raise RuntimeError("Contrôle d'intégrité échoué : la sauvegarde semble corrompue. Restauration annulée.")
    # Lot incomplet ou tronqué (sauvegarde interrompue, pg_dump coupé) : jamais
    # restauré (audit 6.5). La vérification profonde regarde le marqueur de
    # fin du dump et la lisibilité de l'archive, même sans fichier d'empreintes.
    verification = verifier_lot(base)
    if not verification["ok"]:
        motifs = "; ".join(f"{c['nom']} : {c['detail']}" for c in verification["controles"] if c["ok"] is False)
        raise RuntimeError(f"Sauvegarde non restaurable : restauration refusée ({motifs}).")

    # L'archive est entièrement validée avant le moindre changement de base.
    from app.services.instance_archive import stage_archive
    with tempfile.TemporaryDirectory(prefix="mcs-validate-") as temporary:
        stage_archive(uploads_file, temporary)

    # Effacements RGPD validés mais pas encore recopiés hors base : la base
    # courante est leur seule trace, la restauration l'écraserait. On recopie
    # d'abord ; si c'est impossible, on ne restaure pas.
    from app.services.registre_effacements import exporter_en_attente
    from app.services.registre_externe import RegistreErreur
    try:
        exporter_en_attente()
    except RegistreErreur as exc:
        raise RuntimeError(
            "Des effacements RGPD récents n'ont pas encore pu être recopiés dans le registre de "
            f"l'installation ({exc}). Restauration refusée : elle les ferait oublier. Vérifiez les "
            "droits du dossier des données, puis réessayez.") from exc

    # Filet de sécurité : on sauvegarde l'état courant AVANT d'écraser.
    try:
        securite = creer_sauvegarde()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Sauvegarde de sécurité préalable impossible — restauration annulée ({exc}).")

    # Maintenance pendant toute la remise en service (marque sur disque).
    _marquer_restauration({"etat": "en_cours", "lot": base, "securite": securite.get("base")})
    try:
        _remplacer_base_et_fichiers(db_file, uploads_file)
    except Exception as exc:  # noqa: BLE001
        # Remplacement interrompu (base ou pièces jointes) : état incertain,
        # retour complet à la sauvegarde de sécurité.
        current_app.logger.exception("Restauration : remplacement interrompu")
        _revenir_a_la_securite(base, securite.get("base"), str(exc))
    # Une sauvegarde plus ancienne que l'application revient à son schéma :
    # migrations AVANT tout traitement qui utilise les tables récentes.
    remettre_en_service(base, securite.get("base"))
    _lever_la_maintenance()

    # Une sauvegarde antérieure à une anonymisation ou à une suppression ne
    # fait pas revenir la personne en silence (mineur RGPD de l'audit).
    from app.extensions import db
    db.session.remove()
    reanonymises, erreur_rgpd, registres = [], None, None
    copie = out_dir / f"{base}_registres.json"
    if copie.exists():
        # Fusion (jamais d'écrasement) : utile surtout sur une machine neuve,
        # sans effet sur des registres plus récents.
        try:
            from app.services.registres_transfert import fusionner, lire as lire_registres
            registres = fusionner(lire_registres(copie))
        except Exception as exc:  # noqa: BLE001 — la restauration elle-même a réussi
            db.session.rollback()
            registres = {"erreur": str(exc)}
            current_app.logger.exception("Restauration : copie des registres du lot non fusionnée")
    try:
        from app.services.registre_effacements import reappliquer
        reanonymises = reappliquer()
    except Exception as exc:  # noqa: BLE001 — la restauration elle-même a réussi
        db.session.rollback()
        erreur_rgpd = str(exc)
        current_app.logger.exception("Restauration : anonymisations à réappliquer à la main")
    if registres and registres.get("reappliques"):
        reanonymises = sorted(set(reanonymises) | set(registres["reappliques"]))
    return {"base": base, "securite": securite.get("base"),
            "reanonymises": reanonymises, "erreur_rgpd": erreur_rgpd, "registres": registres}


# --------------------------------------------------------------------------
# Vérification à blanc : « cette sauvegarde est-elle vraiment restaurable ? »
# --------------------------------------------------------------------------

#: Tables dont la présence (et le comptage) atteste qu'une sauvegarde
#: contient bien les données métier, pas seulement un schéma vide.
TABLES_TEMOINS = ("user", "participant", "atelier_activite", "session_activite", "subvention")


def _verifier_zip_uploads(zip_path: Path) -> tuple[bool, str]:
    """L'archive des pièces jointes est-elle lisible et sans chemin piégé ?"""
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            corrompu = zf.testzip()
            if corrompu is not None:
                return False, f"archive corrompue (fichier illisible : {corrompu})"
            suspectes = _zip_entrees_suspectes(zf, zip_path.parent / "_extraction")
            if suspectes:
                return False, f"chemins suspects dans l'archive ({suspectes[0]}…)"
            return True, f"{len(zf.infolist())} entrée(s) lisibles"
    except zipfile.BadZipFile:
        return False, "fichier illisible (pas une archive zip valide)"
    except OSError as exc:
        return False, f"lecture impossible ({exc})"


def _verifier_db_sqlite(db_path: Path) -> tuple[bool, str]:
    """Restauration à blanc d'un fichier SQLite : copie temporaire, contrôle
    d'intégrité interne, présence et comptage des tables témoins."""
    import sqlite3
    import tempfile

    with tempfile.TemporaryDirectory(prefix="verif_sauvegarde_") as tmp:
        copie = Path(tmp) / db_path.name
        shutil.copy2(db_path, copie)
        try:
            conn = sqlite3.connect(f"file:{copie}?mode=ro", uri=True)
        except sqlite3.Error as exc:
            return False, f"ouverture impossible ({exc})"
        try:
            resultat = conn.execute("PRAGMA integrity_check").fetchone()
            if not resultat or resultat[0] != "ok":
                return False, f"contrôle d'intégrité SQLite échoué ({resultat and resultat[0]})"
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "alembic_version" not in tables:
                return False, "table alembic_version absente : ce n'est pas une base de l'application"
            manquantes = [t for t in TABLES_TEMOINS if t not in tables]
            if manquantes:
                return False, f"tables métier absentes : {', '.join(manquantes)}"
            comptes = []
            for t in TABLES_TEMOINS:
                n = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                comptes.append(f"{t}={n}")
            return True, "base ouvrable, intègre — " + ", ".join(comptes)
        except sqlite3.Error as exc:
            return False, f"lecture impossible ({exc})"
        finally:
            conn.close()


def _verifier_db_dump_postgres(sql_path: Path) -> tuple[bool, str]:
    """Contrôle structurel d'un dump pg_dump (sans base de test, on vérifie
    que le fichier est un vrai dump complet contenant les tables témoins)."""
    try:
        contenu = sql_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return False, f"lecture impossible ({exc})"
    if len(contenu.strip()) < 200:
        return False, "dump quasiment vide"
    if "PostgreSQL database dump" not in contenu:
        return False, "en-tête pg_dump absent : ce n'est pas un dump PostgreSQL"
    manquantes = [
        t for t in TABLES_TEMOINS
        if f"CREATE TABLE public.{t} " not in contenu
        and f'CREATE TABLE public."{t}" ' not in contenu
    ]
    if manquantes:
        return False, f"tables métier absentes du dump : {', '.join(manquantes)}"
    if "PostgreSQL database dump complete" not in contenu:
        return False, "dump tronqué (marqueur de fin absent) : sauvegarde interrompue ?"
    nb_copy = contenu.count("\nCOPY ")
    return True, f"dump complet, {nb_copy} table(s) avec données"


def verifier_lot(base: str) -> dict:
    """Vérifie en profondeur qu'un lot de sauvegarde est restaurable.

    Contrôles : lot complet, empreintes sha256, archive des pièces jointes
    lisible et saine, base restaurable (restauration à blanc pour SQLite,
    contrôle structurel du dump pour PostgreSQL).

    Retourne {"ok": bool, "controles": [{"nom", "ok", "detail"}]}.
    Ne modifie JAMAIS la base courante ni les fichiers du lot.
    """
    base = _safe_name(base)
    out_dir = dossier_sauvegardes()
    controles: list[dict] = []

    def ajouter(nom: str, ok, detail: str) -> None:
        controles.append({"nom": nom, "ok": ok, "detail": detail})

    db_file = None
    for ext in (".sql", ".db"):
        cand = out_dir / f"{base}{ext}"
        if cand.exists():
            db_file = cand
            break
    uploads_file = out_dir / f"{base}_uploads.zip"

    ajouter("Lot complet", bool(db_file) and uploads_file.exists(),
            "base + pièces jointes présentes" if db_file and uploads_file.exists()
            else "fichier de base ou archive des pièces jointes manquant")

    integrite = verifier_integrite(base)
    if integrite is None:
        ajouter("Empreintes sha256", None, "aucune empreinte enregistrée (sauvegarde ancienne)")
    else:
        ajouter("Empreintes sha256", integrite,
                "fichiers identiques aux empreintes" if integrite else "les fichiers ne correspondent plus aux empreintes")

    if uploads_file.exists():
        ok, detail = _verifier_zip_uploads(uploads_file)
        ajouter("Pièces jointes", ok, detail)

    if db_file is not None:
        if db_file.suffix.lower() == ".db":
            ok, detail = _verifier_db_sqlite(db_file)
        else:
            ok, detail = _verifier_db_dump_postgres(db_file)
        ajouter("Base de données", ok, detail)

    registres = out_dir / f"{base}_registres.json"
    if registres.exists():
        from app.services.registres_transfert import lire as lire_registres
        from app.services.registre_externe import RegistreEndommage
        try:
            copie = lire_registres(registres)
            ajouter("Copie des registres", True, f"{len(copie['numeros'])} série(s) de numéros, "
                                                  f"{len(copie['effacements'])} effacement(s)")
        except RegistreEndommage as exc:
            # Le lot reste restaurable ; les registres de l'installation ne
            # reculent jamais, seule la copie jointe est inutilisable.
            ajouter("Copie des registres", None, f"illisible, ignorée à la restauration ({exc})")
    else:
        ajouter("Copie des registres", None, "absente (lot créé par une version précédente)")

    tout_ok = all(c["ok"] is not False for c in controles) and bool(db_file) and uploads_file.exists()
    return {"base": base, "ok": tout_ok, "controles": controles}


# --------------------------------------------------------------------------
# Copies hors serveur.
#
# Une sauvegarde stockée sur le serveur qu'elle protège n'est pas une
# sauvegarde : panne de disque, vol, rançongiciel ou réinstallation emportent
# l'application ET ses sauvegardes d'un seul coup. Les fonctions ci-dessous
# recopient chaque lot vers une ou plusieurs destinations externes (disque
# amovible, partage réseau, dossier synchronisé vers un cloud) en
# **revérifiant les empreintes après copie** : une copie tronquée par un
# disque plein ou un réseau coupé est détectée ici, pas le jour de la panne.
# --------------------------------------------------------------------------
SUFFIXE_COPIE_EN_COURS = ".part"


def _reglages():
    """La ligne de réglages, ou None (base pas encore migrée ou vide)."""
    try:
        from app.models import InstanceSettings
        return InstanceSettings.query.first()
    except Exception:  # noqa: BLE001 — base pas encore migrée
        from app.extensions import db
        db.session.rollback()
        return None


def _entier_regle(colonne: str, cle_config: str, defaut: int) -> int:
    """Réglage de l'administration, sinon configuration, sinon défaut (> 0)."""
    for valeur in (getattr(_reglages(), colonne, None), current_app.config.get(cle_config)):
        try:
            if valeur is not None and int(valeur) > 0:
                return int(valeur)
        except (TypeError, ValueError):
            continue
    return defaut


def conservation_lots() -> int:
    """Nombre de sauvegardes gardées sur le serveur."""
    return _entier_regle("sauvegarde_conservation_lots", "BACKUP_RETENTION_LOTS", 30)


def conservation_lots_hors_serveur() -> int:
    return _entier_regle("sauvegarde_conservation_lots", "BACKUP_OFFSITE_RETENTION_LOTS", conservation_lots())


def seuil_alerte_jours() -> int:
    """Au-delà de ce nombre de jours sans sauvegarde, l'application alerte."""
    return _entier_regle("sauvegarde_alerte_jours", "BACKUP_ALERT_DAYS", 2)


def seuil_alerte_hors_serveur() -> int:
    return _entier_regle("sauvegarde_alerte_jours", "BACKUP_OFFSITE_ALERT_DAYS", seuil_alerte_jours())


def reglage_hors_serveur() -> str:
    """Destinations saisies dans Administration > Sauvegardes (prioritaires
    sur BACKUP_OFFSITE_DIRS, que l'installation Windows n'a pas)."""
    ligne = _reglages()
    return (getattr(ligne, "sauvegarde_hors_serveur", None) or "") if ligne else ""


def tester_destination(dest: Path) -> dict:
    """Écrit, relit et efface un petit fichier dans la destination, SOUS LE
    COMPTE qui fait tourner l'application (celui de la sauvegarde
    quotidienne, NT SERVICE\\MonCentreSocial sous Windows). Un partage
    accessible à l'administrateur mais pas au service est ainsi détecté."""
    import getpass
    import secrets
    compte = ""
    try:
        compte = getpass.getuser()
    except Exception:  # noqa: BLE001
        pass
    try:
        _preparer_destination(dest)
        essai = dest / f".essai-ecriture-{secrets.token_hex(4)}.tmp"
        contenu = secrets.token_hex(16)
        essai.write_text(contenu, encoding="ascii")
        relu = essai.read_text(encoding="ascii")
        essai.unlink()
        if relu != contenu:
            raise RuntimeError("le fichier relu ne correspond pas à celui écrit")
        return {"destination": str(dest), "ok": True, "compte": compte, "detail": "écriture, relecture et effacement réussis"}
    except Exception as exc:  # noqa: BLE001
        return {"destination": str(dest), "ok": False, "compte": compte, "detail": str(exc)}


def destinations_support() -> list[Path]:
    """Copies en clair sur un autre support du centre (disque externe, NAS),
    dans l'ordre (réglage de l'administration, sinon ``BACKUP_OFFSITE_DIRS``).

    Séparateur : point-virgule ou saut de ligne — jamais la virgule ni le
    deux-points, qui apparaissent dans les chemins Windows (``D:\\...``).
    """
    brut = (reglage_hors_serveur() or current_app.config.get("BACKUP_OFFSITE_DIRS") or "").strip()
    if not brut:
        return []
    chemins: list[Path] = []
    for morceau in brut.replace("\n", ";").split(";"):
        morceau = morceau.strip().strip('"')
        if morceau:
            chemins.append(Path(morceau))
    return chemins


def destination_cloud() -> Path | None:
    """Dossier synchronisé vers un cloud : les copies y partent chiffrées."""
    chemin = (getattr(_reglages(), "sauvegarde_cloud", None) or "").strip().strip('"')
    return Path(chemin) if chemin else None


def destinations_hors_serveur() -> list[Path]:
    """Toutes les destinations des copies : autres supports, puis le cloud."""
    chemins = destinations_support()
    cloud = destination_cloud()
    if cloud is not None and cloud not in chemins:
        chemins.append(cloud)
    return chemins


#: Noms qui trahissent un dossier synchronisé vers un cloud : une copie en
#: clair y partirait chez l'hébergeur, contre la décision du centre.
_INDICES_CLOUD = ("onedrive", "google drive", "googledrive", "mon drive", "my drive", "nextcloud",
                  "owncloud", "dropbox", "icloud", "pcloud", "kdrive", "seafile", "sync.com")


def ressemble_cloud(chemin: Path | str) -> bool:
    return any(indice in str(chemin).lower() for indice in _INDICES_CLOUD)


def _peripherique(chemin: Path) -> int | None:
    """Numéro du disque (volume) qui porte ce chemin, ou None s'il est injoignable."""
    for candidat in (chemin, *chemin.parents):
        try:
            return os.stat(candidat).st_dev
        except OSError:
            continue
    return None


def meme_disque_que_le_serveur(chemin: Path) -> bool:
    """Le dossier est-il sur le disque des sauvegardes ? Ce n'est alors pas un autre support."""
    ici, la = _peripherique(dossier_sauvegardes()), _peripherique(Path(chemin))
    return ici is not None and ici == la


def _fichiers_du_lot(base: str, dossier: Path) -> list[Path]:
    """Fichiers présents composant un lot : base, pièces jointes, empreinte."""
    base = _safe_name(base)
    candidats = [
        dossier / f"{base}.sql",
        dossier / f"{base}.db",
        dossier / f"{base}_uploads.zip",
        dossier / f"{base}.sha256",
        dossier / f"{base}_registres.json",
    ]
    return [c for c in candidats if c.exists()]


def _preparer_destination(dest: Path) -> None:
    """Crée la destination si son parent existe déjà.

    On ne crée volontairement PAS l'arborescence complète : si le parent est
    absent, c'est en général que le disque externe est débranché ou le partage
    réseau non monté. Mieux vaut échouer bruyamment que fabriquer un dossier
    local qui ressemble à une sauvegarde hors serveur sans en être une.
    """
    if dest.is_dir():
        return
    if dest.exists():
        raise RuntimeError(f"{dest} existe mais n'est pas un dossier")
    if not dest.parent.exists():
        raise RuntimeError(
            f"destination injoignable : le dossier parent {dest.parent} est absent "
            "(disque débranché, partage non monté ?)"
        )
    dest.mkdir()


def _copier_fichier_verifie(src: Path, dest_dir: Path) -> None:
    """Copie un fichier et vérifie son empreinte à l'arrivée.

    La copie transite par un fichier ``.part`` renommé en dernier : une copie
    interrompue ne laisse jamais un lot d'apparence complète à la destination.
    """
    empreinte_source = _sha256(src)
    provisoire = dest_dir / (src.name + SUFFIXE_COPIE_EN_COURS)
    try:
        shutil.copy2(src, provisoire)
        if _sha256(provisoire) != empreinte_source:
            raise RuntimeError(
                f"{src.name} : copie altérée à l'arrivée (disque plein ? lien coupé ?)"
            )
        provisoire.replace(dest_dir / src.name)
    except Exception:
        try:
            provisoire.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def copier_lot_hors_serveur(
    base: str | None = None, destinations: list[Path] | None = None
) -> list[dict]:
    """Recopie un lot vers chaque destination hors serveur configurée.

    ``base`` vaut par défaut le lot complet le plus récent. Une destination en
    échec n'interrompt jamais les autres : le rapport dit ce qui a marché.

    Retourne une liste de dicts ``{destination, ok, detail, fichiers, purges}``
    — vide si aucune destination n'est configurée.
    """
    cibles = destinations if destinations is not None else destinations_hors_serveur()
    if not cibles:
        return []

    source = dossier_sauvegardes()
    if base is None:
        complets = [lot for lot in _lots_du_dossier(source) if lot["complet"]]
        if not complets:
            raise RuntimeError("aucun lot complet à copier hors serveur")
        base = complets[0]["base"]
    base = _safe_name(base)

    fichiers = _fichiers_du_lot(base, source)
    if not fichiers:
        raise RuntimeError(f"lot introuvable dans {source} : {base}")

    max_lots = conservation_lots_hors_serveur()
    cloud = destination_cloud()

    rapports: list[dict] = []
    for dest in cibles:
        if cloud is not None and dest == cloud:
            rapports.append(_copier_lot_chiffre(base, fichiers, dest, max_lots))
            continue
        rapport = {
            "destination": str(dest),
            "ok": False,
            "detail": "",
            "fichiers": 0,
            "purges": 0,
        }
        try:
            _preparer_destination(dest)
            for f in fichiers:
                _copier_fichier_verifie(f, dest)
                rapport["fichiers"] += 1
            # Contrôle final : le lot arrivé doit valider sa propre empreinte.
            if verifier_integrite(base, dest) is False:
                raise RuntimeError("le lot copié ne correspond pas à ses empreintes")
            rapport["purges"] = _nettoyer_dossier(dest, max_lots)
            rapport["ok"] = True
            rapport["detail"] = f"{rapport['fichiers']} fichier(s) copié(s) et vérifié(s)"
        except Exception as exc:  # une destination fautive n'en condamne pas d'autres
            rapport["detail"] = str(exc)
            current_app.logger.error(
                "Copie hors serveur échouée vers %s (lot %s) : %s", dest, base, exc
            )
        rapports.append(rapport)

    if all(r["ok"] for r in rapports):
        current_app.logger.info(
            "Lot %s copié hors serveur vers %s destination(s)", base, len(rapports)
        )
    return rapports


def etat_hors_serveur(controler: bool = True) -> dict:
    """État des copies hors serveur, pour la page d'administration et les alertes.

    Retourne ``{configure, seuil_alerte, alerte, destinations: [...]}``. Une
    destination est en alerte si elle est injoignable, vide, sans lot complet,
    ou si son lot le plus récent dépasse le seuil d'ancienneté.
    """
    seuil = seuil_alerte_hors_serveur()
    cloud = destination_cloud()

    cibles = destinations_hors_serveur()
    etat = {
        "configure": bool(cibles),
        "seuil_alerte": seuil,
        "destinations": [],
        # Aucune destination configurée = les sauvegardes ne quittent pas le
        # serveur : c'est l'alerte la plus grave, pas une absence d'alerte.
        "alerte": not cibles,
    }

    maintenant = dt.datetime.now()
    for dest in cibles:
        info = {
            "chemin": str(dest),
            "joignable": False,
            "nb_lots": 0,
            "dernier_lot": None,
            "modifie": None,
            "jours_depuis": None,
            "integre": None,
            "alerte": True,
            "detail": "",
            "chiffre": cloud is not None and dest == cloud,
            "meme_disque": False,
        }
        try:
            joignable = dest.is_dir()
        except OSError:
            joignable = False
        if not joignable:
            info["detail"] = "destination injoignable (disque débranché, partage non monté ?)"
            etat["destinations"].append(info)
            etat["alerte"] = True
            continue

        info["joignable"] = True
        info["meme_disque"] = meme_disque_que_le_serveur(dest)
        if info["chiffre"]:
            lots = [lot for lot in _lots_chiffres_du_dossier(dest) if lot["complet"]]
            if lots and controler:
                lots[0]["integre"] = verifier_lot_chiffre(lots[0]["base"], dest)
        else:
            lots = [lot for lot in _lots_du_dossier(dest, controler) if lot["complet"]]
        info["nb_lots"] = len(lots)
        if not lots:
            info["detail"] = "aucun lot complet à cette destination"
            etat["destinations"].append(info)
            etat["alerte"] = True
            continue

        dernier = lots[0]
        jours = (maintenant - dernier["modifie"]).days if dernier["modifie"] else None
        info.update(
            dernier_lot=dernier["base"],
            modifie=dernier["modifie"],
            jours_depuis=jours,
            integre=dernier["integre"],
            nb_lots=len(lots),
        )
        if jours is not None and jours > seuil:
            info["detail"] = f"copie la plus récente vieille de {jours} jour(s)"
        elif dernier["integre"] is False:
            info["detail"] = "la copie la plus récente ne correspond plus à ses empreintes"
        else:
            info["alerte"] = False
            info["detail"] = f"{len(lots)} lot(s) — copie à jour"
        if info["alerte"]:
            etat["alerte"] = True
        etat["destinations"].append(info)

    return etat


# --------------------------------------------------------------------------
# Copie cloud chiffrée (règle 3-2-1 : une copie hors du centre).
#
# Décision du centre : les fiches des habitants ne partent jamais en clair
# chez un hébergeur. Chaque fichier du lot est chiffré avec la clé publique
# (app/services/chiffrement_sauvegarde.py) : la sauvegarde de la nuit se fait
# sans personne, la phrase secrète ne sert qu'à rouvrir. Un lot chiffré a sa
# propre liste d'empreintes (« <lot>.chiffre.sha256 », écrite en dernier) :
# son intégrité se contrôle sans la phrase secrète.
# --------------------------------------------------------------------------
SUFFIXE_EMPREINTES_CHIFFREES = ".chiffre.sha256"


class PhraseNonDefinie(RuntimeError):
    """Copie cloud demandée sans phrase secrète : rien ne part en clair."""


class DejaSurLeServeur(ValueError):
    """Le lot à rapatrier est déjà sur le serveur : le restaurer directement."""


def trousseau():
    """Clés de chiffrement des copies cloud, ou None si la phrase n'est pas définie."""
    import base64

    from app.services.chiffrement_sauvegarde import Trousseau

    reglages = _reglages()
    publique = getattr(reglages, "sauvegarde_cle_publique", None)
    protegee = getattr(reglages, "sauvegarde_cle_privee", None)
    if not publique or not protegee:
        return None
    return Trousseau(base64.b64decode(publique), base64.b64decode(protegee))


def definir_phrase_secrete(phrase: str) -> None:
    """Nouvelles clés protégées par ``phrase`` (la phrase n'est pas gardée). Ne valide pas.

    Les copies déjà chiffrées restent lisibles avec l'ancienne phrase seulement.
    """
    import base64

    from app.extensions import db
    from app.models import InstanceSettings
    from app.services.chiffrement_sauvegarde import creer_trousseau

    cles = creer_trousseau(phrase)
    reglages = _reglages()
    if reglages is None:
        reglages = InstanceSettings()
        db.session.add(reglages)
    reglages.sauvegarde_cle_publique = base64.b64encode(cles.cle_publique).decode("ascii")
    reglages.sauvegarde_cle_privee = base64.b64encode(cles.cle_privee_protegee).decode("ascii")


def phrase_secrete_correcte(phrase: str) -> bool:
    from app.services.chiffrement_sauvegarde import phrase_correcte

    cles = trousseau()
    return cles is not None and phrase_correcte(phrase, cles.cle_privee_protegee)


def _copier_lot_chiffre(base: str, fichiers: list[Path], dest: Path, max_lots: int) -> dict:
    from app.services.chiffrement_sauvegarde import EXTENSION, chiffrer_fichier

    rapport = {"destination": str(dest), "ok": False, "detail": "", "fichiers": 0, "purges": 0, "chiffre": True}
    try:
        cles = trousseau()
        if cles is None:
            raise PhraseNonDefinie("phrase secrète non définie : rien n'est copié vers le cloud, "
                                   "les données des habitants n'y partent jamais en clair")
        _preparer_destination(dest)
        empreintes = []
        for f in fichiers:
            nom = f.name + EXTENSION
            provisoire = dest / (nom + SUFFIXE_COPIE_EN_COURS)
            try:
                empreinte = chiffrer_fichier(f, provisoire, cles)
                if _sha256(provisoire) != empreinte:
                    raise RuntimeError(f"{nom} : copie altérée à l'arrivée (disque plein ? lien coupé ?)")
                provisoire.replace(dest / nom)
            except Exception:
                provisoire.unlink(missing_ok=True)
                raise
            empreintes.append(f"{empreinte}  {nom}")
            rapport["fichiers"] += 1
        # Écrite en dernier : sans elle, le lot n'est pas considéré complet.
        liste = dest / f"{base}{SUFFIXE_EMPREINTES_CHIFFREES}"
        provisoire = dest / (liste.name + SUFFIXE_COPIE_EN_COURS)
        provisoire.write_text("\n".join(empreintes) + "\n", encoding="utf-8")
        provisoire.replace(liste)
        if not verifier_lot_chiffre(base, dest):
            raise RuntimeError("le lot chiffré ne correspond pas à ses empreintes")
        rapport["purges"] = _nettoyer_lots_chiffres(dest, max_lots)
        rapport["ok"] = True
        rapport["detail"] = f"{rapport['fichiers']} fichier(s) chiffré(s), copié(s) et vérifié(s)"
    except Exception as exc:  # une destination fautive n'en condamne pas d'autres
        rapport["detail"] = str(exc)
        current_app.logger.error("Copie cloud chiffrée échouée vers %s (lot %s) : %s", dest, base, exc)
    return rapport


def _empreintes_chiffrees(base: str, dossier: Path) -> dict[str, str]:
    from app.services.chiffrement_sauvegarde import EXTENSION

    liste = dossier / f"{_safe_name(base)}{SUFFIXE_EMPREINTES_CHIFFREES}"
    attendues = {}
    for ligne in liste.read_text(encoding="utf-8").splitlines():
        attendu, _, nom = ligne.strip().partition("  ")
        nom = nom.strip()
        if not ligne.strip():
            continue
        if (not re.fullmatch(r"[a-fA-F0-9]{64}", attendu) or not nom.startswith(base) or not nom.endswith(EXTENSION)
                or "/" in nom or "\\" in nom):
            raise ValueError(f"liste d'empreintes illisible : {liste.name}")
        attendues[nom] = attendu
    return attendues


def verifier_lot_chiffre(base: str, dossier: Path) -> bool:
    """Les fichiers chiffrés sont-ils ceux qui ont été écrits ? (sans la phrase secrète)"""
    try:
        attendues = _empreintes_chiffrees(base, dossier)
        return bool(attendues) and all(
            (dossier / nom).is_file() and _sha256(dossier / nom) == empreinte for nom, empreinte in attendues.items())
    except (OSError, ValueError):
        return False


def _lots_chiffres_du_dossier(dossier: Path) -> list[dict]:
    """Lots chiffrés d'un dossier cloud, du plus récent au plus ancien."""
    from app.services.chiffrement_sauvegarde import EXTENSION

    try:
        listes = [p for p in dossier.iterdir() if p.name.endswith(SUFFIXE_EMPREINTES_CHIFFREES)]
    except OSError:
        return []
    lots = []
    for liste in listes:
        base = liste.name[: -len(SUFFIXE_EMPREINTES_CHIFFREES)]
        try:
            noms = list(_empreintes_chiffrees(base, dossier))
            modifie = dt.datetime.fromtimestamp(liste.stat().st_mtime)
            taille = sum((dossier / nom).stat().st_size for nom in noms if (dossier / nom).exists())
        except (OSError, ValueError):
            noms, modifie, taille = [], None, 0
        presents = {nom for nom in noms if (dossier / nom).exists()}
        complet = (f"{base}_uploads.zip{EXTENSION}" in presents
                   and bool({f"{base}.sql{EXTENSION}", f"{base}.db{EXTENSION}"} & presents)
                   and presents == set(noms))
        lots.append({"base": base, "modifie": modifie, "taille": taille, "taille_lisible": humaniser_taille(taille),
                     "complet": complet, "integre": None, "fichiers": noms})
    lots.sort(key=lambda l: l["modifie"] or dt.datetime.min, reverse=True)
    return lots


def lister_lots_cloud() -> list[dict]:
    cloud = destination_cloud()
    return _lots_chiffres_du_dossier(cloud) if cloud is not None else []


def _nettoyer_lots_chiffres(dossier: Path, max_lots: int) -> int:
    supprimes = 0
    for lot in _lots_chiffres_du_dossier(dossier)[max_lots:]:
        # La liste d'empreintes d'abord : un lot à moitié effacé n'a plus l'air complet.
        for nom in (f"{lot['base']}{SUFFIXE_EMPREINTES_CHIFFREES}", *lot["fichiers"]):
            try:
                (dossier / nom).unlink(missing_ok=True)
                supprimes += 1
            except OSError:
                pass
    return supprimes


def rapatrier_lot_chiffre(base: str, phrase: str) -> dict:
    """Déchiffre un lot du cloud dans le dossier des sauvegardes du serveur.

    Le lot devient une sauvegarde ordinaire, restaurable depuis la liste.
    Lève ``PhraseIncorrecte`` ou ``CopieIllisible`` ; rien n'est laissé sur
    le serveur en cas d'échec.
    """
    from app.services.chiffrement_sauvegarde import EXTENSION, CopieIllisible, dechiffrer_fichier, phrase_ouvre

    cloud = destination_cloud()
    base = _safe_name(base)
    if cloud is None:
        raise CopieIllisible("aucun dossier cloud n'est réglé")
    if not verifier_lot_chiffre(base, cloud):
        raise CopieIllisible("la copie cloud ne correspond plus à ses empreintes (incomplète ou abîmée)")
    noms = list(_empreintes_chiffrees(base, cloud))
    if not phrase_ouvre(cloud / noms[0], phrase):
        from app.services.chiffrement_sauvegarde import PhraseIncorrecte

        raise PhraseIncorrecte("phrase secrète incorrecte pour cette copie")
    local = dossier_sauvegardes()
    if verifier_integrite(base, local) is True:
        raise DejaSurLeServeur("cette sauvegarde est déjà sur le serveur : restaurez-la directement depuis la liste")
    # Déchiffré et vérifié à l'écart, puis seulement déplacé : un échec en
    # cours de route ne touche jamais aux fichiers du serveur (un lot
    # incomplet qu'on voulait réparer reste tel quel).
    with tempfile.TemporaryDirectory(dir=local, prefix=".rapatriement-") as attente:
        attente = Path(attente)
        for nom in noms:
            dechiffrer_fichier(cloud / nom, attente / nom[: -len(EXTENSION)], phrase)
        if verifier_integrite(base, attente) is not True:
            raise CopieIllisible("le lot déchiffré ne correspond pas à ses empreintes d'origine")
        fichiers = sorted(attente.iterdir())
        for fichier in fichiers:
            fichier.replace(local / fichier.name)
    return {"base": base, "fichiers": len(fichiers)}


def etat_321(etat: dict | None = None) -> dict:
    """La règle 3-2-1 en trois voyants : 3 copies, 2 supports, 1 hors du centre."""
    etat = etat if etat is not None else etat_hors_serveur()
    saines = [d for d in etat["destinations"] if not d["alerte"]]
    # Le dossier cloud est souvent sur le disque du serveur, mais sa copie
    # vit chez l'hébergeur : c'est bien un autre support.
    ailleurs = [d for d in saines if d["chiffre"] or not d["meme_disque"]]
    dehors = [d for d in saines if d["chiffre"]]
    voyants = {
        "copies": {
            "ok": bool(saines),
            "detail": (f"les données, la sauvegarde du serveur et {len(saines)} copie(s) à jour"
                       if saines else "aucune copie à jour en dehors de la sauvegarde du serveur"),
        },
        "supports": {
            "ok": bool(ailleurs),
            "detail": ("au moins une copie sur un autre disque que le serveur" if ailleurs else
                       "toutes les copies sont sur le disque du serveur : une panne les emporterait"
                       if saines else "aucune copie sur un autre support"),
        },
        "hors_centre": {
            "ok": bool(dehors),
            "detail": ("copie chiffrée à jour dans le cloud" if dehors else
                       "aucune copie hors du centre : un incendie ou un cambriolage emporterait tout"),
        },
    }
    voyants["ok"] = all(v["ok"] for v in voyants.values())
    return voyants
