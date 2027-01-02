
from app.utils.dates import utcnow
from datetime import date, timedelta
import json
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db

# ---------- USERS ----------
class FinancialSequence(db.Model):
    __tablename__ = "financial_sequence"
    namespace = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Integer, nullable=False)


class PendingFileDeletion(db.Model):
    """Fichiers métier à retirer après validation de la transaction SQL."""
    __tablename__ = "pending_file_deletion"
    id = db.Column(db.Integer, primary_key=True)
    file_path = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    #: Chemin hors des dossiers métier ou fichier resté indisponible : la ligne
    #: est mise de côté pour contrôle manuel au lieu de bloquer la file
    #: (audit 3.6). Une nouvelle tentative a lieu chaque jour.
    tentatives = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    bloque_le = db.Column(db.DateTime, nullable=True, index=True)
    motif = db.Column(db.String(60), nullable=True)


class EffacementRgpd(db.Model):
    """Effacement RGPD (anonymisation ou suppression) d'une fiche participant.

    La ligne est écrite DANS la transaction de l'effacement : elle n'existe
    que si l'effacement est validé (un rollback, même de point de sauvegarde,
    l'emporte avec lui). Elle est ensuite recopiée dans le registre hors base
    (``app.services.registre_effacements``), qui survit à une restauration ;
    ``exporte_le`` vide = recopie encore à faire.

    Aucune donnée d'identité : la personne est désignée par son numéro de
    fiche ET la date de création exacte de la fiche (un numéro seul peut être
    réattribué à une autre personne).
    """
    __tablename__ = "effacement_rgpd"
    id = db.Column(db.Integer, primary_key=True)
    #: Clé stable, partagée avec le registre hors base.
    cle = db.Column(db.String(80), nullable=False, unique=True)
    nature = db.Column(db.String(20), nullable=False)  # anonymisation | suppression
    participant_id = db.Column(db.Integer, nullable=False, index=True)  # sans clé étrangère : la fiche peut disparaître
    participant_cree_le = db.Column(db.DateTime, nullable=True)
    #: « microseconde » (enregistré par cette version) ou « seconde » (ancien registre).
    precision = db.Column(db.String(12), nullable=False, default="microseconde", server_default="microseconde")
    #: confirme (effacement validé) | a_verifier (ancien registre non départagé) | ecarte
    etat = db.Column(db.String(12), nullable=False, default="confirme", server_default="confirme", index=True)
    #: application | ancien_registre | registre_externe
    origine = db.Column(db.String(20), nullable=False, default="application", server_default="application")
    cree_le = db.Column(db.DateTime, default=utcnow, nullable=False)
    exporte_le = db.Column(db.DateTime, nullable=True, index=True)
    decide_le = db.Column(db.DateTime, nullable=True)
    decide_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    note = db.Column(db.String(255), nullable=True)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    nom = db.Column(db.String(120), nullable=False, default="Utilisateur")
    role = db.Column(db.String(40), nullable=False, default="responsable_secteur")
    secteur_assigne = db.Column(db.String(80), nullable=True)
    # Compte actif : un compte désactivé ne peut plus se connecter (sans
    # perdre son historique, contrairement à une suppression).
    actif = db.Column(db.Boolean, nullable=False, default=True)
    # Mot de passe donné par quelqu'un d'autre : à la prochaine connexion, la
    # personne doit choisir le sien avant de faire quoi que ce soit.
    mdp_provisoire = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Portable perdu ou volé : les sessions ouvertes avant cette heure ne valent
    # plus rien, même quand le compte est rouvert avec le même mot de passe.
    sessions_coupees_le = db.Column(db.DateTime, nullable=True)
    # Jeton secret du flux calendrier iCal personnel (abonnement Google
    # Agenda / Apple / Outlook). NULL tant que la personne n'a pas activé la
    # synchro ; régénérable pour révoquer un ancien lien.
    calendar_token = db.Column(db.String(64), nullable=True, unique=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    # Flask-Login
    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        # Flask-Login refuse la session d'un utilisateur inactif.
        return bool(self.actif)

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        import hashlib
        return f"{self.id}." + hashlib.sha256(self.password_hash.encode()).hexdigest()[:24]

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    # RBAC helpers (roles/permissions)
    def has_perm(self, code: str) -> bool:
        from app.services.modules import permission_enabled
        if not self.is_active or not permission_enabled(code):
            return False
        codes: set[str] = set()
        for role in getattr(self, "roles", []) or []:
            for p in getattr(role, "permissions", []) or []:
                codes.add(p.code)
        return code in codes

    @property
    def role_codes(self) -> list[str]:
        return sorted([r.code for r in getattr(self, "roles", []) or []])


    def has_role(self, code: str | None) -> bool:
        """True si l'utilisateur possède le rôle RBAC `code`.

        Seuls les rôles RBAC (User.roles -> Role.code) font foi. La colonne
        legacy `User.role` ne donne aucun droit : elle est migrée vers un
        rôle RBAC au démarrage par `bootstrap_rbac`.
        Gère quelques alias historiques (directrice -> direction, etc.).
        """
        if not code:
            return False

        c = (code or "").strip().lower()

        aliases = {
            # historiques
            "directrice": "direction",
            "directeur": "direction",
            "financiere": "finance",
            "financière": "finance",
            "responsable_secteurs": "responsable_secteur",
        }
        c = aliases.get(c, c)

        try:
            for r in (getattr(self, "roles", []) or []):
                rc = (getattr(r, "code", "") or "").strip().lower()
                rc = aliases.get(rc, rc)
                if rc == c:
                    return True
        except Exception:
            pass

        return False


class UserDashboardPreference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    ui_mode = db.Column(db.String(20), nullable=False, default="simple")
    quick_actions_json = db.Column(db.Text, nullable=True)
    widgets_json = db.Column(db.Text, nullable=True)
    customized = db.Column(db.Boolean, nullable=False, default=False)
    #: « nouvelle » = la personne essaie la nouvelle interface ; vide = l'interface
    #: habituelle. Chacun choisit pour soi (app/nouvelle_interface).
    interface = db.Column(db.String(20), nullable=True)
    #: Les premiers gestes d'une personne qui arrive (app/nouvelle_interface/guide.py) ;
    #: vide = compte d'avant, ou premier compte du centre.
    guide = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", backref=db.backref("dashboard_pref", uselist=False, cascade="all, delete-orphan"))


# =========================================================
# RBAC (Roles & Permissions)
# ---------------------------------------------------------
# Objectif: remplacer progressivement la logique "role = string" par
# une vraie gestion fine des permissions.
# Le champ User.role reste (compatibilité), mais on le mappe vers
# un ou plusieurs Roles.

user_roles = db.Table(
    "user_roles",
    db.Column("user_id", db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
    db.Column("role_id", db.Integer, db.ForeignKey("role.id", ondelete="CASCADE"), primary_key=True),
)

role_permissions = db.Table(
    "role_permissions",
    db.Column("role_id", db.Integer, db.ForeignKey("role.id", ondelete="CASCADE"), primary_key=True),
    db.Column("permission_id", db.Integer, db.ForeignKey("permission.id", ondelete="CASCADE"), primary_key=True),
)


class Role(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=False, index=True)  # ex: "finance", "admin_tech"
    label = db.Column(db.String(120), nullable=False, default="Rôle")

    permissions = db.relationship(
        "Permission",
        secondary=role_permissions,
        lazy="subquery",
        backref=db.backref("roles", lazy=True),
    )

    def __repr__(self) -> str:
        return f"<Role {self.code}>"


class Permission(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(120), unique=True, nullable=False, index=True)  # ex: "subventions:edit"
    label = db.Column(db.String(200), nullable=False, default="Permission")
    category = db.Column(db.String(60), nullable=True, index=True)  # ex: "Subventions"

    def __repr__(self) -> str:
        return f"<Perm {self.code}>"




class InstanceSettings(db.Model):
    """Paramètres d'instance modifiables depuis l'admin (1 ligne)."""

    id = db.Column(db.Integer, primary_key=True)
    app_name = db.Column(db.String(120), nullable=True)
    organization_name = db.Column(db.String(180), nullable=True)
    app_logo_path = db.Column(db.String(255), nullable=True)
    organization_logo_path = db.Column(db.String(255), nullable=True)
    public_base_url = db.Column(db.String(255), nullable=True)
    # NULL conserve le périmètre historique ; [] désactive les modules métier.
    enabled_modules_json = db.Column(db.Text, nullable=True)

    # SMTP (override optionnel des variables d'environnement)
    smtp_host = db.Column(db.String(255), nullable=True)
    smtp_port = db.Column(db.Integer, nullable=True)
    smtp_username = db.Column(db.String(255), nullable=True)
    smtp_password = db.Column(db.String(255), nullable=True)
    smtp_use_tls = db.Column(db.Boolean, nullable=True)
    smtp_sender = db.Column(db.String(255), nullable=True)

    # Taux horaire de valorisation du bénévolat (prioritaire sur la config env).
    benevolat_taux_horaire = db.Column(db.Float, nullable=True)

    # Purge RGPD (prioritaire sur les variables d'environnement) :
    # délai d'inactivité avant anonymisation automatique, et activation.
    purge_rgpd_annees = db.Column(db.Integer, nullable=True)
    purge_rgpd_auto = db.Column(db.Boolean, nullable=True)
    # Durées de conservation hors participants (audit 3.2, 3.8). NULL = valeur
    # par défaut du service de conservation ; 0 = conserver sans limite.
    conservation_journal_jours = db.Column(db.Integer, nullable=True)
    conservation_bulletins_annees = db.Column(db.Integer, nullable=True)
    conservation_donateurs_annees = db.Column(db.Integer, nullable=True)
    conservation_comptes_annees = db.Column(db.Integer, nullable=True)
    conservation_imports_annees = db.Column(db.Integer, nullable=True)
    # Destinations des copies hors serveur (une par ligne), réglées dans
    # Administration > Sauvegardes ; prioritaire sur BACKUP_OFFSITE_DIRS
    # (audit 6.5 : l'installation Windows n'a pas de fichier .env).
    sauvegarde_hors_serveur = db.Column(db.Text, nullable=True)
    # Règle 3-2-1 (app/services/sauvegarde.py) : dossier synchronisé vers un
    # cloud, où les copies partent toujours chiffrées. Clé publique et clé
    # privée protégée par la phrase secrète, jamais la phrase elle-même
    # (app/services/chiffrement_sauvegarde.py). Réglages prioritaires sur
    # BACKUP_RETENTION_LOTS et BACKUP_ALERT_DAYS.
    sauvegarde_cloud = db.Column(db.Text, nullable=True)
    sauvegarde_cle_publique = db.Column(db.Text, nullable=True)
    sauvegarde_cle_privee = db.Column(db.Text, nullable=True)
    sauvegarde_conservation_lots = db.Column(db.Integer, nullable=True)
    sauvegarde_alerte_jours = db.Column(db.Integer, nullable=True)

    # Vacances scolaires saisies par le centre (app/services/vacances.py) :
    # les séances en série les sautent. NULL = aucune date connue.
    vacances_scolaires_json = db.Column(db.Text, nullable=True)
    # Zone choisie pour aller chercher les dates officielles (« Zone B »).
    vacances_zone = db.Column(db.String(40), nullable=True)
    # Refuser de confirmer une location sans attestation d'assurance ? NULL =
    # non : l'attestation peut arriver le jour de la remise des clés.
    location_assurance_exigee = db.Column(db.Boolean, nullable=True)

    # Mot du jour (app/nouvelle_interface/coups_de_pouce.py) : une phrase sur
    # l'accueil de toute l'équipe, avec son dernier jour et qui l'a écrite.
    mot_du_jour = db.Column(db.String(200), nullable=True)
    mot_du_jour_fin = db.Column(db.Date, nullable=True)
    mot_du_jour_auteur = db.Column(db.String(120), nullable=True)

    # Territoire du centre (app/services/territoire.py) : ville siège, QPV
    # suivis à part dans les bilans et quartiers distingués à l'intérieur de
    # leur QPV (une valeur par ligne), point où centrer la carte.
    territoire_ville = db.Column(db.String(120), nullable=True)
    territoire_code_postal = db.Column(db.String(10), nullable=True)
    territoire_qpv_suivis = db.Column(db.Text, nullable=True)
    territoire_quartiers_distingues = db.Column(db.Text, nullable=True)
    territoire_latitude = db.Column(db.Float, nullable=True)
    territoire_longitude = db.Column(db.Float, nullable=True)
    # « Aucun quartier prioritaire chez nous » : réponse explicite du centre.
    # NULL = pas répondu, les bilans demandent alors de déclarer les QPV.
    territoire_sans_qpv = db.Column(db.Boolean, nullable=True)
    # « Commencez par ici » (app/nouvelle_interface/guide.py) : mots séparés par
    # des virgules. NULL = centre déjà en route avant le guide, jamais concerné.
    guide_depart = db.Column(db.String(120), nullable=True)
    # « Travailler hors du centre » : l'adresse du serveur dans le VPN, quand ce
    # n'est pas Tailscale (celle-là se reconnaît toute seule). Ce n'est qu'un
    # repère d'affichage : ce qui est ouvert se règle sur le serveur.
    adresse_vpn = db.Column(db.String(64), nullable=True)

    # Mode entraînement (app/services/mode_entrainement.py) : fausses données
    # pour se former. « Photo » = plus grand numéro de chaque table au moment
    # de l'activation : en quittant, tout ce qui a été créé depuis s'efface.
    entrainement_actif = db.Column(db.Boolean, nullable=True)
    entrainement_depuis = db.Column(db.DateTime, nullable=True)
    entrainement_photo = db.Column(db.Text, nullable=True)

    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)


class Secteur(db.Model):
    """Secteur métier (liste administrable).

    ⚠️ Pour limiter le refacto, on conserve *label* comme valeur utilisée
    partout (Subvention.secteur, Projet.secteur, etc.). Ne jamais écrire
    *label* directement : ``app.secteurs.renommer_secteur`` renomme aussi
    les fiches.
    Le champ `code` sert surtout d'identifiant stable/slug.
    """

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(80), unique=True, nullable=False, index=True)
    label = db.Column(db.String(120), unique=True, nullable=False, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    #: Liste JSON des noms portés avant : les arrêtés de répartition, eux, ne
    #: sont pas renommés (voir ``app.secteurs.noms_du_secteur``).
    anciens_noms = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    def __repr__(self) -> str:
        return f"<Secteur {self.code} ({'on' if self.is_active else 'off'})>"


# Relation User.roles (déclarée après Role)
User.roles = db.relationship(
    "Role",
    secondary=user_roles,
    lazy="subquery",
    backref=db.backref("users", lazy=True),
)


# ---------- PEDAGOGIE ----------
class Referentiel(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)


class Competence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    referentiel_id = db.Column(db.Integer, db.ForeignKey("referentiel.id"), nullable=False)
    code = db.Column(db.String(40), nullable=False)
    nom = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)

    referentiel = db.relationship("Referentiel", backref=db.backref("competences", cascade="all, delete-orphan"))


projet_competence = db.Table(
    "projet_competence",
    db.Column("projet_id", db.Integer, db.ForeignKey("projet.id"), primary_key=True),
    db.Column("competence_id", db.Integer, db.ForeignKey("competence.id"), primary_key=True),
)


atelier_competence = db.Table(
    "atelier_competence",
    db.Column("atelier_id", db.Integer, db.ForeignKey("atelier_activite.id"), primary_key=True),
    db.Column("competence_id", db.Integer, db.ForeignKey("competence.id"), primary_key=True),
)


session_competence = db.Table(
    "session_competence",
    db.Column("session_id", db.Integer, db.ForeignKey("session_activite.id"), primary_key=True),
    db.Column("competence_id", db.Integer, db.ForeignKey("competence.id"), primary_key=True),
)


objectif_competence = db.Table(
    "objectif_competence",
    db.Column("objectif_id", db.Integer, db.ForeignKey("objectif.id"), primary_key=True),
    db.Column("competence_id", db.Integer, db.ForeignKey("competence.id"), primary_key=True),
)

module_competence = db.Table(
    "module_competence",
    db.Column("module_id", db.Integer, db.ForeignKey("pedagogie_module.id"), primary_key=True),
    db.Column("competence_id", db.Integer, db.ForeignKey("competence.id"), primary_key=True),
)

atelier_module = db.Table(
    "atelier_module",
    db.Column("atelier_id", db.Integer, db.ForeignKey("atelier_activite.id"), primary_key=True),
    db.Column("module_id", db.Integer, db.ForeignKey("pedagogie_module.id"), primary_key=True),
)

session_module = db.Table(
    "session_module",
    db.Column("session_id", db.Integer, db.ForeignKey("session_activite.id"), primary_key=True),
    db.Column("module_id", db.Integer, db.ForeignKey("pedagogie_module.id"), primary_key=True),
)


class PedagogieModule(db.Model):
    __tablename__ = "pedagogie_module"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(160), nullable=False, unique=True, index=True)
    description = db.Column(db.Text, nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    competences = db.relationship(
        "Competence",
        secondary=module_competence,
        backref=db.backref("modules", lazy="dynamic"),
    )


class ObjectifCompetenceMap(db.Model):
    __tablename__ = "objectif_competence_map"

    id = db.Column(db.Integer, primary_key=True)
    objectif_id = db.Column(db.Integer, db.ForeignKey("objectif.id", ondelete="CASCADE"), nullable=False, index=True)
    competence_id = db.Column(db.Integer, db.ForeignKey("competence.id", ondelete="CASCADE"), nullable=False, index=True)
    poids = db.Column(db.Float, nullable=False, default=1.0)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    objectif = db.relationship("Objectif")
    competence = db.relationship("Competence")

    __table_args__ = (
        db.UniqueConstraint("objectif_id", "competence_id", name="uq_objectif_competence_map"),
    )




class PlanProjetAtelierModule(db.Model):
    __tablename__ = "plan_projet_atelier_module"

    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id", ondelete="CASCADE"), nullable=False, index=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id = db.Column(db.Integer, db.ForeignKey("pedagogie_module.id", ondelete="CASCADE"), nullable=False, index=True)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    projet = db.relationship("Projet")
    atelier = db.relationship("AtelierActivite")
    module = db.relationship("PedagogieModule")

    __table_args__ = (
        db.UniqueConstraint("projet_id", "atelier_id", "module_id", name="uq_plan_projet_atelier_module"),
    )

class Objectif(db.Model):
    __tablename__ = "objectif"
    id = db.Column(db.Integer, primary_key=True)
    parent_id = db.Column(db.Integer, db.ForeignKey("objectif.id"), nullable=True)
    type = db.Column(db.String(30), nullable=False)  # general | specifique | operationnel
    titre = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    seuil_validation = db.Column(db.Float, nullable=False, default=60.0)

    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id"), nullable=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id"), nullable=True)
    module_id = db.Column(db.Integer, db.ForeignKey("pedagogie_module.id"), nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow)

    parent = db.relationship("Objectif", remote_side=[id], backref=db.backref("enfants", cascade="all, delete-orphan"))
    projet = db.relationship("Projet")
    atelier = db.relationship("AtelierActivite")
    session = db.relationship("SessionActivite")
    module = db.relationship("PedagogieModule")
    competences = db.relationship(
        "Competence",
        secondary=objectif_competence,
        backref=db.backref("objectifs", lazy="dynamic"),
    )


# ---------- PROJETS ----------
class Projet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(200), nullable=False)
    secteur = db.Column(db.String(80), nullable=False)
    description = db.Column(db.Text, nullable=True)

    cr_filename = db.Column(db.String(255), nullable=True)
    cr_original_name = db.Column(db.String(255), nullable=True)

    # Archivage (soft-delete) : un projet archivé sort des listes sans être détruit.
    is_archive = db.Column(db.Boolean, default=False, nullable=False, index=True)
    archived_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow)

    subventions = db.relationship("SubventionProjet", back_populates="projet", cascade="all, delete-orphan")
    # AAP / Budget projet (charges/produits/ventilations)
    charges_projet = db.relationship("ChargeProjet", back_populates="projet", cascade="all, delete-orphan")
    produits_projet = db.relationship("ProduitProjet", back_populates="projet", cascade="all, delete-orphan")
    journal_entries = db.relationship("ProjetJournalEntry", back_populates="projet", cascade="all, delete-orphan")
    actions_detaillees = db.relationship("ProjetAction", back_populates="projet", cascade="all, delete-orphan")
    competences = db.relationship(
        "Competence",
        secondary=projet_competence,
        backref=db.backref("projets", lazy="dynamic"),
    )

    @property
    def total_demande(self):
        return round(sum(float(sp.subvention.montant_demande or 0) for sp in self.subventions), 2)

    @property
    def total_attribue(self):
        return round(sum(float(sp.subvention.montant_attribue or 0) for sp in self.subventions), 2)

    @property
    def total_recu(self):
        return round(sum(float(sp.subvention.montant_recu or 0) for sp in self.subventions), 2)

    @property
    def total_reel_lignes(self):
        return round(sum(float(sp.subvention.total_reel_lignes or 0) for sp in self.subventions), 2)

    @property
    def total_engage(self):
        return round(sum(float(sp.subvention.total_engage or 0) for sp in self.subventions), 2)

    @property
    def total_reste(self):
        return round(sum(float(sp.subvention.total_reste or 0) for sp in self.subventions), 2)


    # -----------------------------
    # Budget AAP (par projet)
    # -----------------------------
    @property
    def total_charges_previsionnel(self):
        return round(sum(float(c.montant_previsionnel or 0) for c in self.charges_projet), 2)

    @property
    def total_charges_reel(self):
        return round(sum(float(c.montant_reel or 0) for c in self.charges_projet), 2)

    @property
    def total_produits_demandes(self):
        return round(sum(float(p.montant_demande or 0) for p in self.produits_projet), 2)

    @property
    def total_produits_accordes(self):
        return round(sum(float(p.montant_accorde or 0) for p in self.produits_projet), 2)

    @property
    def total_produits_recus(self):
        return round(sum(float(p.montant_recu or 0) for p in self.produits_projet), 2)

    @property
    def reste_a_financer(self):
        # basé sur l'accordé (et non la demande)
        return round(float(self.total_charges_previsionnel or 0) - float(self.total_produits_accordes or 0), 2)




class ChargeProjet(db.Model):
    __tablename__ = "charge_projet"
    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=False, index=True)

    # bloc = directe / indirecte (comme le tableau AAP)
    bloc = db.Column(db.String(20), nullable=False, default="directe")  # directe | indirecte
    # code plan comptable : 60/61/62/63/64/65/...
    code_plan = db.Column(db.String(20), nullable=False, default="60")

    libelle = db.Column(db.String(255), nullable=False)

    montant_previsionnel = db.Column(db.Float, default=0.0)
    montant_reel = db.Column(db.Float, default=0.0)

    commentaire = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    projet = db.relationship("Projet", back_populates="charges_projet")
    ventilations = db.relationship("VentilationProjet", back_populates="charge", cascade="all, delete-orphan")
    depenses = db.relationship("Depense", back_populates="charge_projet", passive_deletes=True)

    @property
    def ventile(self):
        return round(sum(float(v.montant_ventile or 0) for v in self.ventilations), 2)

    @property
    def reste_a_financer(self):
        return round(float(self.montant_previsionnel or 0) - float(self.ventile or 0), 2)

    @property
    def engage(self):
        # engagement réel via les dépenses rattachées à cette charge
        return round(sum(float(d.montant or 0) for d in self.depenses if not d.est_supprimee), 2)

    @property
    def reste_a_engager(self):
        base = float(self.montant_reel or 0) if float(self.montant_reel or 0) > 0 else float(self.montant_previsionnel or 0)
        return round(base - float(self.engage or 0), 2)


class ProduitProjet(db.Model):
    __tablename__ = "produit_projet"
    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=False)

    financeur = db.Column(db.String(255), nullable=False)
    categorie = db.Column(db.String(50), nullable=False, default="autre")  # etat/region/departement/commune/caf/europe/prive/autofinancement/...
    statut = db.Column(db.String(30), nullable=False, default="prevu")  # prevu/demande/accorde/partiel/refuse

    montant_demande = db.Column(db.Float, default=0.0)
    montant_accorde = db.Column(db.Float, default=0.0)
    montant_recu = db.Column(db.Float, default=0.0)

    reference_dossier = db.Column(db.String(120), nullable=True)
    commentaire = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    projet = db.relationship("Projet", back_populates="produits_projet")
    ventilations = db.relationship("VentilationProjet", back_populates="produit", cascade="all, delete-orphan")

    @property
    def ventile(self):
        return round(sum(float(v.montant_ventile or 0) for v in self.ventilations), 2)

    @property
    def reste_a_ventiler(self):
        return round(float(self.montant_accorde or 0) - float(self.ventile or 0), 2)


class VentilationProjet(db.Model):
    __tablename__ = "ventilation_projet"
    id = db.Column(db.Integer, primary_key=True)
    charge_id = db.Column(db.Integer, db.ForeignKey("charge_projet.id", ondelete="CASCADE"), nullable=False)
    produit_id = db.Column(db.Integer, db.ForeignKey("produit_projet.id", ondelete="CASCADE"), nullable=False)
    montant_ventile = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=utcnow)

    charge = db.relationship("ChargeProjet", back_populates="ventilations")
    produit = db.relationship("ProduitProjet", back_populates="ventilations")

#: Une ligne garde le compte tel qu'on l'a choisi : « 62 - Autres services
#: extérieurs ». Doit contenir le plus long compte du référentiel (code de 20,
#: libellé de 160) : trop court, PostgreSQL refusait la ligne.
LONGUEUR_COMPTE = 200


class BudgetPrevisionnel(db.Model):
    __tablename__ = "budget_previsionnel"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(200), nullable=False)
    annee = db.Column(db.Integer, nullable=False, index=True)
    secteur = db.Column(db.String(80), nullable=False, index=True)
    statut = db.Column(db.String(30), nullable=False, default="brouillon")  # brouillon / valide / archive
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    lignes = db.relationship("BudgetPrevisionnelLigne", back_populates="budget", cascade="all, delete-orphan")
    appels = db.relationship("AppelProjetBudget", back_populates="budget", cascade="all, delete-orphan")

    @property
    def total_charges(self):
        return round(sum(float(l.montant or 0) for l in self.lignes if l.nature == "charge"), 2)

    @property
    def total_produits(self):
        return round(sum(float(l.montant or 0) for l in self.lignes if l.nature == "produit"), 2)

    @property
    def solde(self):
        return round(float(self.total_produits or 0) - float(self.total_charges or 0), 2)


class BudgetPrevisionnelLigne(db.Model):
    __tablename__ = "budget_previsionnel_ligne"
    id = db.Column(db.Integer, primary_key=True)
    budget_id = db.Column(db.Integer, db.ForeignKey("budget_previsionnel.id"), nullable=False, index=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=True, index=True)

    nature = db.Column(db.String(10), nullable=False, default="charge")  # charge / produit
    compte = db.Column(db.String(LONGUEUR_COMPTE), nullable=False, default="60")
    libelle = db.Column(db.String(255), nullable=False)
    montant = db.Column(db.Float, default=0.0)
    commentaire = db.Column(db.Text, nullable=True)
    ordre = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)

    budget = db.relationship("BudgetPrevisionnel", back_populates="lignes")
    projet = db.relationship("Projet", backref=db.backref("lignes_previsionnelles", lazy="dynamic"))
    lignes_appel = db.relationship("AppelProjetBudgetLigne", back_populates="ligne_budget", cascade="all, delete-orphan")


class AppelProjetBudget(db.Model):
    __tablename__ = "appel_projet_budget"
    id = db.Column(db.Integer, primary_key=True)
    budget_id = db.Column(db.Integer, db.ForeignKey("budget_previsionnel.id"), nullable=False, index=True)
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id"), nullable=True, index=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=True, index=True)

    nom = db.Column(db.String(200), nullable=False)
    financeur = db.Column(db.String(200), nullable=True)
    statut = db.Column(db.String(30), nullable=False, default="preparation")
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    budget = db.relationship("BudgetPrevisionnel", back_populates="appels")
    subvention = db.relationship("Subvention", backref=db.backref("budgets_appel", lazy="dynamic"))
    projet = db.relationship("Projet", backref=db.backref("budgets_appel", lazy="dynamic"))
    lignes = db.relationship("AppelProjetBudgetLigne", back_populates="appel", cascade="all, delete-orphan")

    @property
    def total_charges(self):
        return round(sum(float(l.montant_retenu or 0) for l in self.lignes if l.ligne_budget and l.ligne_budget.nature == "charge"), 2)

    @property
    def total_produits(self):
        return round(sum(float(l.montant_retenu or 0) for l in self.lignes if l.ligne_budget and l.ligne_budget.nature == "produit"), 2)

    @property
    def solde(self):
        return round(float(self.total_produits or 0) - float(self.total_charges or 0), 2)


class AppelProjetBudgetLigne(db.Model):
    __tablename__ = "appel_projet_budget_ligne"
    id = db.Column(db.Integer, primary_key=True)
    appel_id = db.Column(db.Integer, db.ForeignKey("appel_projet_budget.id"), nullable=False, index=True)
    budget_ligne_id = db.Column(db.Integer, db.ForeignKey("budget_previsionnel_ligne.id"), nullable=False, index=True)
    montant_retenu = db.Column(db.Float, default=0.0)
    pourcentage_retenu = db.Column(db.Float, nullable=True)
    commentaire = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    appel = db.relationship("AppelProjetBudget", back_populates="lignes")
    ligne_budget = db.relationship("BudgetPrevisionnelLigne", back_populates="lignes_appel")

class SubventionProjet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=False)
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    projet = db.relationship("Projet", back_populates="subventions")
    subvention = db.relationship("Subvention", back_populates="projets")

    __table_args__ = (
        db.UniqueConstraint("projet_id", "subvention_id", name="uq_projet_subvention"),
    )



# ---------- LIENS PROJET <-> ATELIERS (activité) ----------
class ProjetAtelier(db.Model):
    __tablename__ = "projet_atelier"
    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=False, index=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    projet = db.relationship("Projet", backref=db.backref("ateliers", cascade="all, delete-orphan"))
    atelier = db.relationship("AtelierActivite")

    __table_args__ = (
        db.UniqueConstraint("projet_id", "atelier_id", name="uq_projet_atelier"),
    )


# ---------- INDICATEURS DE PROJET ----------
class ProjetIndicateur(db.Model):
    __tablename__ = "projet_indicateur"
    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id"), nullable=False, index=True)

    # template (V1)
    code = db.Column(db.String(60), nullable=False)
    label = db.Column(db.String(200), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    params_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    projet = db.relationship("Projet", backref=db.backref("indicateurs", cascade="all, delete-orphan"))

    __table_args__ = (
        db.UniqueConstraint("projet_id", "code", name="uq_projet_indicateur_code"),
    )

    def params(self):
        try:
            return json.loads(self.params_json or "{}")
        except Exception:
            return {}


class ProjetIndicateurValeur(db.Model):
    """Historique des valeurs saisies pour un indicateur (qui / quand / combien).

    Permet de tracer l'évolution d'un indicateur manuel et de répondre aux
    exigences d'audit (RGPD, contrôle financeur) : aucune valeur n'est écrasée
    sans laisser de trace.
    """
    __tablename__ = "projet_indicateur_valeur"

    id = db.Column(db.Integer, primary_key=True)
    indicateur_id = db.Column(db.Integer, db.ForeignKey("projet_indicateur.id", ondelete="CASCADE"), nullable=False, index=True)
    date_releve = db.Column(db.Date, nullable=False, default=date.today, index=True)
    valeur = db.Column(db.Float, nullable=True)
    source = db.Column(db.String(30), nullable=False, default="manual")  # manual | stats
    commentaire = db.Column(db.Text, nullable=True)
    saisie_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    saisie_le = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    indicateur = db.relationship("ProjetIndicateur", backref=db.backref("historique", cascade="all, delete-orphan", order_by="ProjetIndicateurValeur.saisie_le.desc()"))
    user = db.relationship("User")


class ProjetJournalEntry(db.Model):
    __tablename__ = "projet_journal_entry"

    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id", ondelete="CASCADE"), nullable=False, index=True)
    entry_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    categorie = db.Column(db.String(40), nullable=False, default="fait_marquant", index=True)
    titre = db.Column(db.String(180), nullable=True)
    contenu = db.Column(db.Text, nullable=False)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    projet = db.relationship("Projet", back_populates="journal_entries")
    user = db.relationship("User")


class ProjetAction(db.Model):
    __tablename__ = "projet_action"

    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id", ondelete="CASCADE"), nullable=False, index=True)
    titre = db.Column(db.String(200), nullable=False)
    categorie = db.Column(db.String(50), nullable=False, default="atelier", index=True)
    statut = db.Column(db.String(30), nullable=False, default="prevue", index=True)
    referent = db.Column(db.String(160), nullable=True)
    date_debut = db.Column(db.Date, nullable=True, index=True)
    date_fin = db.Column(db.Date, nullable=True, index=True)
    lieu = db.Column(db.String(200), nullable=True)
    public_vise = db.Column(db.Text, nullable=True)
    territoire = db.Column(db.Text, nullable=True)
    objectifs = db.Column(db.Text, nullable=True)
    description = db.Column(db.Text, nullable=True)
    partenaires_text = db.Column(db.Text, nullable=True)
    bilan_qualitatif = db.Column(db.Text, nullable=True)
    # Contenu narratif de la « fiche action » au format imposé (JSON par section).
    # Permet de générer le document officiel pré-rempli avec les chiffres réels.
    fiche_json = db.Column(db.Text, nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    projet = db.relationship("Projet", back_populates="actions_detaillees")
    user = db.relationship("User")
    atelier_links = db.relationship("ProjetActionAtelier", back_populates="action", cascade="all, delete-orphan")


class ProjetActionAtelier(db.Model):
    __tablename__ = "projet_action_atelier"

    id = db.Column(db.Integer, primary_key=True)
    action_id = db.Column(db.Integer, db.ForeignKey("projet_action.id", ondelete="CASCADE"), nullable=False, index=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    action = db.relationship("ProjetAction", back_populates="atelier_links")
    atelier = db.relationship("AtelierActivite")

    __table_args__ = (
        db.UniqueConstraint("action_id", "atelier_id", name="uq_projet_action_atelier"),
    )


class ProjetJalon(db.Model):
    """Échéance / jalon d'un projet (échéancier de pilotage)."""
    __tablename__ = "projet_jalon"

    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id", ondelete="CASCADE"), nullable=False, index=True)
    libelle = db.Column(db.String(200), nullable=False)
    date_echeance = db.Column(db.Date, nullable=True, index=True)
    statut = db.Column(db.String(20), nullable=False, default="a_faire")  # a_faire | fait
    ordre = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    projet = db.relationship("Projet", backref=db.backref("jalons", cascade="all, delete-orphan", order_by="ProjetJalon.ordre.asc(), ProjetJalon.date_echeance.asc()"))




# ---------- SUBVENTIONS / BUDGET ----------
SUBVENTION_STATUTS = [
    ("sollicitee", "Sollicitée"),
    ("accordee", "Accordée"),
    ("versee", "Versée"),
    ("soldee", "Soldée"),
    ("refusee", "Refusée"),
]
SUBVENTION_STATUTS_DICT = dict(SUBVENTION_STATUTS)


class Subvention(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(200), nullable=False)
    secteur = db.Column(db.String(80), nullable=False)
    annee_exercice = db.Column(db.Integer, nullable=False, default=2025)

    # Financeur (organisme qui verse) — distinct du nom du dispositif.
    financeur = db.Column(db.String(200), nullable=True)
    # Référence du dossier chez le financeur (n° convention, n° dossier...).
    reference = db.Column(db.String(120), nullable=True)

    # Cycle de vie du dossier (cf. SUBVENTION_STATUTS).
    statut_cycle = db.Column(db.String(30), nullable=False, default="sollicitee")

    # Échéances clés du dossier.
    date_depot = db.Column(db.Date, nullable=True)            # dépôt de la demande
    date_decision = db.Column(db.Date, nullable=True)         # notification / décision
    date_versement_prevu = db.Column(db.Date, nullable=True)  # versement attendu
    date_bilan_prevu = db.Column(db.Date, nullable=True)      # bilan / compte-rendu à rendre

    montant_demande = db.Column(db.Float, default=0.0)
    montant_attribue = db.Column(db.Float, default=0.0)
    montant_recu = db.Column(db.Float, default=0.0)

    est_archive = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    #: Le mot du centre, en tête du justificatif remis au financeur.
    mot_financeur = db.Column(db.Text, nullable=True)

    @property
    def statut_label(self):
        return SUBVENTION_STATUTS_DICT.get(self.statut_cycle or "sollicitee", self.statut_cycle or "—")

    lignes = db.relationship("LigneBudget", backref="source_sub", cascade="all, delete-orphan")
    depense_affectations = db.relationship("DepenseAffectation", back_populates="subvention", cascade="all, delete-orphan")
    projets = db.relationship("SubventionProjet", back_populates="subvention", cascade="all, delete-orphan")

    @property
    def total_base_lignes(self):
        # compat: total des CHARGES (lignes nature=charge)
        return round(sum(float(l.montant_base or 0) for l in self.lignes if getattr(l, "nature", "charge") == "charge"), 2)

    @property
    def total_reel_lignes(self):
        # compat: total des CHARGES (lignes nature=charge)
        return round(sum(float(l.montant_reel or 0) for l in self.lignes if getattr(l, "nature", "charge") == "charge"), 2)


    @property
    def total_base_produits(self):
        return round(sum(float(l.montant_base or 0) for l in self.lignes if getattr(l, "nature", "charge") == "produit"), 2)

    @property
    def total_reel_produits(self):
        return round(sum(float(l.montant_reel or 0) for l in self.lignes if getattr(l, "nature", "charge") == "produit"), 2)

    @property
    def solde_base(self):
        # Produits - Charges
        return round(float(self.total_base_produits or 0) - float(self.total_base_lignes or 0), 2)

    @property
    def solde_reel(self):
        # Produits - Charges
        return round(float(self.total_reel_produits or 0) - float(self.total_reel_lignes or 0), 2)
    @property
    def total_engage(self):
        return round(sum(float(l.engage or 0) for l in self.lignes if getattr(l, "nature", "charge") == "charge"), 2)

    @property
    def total_reste(self):
        return round(sum(float(l.reste or 0) for l in self.lignes if getattr(l, "nature", "charge") == "charge"), 2)

    @property
    def total_impute_affectations(self):
        return round(sum(float(a.montant or 0) for a in self.depense_affectations if a.depense and not a.depense.est_supprimee), 2)

    @property
    def reste_imputable(self):
        base = float(self.montant_attribue or self.montant_recu or 0)
        if base <= 0:
            base = float(self.montant_demande or 0)
        return round(base - float(self.total_impute_affectations or 0), 2)


class SubventionVersement(db.Model):
    """Un virement du financeur, avec sa date.

    ``Subvention.montant_recu`` reste le total qui fait foi partout ailleurs :
    noter un versement l'augmente, le retirer le diminue. Un total saisi avant,
    ou à la main, n'a pas de date : l'écran le dit au lieu d'en inventer une.
    """
    __tablename__ = "subvention_versement"

    id = db.Column(db.Integer, primary_key=True)
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id", ondelete="CASCADE"), nullable=False, index=True)
    recu_le = db.Column(db.Date, nullable=False)
    montant = db.Column(db.Float, nullable=False)
    #: La somme était déjà dans le total reçu : seule sa date a été ajoutée.
    deja_compte = db.Column(db.Boolean, nullable=False, default=False)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    subvention = db.relationship("Subvention", backref=db.backref(
        "versements", cascade="all, delete-orphan", order_by="SubventionVersement.recu_le, SubventionVersement.id"))


class LigneBudget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id"), nullable=False, index=True)

    # nature = charge (compte 6*) ou produit (compte 7*)
    nature = db.Column(db.String(10), nullable=False, default="charge")  # charge | produit

    compte = db.Column(db.String(LONGUEUR_COMPTE), nullable=False, default="60")
    libelle = db.Column(db.String(200), nullable=False)

    montant_base = db.Column(db.Float, default=0.0)
    montant_reel = db.Column(db.Float, default=0.0)

    created_at = db.Column(db.DateTime, default=utcnow)

    depenses = db.relationship("Depense", backref="budget_source", cascade="all, delete-orphan")
    depense_affectations = db.relationship("DepenseAffectation", back_populates="ligne_budget", cascade="all, delete-orphan")

    @property
    def engage(self):
        # engage / reste n'ont de sens que pour les CHARGES
        if getattr(self, "nature", "charge") != "charge":
            return 0.0

        # Nouveau modèle : on additionne les imputations rattachées à cette ligne.
        affecte = sum(
            float(a.montant or 0)
            for a in self.depense_affectations
            if a.depense and not a.depense.est_supprimee
        )

        # Compatibilité : les anciennes dépenses sans affectation explicite comptent encore à 100%.
        legacy = sum(
            float(d.montant or 0)
            for d in self.depenses
            if not d.est_supprimee and not getattr(d, "affectations", [])
        )
        return round(float(affecte or 0) + float(legacy or 0), 2)

    @property
    def reste(self):
        if getattr(self, "nature", "charge") != "charge":
            return 0.0
        return round(float(self.montant_reel or 0) - float(self.engage or 0), 2)


class Depense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ligne_budget_id = db.Column(db.Integer, db.ForeignKey("ligne_budget.id"), nullable=True, index=True)
    # Nouveau (AAP/Projets) : rattachement direct à une charge projet
    charge_projet_id = db.Column(db.Integer, db.ForeignKey("charge_projet.id", ondelete="SET NULL"), nullable=True, index=True)

    # Provenance facture / inventaire
    facture_ligne_id = db.Column(db.Integer, db.ForeignKey("facture_ligne.id", ondelete="SET NULL"), nullable=True)

    libelle = db.Column(db.String(255), nullable=False)
    montant = db.Column(db.Float, default=0.0)

    # infos finance-friendly (non obligatoires pour l’instant)
    fournisseur = db.Column(db.String(180), nullable=True)
    reference_piece = db.Column(db.String(120), nullable=True)  # n° facture / reçu / référence
    mode_paiement = db.Column(db.String(50), nullable=True)     # CB / Virement / Espèces / Autre

    date_paiement = db.Column(db.Date, nullable=True)
    type_depense = db.Column(db.String(80), default="Fonctionnement")

    # workflow / blindage
    statut = db.Column(db.String(30), nullable=False, default="valide")  # brouillon / valide
    anomalie = db.Column(db.String(255), nullable=True)
    est_supprimee = db.Column(db.Boolean, default=False)

    created_at = db.Column(db.DateTime, default=utcnow)

    documents = db.relationship("DepenseDocument", backref="depense", cascade="all, delete-orphan")
    affectations = db.relationship("DepenseAffectation", back_populates="depense", cascade="all, delete-orphan")
    inventaire_items = db.relationship("InventaireItem", backref="depense", passive_deletes=True)
    # relation SQLAlchemy (nécessaire pour back_populates depuis ChargeProjet)
    charge_projet = db.relationship("ChargeProjet", back_populates="depenses")

    @property
    def total_affecte(self):
        return round(sum(float(a.montant or 0) for a in self.affectations), 2)

    @property
    def reste_a_affecter(self):
        return round(float(self.montant or 0) - float(self.total_affecte or 0), 2)

    @property
    def statut_affectation(self):
        reste = float(self.reste_a_affecter or 0)
        if abs(reste) <= 0.01:
            return "ok"
        if reste > 0:
            return "partiel"
        return "depassement"


class DepenseAffectation(db.Model):
    __tablename__ = "depense_affectation"

    id = db.Column(db.Integer, primary_key=True)
    depense_id = db.Column(db.Integer, db.ForeignKey("depense.id", ondelete="CASCADE"), nullable=False, index=True)

    # source_type = subvention / fonds_propres / autre
    source_type = db.Column(db.String(30), nullable=False, default="subvention")
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id", ondelete="SET NULL"), nullable=True, index=True)
    ligne_budget_id = db.Column(db.Integer, db.ForeignKey("ligne_budget.id", ondelete="SET NULL"), nullable=True, index=True)

    libelle_source = db.Column(db.String(200), nullable=True)
    montant = db.Column(db.Float, nullable=False, default=0.0)
    commentaire = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    depense = db.relationship("Depense", back_populates="affectations")
    subvention = db.relationship("Subvention", back_populates="depense_affectations")
    ligne_budget = db.relationship("LigneBudget", back_populates="depense_affectations")

    @property
    def source_label(self):
        if self.source_type == "fonds_propres":
            return self.libelle_source or "Fonds propres"
        if self.subvention:
            return self.subvention.nom
        return self.libelle_source or "Source non renseignée"

    @property
    def ligne_label(self):
        if self.ligne_budget:
            return f"{self.ligne_budget.compte} — {self.ligne_budget.libelle}"
        return "—"


class DepenseDocument(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    depense_id = db.Column(db.Integer, db.ForeignKey("depense.id"), nullable=False, index=True)

    filename = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)

    uploaded_at = db.Column(db.DateTime, default=utcnow)


# ---------- FACTURES / INVENTAIRE ----------
class FactureAchat(db.Model):
    __tablename__ = "facture_achat"

    id = db.Column(db.Integer, primary_key=True)
    secteur_principal = db.Column(db.String(80), nullable=False)
    fournisseur = db.Column(db.String(180), nullable=True)
    reference_facture = db.Column(db.String(120), nullable=True)
    date_facture = db.Column(db.Date, nullable=True)

    statut = db.Column(db.String(30), nullable=False, default="brouillon")  # brouillon / valide

    filename = db.Column(db.String(255), nullable=True)
    original_name = db.Column(db.String(255), nullable=True)

    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    lignes = db.relationship("FactureLigne", backref="facture", cascade="all, delete-orphan")

    @property
    def total(self):
        return round(sum(float(l.montant_ligne or 0) for l in self.lignes), 2)


class FactureLigne(db.Model):
    __tablename__ = "facture_ligne"

    id = db.Column(db.Integer, primary_key=True)
    facture_id = db.Column(db.Integer, db.ForeignKey("facture_achat.id"), nullable=False, index=True)
    secteur = db.Column(db.String(80), nullable=False)

    financement_type = db.Column(db.String(30), nullable=False, default="subvention")  # subvention / fonds_propres / don / autre
    a_ventiler = db.Column(db.Boolean, default=False)

    libelle = db.Column(db.String(255), nullable=False)
    quantite = db.Column(db.Integer, nullable=False, default=1)
    prix_unitaire = db.Column(db.Float, default=0.0)
    montant_ligne = db.Column(db.Float, default=0.0)

    ligne_budget_id = db.Column(db.Integer, db.ForeignKey("ligne_budget.id"), nullable=True)
    # Nouveau (AAP/Projets) : rattachement direct à une charge projet
    charge_projet_id = db.Column(db.Integer, db.ForeignKey("charge_projet.id", ondelete="SET NULL"), nullable=True)
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id"), nullable=False)

    created_at = db.Column(db.DateTime, default=utcnow)

    # Lues par la page de la facture : sans elles, elle tombait en erreur dès
    # la première ligne, et la facture ne pouvait plus être validée.
    subvention = db.relationship("Subvention")
    ligne_budget = db.relationship("LigneBudget")
    depenses = db.relationship("Depense", backref="facture_ligne", passive_deletes=True)
    inventaire_items = db.relationship("InventaireItem", backref="facture_ligne", passive_deletes=True)


class InventaireItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    secteur = db.Column(db.String(80), nullable=False)
    id_interne = db.Column(db.String(64), nullable=False, unique=True)

    categorie = db.Column(db.String(120), nullable=True)
    designation = db.Column(db.String(255), nullable=False)
    marque = db.Column(db.String(120), nullable=True)
    modele = db.Column(db.String(120), nullable=True)

    quantite = db.Column(db.Integer, nullable=False, default=1)
    numero_serie = db.Column(db.String(180), nullable=True)
    etat = db.Column(db.String(50), nullable=False, default="OK")
    #: Ancienne localisation en texte libre. Conservée telle quelle : elle
    #: reste la source de vérité tant que la reprise vers ``espace_id`` n'a
    #: pas été faite, et sert de trace de ce qui avait été saisi.
    localisation = db.Column(db.String(255), nullable=True)
    #: Emplacement structuré (salle, armoire sécurisée, réserve…). Pointe
    #: vers un ``Espace`` marqué ``stockage``.
    espace_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="SET NULL"), nullable=True, index=True)

    valeur_unitaire = db.Column(db.Float, nullable=True)
    date_entree = db.Column(db.Date, nullable=True)
    notes = db.Column(db.Text, nullable=True)

    facture_ligne_id = db.Column(db.Integer, db.ForeignKey("facture_ligne.id", ondelete="SET NULL"), nullable=True)
    depense_id = db.Column(db.Integer, db.ForeignKey("depense.id", ondelete="SET NULL"), nullable=True)

    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


# ==========================================================
# ===============  ACTIVITÉ / ÉMARGEMENT  ==================
# ==========================================================

class Quartier(db.Model):
    __tablename__ = "quartier"
    id = db.Column(db.Integer, primary_key=True)
    ville = db.Column(db.String(80), nullable=False)
    nom = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_qpv = db.Column(db.Boolean, default=False)

    #: Nom du QUARTIER PRIORITAIRE auquel ce quartier appartient — vide s'il
    #: n'est dans aucun. Un QPV regroupe plusieurs quartiers d'usage : la
    #: Cavée de Senlis et le Rouher sont deux quartiers distincts du même
    #: QPV « Hauts de Creil », et il faut pouvoir les distinguer dans les
    #: bilans tout en les additionnant quand le financeur demande le QPV.
    #:
    #: Sans ce champ, la seule façon d'exprimer l'appartenance était de la
    #: coder dans le NOM (« Rouher (QPV Hauts de Creil) »), et les tableaux
    #: la retrouvaient par recherche de sous-chaîne — deux heuristiques
    #: différentes selon l'export, qui tombaient en panne dès qu'un quartier
    #: s'appelait « Cavée de Senlis ».
    qpv = db.Column(db.String(120), nullable=True, index=True)

    # Position du quartier sur la carte (centroïde). Renseignée par
    # géocodage automatique (BAN sur « nom, ville ») ou placement manuel.
    # geo_manuel=True protège un placement manuel d'un écrasement par l'auto.
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    geo_manuel = db.Column(db.Boolean, nullable=False, default=False)

    __table_args__ = (
        db.UniqueConstraint("ville", "nom", name="uq_quartier_ville_nom"),
    )


class Partenaire(db.Model):
    __tablename__ = "partenaire"
    id = db.Column(db.Integer, primary_key=True)

    nom = db.Column(db.String(180), nullable=False)
    contact_nom = db.Column(db.String(120), nullable=True)
    contact_prenom = db.Column(db.String(120), nullable=True)
    adresse = db.Column(db.String(255), nullable=True)

    email_contact = db.Column(db.String(180), nullable=True)
    email_general = db.Column(db.String(180), nullable=True)
    tel_contact = db.Column(db.String(60), nullable=True)
    tel_general = db.Column(db.String(60), nullable=True)

    description = db.Column(db.Text, nullable=True)
    competences_orientation_json = db.Column(db.Text, nullable=True)
    territoire_couvert = db.Column(db.Text, nullable=True)
    modalites_orientation = db.Column(db.Text, nullable=True)
    niveau_orientation = db.Column(db.String(40), nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    # --- Géolocalisation (carte des partenaires) -----------------------------
    # Coordonnées issues du géocodage de l'adresse (Base Adresse Nationale).
    # Facultatif : NULL = partenaire non localisé. ``geocode_query`` mémorise
    # la dernière adresse résolue (détection de changement).
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    geocode_precision = db.Column(db.String(20), nullable=True)
    geocode_score = db.Column(db.Float, nullable=True)
    geocoded_at = db.Column(db.DateTime, nullable=True)
    geocode_query = db.Column(db.String(255), nullable=True)

    secteurs = db.relationship("PartenaireSecteur", backref="partenaire", cascade="all, delete-orphan")
    interventions = db.relationship(
        "PartenaireIntervention",
        backref="partenaire",
        cascade="all, delete-orphan",
        order_by="desc(PartenaireIntervention.date_intervention)",
    )
    orientations = db.relationship("OrientationAccesDroit", back_populates="partenaire", passive_deletes=True)

    def competences_orientation(self):
        try:
            raw = json.loads(self.competences_orientation_json or "[]")
        except Exception:
            raw = []
        return [str(item).strip() for item in raw if str(item or "").strip()]


class PartenaireSecteur(db.Model):
    __tablename__ = "partenaire_secteur"
    id = db.Column(db.Integer, primary_key=True)
    partenaire_id = db.Column(db.Integer, db.ForeignKey("partenaire.id", ondelete="CASCADE"), nullable=False)
    secteur = db.Column(db.String(80), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("partenaire_id", "secteur", name="uq_partenaire_secteur"),
    )


class PartenaireIntervention(db.Model):
    __tablename__ = "partenaire_intervention"
    id = db.Column(db.Integer, primary_key=True)
    partenaire_id = db.Column(db.Integer, db.ForeignKey("partenaire.id", ondelete="CASCADE"), nullable=False)
    secteur = db.Column(db.String(80), nullable=True)
    date_intervention = db.Column(db.Date, nullable=False)
    description = db.Column(db.Text, nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)


class OrientationAccesDroit(db.Model):
    __tablename__ = "orientation_acces_droit"

    id = db.Column(db.Integer, primary_key=True)
    date_orientation = db.Column(db.Date, nullable=False, default=date.today, index=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)
    ville = db.Column(db.String(120), nullable=True, index=True)
    domaine = db.Column(db.String(80), nullable=False, index=True)
    demande = db.Column(db.String(255), nullable=False)
    statut = db.Column(db.String(40), nullable=False, default="oriente", index=True)
    urgence = db.Column(db.String(30), nullable=False, default="normale", index=True)
    suite_prevue = db.Column(db.Date, nullable=True, index=True)
    note = db.Column(db.Text, nullable=True)
    demandeur_libre = db.Column(db.String(180), nullable=True)

    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"), nullable=True, index=True)
    partenaire_id = db.Column(db.Integer, db.ForeignKey("partenaire.id", ondelete="SET NULL"), nullable=True, index=True)
    quartier_id = db.Column(db.Integer, db.ForeignKey("quartier.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    participant = db.relationship("Participant", backref=db.backref("orientations_acces_droit", lazy="dynamic"))
    partenaire = db.relationship("Partenaire", back_populates="orientations")
    quartier = db.relationship("Quartier")
    user = db.relationship("User")


class SuiviRappel(db.Model):
    __tablename__ = "suivi_rappel"

    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    categorie = db.Column(db.String(40), nullable=False, default="general", index=True)
    priorite = db.Column(db.String(20), nullable=False, default="warn", index=True)
    statut = db.Column(db.String(20), nullable=False, default="ouvert", index=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)
    echeance = db.Column(db.Date, nullable=True, index=True)
    lien_url = db.Column(db.String(500), nullable=True)
    is_private = db.Column(db.Boolean, default=False, nullable=False, index=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    done_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User")


QUESTIONNAIRE_TYPES = [
    ("autre", "Autre"),
    ("satisfaction", "Satisfaction"),
    ("avant", "Avant (état initial)"),
    ("apres", "Après (état final)"),
    # Un seul questionnaire, rempli au début puis à la fin par les mêmes personnes.
    ("avant_apres", "Avant et après (rempli deux fois)"),
]
QUESTIONNAIRE_TYPES_DICT = dict(QUESTIONNAIRE_TYPES)


class Questionnaire(db.Model):
    __tablename__ = "questionnaire"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    # Nature du questionnaire (satisfaction / avant / après…) pour le dépouillement.
    type_questionnaire = db.Column(db.String(30), nullable=False, default="autre")
    # Rattachement optionnel à un projet (mesure d'impact d'un projet).
    projet_id = db.Column(db.Integer, db.ForeignKey("projet.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    projet = db.relationship("Projet")

    @property
    def type_label(self):
        return QUESTIONNAIRE_TYPES_DICT.get(self.type_questionnaire or "autre", self.type_questionnaire or "—")

    secteurs = db.relationship("QuestionnaireSecteur", backref="questionnaire", cascade="all, delete-orphan")
    ateliers = db.relationship("QuestionnaireAtelier", backref="questionnaire", cascade="all, delete-orphan")
    questions = db.relationship("Question", backref="questionnaire", cascade="all, delete-orphan")
    response_groups = db.relationship("QuestionnaireResponseGroup", backref="questionnaire", cascade="all, delete-orphan")


class QuestionnaireSecteur(db.Model):
    __tablename__ = "questionnaire_secteur"
    id = db.Column(db.Integer, primary_key=True)
    questionnaire_id = db.Column(db.Integer, db.ForeignKey("questionnaire.id", ondelete="CASCADE"), nullable=False)
    secteur = db.Column(db.String(80), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("questionnaire_id", "secteur", name="uq_questionnaire_secteur"),
    )


class QuestionnaireAtelier(db.Model):
    __tablename__ = "questionnaire_atelier"
    id = db.Column(db.Integer, primary_key=True)
    questionnaire_id = db.Column(db.Integer, db.ForeignKey("questionnaire.id", ondelete="CASCADE"), nullable=False)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("questionnaire_id", "atelier_id", name="uq_questionnaire_atelier"),
    )


class Question(db.Model):
    __tablename__ = "question"
    id = db.Column(db.Integer, primary_key=True)
    questionnaire_id = db.Column(db.Integer, db.ForeignKey("questionnaire.id", ondelete="CASCADE"), nullable=False)
    label = db.Column(db.String(255), nullable=False)
    kind = db.Column(db.String(30), nullable=False, default="text")  # scale/yesno/multi/text
    is_required = db.Column(db.Boolean, default=False)
    position = db.Column(db.Integer, nullable=False, default=0)
    options_json = db.Column(db.Text, nullable=True)

    responses = db.relationship("QuestionResponse", backref="question", cascade="all, delete-orphan")


class QuestionnaireResponseGroup(db.Model):
    __tablename__ = "questionnaire_response_group"
    id = db.Column(db.Integer, primary_key=True)
    questionnaire_id = db.Column(db.Integer, db.ForeignKey("questionnaire.id", ondelete="CASCADE"), nullable=False)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id"), nullable=True, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id"), nullable=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id"), nullable=True)
    secteur = db.Column(db.String(80), nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    participant = db.relationship("Participant")
    session = db.relationship("SessionActivite")
    atelier = db.relationship("AtelierActivite")


class QuestionResponse(db.Model):
    __tablename__ = "question_response"
    id = db.Column(db.Integer, primary_key=True)
    response_group_id = db.Column(
        db.Integer,
        db.ForeignKey("questionnaire_response_group.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id = db.Column(db.Integer, db.ForeignKey("question.id", ondelete="CASCADE"), nullable=False)
    value_text = db.Column(db.Text, nullable=True)
    value_number = db.Column(db.Float, nullable=True)
    value_json = db.Column(db.Text, nullable=True)

    response_group = db.relationship("QuestionnaireResponseGroup")


class Participant(db.Model):
    __tablename__ = "participant"
    id = db.Column(db.Integer, primary_key=True)

    nom = db.Column(db.String(120), nullable=False)
    prenom = db.Column(db.String(120), nullable=False)
    adresse = db.Column(db.String(255), nullable=True)
    ville = db.Column(db.String(120), nullable=True)
    email = db.Column(db.String(180), nullable=True)
    telephone = db.Column(db.String(60), nullable=True)
    genre = db.Column(db.String(20), nullable=True)
    date_naissance = db.Column(db.Date, nullable=True)
    # Import historique : une année connue n'est pas une date au 1er janvier.
    annee_naissance = db.Column(db.Integer, nullable=True)
    # Champs legacy insertion : conservés temporairement pour migration douce.
    # La source cible doit désormais vivre dans les tables dédiées du module insertion.
    pays_origine = db.Column(db.String(120), nullable=True)
    titre_sejour_type = db.Column(db.String(120), nullable=True)
    date_entree_dispositif = db.Column(db.Date, nullable=True)
    date_sortie_dispositif = db.Column(db.Date, nullable=True)
    diplome_obtenu = db.Column(db.String(180), nullable=True)
    cir_obtenu = db.Column(db.Boolean, nullable=True)

    # Code apprenant sur le portail externe (idempotent : 1 code par participant).
    portail_code = db.Column(db.String(120), nullable=True, index=True)

    # Type de public (ex: H/S/B/A/P). Par défaut: H
    type_public = db.Column(db.String(2), nullable=False, default="H")

    # Bénévole du centre (SENACS « vitalité démocratique », valorisation compte 87).
    est_benevole = db.Column(db.Boolean, nullable=False, default=False, index=True)

    # Statut « inscription annuelle » : une fiche créée depuis un bulletin de
    # rentrée reste « attente_premiere_participation » tant que la personne
    # n'a pas été pointée présente une première fois. La bascule vers
    # « actif » est automatique (voir app.services.inscriptions_annuelles).
    statut_inscription = db.Column(db.String(40), nullable=False, default="actif", index=True)

    quartier_id = db.Column(db.Integer, db.ForeignKey("quartier.id"), nullable=True)
    quartier = db.relationship("Quartier")

    # --- Droit à l'image (consentement RGPD dématérialisé) ---
    # Statuts: non_renseigne / accepte / refuse.
    # Preuve dématérialisée = statut + date + agent qui l'a recueilli.
    droit_image_statut = db.Column(db.String(20), nullable=False, default="non_renseigne")
    droit_image_date = db.Column(db.Date, nullable=True)
    droit_image_recueilli_par = db.Column(db.String(180), nullable=True)

    # Foyer (famille) : rapproche des participants pour l'adhésion familiale.
    foyer_id = db.Column(db.Integer, db.ForeignKey("foyer.id"), nullable=True, index=True)
    foyer = db.relationship("Foyer", back_populates="membres")

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    # Pour permettre la création "en avance" (avant toute présence) tout en respectant
    # le cloisonnement par secteur en rôle responsable_secteur.
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    # Dernier envoi au portail CSAT : voir app/services/export_csat.py.
    exported_csat_at = db.Column(db.DateTime, nullable=True)
    created_secteur = db.Column(db.String(80), nullable=True)

    # --- Géolocalisation (carte des habitants) -------------------------------
    # Coordonnées issues du géocodage de l'adresse via la Base Adresse
    # Nationale. ENTIÈREMENT FACULTATIF : NULL = participant « non localisé »
    # (jamais bloquant). ``geocode_query`` mémorise la dernière adresse résolue
    # (détection de changement, évite de re-géocoder inutilement) et
    # ``geocoded_at`` l'horodatage de la dernière résolution.
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    geocode_precision = db.Column(db.String(20), nullable=True)
    geocode_score = db.Column(db.Float, nullable=True)
    geocoded_at = db.Column(db.DateTime, nullable=True)
    geocode_query = db.Column(db.String(255), nullable=True)

    @property
    def attend_premiere_participation(self) -> bool:
        """Fiche créée par une inscription annuelle, jamais encore pointée."""
        return (self.statut_inscription or "actif") == STATUT_PARTICIPANT_ATTENTE

    @property
    def statut_inscription_label(self) -> str:
        return STATUTS_PARTICIPANT_LABELS.get(
            self.statut_inscription or STATUT_PARTICIPANT_ACTIF, self.statut_inscription
        )

    @property
    def code_pseudonyme(self):
        """Code des exports pseudonymisés (« P-7K3Q9X »), ou None s'il n'en a pas."""
        if self.id is None:
            return None
        return (db.session.query(CodePseudonyme.code)
                .filter(CodePseudonyme.participant_id == self.id).scalar())

    @property
    def is_qpv(self):
        """La personne habite-t-elle un quartier prioritaire ?

        Le champ ``Quartier.qpv`` fait foi. Les recherches de sous-chaîne qui
        suivent ne sont qu'un repli pour une base dont les quartiers n'ont
        pas encore reçu leur QPV : elles ne reconnaissent pas un quartier
        nommé « Cavée de Senlis », qui est pourtant aux Hauts de Creil.
        """
        if not self.quartier:
            return False
        if (getattr(self.quartier, "qpv", None) or "").strip():
            return True
        if self.quartier.is_qpv:
            return True
        nom = (self.quartier.nom or "").strip().lower()
        if "qpv" in nom:
            return True
        # Dernier recours : un quartier de la ville siège dont le nom cite
        # un QPV suivi ou un quartier distingué (réglages du territoire).
        from app.services.territoire import territoire

        terr = territoire()
        return terr.habite_ville_siege(self.quartier.ville) and terr.nomme_un_qpv(self.quartier.nom, self.quartier.ville)

    def age_au(self, reference: date | None = None):
        """Âge révolu à une date de référence (par défaut aujourd'hui).

        Utilisé par les bilans et indicateurs pour figer l'âge à la fin de la
        période analysée : un bilan d'une année passée ne doit pas dériver avec
        le temps. Pour une période = année civile, l'âge au 31/12 coïncide avec
        la convention SENACS (année - année de naissance)."""
        reference = reference or date.today()
        if not self.date_naissance:
            # Une année seule donne un âge certain au 31/12, pas à une autre date.
            if self.annee_naissance and (reference.month, reference.day) == (12, 31):
                return reference.year - self.annee_naissance
            return None
        years = reference.year - self.date_naissance.year
        if (reference.month, reference.day) < (self.date_naissance.month, self.date_naissance.day):
            years -= 1
        return years

    @property
    def age(self):
        return self.age_au(date.today())

    @property
    def current_insertion_parcours(self):
        today = date.today()
        rows = sorted(
            list(getattr(self, "insertion_parcours", []) or []),
            key=lambda row: ((row.date_entree or date.min), row.id or 0),
            reverse=True,
        )
        for row in rows:
            start_ok = row.date_entree is None or row.date_entree <= today
            end_ok = row.date_sortie is None or row.date_sortie >= today
            if start_ok and end_ok:
                return row
        return rows[0] if rows else None


    @property
    def current_insertion_positionnement(self):
        rows = sorted(
            list(getattr(self, "insertion_positionnements", []) or []),
            key=lambda row: ((row.date_positionnement or date.min), row.id or 0),
            reverse=True,
        )
        return rows[0] if rows else None


class InsertionDispositifRef(db.Model):
    __tablename__ = "insertion_dispositif_ref"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(180), nullable=False, unique=True, index=True)
    code = db.Column(db.String(80), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    def __repr__(self) -> str:
        return f"<InsertionDispositifRef {self.label}>"


class InsertionPrescripteurRef(db.Model):
    __tablename__ = "insertion_prescripteur_ref"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(180), nullable=False, unique=True, index=True)
    code = db.Column(db.String(80), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    def __repr__(self) -> str:
        return f"<InsertionPrescripteurRef {self.label}>"


class InsertionTitreSejourTypeRef(db.Model):
    __tablename__ = "insertion_titre_sejour_type_ref"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(180), nullable=False, unique=True, index=True)
    code = db.Column(db.String(80), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    def __repr__(self) -> str:
        return f"<InsertionTitreSejourTypeRef {self.label}>"


class InsertionDiplomeRef(db.Model):
    __tablename__ = "insertion_diplome_ref"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(180), nullable=False, unique=True, index=True)
    code = db.Column(db.String(80), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    def __repr__(self) -> str:
        return f"<InsertionDiplomeRef {self.label}>"


class InsertionNiveauRef(db.Model):
    __tablename__ = "insertion_niveau_ref"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(180), nullable=False, unique=True, index=True)
    code = db.Column(db.String(80), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    def __repr__(self) -> str:
        return f"<InsertionNiveauRef {self.label}>"


class CodePseudonyme(db.Model):
    """Table de correspondance fiche ↔ code des exports pseudonymisés.

    Table à part plutôt que colonne sur participant : la correspondance est
    ce qui rend des données pseudonymisées réidentifiables, elle se garde à
    l'écart des fiches ; et la table participant reste inchangée pour les
    bases et les outils qui la lisent. Voir app/services/code_pseudonyme.py.
    """

    __tablename__ = "participant_code_pseudonyme"
    __table_args__ = (db.Index("uq_participant_code_pseudonyme_code", "code", unique=True),)

    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"),
                               primary_key=True)
    code = db.Column(db.String(12), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class ParticipantInsertionProfile(db.Model):
    __tablename__ = "participant_insertion_profile"
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), primary_key=True)
    pays_origine = db.Column(db.String(120), nullable=True)
    cir_obtenu = db.Column(db.Boolean, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)

    participant = db.relationship(
        "Participant",
        backref=db.backref("insertion_profile", uselist=False, cascade="all, delete-orphan", passive_deletes=True),
    )
    created_by = db.relationship("User", foreign_keys=[created_by_user_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_user_id])


class ParticipantInsertionParcours(db.Model):
    __tablename__ = "participant_insertion_parcours"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    dispositif_id = db.Column(db.Integer, db.ForeignKey("insertion_dispositif_ref.id"), nullable=True)
    prescripteur_id = db.Column(db.Integer, db.ForeignKey("insertion_prescripteur_ref.id"), nullable=True)
    titre_sejour_type_id = db.Column(db.Integer, db.ForeignKey("insertion_titre_sejour_type_ref.id"), nullable=True)
    date_debut_titre_sejour = db.Column(db.Date, nullable=True)
    date_expiration_titre_sejour = db.Column(db.Date, nullable=True)
    date_entree = db.Column(db.Date, nullable=True)
    date_sortie = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    legacy_source = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)

    participant = db.relationship(
        "Participant",
        backref=db.backref("insertion_parcours", cascade="all, delete-orphan", passive_deletes=True),
    )
    dispositif = db.relationship("InsertionDispositifRef", backref=db.backref("parcours", lazy=True))
    prescripteur = db.relationship("InsertionPrescripteurRef", backref=db.backref("parcours", lazy=True))
    titre_sejour_type = db.relationship("InsertionTitreSejourTypeRef", backref=db.backref("parcours", lazy=True))
    created_by = db.relationship("User", foreign_keys=[created_by_user_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_user_id])


class ParticipantInsertionPositionnement(db.Model):
    __tablename__ = "participant_insertion_positionnement"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    parcours_id = db.Column(db.Integer, db.ForeignKey("participant_insertion_parcours.id", ondelete="SET NULL"), nullable=True, index=True)
    niveau_id = db.Column(db.Integer, db.ForeignKey("insertion_niveau_ref.id"), nullable=True)
    date_positionnement = db.Column(db.Date, nullable=True)
    type_positionnement = db.Column(db.String(32), nullable=False, default="entree")
    commentaire = db.Column(db.Text, nullable=True)
    legacy_source = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)

    participant = db.relationship(
        "Participant",
        backref=db.backref("insertion_positionnements", cascade="all, delete-orphan", passive_deletes=True),
    )
    parcours = db.relationship("ParticipantInsertionParcours", backref=db.backref("positionnements", lazy=True))
    niveau = db.relationship("InsertionNiveauRef", backref=db.backref("positionnements", lazy=True))
    created_by = db.relationship("User", foreign_keys=[created_by_user_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_user_id])


class ParticipantInsertionCertification(db.Model):
    __tablename__ = "participant_insertion_certification"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    parcours_id = db.Column(db.Integer, db.ForeignKey("participant_insertion_parcours.id", ondelete="SET NULL"), nullable=True, index=True)
    diplome_id = db.Column(db.Integer, db.ForeignKey("insertion_diplome_ref.id"), nullable=True)
    niveau_id = db.Column(db.Integer, db.ForeignKey("insertion_niveau_ref.id"), nullable=True)
    date_passage = db.Column(db.Date, nullable=True)
    date_obtention = db.Column(db.Date, nullable=True)
    resultat = db.Column(db.String(32), nullable=True)
    commentaire = db.Column(db.Text, nullable=True)
    legacy_source = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)

    participant = db.relationship(
        "Participant",
        backref=db.backref("insertion_certifications", cascade="all, delete-orphan", passive_deletes=True),
    )
    parcours = db.relationship("ParticipantInsertionParcours", backref=db.backref("certifications", lazy=True))
    diplome = db.relationship("InsertionDiplomeRef", backref=db.backref("certifications", lazy=True))
    niveau = db.relationship("InsertionNiveauRef", backref=db.backref("certifications", lazy=True))
    created_by = db.relationship("User", foreign_keys=[created_by_user_id])
    updated_by = db.relationship("User", foreign_keys=[updated_by_user_id])


class AtelierActivite(db.Model):
    __tablename__ = "atelier_activite"
    id = db.Column(db.Integer, primary_key=True)
    secteur = db.Column(db.String(80), nullable=False, index=True)
    nom = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    type_atelier = db.Column(db.String(30), nullable=False, default="COLLECTIF")
    # COLLECTIF: nb places. INDIVIDUEL_MENSUEL: heures dispo / mois.
    capacite_defaut = db.Column(db.Integer, nullable=True)
    heures_dispo_defaut_mois = db.Column(db.Float, nullable=True)
    duree_defaut_minutes = db.Column(db.Integer, nullable=True)

    motifs_json = db.Column(db.Text, nullable=True)  # liste JSON de motifs (dropdown)

    # Atelier intersecteur : visible et utilisable par TOUS les secteurs
    # (animation globale, temps forts partagés). Le champ ``secteur`` devient
    # alors le secteur d'IMPUTATION des statistiques, choisi à la création —
    # pas forcément celui de la personne qui crée.
    est_intersecteur = db.Column(db.Boolean, nullable=False, default=False, index=True)

    #: Salle de référence : la séance créée s'y attache toute seule, et
    #: reste modifiable au cas par cas (sortie, salle occupée, hors les
    #: murs). C'est ce réglage qui évite d'ouvrir l'écran de réservation
    #: pour chaque atelier interne.
    espace_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="SET NULL"), nullable=True, index=True)
    modele_docx_collectif = db.Column(db.String(255), nullable=True)
    modele_docx_individuel = db.Column(db.String(255), nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow)

    # Statut métier + soft-delete
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)

    # Continuité statistique (ex: atelier renommé d'une année à l'autre)
    continuity_parent_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id"), nullable=True, index=True)
    continuity_parent = db.relationship(
        "AtelierActivite",
        remote_side=[id],
        foreign_keys=[continuity_parent_id],
        post_update=True,
        backref=db.backref("continuity_children", lazy="dynamic"),
    )

    sessions = db.relationship("SessionActivite", backref="atelier", cascade="all, delete-orphan")
    competences = db.relationship(
        "Competence",
        secondary=atelier_competence,
        backref=db.backref("ateliers", lazy="dynamic"),
    )
    modules = db.relationship(
        "PedagogieModule",
        secondary=atelier_module,
        backref=db.backref("ateliers", lazy="dynamic"),
    )

    def motifs(self):
        try:
            return json.loads(self.motifs_json or "[]")
        except Exception:
            return []

    @property
    def types_public(self) -> list[str]:
        """Types de public déclarés (codes, dans l'ordre des bilans)."""
        from app.services.types_public import types_declares
        return types_declares(self.id) if self.id else []


class AtelierTypePublic(db.Model):
    """Type de public déclaré pour un atelier (familles, jeunes…).

    Case « type de public » des bilans de financeurs (Contrat de ville…) :
    c'est une intention déclarée par l'équipe, pas un calcul — un atelier
    parents-enfants est « familles » même un jour où seuls des adultes
    viennent. Table à part plutôt que colonne sur atelier_activite : les
    tests de reprise d'anciens schémas insèrent des ateliers avec le modèle
    courant. Voir app/services/types_public.py.
    """

    __tablename__ = "atelier_type_public"

    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"),
                           primary_key=True)
    type_public = db.Column(db.String(30), primary_key=True)


class SessionActivite(db.Model):
    __tablename__ = "session_activite"
    id = db.Column(db.Integer, primary_key=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id"), nullable=False, index=True)
    #: Secteur d'IMPUTATION de la séance : c'est lui qui décide dans quelles
    #: statistiques la séance et ses présences sont comptées. Il vaut par
    #: défaut le secteur de l'atelier, mais peut être changé séance par séance
    #: (ex. animer une séance pour un autre secteur : elle compte alors pour
    #: ce secteur-là, pas pour le sien). L'accès reste ouvert aux deux
    #: secteurs concernés — voir _session_est_accessible.
    secteur = db.Column(db.String(80), nullable=False, index=True)
    session_type = db.Column(db.String(30), nullable=False, default="COLLECTIF")
    # COLLECTIF
    date_session = db.Column(db.Date, nullable=True, index=True)
    heure_debut = db.Column(db.String(10), nullable=True)
    heure_fin = db.Column(db.String(10), nullable=True)
    # Libellé source conservé sans conversion arbitraire M/AM/ME en heures.
    creneau_source = db.Column(db.String(80), nullable=True)
    #: Salle où se déroule la séance. Dès qu'elle est renseignée, une
    #: ``Occupation`` est créée automatiquement : la salle devient
    #: indisponible pour toute autre séance, réunion ou location.
    espace_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="SET NULL"), nullable=True, index=True)
    capacite = db.Column(db.Integer, nullable=True)
    statut = db.Column(db.String(20), nullable=False, default="realisee")  # realisee / annulee

    # INDIVIDUEL_MENSUEL (rdv)
    rdv_date = db.Column(db.Date, nullable=True, index=True)
    rdv_debut = db.Column(db.String(10), nullable=True)
    rdv_fin = db.Column(db.String(10), nullable=True)
    duree_minutes = db.Column(db.Integer, nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow)
    consommation_config_id = db.Column(
        db.Integer,
        db.ForeignKey("materiel_consommation_config.id"),
        nullable=True,
        index=True,
    )

    # Soft-delete (safe during tests)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)

    # KIOSQUE (public) : émargement via /kiosk sans exposer l'app complète
    kiosk_open = db.Column(db.Boolean, default=False, index=True)
    kiosk_pin = db.Column(db.String(10), nullable=True, index=True)
    kiosk_token = db.Column(db.String(64), nullable=True, index=True)
    kiosk_opened_at = db.Column(db.DateTime, nullable=True)

    #: Durée de validité d'un pointage tablette (code, lien, QR code) : le lien
    #: peut circuler hors du centre (tunnel « hors les murs »), il s'éteint seul.
    KIOSQUE_DUREE = timedelta(hours=12)

    @property
    def kiosk_expire_le(self):
        """Fin de validité (UTC naïf) du pointage ouvert, sinon None."""
        if not self.kiosk_open or not self.kiosk_opened_at:
            return None
        return self.kiosk_opened_at + self.KIOSQUE_DUREE

    @property
    def kiosk_etat(self) -> str:
        """« ouvert », « expire » (ouvert il y a plus de 12 h, ou date
        d'ouverture inconnue : code et QR code ne fonctionnent plus) ou « ferme ».
        Même règle que le kiosque (app/kiosk/routes._active_kiosks)."""
        if not self.kiosk_open:
            return "ferme"
        fin = self.kiosk_expire_le
        return "ouvert" if fin is not None and utcnow() < fin else "expire"

    @property
    def kiosk_expire_heure(self) -> str:
        """Heure locale du serveur (« 21:35 ») de fin de validité."""
        fin = self.kiosk_expire_le
        if fin is None:
            return ""
        from datetime import timezone
        return fin.replace(tzinfo=timezone.utc).astimezone().strftime("%H:%M")

    # Pont manuel CSAT (portail sans API) : date de dernière inclusion dans
    # l'export « Sessions ». NULL = jamais exportée, remonte dans le prochain export.
    exported_csat_at = db.Column(db.DateTime, nullable=True)

    # Séance « événementielle » (fête de quartier, temps fort, sortie…) :
    # comptée à part dans le volet événementiel du SENACS.
    est_evenement = db.Column(db.Boolean, nullable=False, default=False, index=True)

    # Volet pédagogique porté par la séance (saisi par l'animateur·rice) :
    # intention préparée avant, bilan qualitatif et observations après.
    intention_seance = db.Column(db.String(255), nullable=True)
    intention_seance_detail = db.Column(db.Text, nullable=True)
    bilan_qualitatif = db.Column(db.Text, nullable=True)
    pertinence = db.Column(db.String(30), nullable=True)
    difficulte = db.Column(db.String(30), nullable=True)
    participation_groupe = db.Column(db.String(30), nullable=True)
    a_reprendre = db.Column(db.Boolean, nullable=True)
    commentaire_pedagogique = db.Column(db.Text, nullable=True)

    presences = db.relationship("PresenceActivite", backref="session", cascade="all, delete-orphan")
    competences = db.relationship(
        "Competence",
        secondary=session_competence,
        backref=db.backref("sessions", lazy="dynamic"),
    )
    modules = db.relationship(
        "PedagogieModule",
        secondary=session_module,
        backref=db.backref("sessions", lazy="dynamic"),
    )
    materiels = db.relationship("SessionMateriel", backref="session", cascade="all, delete-orphan")
    consommation_config = db.relationship(
        "MaterielConsommationConfig",
        backref="sessions",
        lazy="joined",
    )

    @property
    def date_reference(self):
        return self.rdv_date or self.date_session

    @property
    def duree_heures(self):
        if self.duree_minutes:
            return self.duree_minutes / 60

        if self.heure_debut and self.heure_fin:
            try:
                h1, m1 = map(int, self.heure_debut.split(":"))
                h2, m2 = map(int, self.heure_fin.split(":"))
                return ((h2 * 60 + m2) - (h1 * 60 + m1)) / 60
            except Exception:
                return 1

        return 1


class MaterielType(db.Model):
    __tablename__ = "materiel_type"
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    actif = db.Column(db.Boolean, default=True, nullable=False)
    ordre = db.Column(db.Integer, default=0, nullable=False)


class MaterielConsommationConfig(db.Model):
    __tablename__ = "materiel_consommation_config"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(120), nullable=False)
    date_debut = db.Column(db.Date, nullable=False, index=True)
    date_fin = db.Column(db.Date, nullable=True, index=True)
    co2_kg_par_kwh = db.Column(db.Float, nullable=False, default=0.06)
    actif = db.Column(db.Boolean, default=True, nullable=False, index=True)
    notes = db.Column(db.Text, nullable=True)
    lignes = db.relationship("MaterielConsommationLigne", backref="config", cascade="all, delete-orphan")


class MaterielConsommationLigne(db.Model):
    __tablename__ = "materiel_consommation_ligne"
    id = db.Column(db.Integer, primary_key=True)
    config_id = db.Column(db.Integer, db.ForeignKey("materiel_consommation_config.id"), nullable=False, index=True)
    materiel_id = db.Column(db.Integer, db.ForeignKey("materiel_type.id"), nullable=False, index=True)
    watts = db.Column(db.Float, nullable=False, default=0.0)
    materiel = db.relationship("MaterielType")


class SessionMateriel(db.Model):
    __tablename__ = "session_materiel"
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id"), nullable=False, index=True)
    materiel_id = db.Column(db.Integer, db.ForeignKey("materiel_type.id"), nullable=False, index=True)
    quantite = db.Column(db.Integer, nullable=False, default=1)
    materiel = db.relationship("MaterielType")


class SessionScheduleEditLog(db.Model):
    __tablename__ = "session_schedule_edit_log"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="SET NULL"), nullable=True, index=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)

    old_date = db.Column(db.Date, nullable=True)
    old_start = db.Column(db.String(10), nullable=True)
    old_end = db.Column(db.String(10), nullable=True)

    new_date = db.Column(db.Date, nullable=True)
    new_start = db.Column(db.String(10), nullable=True)
    new_end = db.Column(db.String(10), nullable=True)

    reason = db.Column(db.Text, nullable=False)
    edited_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    edited_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    session = db.relationship("SessionActivite")
    atelier = db.relationship("AtelierActivite")
    editor = db.relationship("User")

class AtelierCapaciteMois(db.Model):
    __tablename__ = "atelier_capacite_mois"
    id = db.Column(db.Integer, primary_key=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id"), nullable=False)
    annee = db.Column(db.Integer, nullable=False)
    mois = db.Column(db.Integer, nullable=False)
    heures_dispo = db.Column(db.Float, nullable=False, default=0.0)
    locked = db.Column(db.Boolean, default=False)

    __table_args__ = (
        db.UniqueConstraint("atelier_id", "annee", "mois", name="uq_atelier_capacite_mois"),
    )


ORIGINE_KIOSQUE = "kiosque"
ORIGINE_PERSONNEL = "personnel"
#: Présence ancienne dont l'origine ne peut pas être établie (fichier de
#: signature purgé, pointage sans signature antérieur au suivi de l'origine).
#: Traitée comme une présence de kiosque tant que l'équipe ne l'a pas validée.
ORIGINE_INDETERMINEE = "indeterminee"
ORIGINES_A_VALIDER = (ORIGINE_KIOSQUE, ORIGINE_INDETERMINEE)


class PresenceActivite(db.Model):
    __tablename__ = "presence_activite"
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id"), nullable=False)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id"), nullable=False, index=True)
    participant = db.relationship("Participant")
    consommations_materiel = db.relationship(
        "PresenceMaterielConsommation",
        backref="presence",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    # Motif (liste + autre)
    motif = db.Column(db.String(180), nullable=True)
    motif_autre = db.Column(db.String(255), nullable=True)

    # Statut de présence : présent / en retard / absent excusé.
    presence_type = db.Column(db.String(20), nullable=False, default="present")

    # signature: stockée en fichier (temp), ici juste le chemin
    signature_path = db.Column(db.String(255), nullable=True)

    # Signature à distance : jeton personnel à usage unique envoyé au
    # participant (lien /signer/<jeton>). Effacé dès que la signature est
    # posée — le lien ne fonctionne qu'une fois.
    signature_token = db.Column(db.String(64), nullable=True, unique=True, index=True)

    # Qui a créé la présence : « personnel » (compte connecté, tracé),
    # « kiosque » (la personne elle-même, page publique) ou « indeterminee »
    # (ancienne présence dont l'origine n'est plus établissable). Seule une
    # présence du personnel (ou validée par lui) ouvre la MODIFICATION de la
    # fiche au secteur de la séance ; les autres n'ouvrent que la lecture.
    # L'origine est indépendante du fichier de signature (purgeable).
    origine = db.Column(db.String(20), nullable=True, default="personnel", server_default="personnel")
    # Qui a validé une présence de kiosque ou d'origine indéterminée, et quand.
    validee_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    validee_le = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow)

    __table_args__ = (
        db.UniqueConstraint("session_id", "participant_id", name="uq_presence_session_participant"),
    )


STATUTS_INSCRIPTION = ["inscrit", "attente", "annule"]
STATUTS_INSCRIPTION_LABELS = {
    "inscrit": "Inscrit·e",
    "attente": "Liste d'attente",
    "annule": "Annulée",
}


class HistoricalImportBatch(db.Model):
    """Un lot validé, atomique. Les prévisualisations restent hors base."""
    __tablename__ = "historical_import_batch"
    id = db.Column(db.String(36), primary_key=True)
    file_hash = db.Column(db.String(64), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    secteurs_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"))
    plan_digest = db.Column(db.String(64), nullable=False)
    decisions_json = db.Column(db.Text, nullable=False)
    summary_json = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint("file_hash", name="uq_historical_file"),)


class HistoricalImportSource(db.Model):
    """Preuve de chaque ligne/cellule, y compris les exclusions explicites."""
    __tablename__ = "historical_import_source"
    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(db.String(36), db.ForeignKey("historical_import_batch.id"), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    source_key = db.Column(db.String(255), nullable=False)
    source_sheet = db.Column(db.String(100), nullable=True)
    source_row = db.Column(db.Integer, nullable=True)
    source_column = db.Column(db.Integer, nullable=True)
    source_cell = db.Column(db.String(30), nullable=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"), index=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="SET NULL"))
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="SET NULL"))
    presence_id = db.Column(db.Integer, db.ForeignKey("presence_activite.id", ondelete="SET NULL"))
    created_target = db.Column(db.Boolean, nullable=False, default=False)
    raw_json = db.Column(db.Text, nullable=False)
    decision_json = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint("batch_id", "kind", "source_key", name="uq_historical_source"),)


class ImportLot(db.Model):
    """Un import Excel du quotidien (présences, annuaire), pour pouvoir l'annuler.

    Retient la sauvegarde faite juste avant, ce que l'import a créé et ce
    qu'il a modifié (valeur d'avant, valeur posée) : l'annulation retire
    exactement cela, sans toucher à ce que l'équipe a saisi depuis — ce que
    ferait une restauration de sauvegarde. Service : app/services/imports_lots.py.
    """
    __tablename__ = "import_lot"
    id = db.Column(db.Integer, primary_key=True)
    #: « presences_excel » (Administration > Import Excel) ou « annuaire »
    #: (Participants > Importer).
    nature = db.Column(db.String(40), nullable=False, index=True)
    fichier = db.Column(db.String(255), nullable=True)
    cree_le = db.Column(db.DateTime, default=utcnow, nullable=False)
    cree_par_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    #: Nom du lot de sauvegarde fait juste avant l'import.
    sauvegarde = db.Column(db.String(255), nullable=True)
    #: {"participants": [ids], "presences": [...], "sessions": [...],
    #:  "ateliers": [...], "quartiers": [...], "modifications": [...]}
    elements_json = db.Column(db.Text, nullable=False, default="{}")
    annule_le = db.Column(db.DateTime, nullable=True)
    annule_par_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    #: Compte rendu de l'annulation : retiré, conservé (et pourquoi).
    annulation_json = db.Column(db.Text, nullable=True)


class InscriptionActivite(db.Model):
    """Inscription PRÉALABLE à une activité — l'étage « avant la séance ».

    Deux portées :
    - ``session_id`` renseigné : inscription à une séance précise (sortie,
      événement à places limitées) ;
    - ``session_id`` vide : inscription à l'atelier pour la période (les
      habitué·es attendu·es à chaque séance).

    La jauge s'appuie sur la capacité existante (séance, sinon atelier) :
    au-delà, l'inscription bascule en liste d'attente ; une annulation
    promeut automatiquement le plus ancien de la liste d'attente.
    L'émargement se pré-remplit depuis les inscrits (« pointer présent »).
    """
    __tablename__ = "inscription_activite"

    id = db.Column(db.Integer, primary_key=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="CASCADE"), nullable=True, index=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)

    statut = db.Column(db.String(20), nullable=False, default="inscrit", index=True)
    commentaire = db.Column(db.String(255), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    atelier = db.relationship(
        "AtelierActivite",
        backref=db.backref("inscriptions", cascade="all, delete-orphan", passive_deletes=True),
    )
    session = db.relationship(
        "SessionActivite",
        backref=db.backref("inscriptions", cascade="all, delete-orphan", passive_deletes=True),
    )
    participant = db.relationship(
        "Participant",
        backref=db.backref("inscriptions_activite", cascade="all, delete-orphan", passive_deletes=True),
    )

    __table_args__ = (
        db.Index("ix_inscription_activite_cible", "atelier_id", "session_id", "statut"),
    )

    @property
    def statut_label(self):
        return STATUTS_INSCRIPTION_LABELS.get(self.statut, self.statut)


class PresenceMaterielConsommation(db.Model):
    """Consommation individuelle figée pour une présence.

    Le référentiel matériel peut évoluer dans le temps. Les watts, la durée,
    les kWh et le CO2 sont donc copiés au moment du calcul pour que les
    anciennes feuilles d'émargement ne changent pas rétroactivement.
    """

    __tablename__ = "presence_materiel_consommation"

    id = db.Column(db.Integer, primary_key=True)
    presence_id = db.Column(db.Integer, db.ForeignKey("presence_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    materiel_id = db.Column(db.Integer, db.ForeignKey("materiel_type.id", ondelete="SET NULL"), nullable=True, index=True)

    quantite = db.Column(db.Integer, nullable=False, default=1)
    materiel_nom_snapshot = db.Column(db.String(120), nullable=True)
    watts_snapshot = db.Column(db.Float, nullable=False, default=0.0)
    duree_minutes_snapshot = db.Column(db.Integer, nullable=False, default=60)
    kwh_snapshot = db.Column(db.Float, nullable=False, default=0.0)
    co2_kg_snapshot = db.Column(db.Float, nullable=False, default=0.0)
    co2_kg_par_kwh_snapshot = db.Column(db.Float, nullable=False, default=0.06)
    mode_calcul = db.Column(db.String(40), nullable=False, default="manuel")
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    materiel = db.relationship("MaterielType")
    session = db.relationship("SessionActivite")
    participant = db.relationship("Participant")

    __table_args__ = (
        db.UniqueConstraint("presence_id", "materiel_id", "mode_calcul", name="uq_presence_materiel_conso_ligne"),
    )


class Evaluation(db.Model):
    __tablename__ = "evaluation"
    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id"), nullable=False)
    competence_id = db.Column(db.Integer, db.ForeignKey("competence.id"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id"), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    etat = db.Column(db.Integer, nullable=False, default=0)  # échelle : app/services/acquis.py
    date_evaluation = db.Column(db.Date, nullable=False, default=date.today)
    commentaire = db.Column(db.Text, nullable=True)

    participant = db.relationship("Participant")
    competence = db.relationship("Competence")
    session = db.relationship("SessionActivite")
    user = db.relationship("User")

    __table_args__ = (
        db.UniqueConstraint("participant_id", "competence_id", "session_id", name="uq_eval_participant_competence_session"),
    )


class PasseportNote(db.Model):
    __tablename__ = "passeport_note"

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="SET NULL"), nullable=True, index=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)
    categorie = db.Column(db.String(60), nullable=False, default="journal", index=True)
    contenu = db.Column(db.Text, nullable=False)
    # Figure sur la feuille remise à la personne. Non par défaut : une note
    # est écrite pour l'équipe tant que quelqu'un n'a pas décidé du contraire.
    partage_personne = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    participant = db.relationship("Participant")
    session = db.relationship("SessionActivite")
    user = db.relationship("User")


class PasseportPieceJointe(db.Model):
    __tablename__ = "passeport_piece_jointe"

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="SET NULL"), nullable=True, index=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)
    categorie = db.Column(db.String(60), nullable=False, default="atelier", index=True)
    titre = db.Column(db.String(255), nullable=True)
    file_path = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(120), nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, index=True)

    participant = db.relationship("Participant")
    session = db.relationship("SessionActivite")
    user = db.relationship("User")


class ObjectifSuivi(db.Model):
    __tablename__ = "objectif_suivi"

    id = db.Column(db.Integer, primary_key=True)
    objectif_id = db.Column(db.Integer, db.ForeignKey("objectif.id"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id"), nullable=False, index=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id"), nullable=True, index=True)

    mode = db.Column(db.String(20), nullable=False, default="ressenti")  # ressenti | competence | mixte
    etat = db.Column(db.Integer, nullable=False, default=1)  # 0=non atteint,1=en progression,2=atteint,3=depasse
    ressenti = db.Column(db.Integer, nullable=True)  # 1..5 (optionnel)
    commentaire = db.Column(db.Text, nullable=True)

    date_saisie = db.Column(db.Date, nullable=False, default=date.today, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    objectif = db.relationship("Objectif")
    session = db.relationship("SessionActivite")
    participant = db.relationship("Participant")
    user = db.relationship("User")


class ArchiveEmargement(db.Model):
    __tablename__ = "archive_emargement"
    id = db.Column(db.Integer, primary_key=True)
    secteur = db.Column(db.String(80), nullable=False, index=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id"), nullable=False)
    atelier = db.relationship("AtelierActivite")
    # pour collectif : session_id ; pour individuel mensuel : null
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id"), nullable=True)
    annee = db.Column(db.Integer, nullable=False)
    mois = db.Column(db.Integer, nullable=True)

    docx_path = db.Column(db.String(255), nullable=True)
    pdf_path = db.Column(db.String(255), nullable=True)

    # Option : version corrigée manuellement (upload après édition Word)
    corrected_docx_path = db.Column(db.String(255), nullable=True)
    corrected_pdf_path = db.Column(db.String(255), nullable=True)

    # Suivi envoi mail
    last_emailed_to = db.Column(db.String(255), nullable=True)
    last_emailed_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="open")  # open/locked
    created_at = db.Column(db.DateTime, default=utcnow)



class PeriodeFinancement(db.Model):
    """Périodes enregistrées (souvent calées sur un financeur) pour filtrer les stats.

    - sectorisée : une période peut être rattachée à un secteur (ou globale si secteur=None)
    - RGPD : ne contient pas de données personnelles
    """
    __tablename__ = "periode_financement"
    id = db.Column(db.Integer, primary_key=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)  # None = global
    nom = db.Column(db.String(255), nullable=False)
    date_debut = db.Column(db.Date, nullable=False, index=True)
    date_fin = db.Column(db.Date, nullable=False, index=True)

    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)

    def __repr__(self):
        return f"<PeriodeFinancement {self.id} {self.nom} {self.date_debut}..{self.date_fin} secteur={self.secteur}>"


class BilanLourdNarratif(db.Model):
    __tablename__ = "bilan_lourd_narratif"

    id = db.Column(db.Integer, primary_key=True)
    annee = db.Column(db.Integer, nullable=False, index=True)
    secteur = db.Column(db.String(80), nullable=False, index=True)

    faits_marquants = db.Column(db.Text, nullable=True)
    difficultes = db.Column(db.Text, nullable=True)
    perspectives = db.Column(db.Text, nullable=True)
    photos_json = db.Column(db.Text, nullable=True)
    timeline_json = db.Column(db.Text, nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        db.UniqueConstraint("annee", "secteur", name="uq_bilan_lourd_narratif_annee_secteur"),
    )

# ---------------------------------------------------------------------
# RBAC COMPAT: provide User.role property
# ---------------------------------------------------------------------
# Depuis l'introduction du RBAC (User.roles), certaines branches/test DB
# peuvent ne plus avoir la colonne legacy `User.role`. Or beaucoup de routes
# utilisent encore `current_user.role`.
#
# Objectif: éviter les 500/AttributeError en fournissant un fallback READ-ONLY
# (et une compat "directrice" vs "direction") tant que la migration complète
# n'est pas terminée.
#
# IMPORTANT: on n'écrase PAS un attribut SQLAlchemy existant. On ne crée ce
# fallback QUE si `User.role` n'existe pas déjà.
# ---------------------------------------------------------------------

def _role_compat_get(u) -> str:
    # 1) si une colonne legacy existe (cas ancien), on la privilégie
    legacy = getattr(u, "__dict__", {}).get("role", None)
    if legacy:
        return legacy

    # 2) sinon, on dérive depuis RBAC: premier rôle, sinon responsable_secteur
    codes = []
    try:
        codes = [r.code for r in (getattr(u, "roles", []) or []) if getattr(r, "code", None)]
    except Exception:
        codes = []
    code = (codes[0] if codes else "responsable_secteur")

    # 3) compat historique : certaines routes comparent à "directrice"
    mapping = {
        "direction": "directrice",
    }
    return mapping.get(code, code)

def _role_compat_set(u, value: str):
    # Si la colonne legacy n'existe pas, on ignore (fallback read-only).
    try:
        if "role" in getattr(u, "__dict__", {}):
            u.__dict__["role"] = value
    except Exception:
        pass

try:
    # Ne créer la propriété QUE si SQLAlchemy n'a pas déjà mappé `role`
    if not hasattr(User, "role"):
        User.role = property(_role_compat_get, _role_compat_set)  # type: ignore[attr-defined]
except Exception:
    # On ne doit jamais empêcher l'app de démarrer pour un souci de compat.
    pass


# ---------------------------------------------------------------------------
# Référentiels de compétences (DigComp / Pix / CléA, etc.) + projets pédagogiques
# ---------------------------------------------------------------------------
#
# Objectif:
# - Importer des référentiels une seule fois (pas de saisie manuelle)
# - Lier les ateliers à plusieurs projets (Option B)
# - Tagger les compétences au niveau SESSION (ex: "Créer un mail") plutôt qu'au
#   niveau atelier large (ex: "Numérique par tous")
# - Évaluer par session de façon légère (NA / EN_COURS / ACQUIS)
#
# IMPORTANT : le passeport des habitants (PasseportNote / PasseportPieceJointe)
# reste INCHANGÉ et non négociable. Les tables ci-dessous n'écrasent rien et
# pourront ensuite alimenter le passeport via un pont/export.


class Framework(db.Model):
    __tablename__ = "framework"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    nom = db.Column(db.String(160), nullable=False)
    version = db.Column(db.String(32), nullable=True)
    lang = db.Column(db.String(8), nullable=True, default="fr")
    source_url = db.Column(db.String(512), nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    skills = db.relationship("Skill", backref="framework", lazy=True)

    def __repr__(self):
        return f"<Framework {self.code} {self.version or ''}>"


class Skill(db.Model):
    __tablename__ = "skill"
    __table_args__ = (
        db.UniqueConstraint("framework_id", "code", name="uq_skill_framework_code"),
    )

    id = db.Column(db.Integer, primary_key=True)
    framework_id = db.Column(db.Integer, db.ForeignKey("framework.id"), nullable=False, index=True)
    code = db.Column(db.String(64), nullable=False, index=True)
    label = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    domain_code = db.Column(db.String(32), nullable=True, index=True)
    domain_label = db.Column(db.String(255), nullable=True)
    sort_order = db.Column(db.Integer, nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    def __repr__(self):
        return f"<Skill {self.framework_id}:{self.code}>"


class LearningProject(db.Model):
    __tablename__ = "learning_project"

    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(255), nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    date_debut = db.Column(db.Date, nullable=True)
    date_fin = db.Column(db.Date, nullable=True)
    public_cible = db.Column(db.String(255), nullable=True)
    framework_id_default = db.Column(db.Integer, db.ForeignKey("framework.id"), nullable=True, index=True)
    seuil_reussite = db.Column(db.Float, nullable=False, default=0.6)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)
    created_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)

    framework_default = db.relationship("Framework", foreign_keys=[framework_id_default])
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    def __repr__(self):
        return f"<LearningProject {self.id} {self.titre}>"


class LearningProjectSkill(db.Model):
    __tablename__ = "learning_project_skill"
    __table_args__ = (
        db.UniqueConstraint("project_id", "skill_id", name="uq_learning_project_skill"),
    )

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("learning_project.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id", ondelete="CASCADE"), nullable=False, index=True)
    target_level = db.Column(db.String(32), nullable=True)
    poids = db.Column(db.Float, nullable=False, default=1.0)
    obligatoire = db.Column(db.Boolean, nullable=False, default=False)
    notes = db.Column(db.Text, nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    project = db.relationship("LearningProject", backref=db.backref("skills", lazy=True, cascade="all, delete-orphan"))
    skill = db.relationship("Skill")


class AtelierProject(db.Model):
    __tablename__ = "atelier_project"
    __table_args__ = (
        db.PrimaryKeyConstraint("atelier_id", "project_id"),
    )

    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey("learning_project.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    atelier = db.relationship("AtelierActivite", backref=db.backref("projects", lazy=True, cascade="all, delete-orphan"))
    project = db.relationship("LearningProject", backref=db.backref("ateliers", lazy=True))


class SessionSkill(db.Model):
    __tablename__ = "session_skill"
    __table_args__ = (
        db.PrimaryKeyConstraint("session_id", "skill_id"),
    )

    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="CASCADE"), nullable=False)
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id", ondelete="CASCADE"), nullable=False)
    expected_level = db.Column(db.String(32), nullable=True)
    coverage = db.Column(db.Float, nullable=False, default=1.0)
    created_at = db.Column(db.DateTime, default=utcnow)

    session = db.relationship("SessionActivite", backref=db.backref("skills", lazy=True, cascade="all, delete-orphan"))
    skill = db.relationship("Skill")


class SessionAssessment(db.Model):
    __tablename__ = "session_assessment"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("learning_project.id", ondelete="SET NULL"), nullable=True, index=True)
    method = db.Column(db.String(32), nullable=False, default="OBSERVATION")
    notes = db.Column(db.Text, nullable=True)
    assessed_at = db.Column(db.DateTime, default=utcnow, index=True)
    assessed_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)

    session = db.relationship("SessionActivite")
    project = db.relationship("LearningProject")
    assessed_by = db.relationship("User")


class SessionAssessmentSkill(db.Model):
    __tablename__ = "session_assessment_skill"
    __table_args__ = (
        db.UniqueConstraint("session_assessment_id", "skill_id", name="uq_session_assessment_skill"),
    )

    id = db.Column(db.Integer, primary_key=True)
    session_assessment_id = db.Column(
        db.Integer,
        db.ForeignKey("session_assessment.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id", ondelete="CASCADE"), nullable=False, index=True)

    # NA / EN_COURS / ACQUIS
    result = db.Column(db.String(16), nullable=False, default="EN_COURS", index=True)
    score = db.Column(db.Integer, nullable=True)
    observed_level = db.Column(db.String(32), nullable=True)
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    assessment = db.relationship(
        "SessionAssessment",
        backref=db.backref("results", lazy=True, cascade="all, delete-orphan"),
    )
    skill = db.relationship("Skill")


# ---------- JOURNAL DES CONNEXIONS (sécurité + audit) ----------

class SessionRevoquee(db.Model):
    """Session fermée par « Se déconnecter » (mineur sécurité de l'audit).

    Le cookie de session est signé mais ne vit que chez le navigateur : sans
    cette liste, un cookie copié avant la déconnexion restait valable. La
    ligne disparaît après la durée maximale d'une session (le cookie ne
    serait plus accepté de toute façon)."""
    __tablename__ = "session_revoquee"

    sid = db.Column(db.String(64), primary_key=True)
    expire_le = db.Column(db.DateTime, nullable=False, index=True)


class AccesDehors(db.Model):
    """Le portable d'une personne qui entre par le VPN (app/services/acces_dehors.py).

    Une ligne par compte, et seulement deux heures : jamais d'adresse, ni la
    liste des visites. Savoir d'où et combien de fois quelqu'un travaille ne
    sert pas à retirer un portable."""
    __tablename__ = "acces_dehors"

    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    premiere_le = db.Column(db.DateTime, nullable=True)
    derniere_le = db.Column(db.DateTime, nullable=True)
    #: Compte fermé par « Portable perdu ou volé », pas encore rouvert.
    perdu_le = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", backref=db.backref("acces_dehors", uselist=False, cascade="all, delete-orphan"))


class JournalConnexion(db.Model):
    """Trace chaque tentative de connexion (réussie ou non).

    Sert à la fois :
    - au verrouillage temporaire après échecs répétés (anti force brute),
    - à l'audit « qui s'est connecté quand » (recommandation CNIL/ANSSI).
    Les entrées anciennes sont purgées automatiquement (voir
    app.services.connexion_securite).
    """

    __tablename__ = "journal_connexion"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(180), nullable=False, index=True)
    adresse_ip = db.Column(db.String(45), nullable=True)
    succes = db.Column(db.Boolean, nullable=False, default=False)
    cree_le = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)


class AuditLog(db.Model):
    """Journal d'audit des actions sensibles (conformité RGPD / traçabilité).

    Enregistre QUI a fait QUOI et QUAND pour les actions à fort enjeu :
    gestion des comptes/rôles, restauration de sauvegarde, exports de données
    personnelles. ``user_email`` est un instantané (l'utilisateur peut être
    supprimé ensuite).
    """

    __tablename__ = "journal_audit"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    user_email = db.Column(db.String(180), nullable=True)
    action = db.Column(db.String(60), nullable=False, index=True)
    cible = db.Column(db.String(255), nullable=True)
    details = db.Column(db.Text, nullable=True)
    #: Fiche concernée, sans clé étrangère (la trace survit à la suppression).
    #: Sert à retrouver EXACTEMENT les lignes d'une personne à l'anonymisation,
    #: au lieu de chercher son nom dans le texte (audit 3.2).
    participant_id = db.Column(db.Integer, nullable=True, index=True)


# ---------- TÂCHES PLANIFIÉES INTERNES ----------

class TachePlanifiee(db.Model):
    """Mémorise la dernière exécution des tâches automatiques internes
    (ex: purge RGPD quotidienne), pour ne les lancer qu'une fois par jour
    sans dépendre d'un planificateur externe."""

    __tablename__ = "tache_planifiee"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(80), unique=True, nullable=False)
    derniere_execution = db.Column(db.DateTime, nullable=True)


class NotificationReglage(db.Model):
    """Réglage d'un type de notification automatique (digest e-mail).

    Chaque type (échéances financeurs, impayés, sauvegarde en retard…) est
    activable individuellement, avec ses destinataires et sa fréquence —
    RIEN n'est actif par défaut : une petite structure choisit exactement
    ce qui doit la prévenir, pour ne pas être noyée d'e-mails."""

    __tablename__ = "notification_reglage"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=False, index=True)
    actif = db.Column(db.Boolean, nullable=False, default=False)
    # Adresses e-mail, séparées par virgules ou retours à la ligne.
    destinataires = db.Column(db.Text, nullable=True)
    frequence = db.Column(db.String(20), nullable=False, default="quotidien")  # quotidien | hebdomadaire
    seuil_jours = db.Column(db.Integer, nullable=True)  # sens propre à chaque type
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)


# ---------- OBJECTIFS SECTORIELS (cadre stratégique du projet social) ----------

class ObjectifSectoriel(db.Model):
    """Objectif sectoriel configurable, propre à chaque secteur.

    Ex. pour le secteur Transitions : OS1 « Comprendre », OS2 « Expérimenter »,
    OS3 « Coopérer ». Chaque secteur définit les siens. Les actions s'y
    rattachent (ActionObjectifSectoriel) pour produire les tableaux de
    contribution et consolider au niveau du projet social.
    """

    __tablename__ = "objectif_sectoriel"

    id = db.Column(db.Integer, primary_key=True)
    secteur = db.Column(db.String(80), nullable=False, index=True)
    code = db.Column(db.String(20), nullable=False)        # ex. OS1
    libelle = db.Column(db.String(255), nullable=False)    # ex. Comprendre
    axe = db.Column(db.String(160), nullable=True)         # regroupement optionnel
    ordre = db.Column(db.Integer, nullable=False, default=0)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class ActionObjectifSectoriel(db.Model):
    """Rattachement d'une action à un objectif sectoriel, avec sa contribution."""

    __tablename__ = "action_objectif_sectoriel"

    id = db.Column(db.Integer, primary_key=True)
    action_id = db.Column(db.Integer, db.ForeignKey("projet_action.id", ondelete="CASCADE"), nullable=False, index=True)
    objectif_id = db.Column(db.Integer, db.ForeignKey("objectif_sectoriel.id", ondelete="CASCADE"), nullable=False, index=True)
    contribution = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    action = db.relationship("ProjetAction", backref=db.backref("objectif_links", cascade="all, delete-orphan", lazy="selectin"))
    objectif = db.relationship("ObjectifSectoriel")

    __table_args__ = (
        db.UniqueConstraint("action_id", "objectif_id", name="uq_action_objectif"),
    )


# ---------- PORTAIL DES APPRENANTS (intégration externe) ----------
class PortailAttempt(db.Model):
    """Résultat d'activité importé du portail des apprenants (externe).

    Dédoublonné par ``attempt_id`` (l'``id`` renvoyé par le portail, car la
    borne ``since`` est inclusive). Rapproché à un participant via l'externalId
    (= notre ``Participant.id``).
    """
    __tablename__ = "portail_attempt"

    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.String(255), nullable=False, unique=True, index=True)
    external_id = db.Column(db.String(64), nullable=True, index=True)
    participant_id = db.Column(
        db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"), nullable=True, index=True
    )
    activity = db.Column(db.String(255), nullable=True)
    activity_type = db.Column(db.String(120), nullable=True)
    theme = db.Column(db.String(255), nullable=True)
    score = db.Column(db.Float, nullable=True)
    max_score = db.Column(db.Float, nullable=True)
    pct = db.Column(db.Float, nullable=True)
    duration_ms = db.Column(db.Integer, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    participant = db.relationship(
        "Participant", backref=db.backref("portail_attempts", lazy="dynamic")
    )


class PortailSyncState(db.Model):
    """État de la synchronisation périodique avec le portail (curseur ``since``).

    Une seule ligne (id=1) : mémorise le dernier ``generatedAt`` reçu, à
    renvoyer comme ``since`` au passage suivant.
    """
    __tablename__ = "portail_sync_state"

    id = db.Column(db.Integer, primary_key=True)
    last_since = db.Column(db.String(40), nullable=True)
    last_run_at = db.Column(db.DateTime, nullable=True)
    last_status = db.Column(db.String(255), nullable=True)


class PortailCompetenceMap(db.Model):
    """Correspondance globale : un exercice du portail (champ ``activity``)
    est une composante d'une compétence de l'ERP, avec un seuil de réussite.

    Sert à alimenter la progression pédagogique : une tentative dont le
    pourcentage atteint ``seuil_pct`` rend l'exercice « réussi » pour la
    compétence visée.
    """
    __tablename__ = "portail_competence_map"

    id = db.Column(db.Integer, primary_key=True)
    activity = db.Column(db.String(255), nullable=False, index=True)
    competence_id = db.Column(
        db.Integer, db.ForeignKey("competence.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seuil_pct = db.Column(db.Integer, nullable=False, default=80)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    competence = db.relationship("Competence")

    __table_args__ = (
        db.UniqueConstraint("activity", "competence_id", name="uq_portail_competence_map"),
    )


# ---------- ÉCHELLE DE HART (participation des habitants) ----------

HART_TYPES_EVALUATION = [
    ("initiale", "Première venue"),
    ("suivi", "Suivi (toutes les 5 séances)"),
    ("mi_parcours", "Mi-parcours"),
    ("fin_parcours", "Fin de parcours"),
]
HART_TYPES_DICT = dict(HART_TYPES_EVALUATION)


class HartEvaluation(db.Model):
    """Positionnement d'un participant sur l'échelle de Hart (1 à 8).

    L'échelle mesure le degré de participation des habitants (référence
    fédération des centres sociaux / agrément CAF - éducation populaire).
    Les niveaux 1-3 relèvent de la non-participation, 4-8 de la participation
    effective. L'évaluation est déclenchée par l'émargement : première venue,
    puis toutes les 5 séances ; le professionnel peut aussi poser une
    évaluation de mi-parcours ou de fin de parcours à tout moment.
    """
    __tablename__ = "hart_evaluation"

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    niveau = db.Column(db.Integer, nullable=False)  # 1..8
    type_evaluation = db.Column(db.String(20), nullable=False, default="suivi", index=True)
    date_evaluation = db.Column(db.Date, nullable=False, default=date.today, index=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)
    temoignage = db.Column(db.Text, nullable=True)      # parole du participant
    remarque_pro = db.Column(db.Text, nullable=True)    # observation du professionnel
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    participant = db.relationship("Participant", backref=db.backref("hart_evaluations", cascade="all, delete-orphan", order_by="HartEvaluation.date_evaluation.asc(), HartEvaluation.id.asc()"))
    user = db.relationship("User")

    @property
    def type_label(self):
        return HART_TYPES_DICT.get(self.type_evaluation or "suivi", self.type_evaluation or "—")


# ---------- DONS & REÇUS FISCAUX (CERFA 11580) ----------

class Don(db.Model):
    """Don reçu par l'association, avec reçu fiscal numéroté (CERFA 11580).

    Un reçu émis est un document comptable : il ne se supprime pas, il
    s'annule (le numéro reste dans le registre). Les coordonnées de
    l'organisme sont figées sur le don pour que le reçu reste reproductible
    à l'identique même si l'organisme change d'adresse ensuite.
    """
    __tablename__ = "don"

    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(20), nullable=False, unique=True)   # ex. 2026-0001
    annee = db.Column(db.Integer, nullable=False, index=True)

    type_donateur = db.Column(db.String(20), nullable=False, default="particulier")  # particulier | entreprise
    donateur_civilite = db.Column(db.String(20), nullable=True)
    donateur_nom = db.Column(db.String(160), nullable=False)
    donateur_prenom = db.Column(db.String(120), nullable=True)
    donateur_adresse = db.Column(db.String(255), nullable=True)
    donateur_cp = db.Column(db.String(10), nullable=True)
    donateur_ville = db.Column(db.String(120), nullable=True)
    donateur_email = db.Column(db.String(180), nullable=True)

    montant = db.Column(db.Float, nullable=False, default=0.0)
    date_don = db.Column(db.Date, nullable=False, default=date.today)
    forme_don = db.Column(db.String(20), nullable=False, default="numeraire")   # numeraire | nature
    mode_versement = db.Column(db.String(20), nullable=False, default="virement")  # especes | cheque | virement | autre
    nature_description = db.Column(db.Text, nullable=True)   # si don en nature

    organisme_nom = db.Column(db.String(200), nullable=True)
    organisme_adresse = db.Column(db.String(255), nullable=True)

    est_annule = db.Column(db.Boolean, nullable=False, default=False)
    annulation_motif = db.Column(db.String(255), nullable=True)
    # Annulation d'un don en espèces/chèque : la caisse n'est pas réécrite
    # rétroactivement, une correction datée du jour l'équilibre (et ce lien).
    annulation_mouvement_id = db.Column(db.Integer, db.ForeignKey("caisse_mouvement.id", ondelete="SET NULL"),
                                        nullable=True)
    # Don par chèque : le dépôt avec lequel il est parti (comme Encaissement.depot_id).
    depot_id = db.Column(db.Integer, db.ForeignKey("caisse_mouvement.id", ondelete="SET NULL", name="fk_don_depot"),
                         nullable=True, index=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User")


# ---------- BÉNÉVOLAT (heures, missions, valorisation) ----------

class BenevoleHeures(db.Model):
    """Heures de bénévolat réalisées par un habitant.

    Alimente l'onglet « bénévolat / vitalité démocratique » du SENACS et la
    valorisation comptable des contributions volontaires (compte 87).
    """
    __tablename__ = "benevole_heures"

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    date_action = db.Column(db.Date, nullable=False, default=date.today, index=True)
    heures = db.Column(db.Float, nullable=False, default=0.0)
    mission = db.Column(db.String(200), nullable=True)     # ex. accueil, accompagnement scolaire, CA
    secteur = db.Column(db.String(80), nullable=True, index=True)
    commentaire = db.Column(db.Text, nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    participant = db.relationship("Participant", backref=db.backref("benevolat_heures", cascade="all, delete-orphan"))
    user = db.relationship("User")


# ---------- LIEN SUBVENTION <-> ATELIERS (justificatif financeur) ----------

class SubventionAtelier(db.Model):
    """Rattache une subvention aux ateliers qu'elle finance.

    Permet de produire le justificatif financeur : « cette subvention a
    financé ces ateliers = X séances, Y heures, Z participants, soit N € par
    participant ». ``poids_pct`` = part de la subvention affectée à l'atelier.
    """
    __tablename__ = "subvention_atelier"

    id = db.Column(db.Integer, primary_key=True)
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id", ondelete="CASCADE"), nullable=False, index=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    poids_pct = db.Column(db.Float, nullable=False, default=100.0)
    justification = db.Column(db.Text, nullable=True)   # ex. « 40 jeunes QPV, hors temps scolaire »
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    subvention = db.relationship("Subvention", backref=db.backref("ateliers_finances", cascade="all, delete-orphan"))
    atelier = db.relationship("AtelierActivite")

    __table_args__ = (
        db.UniqueConstraint("subvention_id", "atelier_id", name="uq_subvention_atelier"),
    )


# ---------- SENACS : EMPLOIS / ETP ----------

SENACS_TYPES_CONTRAT = [
    ("cdi", "CDI"),
    ("cdd", "CDD"),
    ("emploi_aide", "Emploi aidé"),
    ("mise_a_disposition", "Mise à disposition"),
    ("autre", "Autre"),
]
SENACS_TYPES_CONTRAT_DICT = dict(SENACS_TYPES_CONTRAT)


class SenacsEmploi(db.Model):
    """Poste salarié déclaré pour l'onglet « Emplois » du SENACS.

    Saisie simple par exercice : fonction, type de contrat, quotité (ETP).
    Pas un module RH : juste ce qu'exige l'enquête annuelle.
    """
    __tablename__ = "senacs_emploi"

    id = db.Column(db.Integer, primary_key=True)
    annee = db.Column(db.Integer, nullable=False, index=True)
    intitule = db.Column(db.String(200), nullable=False)     # ex. Directeur, animatrice famille
    type_contrat = db.Column(db.String(30), nullable=False, default="cdi")
    etp = db.Column(db.Float, nullable=False, default=1.0)
    commentaire = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    @property
    def contrat_label(self):
        return SENACS_TYPES_CONTRAT_DICT.get(self.type_contrat or "autre", self.type_contrat or "—")


# ---------- RH : SALARIÉS (réservé direction) ----------

class Salarie(db.Model):
    """Salarié du centre — module RH minimal, réservé à la direction.

    Nourrit le SENACS (emplois/ETP) et la masse salariale ; la direction
    affecte chaque salarié à son secteur et à son poste dans le secteur.
    Peut être alimenté par import depuis un outil RH externe (source_ref
    conserve l'identifiant externe pour les rapprochements).
    """
    __tablename__ = "salarie"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(160), nullable=False)
    prenom = db.Column(db.String(120), nullable=True)
    poste = db.Column(db.String(200), nullable=True)        # poste dans le secteur
    secteur = db.Column(db.String(80), nullable=True, index=True)
    type_contrat = db.Column(db.String(30), nullable=False, default="cdi")  # cf. SENACS_TYPES_CONTRAT
    etp = db.Column(db.Float, nullable=False, default=1.0)
    salaire_brut_charge = db.Column(db.Float, nullable=True)  # annuel, chargé (€)
    date_entree = db.Column(db.Date, nullable=True)
    date_sortie = db.Column(db.Date, nullable=True, index=True)
    commentaire = db.Column(db.Text, nullable=True)
    source_ref = db.Column(db.String(120), nullable=True, index=True)  # id dans l'outil RH externe
    #: Compte de connexion de la personne : ouvre son espace salarié (heures,
    #: récupérations, frais km, documents). Relié automatiquement quand le nom
    #: ne laisse aucun doute, sinon par la direction depuis la page RH.
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"),
                        nullable=True, unique=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    compte = db.relationship("User", foreign_keys=[user_id], lazy="joined")

    @property
    def nom_complet(self) -> str:
        return f"{self.prenom or ''} {self.nom}".strip()

    @property
    def contrat_label(self):
        return SENACS_TYPES_CONTRAT_DICT.get(self.type_contrat or "autre", self.type_contrat or "—")

    def actif_sur(self, annee: int) -> bool:
        """Présent au moins un jour sur l'exercice."""
        debut, fin = date(annee, 1, 1), date(annee, 12, 31)
        if self.date_entree and self.date_entree > fin:
            return False
        if self.date_sortie and self.date_sortie < debut:
            return False
        return True


# ---------- ESPACE SALARIÉ : heures sup, récupérations, frais km, salaires, documents ----------
#
# Ancienne application « Récup », intégrée. Tout est rattaché à la FICHE
# salarié (et non au compte) : l'historique signé survit à un changement ou à
# la suppression du compte. Montants en centimes et durées en minutes
# (entiers), jamais de flottants pour de l'argent.

class SignatureRh(db.Model):
    """Signature manuscrite (PNG) posée à une étape d'un circuit RH.

    L'empreinte SHA-256 permet de prouver que le fichier n'a pas été
    remplacé après coup."""

    __tablename__ = "signature_rh"

    id = db.Column(db.Integer, primary_key=True)
    signataire_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    signataire_nom = db.Column(db.String(160), nullable=False, default="")
    contexte = db.Column(db.String(60), nullable=False)          # ex. recup_soumission
    objet_type = db.Column(db.String(40), nullable=False)        # ex. demande_recuperation
    objet_id = db.Column(db.Integer, nullable=False, index=True)
    chemin = db.Column(db.String(500), nullable=True)            # relatif au dossier des pièces jointes
    sha256 = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)


class HeureSupplementaire(db.Model):
    """Crédit (ou débit d'ajustement) d'heures supplémentaires.

    Le salarié déclare (minutes > 0) ; la direction peut retirer une
    déclaration par un ajustement négatif motivé, sans jamais effacer la
    ligne d'origine."""

    __tablename__ = "heure_supplementaire"

    id = db.Column(db.Integer, primary_key=True)
    salarie_id = db.Column(db.Integer, db.ForeignKey("salarie.id"), nullable=False, index=True)
    saisi_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    date_travail = db.Column(db.Date, nullable=False, index=True)
    minutes = db.Column(db.Integer, nullable=False)
    motif = db.Column(db.Text, nullable=False, default="")
    #: Secteur du salarié AU MOMENT de la saisie : un changement de secteur
    #: ultérieur ne réimpute pas les heures passées (exports, bilans).
    secteur = db.Column(db.String(80), nullable=True, index=True)
    est_ajustement = db.Column(db.Boolean, nullable=False, default=False)
    origine_id = db.Column(db.Integer, db.ForeignKey("heure_supplementaire.id"), nullable=True, index=True)
    commentaire_direction = db.Column(db.Text, nullable=True)
    #: Retrait décidé par la personne elle-même sur son propre solde : permis,
    #: mais toujours signalé (fiche, journal, accueil de la direction).
    par_interesse = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    #: Lien vers ce qui a été fait ce jour-là (séance animée, réunion…).
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="SET NULL"), nullable=True, index=True)
    creneau_id = db.Column(db.Integer, db.ForeignKey("agenda_creneau.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    salarie = db.relationship("Salarie", lazy="joined")
    saisi_par = db.relationship("User", foreign_keys=[saisi_par_user_id])
    session = db.relationship("SessionActivite")
    creneau = db.relationship("AgendaCreneau")


class DemandeRecuperation(db.Model):
    """Demande de récupération : salarié → assistant·e → direction → prise de connaissance.

    Statuts : brouillon, soumise, transmise, acceptee, refusee, annulee.
    L'assistant·e transmet à la direction ou refuse (``refusee_par_relais``) ;
    la direction accepte ou refuse. Un refus est toujours justifié
    (``commentaire_direction``, quel que soit l'auteur). Après la décision de
    la direction, l'assistant·e marque « pris connaissance » (``notifiee_le``,
    sans signature)."""

    __tablename__ = "demande_recuperation"

    id = db.Column(db.Integer, primary_key=True)
    salarie_id = db.Column(db.Integer, db.ForeignKey("salarie.id"), nullable=False, index=True)
    demandeur_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    date_recuperation = db.Column(db.Date, nullable=False, index=True)
    minutes = db.Column(db.Integer, nullable=False)
    motif = db.Column(db.Text, nullable=False, default="")
    secteur = db.Column(db.String(80), nullable=True, index=True)  # figé à la demande
    statut = db.Column(db.String(20), nullable=False, default="brouillon", index=True)
    commentaire_direction = db.Column(db.Text, nullable=True)

    transmise_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    transmise_le = db.Column(db.DateTime, nullable=True)
    decidee_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    decidee_le = db.Column(db.DateTime, nullable=True)
    #: Décision prise par la personne elle-même (ex. la direction sur sa propre
    #: demande) : permise, mais toujours signalée et contrôlable.
    decision_par_interesse = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    #: Refus prononcé par l'assistant·e (premier niveau), sans passage en direction.
    refusee_par_relais = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    notifiee_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    notifiee_le = db.Column(db.DateTime, nullable=True)

    signature_salarie_id = db.Column(db.Integer, db.ForeignKey("signature_rh.id", ondelete="SET NULL"), nullable=True)
    signature_transmission_id = db.Column(db.Integer, db.ForeignKey("signature_rh.id", ondelete="SET NULL"), nullable=True)
    signature_decision_id = db.Column(db.Integer, db.ForeignKey("signature_rh.id", ondelete="SET NULL"), nullable=True)
    signature_notification_id = db.Column(db.Integer, db.ForeignKey("signature_rh.id", ondelete="SET NULL"), nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    salarie = db.relationship("Salarie", lazy="joined")
    transmise_par = db.relationship("User", foreign_keys=[transmise_par_user_id])
    decidee_par = db.relationship("User", foreign_keys=[decidee_par_user_id])
    notifiee_par = db.relationship("User", foreign_keys=[notifiee_par_user_id])


class BaremeKilometrique(db.Model):
    """Ligne du barème kilométrique : montant annuel = d × taux + forfait.

    ``km_de`` / ``km_a`` bornent la DISTANCE ANNUELLE parcourue avec le
    véhicule (tranches officielles 0–5 000, 5 001–20 000, au-delà). Taux en
    millièmes d'euro par km (0,529 € → 529) et forfait en centimes."""

    __tablename__ = "bareme_kilometrique"
    __table_args__ = (
        db.UniqueConstraint("annee", "type_vehicule", "puissance_fiscale", "km_de", "km_a",
                            name="uq_bareme_kilometrique"),
    )

    id = db.Column(db.Integer, primary_key=True)
    annee = db.Column(db.Integer, nullable=False, index=True)
    type_vehicule = db.Column(db.String(30), nullable=False)       # voiture, moto, cyclo…
    puissance_fiscale = db.Column(db.Integer, nullable=False)      # CV
    km_de = db.Column(db.Integer, nullable=False, default=0)
    km_a = db.Column(db.Integer, nullable=True)                    # None = sans limite
    taux_millieme = db.Column(db.Integer, nullable=False, default=0)
    forfait_centimes = db.Column(db.Integer, nullable=False, default=0)
    bonus_electrique_pct = db.Column(db.Integer, nullable=False, default=0)


class FraisKilometrique(db.Model):
    """Note de frais kilométriques signée par le salarié.

    Le montant est calculé côté serveur et figé avec le barème appliqué.
    La finance peut la « passer en dépense » : une dépense brouillon est
    créée et reliée (``depense_id``)."""

    __tablename__ = "frais_kilometrique"

    id = db.Column(db.Integer, primary_key=True)
    salarie_id = db.Column(db.Integer, db.ForeignKey("salarie.id"), nullable=False, index=True)
    saisi_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    date_trajet = db.Column(db.Date, nullable=False, index=True)
    annee = db.Column(db.Integer, nullable=False, index=True)       # exercice du trajet
    annee_bareme = db.Column(db.Integer, nullable=False)           # barème réellement appliqué
    type_vehicule = db.Column(db.String(30), nullable=False)
    puissance_fiscale = db.Column(db.Integer, nullable=False)
    electrique = db.Column(db.Boolean, nullable=False, default=False)
    distance_km = db.Column(db.Integer, nullable=False)
    secteur = db.Column(db.String(80), nullable=True, index=True)  # figé au trajet
    cumul_km_avant = db.Column(db.Integer, nullable=False, default=0)
    motif = db.Column(db.String(500), nullable=False)
    montant_centimes = db.Column(db.Integer, nullable=False)
    taux_millieme = db.Column(db.Integer, nullable=False, default=0)
    forfait_centimes = db.Column(db.Integer, nullable=False, default=0)
    bonus_electrique_pct = db.Column(db.Integer, nullable=False, default=0)
    justificatif_chemin = db.Column(db.String(500), nullable=True)
    justificatif_nom = db.Column(db.String(300), nullable=True)
    statut = db.Column(db.String(20), nullable=False, default="signee")
    signee_le = db.Column(db.DateTime, nullable=True)
    signature_id = db.Column(db.Integer, db.ForeignKey("signature_rh.id", ondelete="SET NULL"), nullable=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="SET NULL"), nullable=True, index=True)
    depense_id = db.Column(db.Integer, db.ForeignKey("depense.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    salarie = db.relationship("Salarie", lazy="joined")
    session = db.relationship("SessionActivite")
    depense = db.relationship("Depense")


class ProfilSalarial(db.Model):
    """Coûts horaires d'un salarié — CONFIDENTIEL (permission salaires:gerer).

    Le salarié voit le sien (et son calculateur), personne d'autre."""

    __tablename__ = "profil_salarial"

    id = db.Column(db.Integer, primary_key=True)
    salarie_id = db.Column(db.Integer, db.ForeignKey("salarie.id"), nullable=False, unique=True, index=True)
    taux_horaire_brut_centimes = db.Column(db.Integer, nullable=False, default=0)    # hors charges
    taux_horaire_charge_centimes = db.Column(db.Integer, nullable=False, default=0)  # chargé
    semaines_travaillees = db.Column(db.Integer, nullable=False, default=46)         # ALISFA : 46/47
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)

    salarie = db.relationship("Salarie", lazy="joined")
    charges = db.relationship("ProfilSalarialCharge", cascade="all, delete-orphan",
                              order_by="ProfilSalarialCharge.id", lazy="selectin")

    def cout_annuel_estime(self, etp: float = 1.0, heures_semaine: float = 35.0) -> float | None:
        """Taux chargé × 35 h × ETP × semaines travaillées, en euros."""
        if not self.taux_horaire_charge_centimes or not self.semaines_travaillees:
            return None
        return round(self.taux_horaire_charge_centimes * heures_semaine * float(etp or 0)
                     * self.semaines_travaillees / 100, 2)


class ProfilSalarialCharge(db.Model):
    """Détail d'une charge (mutuelle, prévoyance…) DÉJÀ incluse dans le taux chargé."""

    __tablename__ = "profil_salarial_charge"

    id = db.Column(db.Integer, primary_key=True)
    profil_id = db.Column(db.Integer, db.ForeignKey("profil_salarial.id", ondelete="CASCADE"), nullable=False, index=True)
    libelle = db.Column(db.String(120), nullable=False)
    centimes_par_heure = db.Column(db.Integer, nullable=False, default=0)
    note = db.Column(db.String(500), nullable=True)


class TypeDocumentRh(db.Model):
    """Type de document du coffre-fort et extensions acceptées."""

    __tablename__ = "type_document_rh"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)
    libelle = db.Column(db.String(120), nullable=False)
    extensions = db.Column(db.String(300), nullable=False, default="pdf,jpg,png,docx,xlsx")

    @property
    def liste_extensions(self) -> list[str]:
        return [e.strip().lower().lstrip(".") for e in (self.extensions or "").split(",") if e.strip()]


class DocumentRh(db.Model):
    """Document du coffre-fort : lisible par son déposant et par la liste
    d'accès explicite, personne d'autre (pas même la direction)."""

    __tablename__ = "document_rh"

    id = db.Column(db.Integer, primary_key=True)
    depose_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    type_id = db.Column(db.Integer, db.ForeignKey("type_document_rh.id"), nullable=False, index=True)
    #: Salarié concerné (fiche de paie, contrat…) : son compte reçoit l'accès.
    salarie_id = db.Column(db.Integer, db.ForeignKey("salarie.id"), nullable=True, index=True)
    nom_original = db.Column(db.String(300), nullable=False)
    chemin = db.Column(db.String(500), nullable=False)
    taille = db.Column(db.Integer, nullable=False, default=0)
    mime = db.Column(db.String(120), nullable=True)
    note = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    depose_par = db.relationship("User", foreign_keys=[depose_par_user_id])
    type_document = db.relationship("TypeDocumentRh", lazy="joined")
    salarie = db.relationship("Salarie")
    acces = db.relationship("DocumentRhAcces", cascade="all, delete-orphan", lazy="selectin")


class DocumentRhAcces(db.Model):
    __tablename__ = "document_rh_acces"
    __table_args__ = (db.UniqueConstraint("document_id", "user_id", name="uq_document_rh_acces"),)

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("document_rh.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)

    user = db.relationship("User")


class CourrielRh(db.Model):
    """File d'envoi des e-mails de l'espace salarié.

    Chaque e-mail est d'abord écrit ici (dans la transaction de l'action),
    puis envoyé juste après. Un échec (serveur de mail absent ou injoignable)
    ne bloque jamais l'action : l'e-mail reste en file et est réessayé
    (prochaine action RH, puis chaque jour), au plus ``MAX_TENTATIVES`` fois.
    Le contenu ne porte jamais de donnée sensible (montant de salaire,
    document) : un fait et un lien."""

    __tablename__ = "courriel_rh"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True, index=True)
    destinataire = db.Column(db.String(255), nullable=False)
    evenement = db.Column(db.String(60), nullable=False, index=True)
    sujet = db.Column(db.String(255), nullable=False)
    corps = db.Column(db.Text, nullable=False)
    objet_type = db.Column(db.String(40), nullable=True)
    objet_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    envoye_le = db.Column(db.DateTime, nullable=True, index=True)
    tentatives = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    derniere_erreur = db.Column(db.String(500), nullable=True)


class PreferenceCourrielRh(db.Model):
    """Une personne peut couper les e-mails de l'espace salarié (actifs par défaut)."""

    __tablename__ = "preference_courriel_rh"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)


# ---------- GLOSSAIRE : personnalisations locales ----------

class GlossaireTerme(db.Model):
    """Personnalisation du glossaire (« dico du social »).

    Le glossaire de base vit dans le code (app/aide/glossaire.py) et suit
    les mises à jour de l'application. Cette table ne stocke QUE les
    ajustements de la structure :
    - un terme du même nom qu'un terme de base le REMPLACE (modification) ;
    - ``masque=True`` retire un terme de base de l'affichage (suppression) ;
    - les autres lignes sont des mots AJOUTÉS par la structure.
    Supprimer la ligne d'une modification rétablit la version d'origine.
    """
    __tablename__ = "glossaire_terme"

    id = db.Column(db.Integer, primary_key=True)
    terme = db.Column(db.String(180), nullable=False, unique=True, index=True)
    definition = db.Column(db.Text, nullable=False, default="")
    categorie = db.Column(db.String(120), nullable=True)
    dans_app = db.Column(db.Text, nullable=True)
    masque = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)


# ---------- ADHÉSIONS, PARTICIPATION & FOYERS ----------

class Foyer(db.Model):
    """Foyer (famille) : rapproche des participants pour l'adhésion familiale.

    L'adhésion familiale se règle une fois par foyer et par année scolaire ;
    elle couvre tous les membres du foyer pour cette année-là.
    """
    __tablename__ = "foyer"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    membres = db.relationship("Participant", back_populates="foyer")
    cotisations = db.relationship("Cotisation", back_populates="foyer", cascade="all, delete-orphan")


TYPES_TARIF = ["adhesion_individuelle", "adhesion_familiale", "participation"]
TYPES_TARIF_LABELS = {
    "adhesion_individuelle": "Adhésion individuelle",
    "adhesion_familiale": "Adhésion familiale",
    "participation": "Participation",
}

MODES_PAIEMENT = ["especes", "cheque", "carte", "virement", "autre"]
MODES_PAIEMENT_LABELS = {
    "especes": "Espèces",
    "cheque": "Chèque",
    "carte": "Carte bancaire",
    "virement": "Virement",
    "autre": "Autre",
    # Jamais proposé à la saisie : mode d'un encaissement ancien que
    # l'application ne peut pas reconstituer (voir Encaissement.a_qualifier).
    "inconnu": "Mode à préciser",
}


class TarifBareme(db.Model):
    """Barème des tarifs (adhésions + participation) par année scolaire.

    Plusieurs lignes peuvent coexister pour un même (année, type) avec des
    dates de début différentes : le tarif « en vigueur » à une date donnée
    est celui dont la date de début est la plus récente sans dépasser cette
    date (permet de faire évoluer le prix de la participation en cours
    d'année, ex. moins cher en fin d'année scolaire).
    """
    __tablename__ = "tarif_bareme"

    id = db.Column(db.Integer, primary_key=True)
    annee_scolaire = db.Column(db.Integer, nullable=False, index=True)  # année de rentrée (ex. 2026 -> "2026-2027")
    type_tarif = db.Column(db.String(30), nullable=False, index=True)
    montant = db.Column(db.Float, nullable=False)
    date_debut = db.Column(db.Date, nullable=False)
    commentaire = db.Column(db.String(255), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    __table_args__ = (
        db.Index("ix_tarif_bareme_lookup", "annee_scolaire", "type_tarif", "date_debut"),
    )

    @property
    def type_label(self):
        return TYPES_TARIF_LABELS.get(self.type_tarif, self.type_tarif)

    @property
    def libelle_annee(self):
        return f"{self.annee_scolaire}-{self.annee_scolaire + 1}"


class Cotisation(db.Model):
    """Une obligation de règlement : adhésion (individuelle ou familiale) ou
    participation, pour une année scolaire donnée.

    - adhesion_individuelle / participation : rattachées à un participant ;
    - adhesion_familiale : rattachée à un foyer (couvre tous ses membres).
    Le montant dû est calculé depuis le barème en vigueur à la date de
    référence, mais reste modifiable au cas par cas (situations de
    précarité, tarifs réduits négociés).
    """
    __tablename__ = "cotisation"

    id = db.Column(db.Integer, primary_key=True)
    annee_scolaire = db.Column(db.Integer, nullable=False, index=True)
    type_cotisation = db.Column(db.String(30), nullable=False, index=True)

    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=True, index=True)
    foyer_id = db.Column(db.Integer, db.ForeignKey("foyer.id", ondelete="CASCADE"), nullable=True, index=True)

    montant_du = db.Column(db.Float, nullable=False, default=0.0)
    date_reference = db.Column(db.Date, nullable=False)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    participant = db.relationship("Participant", backref=db.backref("cotisations", cascade="all, delete-orphan"))
    foyer = db.relationship("Foyer", back_populates="cotisations")
    paiements = db.relationship("Paiement", back_populates="cotisation", cascade="all, delete-orphan", order_by="Paiement.date_paiement")

    __table_args__ = (
        db.Index("ix_cotisation_participant_annee", "participant_id", "annee_scolaire", "type_cotisation"),
        db.Index("ix_cotisation_foyer_annee", "foyer_id", "annee_scolaire"),
    )

    @property
    def type_label(self):
        return TYPES_TARIF_LABELS.get(self.type_cotisation, self.type_cotisation)

    @property
    def libelle_annee(self):
        return f"{self.annee_scolaire}-{self.annee_scolaire + 1}"

    @property
    def montant_regle(self):
        return round(sum(float(p.montant or 0) for p in self.paiements), 2)

    @property
    def reste_du(self):
        return round(max(0.0, float(self.montant_du or 0) - self.montant_regle), 2)

    @property
    def solde(self):
        return self.reste_du <= 0.009


class Paiement(db.Model):
    """Un versement (règlement partiel ou total) contre une cotisation."""
    __tablename__ = "paiement"

    id = db.Column(db.Integer, primary_key=True)
    cotisation_id = db.Column(db.Integer, db.ForeignKey("cotisation.id", ondelete="CASCADE"), nullable=False, index=True)
    montant = db.Column(db.Float, nullable=False)
    date_paiement = db.Column(db.Date, nullable=False)
    mode = db.Column(db.String(20), nullable=False, default="especes")
    commentaire = db.Column(db.String(255), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    cotisation = db.relationship("Cotisation", back_populates="paiements")

    # L'encaissement dont ce versement est une part (ventilation). Montant,
    # mode et date sont recopiés depuis lui : ce sont eux que lisent les
    # impayés, la répartition et les bilans, sans jointure.
    encaissement_id = db.Column(db.Integer, db.ForeignKey("encaissement.id", ondelete="SET NULL"),
                                nullable=True, index=True)
    encaissement = db.relationship("Encaissement", back_populates="ventilations")

    @property
    def mode_label(self):
        return MODES_PAIEMENT_LABELS.get(self.mode, self.mode)


class Encaissement(db.Model):
    """Une somme réellement reçue (ou rendue), écrite AU MOMENT où elle l'est.

    C'est la pièce du livre de caisse : elle existe dès l'encaissement, même
    si aucune fiche ni cotisation n'existe encore (bulletin d'inscription),
    et ne disparaît jamais. Sa ventilation sur les cotisations (``Paiement``)
    peut venir plus tard ; ce qui n'est pas ventilé reste visible comme
    trop-perçu ou somme en attente de rattachement.

    Une erreur se corrige par une CONTRE-PASSATION : un encaissement négatif
    lié à l'original (``origine_id``), avec motif et auteur. On ne modifie ni
    ne supprime jamais un encaissement enregistré.
    """
    __tablename__ = "encaissement"

    id = db.Column(db.Integer, primary_key=True)
    montant = db.Column(db.Float, nullable=False)
    mode = db.Column(db.String(20), nullable=False, default="especes")
    date_encaissement = db.Column(db.Date, nullable=False, index=True)

    # Ce que l'argent règle (au plus un objet principal).
    inscription_annuelle_id = db.Column(db.Integer, db.ForeignKey("inscription_annuelle.id", ondelete="SET NULL"),
                                        nullable=True, index=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"),
                               nullable=True, index=True)
    foyer_id = db.Column(db.Integer, db.ForeignKey("foyer.id", ondelete="SET NULL"), nullable=True, index=True)
    reservation_id = db.Column(db.Integer, db.ForeignKey("reservation.id", ondelete="SET NULL"),
                               nullable=True, index=True)
    libelle = db.Column(db.String(160), nullable=True)
    commentaire = db.Column(db.String(255), nullable=True)

    # Chèque : son numéro (facultatif), et le dépôt avec lequel il est parti à
    # la banque. Vide = encore dans la caisse, ou parti par un dépôt global qui
    # ne disait pas quels chèques il contenait (voir caisse.cheques_a_deposer).
    numero_cheque = db.Column(db.String(40), nullable=True)
    depot_id = db.Column(db.Integer, db.ForeignKey("caisse_mouvement.id", ondelete="SET NULL",
                                                   name="fk_encaissement_depot"), nullable=True, index=True)

    # Contre-passation : l'encaissement corrigé, et pourquoi.
    origine_id = db.Column(db.Integer, db.ForeignKey("encaissement.id"),
                           nullable=True, index=True)
    motif = db.Column(db.String(255), nullable=True)

    # Données anciennes : montant ou mode reconstitués sans certitude.
    a_qualifier = db.Column(db.Boolean, nullable=False, default=False, index=True)
    note_qualification = db.Column(db.String(255), nullable=True)
    # Hors du théorique de caisse : ancienne somme déjà absorbée par un
    # comptage, ou pas encore qualifiée.
    hors_caisse = db.Column(db.Boolean, nullable=False, default=False)
    # Clé d'idempotence d'une reprise de données anciennes (« paiement:12 »).
    source_ancienne = db.Column(db.String(60), nullable=True, unique=True)
    # Jeton du formulaire : un double clic ou un renvoi après coupure ne
    # crée pas deux encaissements.
    jeton = db.Column(db.String(64), nullable=True, unique=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    ventilations = db.relationship("Paiement", back_populates="encaissement", order_by="Paiement.id")
    origine = db.relationship("Encaissement", remote_side=[id], backref="contre_passations")
    inscription_annuelle = db.relationship("InscriptionAnnuelle")
    participant = db.relationship("Participant")
    reservation = db.relationship("Reservation", backref=db.backref(
        "encaissements", order_by="Encaissement.id", lazy="selectin"))
    created_by = db.relationship("User", foreign_keys=[created_by_user_id])

    @property
    def mode_label(self):
        return MODES_PAIEMENT_LABELS.get(self.mode, self.mode)

    @property
    def montant_ventile(self) -> float:
        return round(sum(float(v.montant or 0) for v in self.ventilations), 2)

    @property
    def reste_a_ventiler(self) -> float:
        """Part non rattachée à une cotisation (trop-perçu ou attente)."""
        if self.origine_id or self.montant <= 0:
            return 0.0
        return round(max(0.0, float(self.montant) - self.montant_ventile - self.montant_contre_passe), 2)

    @property
    def montant_contre_passe(self) -> float:
        return round(-sum(float(c.montant or 0) for c in self.contre_passations), 2)

    @property
    def est_contre_passe(self) -> bool:
        return self.origine_id is None and self.montant > 0 and self.montant_contre_passe >= self.montant - 0.009


# ---------- CAISSE (espèces & chèques) ----------

TYPES_MOUVEMENT_CAISSE = ["fond", "depot", "comptage", "ajustement"]
TYPES_MOUVEMENT_CAISSE_LABELS = {
    "fond": "Fond de caisse",
    "depot": "Dépôt en banque",
    "comptage": "Comptage (arrêté de caisse)",
    "ajustement": "Ajustement",
}


class RapprochementBulletin(db.Model):
    """Règlement noté sur un ancien bulletin, classé à la reprise (défaut A).

    Valeurs d'origine figées (montant, dernier mode, date) : la colonne du
    bulletin n'est plus qu'un miroir du total réglé et peut avoir été
    réécrite depuis. ``classement`` : reporte (preuve dans ``preuve``),
    suivi (déjà dans le registre des encaissements), a_rapprocher (une
    personne tranche). ``decision`` : report_confirme (rien n'est ajouté) ou
    encaissement_constate (``encaissement_id`` : somme ajoutée « à
    qualifier », hors caisse, jamais en double).
    """
    __tablename__ = "rapprochement_bulletin"

    id = db.Column(db.Integer, primary_key=True)
    cle = db.Column(db.String(80), nullable=False, unique=True)
    inscription_annuelle_id = db.Column(db.Integer, db.ForeignKey("inscription_annuelle.id", ondelete="SET NULL"),
                                        nullable=True, index=True)
    annee_scolaire = db.Column(db.Integer, nullable=False)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"), nullable=True)
    foyer_id = db.Column(db.Integer, nullable=True)
    montant_origine = db.Column(db.Float, nullable=False)
    mode_origine = db.Column(db.String(20), nullable=True)
    date_origine = db.Column(db.Date, nullable=True)
    statut_bulletin = db.Column(db.String(30), nullable=True)
    #: base (valeur lue en base à la migration) | sauvegarde (valeur lue dans un lot)
    source = db.Column(db.String(20), nullable=False, default="base")
    source_detail = db.Column(db.String(120), nullable=True)
    classement = db.Column(db.String(20), nullable=False, index=True)
    montant_prouve = db.Column(db.Float, nullable=False, default=0.0)
    montant_ecart = db.Column(db.Float, nullable=False, default=0.0)
    preuve = db.Column(db.Text, nullable=True)
    motif = db.Column(db.String(255), nullable=True)
    encaissement_ancien_id = db.Column(db.Integer, db.ForeignKey("encaissement.id", ondelete="SET NULL"), nullable=True)
    version_classement = db.Column(db.Integer, nullable=False, default=1)
    cree_le = db.Column(db.DateTime, default=utcnow, nullable=False)

    decision = db.Column(db.String(30), nullable=True, index=True)
    decision_montant = db.Column(db.Float, nullable=True)
    decision_note = db.Column(db.String(255), nullable=True)
    encaissement_id = db.Column(db.Integer, db.ForeignKey("encaissement.id", ondelete="SET NULL"), nullable=True)
    decide_par_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    decide_le = db.Column(db.DateTime, nullable=True)
    #: Contrôle a posteriori (consolidation après la PR #60) : doublon_a_annuler
    #: (somme « à qualifier » historique jamais annulée alors qu'une somme
    #: distincte a été constatée), a_verifier (somme historique déjà qualifiée
    #: alors qu'un report existe : impossible à départager seul), corrige,
    #: verifie. Vide : rien à signaler.
    controle = db.Column(db.String(30), nullable=True, index=True)
    controle_note = db.Column(db.String(255), nullable=True)

    inscription_annuelle = db.relationship("InscriptionAnnuelle")
    encaissement = db.relationship("Encaissement", foreign_keys=[encaissement_id])
    encaissement_ancien = db.relationship("Encaissement", foreign_keys=[encaissement_ancien_id])
    decide_par = db.relationship("User", foreign_keys=[decide_par_user_id])

    @property
    def preuve_detail(self) -> dict:
        try:
            return json.loads(self.preuve or "{}")
        except ValueError:
            return {}

    @property
    def mode_origine_label(self):
        return MODES_PAIEMENT_LABELS.get(self.mode_origine or "", self.mode_origine or "non noté")


class CaisseMouvement(db.Model):
    """Journal de la caisse (la boîte physique : espèces + chèques).

    Les ENCAISSEMENTS n'apparaissent pas ici : ce sont les règlements
    (Paiement) en espèces/chèque et les dons en numéraire déjà saisis
    ailleurs — la caisse les lit, jamais de double saisie. Cette table ne
    stocke que ce qui est propre à la caisse :
    - ``fond``       : nouveau montant du fond de caisse (le dernier fait foi) ;
    - ``depot``      : sortie vers la banque (montant déposé, positif) ;
    - ``comptage``   : arrêté de caisse (montant = constaté, ecart = constaté − théorique) ;
    - ``ajustement`` : correction signée du théorique (auto-créée par un
                       comptage en écart, ou manuelle avec motif).
    """
    __tablename__ = "caisse_mouvement"

    id = db.Column(db.Integer, primary_key=True)
    type_mouvement = db.Column(db.String(20), nullable=False, index=True)
    canal = db.Column(db.String(10), nullable=False, default="especes", index=True)  # especes | cheque
    montant = db.Column(db.Float, nullable=False, default=0.0)
    ecart = db.Column(db.Float, nullable=True)          # comptage uniquement
    nb_cheques = db.Column(db.Integer, nullable=True)   # dépôt de chèques
    # En JSON. Comptage pièce par pièce : {"valeur en centimes": quantité}.
    # Annulation d'un dépôt : ["e12", "d3"], les chèques qu'il contenait.
    detail = db.Column(db.Text, nullable=True)
    # Écriture inverse : le dépôt qu'elle annule (montant négatif). Unique :
    # un dépôt ne s'annule qu'une fois.
    origine_id = db.Column(db.Integer, db.ForeignKey("caisse_mouvement.id", ondelete="RESTRICT",
                                                     name="fk_caisse_mouvement_origine"), nullable=True)
    # Jeton du formulaire : un double envoi ne crée pas deux mouvements.
    jeton = db.Column(db.String(64), nullable=True, unique=True)
    date_mouvement = db.Column(db.Date, nullable=False, index=True)
    commentaire = db.Column(db.String(255), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    __table_args__ = (db.Index("uq_caisse_mouvement_origine", "origine_id", unique=True),)

    user = db.relationship("User")
    annulation = db.relationship("CaisseMouvement", uselist=False, foreign_keys=[origine_id],
                                 backref=db.backref("origine", remote_side=[id]))

    @property
    def type_label(self):
        if self.type_mouvement == "depot" and self.origine_id:
            return "Dépôt annulé"
        return TYPES_MOUVEMENT_CAISSE_LABELS.get(self.type_mouvement, self.type_mouvement)


# ---------- AGENDA : préférences du flux + créneaux hors ateliers ----------

TYPES_CRENEAU = ["reunion", "preparation", "formation", "partenariat", "administratif", "autre"]
TYPES_CRENEAU_LABELS = {
    "reunion": "Réunion",
    "preparation": "Préparation",
    "formation": "Formation",
    "partenariat": "Partenariat",
    "administratif": "Administratif",
    "autre": "Autre",
}


class AgendaPreference(db.Model):
    """Réglages personnels du flux calendrier iCal (titre, description,
    fenêtre, préparation automatique…). Stockés en JSON : on peut ajouter
    des options sans migration."""
    __tablename__ = "agenda_preference"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    options_json = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User", backref=db.backref("agenda_pref", uselist=False, cascade="all, delete-orphan"))


class AgendaCreneau(db.Model):
    """Créneau de travail hors ateliers (réunion, préparation, formation…).

    Complète les séances dans le flux calendrier : l'agenda extrait par les
    financeurs reflète alors TOUT le temps effectif, pas seulement le
    face-à-face. Personnel à chaque utilisateur. La répétition hebdomadaire
    est matérialisée à la création (une ligne par occurrence) : simple,
    fiable, chaque occurrence reste modifiable/supprimable individuellement.
    """
    __tablename__ = "agenda_creneau"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    type_creneau = db.Column(db.String(20), nullable=False, default="reunion")
    titre = db.Column(db.String(200), nullable=False)
    date_creneau = db.Column(db.Date, nullable=False, index=True)
    heure_debut = db.Column(db.String(10), nullable=True)
    heure_fin = db.Column(db.String(10), nullable=True)
    description = db.Column(db.String(500), nullable=True)
    #: Salle du créneau (réunion, formation…). Même effet que sur une
    #: séance : la salle se bloque toute seule dans le planning.
    espace_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="SET NULL"), nullable=True, index=True)
    # Rattachement facultatif à une subvention : le créneau compte alors dans
    # la feuille de temps du financeur (réunion projet, préparation dédiée…).
    subvention_id = db.Column(db.Integer, db.ForeignKey("subvention.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User")
    subvention = db.relationship("Subvention")

    @property
    def type_label(self):
        return TYPES_CRENEAU_LABELS.get(self.type_creneau, self.type_creneau)

    @property
    def duree_minutes(self):
        try:
            h1, m1 = (self.heure_debut or "").split(":")[:2]
            h2, m2 = (self.heure_fin or "").split(":")[:2]
            d = (int(h2) * 60 + int(m2)) - (int(h1) * 60 + int(m1))
            return d if d > 0 else 0
        except Exception:
            return 0


class GoogleAgendaCompte(db.Model):
    """Connexion Google Agenda d'une personne (synchro « push » temps réel).

    Complète le flux iCal : au lieu d'attendre que Google relise le flux
    (souvent 24 h), l'application POUSSE chaque séance via l'API Google
    Calendar dès sa création/modification. Les événements vont dans un
    calendrier dédié créé dans le compte Google de la personne — jamais
    dans son calendrier principal — pour pouvoir tout retirer proprement.
    """
    __tablename__ = "google_agenda_compte"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    #: Adresse du compte Google connecté (affichage/vérification uniquement).
    google_email = db.Column(db.String(255), nullable=True)
    #: Jeton long-terme délivré par Google (access_type=offline). Révocable
    #: à tout moment côté application (déconnexion) ou côté compte Google.
    refresh_token = db.Column(db.Text, nullable=False)
    #: Jeton court-terme mis en cache (renouvelé automatiquement à expiration).
    access_token = db.Column(db.Text, nullable=True)
    access_token_expire_at = db.Column(db.DateTime, nullable=True)
    #: Calendrier dédié « Séances — … » créé à la connexion.
    calendar_id = db.Column(db.String(255), nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    derniere_synchro = db.Column(db.DateTime, nullable=True)
    #: Dernière erreur rencontrée (None = tout va bien). Affichée sur la
    #: page Mon agenda pour que la personne sache si la synchro décroche.
    derniere_erreur = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    user = db.relationship("User", backref=db.backref("google_agenda", uselist=False, cascade="all, delete-orphan"))
    evenements = db.relationship("GoogleAgendaEvenement", backref="compte", cascade="all, delete-orphan")


class GoogleAgendaEvenement(db.Model):
    """Correspondance séance OU créneau ↔ événement Google (par compte).

    Exactement une des deux références (``session_id`` / ``creneau_id``)
    est renseignée. ``empreinte`` est le hachage du contenu poussé : si
    rien n'a changé, aucune requête n'est envoyée à Google (la
    resynchronisation périodique reste alors quasi gratuite).
    """
    __tablename__ = "google_agenda_evenement"

    id = db.Column(db.Integer, primary_key=True)
    compte_id = db.Column(db.Integer, db.ForeignKey("google_agenda_compte.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("session_activite.id", ondelete="CASCADE"), nullable=True, index=True)
    #: Créneau hors ateliers. Référence SOUPLE (pas de clé étrangère) : un
    #: créneau se supprime définitivement, et la correspondance doit lui
    #: survivre le temps d'aller retirer l'événement côté Google.
    creneau_id = db.Column(db.Integer, nullable=True, index=True)
    google_event_id = db.Column(db.String(255), nullable=False)
    empreinte = db.Column(db.String(64), nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("compte_id", "session_id", name="uq_google_agenda_compte_session"),
        db.UniqueConstraint("compte_id", "creneau_id", name="uq_google_agenda_compte_creneau"),
    )


# ---------- TRANSITIONS (thématiques, défis, mesures) ----------

#: Thématiques par défaut, créées au premier usage (modifiables ensuite).
TRANSITION_THEMATIQUES_DEFAUT = [
    ("alimentation", "Alimentation durable"),
    ("mobilite", "Mobilité douce"),
    ("energie", "Énergie & sobriété"),
    ("reemploi", "Déchets & réemploi"),
    ("nature", "Nature & biodiversité"),
    ("numerique", "Numérique responsable"),
]

STATUTS_DEFI = ["en_cours", "realise", "abandonne"]
STATUTS_DEFI_LABELS = {
    "en_cours": "En cours",
    "realise": "Réalisé",
    "abandonne": "Abandonné",
}

#: Ateliers ↔ thématiques transitions (un atelier peut toucher plusieurs).
atelier_transition_thematique = db.Table(
    "atelier_transition_thematique",
    db.Column("atelier_id", db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), primary_key=True),
    db.Column("thematique_id", db.Integer, db.ForeignKey("transition_thematique.id", ondelete="CASCADE"), primary_key=True),
)

#: Ateliers ↔ objectifs sectoriels (croisement thématique × OS demandé au cadrage).
atelier_transition_objectif = db.Table(
    "atelier_transition_objectif",
    db.Column("atelier_id", db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), primary_key=True),
    db.Column("objectif_id", db.Integer, db.ForeignKey("objectif_sectoriel.id", ondelete="CASCADE"), primary_key=True),
)


class TransitionThematique(db.Model):
    """Référentiel des thématiques de transition (alimentation, mobilité…).

    Sert d'axe de classement des ateliers étiquetés « transitions », des
    défis habitants et des mesures chiffrées. Seedé avec une liste standard,
    modifiable depuis le module (renommage, ajout, désactivation)."""

    __tablename__ = "transition_thematique"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    libelle = db.Column(db.String(160), nullable=False)
    ordre = db.Column(db.Integer, nullable=False, default=0)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    ateliers = db.relationship(
        "AtelierActivite",
        secondary=atelier_transition_thematique,
        backref=db.backref("transition_thematiques", lazy="selectin"),
    )


class DefiTransition(db.Model):
    """Défi d'un habitant ou d'une famille (« un mois à vélo », « composter »).

    Le défi se rattache à une thématique (et, en option, à un objectif
    sectoriel). Porté par un participant OU un foyer. Cycle : en cours →
    réalisé / abandonné."""

    __tablename__ = "defi_transition"

    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(200), nullable=False)
    thematique_id = db.Column(db.Integer, db.ForeignKey("transition_thematique.id", ondelete="CASCADE"), nullable=False, index=True)
    objectif_id = db.Column(db.Integer, db.ForeignKey("objectif_sectoriel.id", ondelete="SET NULL"), nullable=True, index=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=True, index=True)
    foyer_id = db.Column(db.Integer, db.ForeignKey("foyer.id", ondelete="CASCADE"), nullable=True, index=True)

    statut = db.Column(db.String(20), nullable=False, default="en_cours", index=True)
    date_engagement = db.Column(db.Date, nullable=False, index=True)
    date_realisation = db.Column(db.Date, nullable=True)
    commentaire = db.Column(db.String(500), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    thematique = db.relationship("TransitionThematique", backref=db.backref("defis", passive_deletes=True))
    objectif = db.relationship("ObjectifSectoriel")
    participant = db.relationship(
        "Participant",
        backref=db.backref("defis_transition", cascade="all, delete-orphan", passive_deletes=True),
    )
    foyer = db.relationship(
        "Foyer",
        backref=db.backref("defis_transition", cascade="all, delete-orphan", passive_deletes=True),
    )

    @property
    def statut_label(self):
        return STATUTS_DEFI_LABELS.get(self.statut, self.statut)

    @property
    def porteur_label(self):
        if self.participant is not None:
            return f"{self.participant.prenom} {self.participant.nom}"
        if self.foyer is not None:
            return self.foyer.nom or f"Foyer #{self.foyer_id}"
        return "—"


class TransitionMesure(db.Model):
    """Mesure chiffrée saisie à la main sur un atelier transitions.

    Ex. « km évités : 120 », « kg détournés de la benne : 45 »,
    « repas végétariens servis : 60 ». Libellé et unité libres : le tableau
    de bord et l'export additionnent par (libellé, unité) et par thématique.
    Valeurs indicatives, destinées au suivi et aux bilans — pas des mesures
    certifiées."""

    __tablename__ = "transition_mesure"

    id = db.Column(db.Integer, primary_key=True)
    atelier_id = db.Column(db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), nullable=False, index=True)
    thematique_id = db.Column(db.Integer, db.ForeignKey("transition_thematique.id", ondelete="SET NULL"), nullable=True, index=True)

    libelle = db.Column(db.String(160), nullable=False)
    valeur = db.Column(db.Float, nullable=False, default=0.0)
    unite = db.Column(db.String(40), nullable=True)
    date_mesure = db.Column(db.Date, nullable=False, index=True)
    commentaire = db.Column(db.String(255), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    atelier = db.relationship(
        "AtelierActivite",
        backref=db.backref("transition_mesures", cascade="all, delete-orphan", passive_deletes=True),
    )
    thematique = db.relationship("TransitionThematique")


# Rattachement tardif : ObjectifSectoriel est défini plus haut dans le fichier,
# la table d'association juste au-dessus. Expose atelier.transition_objectifs.
ObjectifSectoriel.ateliers_transitions = db.relationship(
    "AtelierActivite",
    secondary=atelier_transition_objectif,
    backref=db.backref("transition_objectifs", lazy="selectin"),
)


# ---------- VEILLE FINANCEMENTS ----------
class VeilleSource(db.Model):
    """Une source surveillée par la veille financements.

    Trois familles (``type_source``) :
    - ``aides_territoires`` : l'API publique Aides-territoires (État, régions,
      départements, Europe...) — la plus riche, filtrée « associations » ;
    - ``rss`` : n'importe quel flux RSS/Atom (fondations, collectivités...) ;
    - ``html_liens`` : une page web dont on extrait les liens ressemblant à
      des appels à projets (villes, agglos, CAF... sans flux RSS).
    """

    __tablename__ = "veille_source"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(160), nullable=False)
    type_source = db.Column(db.String(30), nullable=False, default="rss")
    url = db.Column(db.String(500), nullable=False)
    # Clé API facultative (nécessaire uniquement pour Aides-territoires :
    # compte gratuit sur aides-territoires.beta.gouv.fr → « Mon compte » → API).
    api_cle = db.Column(db.String(255), nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True)
    # Identifiant stable des sources livrées avec l'application : permet de
    # re-proposer le catalogue par défaut sans dupliquer ni écraser les
    # personnalisations de l'utilisateur.
    code_defaut = db.Column(db.String(60), nullable=True, unique=True)

    derniere_verification = db.Column(db.DateTime, nullable=True)
    dernier_statut = db.Column(db.String(20), nullable=True)  # ok | erreur
    dernier_message = db.Column(db.String(500), nullable=True)
    dernieres_trouvailles = db.Column(db.Integer, nullable=False, default=0)

    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<VeilleSource {self.nom} ({self.type_source})>"


class VeilleOpportunite(db.Model):
    """Un financement repéré par la veille (AAP, AMI, appel à candidatures...).

    Dédoublonnée par ``url_hash`` : un même appel revu lors d'un
    rafraîchissement ultérieur est mis à jour, jamais dupliqué, et le statut
    de suivi posé par l'équipe est conservé.
    """

    __tablename__ = "veille_opportunite"

    STATUTS = {
        "nouveau": "Nouveau",
        "a_etudier": "À étudier",
        "en_cours": "Candidature en cours",
        "depose": "Dossier déposé",
        "retenu": "Financement obtenu",
        "ecarte": "Écarté",
    }

    TYPES = {
        "aap": "Appel à projets",
        "ami": "Appel à manifestation d'intérêt",
        "candidature": "Appel à candidatures",
        "subvention": "Subvention / aide",
        "prix": "Prix / concours",
        "autre": "Autre",
    }

    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(
        db.Integer, db.ForeignKey("veille_source.id", ondelete="SET NULL"), nullable=True, index=True
    )

    titre = db.Column(db.String(300), nullable=False)
    financeur = db.Column(db.String(200), nullable=True)
    description = db.Column(db.Text, nullable=True)
    url = db.Column(db.String(600), nullable=False)
    url_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)

    type_dispositif = db.Column(db.String(20), nullable=False, default="autre")
    date_publication = db.Column(db.Date, nullable=True)
    date_cloture = db.Column(db.Date, nullable=True, index=True)

    # Pertinence pour la structure : somme des poids des mots-clés du profil
    # associatif retrouvés dans le titre/la description (voir le service).
    score = db.Column(db.Integer, nullable=False, default=0)
    mots_cles = db.Column(db.String(300), nullable=True)

    statut = db.Column(db.String(20), nullable=False, default="nouveau", index=True)
    commentaire = db.Column(db.String(500), nullable=True)

    cree_le = db.Column(db.DateTime, default=utcnow, nullable=False)
    maj_le = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    source = db.relationship(
        "VeilleSource",
        backref=db.backref("opportunites", passive_deletes=True),
    )

    @property
    def est_expiree(self) -> bool:
        return self.date_cloture is not None and self.date_cloture < date.today()

    @property
    def jours_restants(self) -> int | None:
        if self.date_cloture is None:
            return None
        return (self.date_cloture - date.today()).days

    def __repr__(self) -> str:  # pragma: no cover
        return f"<VeilleOpportunite {self.titre[:40]!r} ({self.statut})>"


# ---------------------------------------------------------------------------
# INSCRIPTIONS ANNUELLES (campagne de rentrée, année scolaire)
# ---------------------------------------------------------------------------

#: Cycle de vie d'une inscription annuelle :
#: ``saisie``     : le bulletin est enregistré, aucune fiche participant créée ;
#: ``en_attente`` : la fiche participant existe et attend la 1re participation ;
#: ``active``     : la personne a été pointée présente au moins une fois ;
#: ``annulee``    : désistement (on garde la trace, on ne supprime pas).
STATUTS_INSCRIPTION_ANNUELLE = ["saisie", "en_attente", "active", "annulee"]
STATUTS_INSCRIPTION_ANNUELLE_LABELS = {
    "saisie": "Saisie (pas encore de fiche)",
    "en_attente": "En attente de 1re participation",
    "active": "Active (a participé)",
    "annulee": "Annulée",
}

#: Statut d'une fiche participant vis-à-vis de son inscription annuelle.
#: Le statut « spécial » demandé à l'accueil : la fiche existe, elle compte
#: dans l'annuaire, mais la personne n'est encore jamais venue.
STATUT_PARTICIPANT_ACTIF = "actif"
STATUT_PARTICIPANT_ATTENTE = "attente_premiere_participation"
STATUTS_PARTICIPANT_LABELS = {
    STATUT_PARTICIPANT_ACTIF: "Actif",
    STATUT_PARTICIPANT_ATTENTE: "Inscrit·e — en attente de 1re participation",
}

#: Une inscription est individuelle (une personne seule) ou familiale (un
#: foyer). Le type décide du tarif d'adhésion appliqué — la participation,
#: elle, se compte par personne dans les deux cas.
TYPES_INSCRIPTION_ANNUELLE = ["individuelle", "familiale"]
TYPES_INSCRIPTION_ANNUELLE_LABELS = {
    "individuelle": "Inscription individuelle",
    "familiale": "Inscription familiale",
}

JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
JOURS_SEMAINE_LABELS = {j: j.capitalize() for j in JOURS_SEMAINE}

DEMI_JOURNEES = ["matin", "apres_midi"]
DEMI_JOURNEES_LABELS = {"matin": "Matin", "apres_midi": "Après-midi"}


#: Ateliers souhaités à l'inscription (choix multiple sur le bulletin).
inscription_annuelle_atelier = db.Table(
    "inscription_annuelle_atelier",
    db.Column("inscription_id", db.Integer, db.ForeignKey("inscription_annuelle.id", ondelete="CASCADE"), primary_key=True),
    db.Column("atelier_id", db.Integer, db.ForeignKey("atelier_activite.id", ondelete="CASCADE"), primary_key=True),
)


class ProcheMineur(db.Model):
    """Qui prévenir pour un enfant, dans l'ordre, et qui peut venir le chercher.

    Ces numéros restent d'une année sur l'autre, contrairement au reste du
    dossier (``DossierMineur``) : ce sont eux qu'on cherche en urgence.
    """
    __tablename__ = "proche_mineur"

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    rang = db.Column(db.Integer, nullable=False, default=0)
    nom = db.Column(db.String(160), nullable=False)
    lien = db.Column(db.String(80), nullable=True)
    telephone = db.Column(db.String(60), nullable=False)
    #: « le mardi », « après 18 h »…
    precision = db.Column(db.String(120), nullable=True)
    vient_chercher = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class DossierMineur(db.Model):
    """Ce que les parents d'un enfant ont décidé, pour UNE année scolaire.

    Une ligne par année : au 1er septembre il n'y en a pas encore, donc tout
    est à redemander, sans rien avoir à remettre à zéro. L'accord signé des
    années passées reste, c'est une preuve ; la santé, elle, est effacée
    (``app/services/mineurs.nettoyer``) et n'est jamais relue d'une autre année.
    """
    __tablename__ = "dossier_mineur"
    __table_args__ = (db.UniqueConstraint("participant_id", "annee_scolaire", name="uq_dossier_mineur_annee"),)

    id = db.Column(db.Integer, primary_key=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False, index=True)
    #: Année de la rentrée : 2026 pour 2026-2027.
    annee_scolaire = db.Column(db.Integer, nullable=False, index=True)

    #: « cherche », « seul », ou vide : pas encore demandé.
    depart = db.Column(db.String(20), nullable=True)

    #: Les autorisations ne valent que si ``accord_le`` est rempli.
    accord_le = db.Column(db.Date, nullable=True)
    accord_par = db.Column(db.String(160), nullable=True)
    accord_sur = db.Column(db.String(20), nullable=True)  # « tablette » ou « papier »
    accord_activites = db.Column(db.Boolean, nullable=False, default=False)
    accord_sortie = db.Column(db.Boolean, nullable=False, default=False)
    #: Les deux parents, ou celui qui exerce seul l'autorité parentale (loi du 19 février 2024).
    accord_photos = db.Column(db.Boolean, nullable=False, default=False)
    signature_path = db.Column(db.String(255), nullable=True)
    #: Le papier signé est revenu ; ses réponses sont peut-être encore à reporter.
    papier_revenu_le = db.Column(db.Date, nullable=True)

    #: « rien », « consigne », « sans_reponse », ou vide. Jamais le nom d'une
    #: maladie : la consigne à suivre, avec l'accord exprès des parents.
    sante = db.Column(db.String(20), nullable=True)
    consigne = db.Column(db.String(160), nullable=True)
    consigne_accord_le = db.Column(db.Date, nullable=True)
    #: Un protocole de soins (PAI) existe, sur papier.
    pai = db.Column(db.Boolean, nullable=False, default=False)
    pai_lieu = db.Column(db.String(160), nullable=True)

    created_at = db.Column(db.DateTime, default=utcnow)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow)


class InscriptionAnnuelle(db.Model):
    """Bulletin d'inscription annuelle (année scolaire), saisi à l'accueil.

    C'est l'étage AVANT la fiche participant : on récolte les coordonnées,
    le secteur qui a fait venir la personne, les ateliers souhaités et
    l'éventuelle envie de bénévolat. Le bulletin vit sa vie même si la fiche
    participant n'est pas créée tout de suite (file d'attente de la rentrée).

    Il est ensuite « transformé » en fiche participant portant le statut
    spécial « en attente de 1re participation » (voir
    ``app.services.inscriptions_annuelles``), et le règlement est confirmé
    ou non — avec, en option, création de l'adhésion dans le module
    Adhésions & participation.
    """

    __tablename__ = "inscription_annuelle"

    id = db.Column(db.Integer, primary_key=True)

    #: Année de rentrée (2026 -> « 2026-2027 »), même convention que les cotisations.
    annee_scolaire = db.Column(db.Integer, nullable=False, index=True)
    date_inscription = db.Column(db.Date, nullable=False, default=date.today)

    # --- Identité et coordonnées -------------------------------------------
    nom = db.Column(db.String(120), nullable=False)
    prenom = db.Column(db.String(120), nullable=False)
    adresse = db.Column(db.String(255), nullable=True)
    code_postal = db.Column(db.String(10), nullable=True)
    ville = db.Column(db.String(120), nullable=True)
    email = db.Column(db.String(180), nullable=True)
    telephone = db.Column(db.String(60), nullable=True)
    #: Compléments FACULTATIFS : ils ne sont pas demandés sur le bulletin,
    #: mais recopiés dans la fiche participant s'ils sont renseignés (l'âge
    #: et le genre alimentent les bilans SENACS et financeurs).
    date_naissance = db.Column(db.Date, nullable=True)
    genre = db.Column(db.String(20), nullable=True)

    #: Secteur qui fait venir la personne (référentiel Secteur, par libellé).
    secteur_orienteur = db.Column(db.String(80), nullable=True, index=True)

    # --- Foyer --------------------------------------------------------------
    #: « individuelle » ou « familiale ». Une inscription familiale déclare les
    #: autres membres du foyer (voir ``membres``) : ils deviennent des fiches
    #: participant regroupées dans un ``Foyer``, exactement comme un
    #: rapprochement fait à la main depuis une fiche.
    type_inscription = db.Column(db.String(20), nullable=False, default="individuelle", index=True)
    #: Foyer créé ou rejoint à la transformation (NULL tant qu'elle n'a pas eu lieu).
    foyer_id = db.Column(db.Integer, db.ForeignKey("foyer.id", ondelete="SET NULL"), nullable=True, index=True)

    # --- Ateliers souhaités -------------------------------------------------
    #: Champ libre en complément des cases cochées (atelier pas encore créé,
    #: demande floue, précision d'horaire…).
    ateliers_libre = db.Column(db.Text, nullable=True)

    commentaire = db.Column(db.Text, nullable=True)

    # --- Bénévolat ----------------------------------------------------------
    benevolat_souhaite = db.Column(db.Boolean, nullable=False, default=False, index=True)
    #: « Pour quoi faire » : champ libre rempli seulement si l'envie est là.
    benevolat_mission = db.Column(db.Text, nullable=True)
    #: « Je ne sais pas » : la personne veut aider mais ne sait pas encore quand.
    benevolat_dispo_inconnue = db.Column(db.Boolean, nullable=False, default=False)

    # --- Cycle de vie -------------------------------------------------------
    statut = db.Column(db.String(20), nullable=False, default="saisie", index=True)
    participant_id = db.Column(db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"), nullable=True, index=True)
    premiere_participation_le = db.Column(db.Date, nullable=True)

    # --- Règlement ----------------------------------------------------------
    #: « rien » / « partiel » / « complet ». Recalculé depuis les cotisations
    #: dès qu'elles existent (module Adhésions), pour que l'état affiché ici
    #: et celui de la fiche participant ne divergent jamais.
    reglement_statut = db.Column(db.String(20), nullable=False, default="rien", index=True)
    #: Montant dû (adhésion + participations), figé pour lister et exporter.
    reglement_du = db.Column(db.Float, nullable=True)
    #: Vrai quand tout est réglé — miroir de ``reglement_statut``, conservé
    #: pour les filtres et exports qui raisonnent en oui/non.
    reglement_confirme = db.Column(db.Boolean, nullable=False, default=False, index=True)
    #: Montant encaissé constaté.
    reglement_montant = db.Column(db.Float, nullable=True)
    reglement_mode = db.Column(db.String(20), nullable=True)
    reglement_date = db.Column(db.Date, nullable=True)
    reglement_commentaire = db.Column(db.String(255), nullable=True)
    #: Adhésion créée le cas échéant dans le module Adhésions & participation.
    cotisation_id = db.Column(db.Integer, db.ForeignKey("cotisation.id", ondelete="SET NULL"), nullable=True)

    # --- Traçabilité --------------------------------------------------------
    created_secteur = db.Column(db.String(80), nullable=True, index=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    participant = db.relationship(
        "Participant",
        # Lues seulement si on les demande. Chargées d'office, elles ajoutaient
        # deux lectures à chaque écran qui affiche des personnes, pour rien.
        backref=db.backref("inscriptions_annuelles", lazy="select"),
    )
    cotisation = db.relationship("Cotisation")
    foyer = db.relationship("Foyer", backref=db.backref("inscriptions_annuelles", lazy="select"))
    ateliers = db.relationship(
        "AtelierActivite",
        secondary=inscription_annuelle_atelier,
        backref=db.backref("inscriptions_annuelles", lazy="dynamic"),
    )
    # Pas de ``passive_deletes`` ici : SQLite (base par défaut) n'applique pas
    # les ON DELETE CASCADE sans PRAGMA foreign_keys, et des créneaux orphelins
    # feraient sauter la contrainte d'unicité au prochain id réutilisé. L'ORM
    # supprime donc les lignes lui-même ; le CASCADE reste le filet PostgreSQL.
    disponibilites = db.relationship(
        "InscriptionAnnuelleDispo",
        back_populates="inscription",
        cascade="all, delete-orphan",
        order_by="InscriptionAnnuelleDispo.id",
    )
    membres = db.relationship(
        "InscriptionAnnuelleMembre",
        back_populates="inscription",
        cascade="all, delete-orphan",
        order_by="InscriptionAnnuelleMembre.ordre, InscriptionAnnuelleMembre.id",
    )

    __table_args__ = (
        db.Index("ix_inscription_annuelle_recherche", "annee_scolaire", "nom", "prenom"),
        db.Index("ix_inscription_annuelle_suivi", "annee_scolaire", "statut", "reglement_confirme"),
    )

    # --- Confort d'affichage ------------------------------------------------
    @property
    def libelle_annee(self) -> str:
        return f"{self.annee_scolaire}-{self.annee_scolaire + 1}"

    @property
    def statut_label(self) -> str:
        return STATUTS_INSCRIPTION_ANNUELLE_LABELS.get(self.statut, self.statut)

    @property
    def nom_complet(self) -> str:
        return f"{(self.prenom or '').strip()} {(self.nom or '').strip()}".strip()

    @property
    def adresse_complete(self) -> str:
        bloc = " ".join(x for x in [(self.code_postal or "").strip(), (self.ville or "").strip()] if x)
        return ", ".join(x for x in [(self.adresse or "").strip(), bloc] if x)

    @property
    def est_familiale(self) -> bool:
        return (self.type_inscription or "individuelle") == "familiale"

    @property
    def type_inscription_label(self) -> str:
        return TYPES_INSCRIPTION_ANNUELLE_LABELS.get(
            self.type_inscription or "individuelle", self.type_inscription
        )

    @property
    def type_adhesion(self) -> str:
        """Type de tarif d'adhésion applicable (clé de ``TarifBareme``)."""
        return "adhesion_familiale" if self.est_familiale else "adhesion_individuelle"

    @property
    def nb_personnes(self) -> int:
        """Nombre de personnes couvertes : l'inscrit·e principal·e + les membres.

        C'est le multiplicateur de la participation : chaque personne du foyer
        en paye une."""
        return 1 + len(self.membres or [])

    @property
    def reglement_label(self) -> str:
        from app.services.cotisations import ETATS_REGLEMENT_LABELS

        statut = self.reglement_statut or ("complet" if self.reglement_confirme else "rien")
        if statut == "complet":
            mode = MODES_PAIEMENT_LABELS.get(self.reglement_mode or "", self.reglement_mode or "")
            return f"Réglé{f' ({mode})' if mode else ''}"
        if statut == "partiel":
            reste = round(float(self.reglement_du or 0) - float(self.reglement_montant or 0), 2)
            return f"Partiellement réglé (reste {max(0.0, reste):.2f} €)"
        return ETATS_REGLEMENT_LABELS.get(statut, "Non réglé")

    @property
    def reglement_reste(self) -> float:
        return round(max(0.0, float(self.reglement_du or 0) - float(self.reglement_montant or 0)), 2)

    @property
    def creneaux_benevolat(self) -> list[tuple[str, str]]:
        """Créneaux cochés, ordonnés lundi→dimanche puis matin→après-midi."""
        ordre_j = {j: i for i, j in enumerate(JOURS_SEMAINE)}
        ordre_d = {d: i for i, d in enumerate(DEMI_JOURNEES)}
        rows = sorted(
            self.disponibilites or [],
            key=lambda d: (ordre_j.get(d.jour, 99), ordre_d.get(d.demi_journee, 99)),
        )
        return [(d.jour, d.demi_journee) for d in rows]

    @property
    def creneaux_benevolat_libelle(self) -> str:
        if self.benevolat_dispo_inconnue and not self.disponibilites:
            return "Ne sait pas encore"
        libelles = [
            f"{JOURS_SEMAINE_LABELS.get(j, j)} {DEMI_JOURNEES_LABELS.get(d, d).lower()}"
            for j, d in self.creneaux_benevolat
        ]
        if self.benevolat_dispo_inconnue:
            libelles.append("(reste à préciser)")
        return " · ".join(libelles) or "—"

    def a_creneau(self, jour: str, demi_journee: str) -> bool:
        return any(d.jour == jour and d.demi_journee == demi_journee for d in (self.disponibilites or []))

    def __repr__(self) -> str:  # pragma: no cover
        return f"<InscriptionAnnuelle {self.nom_complet!r} {self.libelle_annee} ({self.statut})>"


class InscriptionAnnuelleMembre(db.Model):
    """Un autre membre du foyer déclaré sur le bulletin d'inscription familiale.

    On récolte le strict nécessaire pour ouvrir une fiche : nom (repris de
    l'inscrit·e principal·e s'il n'est pas précisé — cas courant de la
    fratrie), prénom, date de naissance et, si la famille veut bien le dire,
    le lien de filiation. Ce dernier reste FACULTATIF : beaucoup de
    configurations familiales ne rentrent pas dans une case, et l'accueil n'a
    pas à en faire une condition d'inscription.

    À la transformation, chaque membre devient un ``Participant`` rattaché au
    même ``Foyer`` que l'inscrit·e principal·e — le même foyer que celui qu'on
    compose à la main depuis une fiche participant.
    """

    __tablename__ = "inscription_annuelle_membre"

    id = db.Column(db.Integer, primary_key=True)
    inscription_id = db.Column(
        db.Integer, db.ForeignKey("inscription_annuelle.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nom = db.Column(db.String(120), nullable=True)
    prenom = db.Column(db.String(120), nullable=False)
    date_naissance = db.Column(db.Date, nullable=True)
    #: « Fille », « conjoint », « neveu »… ou rien du tout.
    lien_filiation = db.Column(db.String(80), nullable=True)

    participant_id = db.Column(
        db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"), nullable=True, index=True
    )
    ordre = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    inscription = db.relationship("InscriptionAnnuelle", back_populates="membres")
    participant = db.relationship(
        "Participant",
        backref=db.backref("inscriptions_annuelles_membre", lazy="select"),
    )

    def nom_effectif(self) -> str:
        """Nom du membre, à défaut celui de l'inscrit·e principal·e."""
        propre = (self.nom or "").strip()
        if propre:
            return propre
        return (getattr(self.inscription, "nom", "") or "").strip()

    @property
    def nom_complet(self) -> str:
        return f"{(self.prenom or '').strip()} {self.nom_effectif()}".strip()

    @property
    def age(self):
        """Âge révolu aujourd'hui (None si la date de naissance manque)."""
        from app.services.genre import age_au
        return age_au(self.date_naissance)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<InscriptionAnnuelleMembre {self.nom_complet!r}>"


class InscriptionAnnuelleDispo(db.Model):
    """Un créneau de disponibilité coché pour le bénévolat (jour × demi-journée)."""

    __tablename__ = "inscription_annuelle_dispo"

    id = db.Column(db.Integer, primary_key=True)
    inscription_id = db.Column(
        db.Integer, db.ForeignKey("inscription_annuelle.id", ondelete="CASCADE"), nullable=False, index=True
    )
    jour = db.Column(db.String(12), nullable=False)
    demi_journee = db.Column(db.String(12), nullable=False)

    inscription = db.relationship("InscriptionAnnuelle", back_populates="disponibilites")

    __table_args__ = (
        db.UniqueConstraint("inscription_id", "jour", "demi_journee", name="uq_inscription_annuelle_dispo"),
    )

    @property
    def libelle(self) -> str:
        return f"{JOURS_SEMAINE_LABELS.get(self.jour, self.jour)} {DEMI_JOURNEES_LABELS.get(self.demi_journee, self.demi_journee).lower()}"


# =====================================================================
# SALLES & ESPACES — référentiel des lieux, occupations, stockage
# =====================================================================
#
# Principe central : un espace n'est PAS une ligne dans une liste plate,
# c'est un NŒUD DANS UN ARBRE (``Espace.parent_id``). C'est ce qui permet
# de gérer sans cas particulier :
#   - la grande salle d'activité séparable en deux par cloisons amovibles
#     (« Grande salle » parent de « Demi-salle A » et « Demi-salle B ») ;
#   - l'espace petite enfance qui contient garderie, dortoir, snoezelen… ;
#   - les points de stockage (« Armoire sécurisée n°1 » enfant de l'atelier).
#
# Règle d'or de la disponibilité, écrite UNE SEULE FOIS dans
# ``app/services/salles.py`` : occuper un espace rend indisponibles tous
# ses ANCÊTRES et tous ses DESCENDANTS. Louer la demi-salle A interdit la
# grande salle entière ; louer la grande salle interdit les deux moitiés.

#: Nature d'un site : d'où vient le bâtiment, et donc ce qu'on a le droit
#: d'en faire. ``mis_a_disposition`` est le cas du bâtiment municipal.
TYPES_SITE = ["propriete", "mis_a_disposition", "externe"]
TYPES_SITE_LABELS = {
    "propriete": "Propriété de la structure",
    "mis_a_disposition": "Mis à disposition (mairie, bailleur…)",
    "externe": "Site externe (agglomération, partenaire)",
}

#: Ce que la convention d'occupation autorise vis-à-vis des tiers. Sert de
#: garde-fou : on affiche l'avertissement au moment de louer, on ne
#: découvre pas la restriction après la signature.
REGIMES_SOUS_LOCATION = ["autorisee", "soumise_autorisation", "interdite", "inconnue"]
REGIMES_SOUS_LOCATION_LABELS = {
    "autorisee": "Mise à disposition de tiers autorisée",
    "soumise_autorisation": "Soumise à autorisation préalable",
    "interdite": "Interdite par la convention",
    "inconnue": "Non renseigné",
}

#: Nature d'un espace. Purement descriptif (filtres, icônes, regroupements) :
#: ce sont les drapeaux ``reservable`` / ``louable`` / ``stockage`` qui
#: décident du comportement réel, jamais le type.
TYPES_ESPACE = [
    "zone", "salle", "bureau", "atelier", "cuisine",
    "sanitaire", "exterieur", "circulation", "stockage", "technique",
]
TYPES_ESPACE_LABELS = {
    "zone": "Zone / aile",
    "salle": "Salle",
    "bureau": "Bureau",
    "atelier": "Atelier",
    "cuisine": "Cuisine",
    "sanitaire": "Sanitaires / vestiaire",
    "exterieur": "Espace extérieur",
    "circulation": "Hall / circulation",
    "stockage": "Rangement / stockage",
    "technique": "Local technique",
}
TYPES_ESPACE_ICONES = {
    "zone": "🏢", "salle": "🚪", "bureau": "💼", "atelier": "🔧", "cuisine": "🍳",
    "sanitaire": "🚻", "exterieur": "🌳", "circulation": "🚶", "stockage": "📦", "technique": "⚙️",
}

#: Origine d'une occupation. Une seule table pour toutes, sinon la détection
#: de conflits devrait interroger autant de tables qu'il y a de natures.
#:
#: Les deux premières sont PILOTÉES : elles naissent et meurent avec leur
#: séance ou leur créneau d'agenda, et ne se modifient qu'à leur source. Les
#: quatre suivantes sont saisies à la main directement sur le planning, et
#: se suppriment librement. La distinction n'est pas cosmétique : la
#: réconciliation reconstruit les premières et ne doit jamais toucher aux
#: secondes.
ORIGINES_OCCUPATION = ["seance", "creneau", "interne", "reunion", "location", "blocage"]
ORIGINES_OCCUPATION_LABELS = {
    "seance": "Séance d'atelier",
    "creneau": "Créneau agenda (réunion, préparation…)",
    "interne": "Activité / atelier",
    "reunion": "Réunion, temps d'équipe",
    "location": "Mise à disposition / location",
    "blocage": "Indisponibilité (travaux, fermeture…)",
}

#: Natures posées à la main, dans les mots de l'accueil. L'ordre est celui
#: de la liste à l'écran : du plus fréquent au plus rare.
ORIGINES_MANUELLES = ["interne", "reunion", "location", "blocage"]
ORIGINES_MANUELLES_AIDE = {
    "interne": "Un atelier, une animation, un temps d'accueil du public.",
    "reunion": "Une réunion d'équipe, une préparation, un rendez-vous partenaire.",
    "location": "Une association, une entreprise ou un particulier occupe les lieux.",
    "blocage": "Personne n'occupe la salle, mais elle n'est pas utilisable : travaux, fermeture, panne.",
}

#: Origines pilotées par une source : ni supprimables ni modifiables depuis
#: le planning, elles reviendraient à la synchronisation suivante.
ORIGINES_PILOTEES = ["seance", "creneau"]

STATUTS_OCCUPATION = ["confirme", "option", "annule"]
STATUTS_OCCUPATION_LABELS = {
    "confirme": "Confirmée",
    "option": "Option (pré-réservation)",
    "annule": "Annulée",
}


def minutes_depuis_texte(valeur) -> int | None:
    """Convertit « 14:00 », « 9h30 », « 0900 » en minutes depuis minuit.

    Les heures sont stockées en texte libre dans les séances et les
    créneaux existants : impossible de comparer « 9:00 » et « 09:00 »
    lexicographiquement. On normalise donc en entier une bonne fois pour
    toutes, ce qui rend les chevauchements triviaux à calculer.

    Retourne ``None`` si la valeur est vide ou inexploitable.
    """
    if valeur is None:
        return None
    if isinstance(valeur, int):
        return valeur if 0 <= valeur <= 24 * 60 else None
    txt = str(valeur).strip().lower().replace("h", ":").replace(".", ":")
    if not txt:
        return None
    if ":" not in txt and txt.isdigit() and len(txt) == 4:  # « 0900 »
        txt = txt[:2] + ":" + txt[2:]
    morceaux = txt.split(":")
    try:
        heures = int(morceaux[0])
        minutes = int(morceaux[1]) if len(morceaux) > 1 and morceaux[1] else 0
    except (TypeError, ValueError):
        return None
    if not (0 <= heures <= 24) or not (0 <= minutes < 60):
        return None
    total = heures * 60 + minutes
    return total if 0 <= total <= 24 * 60 else None


def texte_depuis_minutes(valeur) -> str:
    """Formate des minutes depuis minuit en « 14:00 » (vide si None)."""
    if valeur is None:
        return ""
    try:
        v = int(valeur)
    except (TypeError, ValueError):
        return ""
    return f"{v // 60:02d}:{v % 60:02d}"


class Site(db.Model):
    """Un bâtiment ou un lieu distinct : le centre social, une salle
    municipale prêtée à l'autre bout de l'agglo, un local partenaire.

    Porte la convention d'occupation (qui met à disposition, jusqu'à quand,
    et surtout ce qu'elle autorise vis-à-vis des tiers) ainsi que la valeur
    locative annuelle estimée, qui alimente la valorisation des
    contributions volontaires en nature au compte de résultat.
    """

    __tablename__ = "site"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(180), nullable=False)
    code = db.Column(db.String(40), nullable=False, unique=True, index=True)
    type_site = db.Column(db.String(30), nullable=False, default="propriete", index=True)

    adresse = db.Column(db.String(255), nullable=True)
    code_postal = db.Column(db.String(10), nullable=True)
    ville = db.Column(db.String(120), nullable=True)

    #: Qui met le site à disposition (la commune, un bailleur…).
    proprietaire = db.Column(db.String(180), nullable=True)
    convention_reference = db.Column(db.String(120), nullable=True)
    convention_debut = db.Column(db.Date, nullable=True)
    convention_fin = db.Column(db.Date, nullable=True)
    regime_sous_location = db.Column(db.String(30), nullable=False, default="inconnue")
    convention_notes = db.Column(db.Text, nullable=True)

    #: Valeur locative annuelle estimée de l'ensemble du site. Sert de
    #: repli quand les espaces n'ont pas de valeur individuelle.
    valeur_locative_annuelle = db.Column(db.Float, nullable=True)

    # --- Identité pour les contrats ------------------------------------
    #: Qui met à disposition, tel que ça doit figurer sur un contrat. Vide,
    #: on reprend le nom de la structure défini dans les réglages.
    bailleur_nom = db.Column(db.String(180), nullable=True)
    bailleur_adresse = db.Column(db.String(255), nullable=True)
    bailleur_siret = db.Column(db.String(20), nullable=True)
    bailleur_representant = db.Column(db.String(160), nullable=True)
    bailleur_qualite = db.Column(db.String(120), nullable=True)
    #: Conditions générales imprimées au dos du contrat. Modifiables sans
    #: toucher au code : une structure fait évoluer ses règles, et personne
    #: ne devrait avoir à demander un développement pour ça.
    conditions_generales = db.Column(db.Text, nullable=True)

    #: Assujettissement à la TVA sur les mises à disposition. La plupart
    #: des centres sociaux ne le sont pas et doivent porter la mention
    #: d'exonération sur leurs contrats et factures.
    tva_applicable = db.Column(db.Boolean, nullable=False, default=False)
    mention_tva = db.Column(db.String(255), nullable=True)

    #: Horaires d'ouverture par jour de semaine, en JSON :
    #: ``{"lundi": ["09:00", "18:00"], "dimanche": null}``. Une plage
    #: absente ou nulle signifie « fermé ». Sert à borner les plannings et
    #: à éviter qu'on réserve le dimanche à 3 h du matin par mégarde.
    horaires_json = db.Column(db.Text, nullable=True)

    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    # Pas de ``passive_deletes`` : SQLite (base par défaut) n'applique pas les
    # ON DELETE CASCADE sans PRAGMA foreign_keys. L'ORM fait donc le ménage
    # lui-même ; le CASCADE en base reste le filet de sécurité PostgreSQL.
    espaces = db.relationship(
        "Espace", back_populates="site", cascade="all, delete-orphan",
        order_by="Espace.ordre, Espace.nom",
    )

    @property
    def type_label(self) -> str:
        return TYPES_SITE_LABELS.get(self.type_site, self.type_site)

    @property
    def regime_label(self) -> str:
        return REGIMES_SOUS_LOCATION_LABELS.get(self.regime_sous_location, self.regime_sous_location)

    def identite_bailleur(self, defaut_nom: str = "") -> dict:
        """Le bloc « entre les soussignés » d'un contrat, côté structure."""
        return {
            "nom": (self.bailleur_nom or defaut_nom or "").strip(),
            "adresse": (self.bailleur_adresse or self.adresse or "").strip(),
            "code_postal": (self.code_postal or "").strip(),
            "ville": (self.ville or "").strip(),
            "siret": (self.bailleur_siret or "").strip(),
            "representant": (self.bailleur_representant or "").strip(),
            "qualite": (self.bailleur_qualite or "").strip(),
        }

    @property
    def mention_tva_affichee(self) -> str:
        """Mention légale à porter sur les contrats et factures."""
        if self.tva_applicable:
            return (self.mention_tva or "TVA applicable au taux en vigueur.").strip()
        return (self.mention_tva or "TVA non applicable, art. 293 B du CGI.").strip()

    @property
    def alerte_sous_location(self) -> str | None:
        """Message d'avertissement à afficher avant toute mise à disposition."""
        if self.regime_sous_location == "interdite":
            return "La convention d'occupation interdit la mise à disposition à des tiers."
        if self.regime_sous_location == "soumise_autorisation":
            return "Mise à disposition soumise à l'autorisation préalable du propriétaire."
        if self.regime_sous_location == "inconnue":
            return "Régime de mise à disposition non renseigné : à vérifier dans la convention."
        return None

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Site {self.code} {self.nom!r}>"


class Espace(db.Model):
    """Un nœud du plan : aile, salle, bureau, sanitaire, armoire sécurisée.

    Trois drapeaux indépendants commandent tout le comportement :

    - ``reservable`` : l'espace peut recevoir une occupation et apparaît
      dans les plannings. Un WC public ou une armoire : non.
    - ``louable`` : l'espace peut être mis à disposition d'un TIERS.
      Implique ``reservable``. Le bureau de la petite enfance est
      réservable en interne mais jamais louable ; la salle informatique
      peut l'être aussi (matériel sensible) selon le choix de l'équipe.
    - ``stockage`` : l'espace est proposé comme emplacement d'inventaire.
      C'est ce qui permet de dire « cette tablette est dans l'armoire
      sécurisée n°1 de l'atelier » sans polluer la liste des salles.
    """

    __tablename__ = "espace"

    id = db.Column(db.Integer, primary_key=True)
    site_id = db.Column(db.Integer, db.ForeignKey("site.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="CASCADE"), nullable=True, index=True)

    nom = db.Column(db.String(180), nullable=False)
    type_espace = db.Column(db.String(30), nullable=False, default="salle", index=True)
    #: Ordre d'affichage entre frères (plan de circulation réel plutôt
    #: qu'ordre alphabétique : le hall avant les salles du fond).
    ordre = db.Column(db.Integer, nullable=False, default=0)

    # --- Comportement -----------------------------------------------------
    reservable = db.Column(db.Boolean, nullable=False, default=True, index=True)
    louable = db.Column(db.Boolean, nullable=False, default=False, index=True)
    stockage = db.Column(db.Boolean, nullable=False, default=False, index=True)
    securise = db.Column(db.Boolean, nullable=False, default=False)
    detenteur_cle = db.Column(db.String(180), nullable=True)

    # --- Capacités --------------------------------------------------------
    #: Effectif maximal fixé par la commission de sécurité (ERP au sens
    #: « Établissement Recevant du Public »). Jamais dépassable.
    capacite_reglementaire = db.Column(db.Integer, nullable=True)
    #: Effectif de travail confortable, variable selon la configuration
    #: (12 en atelier numérique, 20 en réunion dans la même pièce).
    capacite_usage = db.Column(db.Integer, nullable=True)
    surface_m2 = db.Column(db.Float, nullable=True)
    pmr = db.Column(db.Boolean, nullable=False, default=False)

    #: Battement minimal EN MINUTES entre deux occupations successives :
    #: remise en état, ménage, aération. Une cuisine professionnelle en
    #: demande nettement plus qu'une salle de réunion.
    battement_minutes = db.Column(db.Integer, nullable=False, default=0)
    #: Prérequis à la mise à disposition (HACCP pour la cuisine pro…).
    habilitation_requise = db.Column(db.String(255), nullable=True)

    equipements = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    valeur_locative_annuelle = db.Column(db.Float, nullable=True)

    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    site = db.relationship("Site", back_populates="espaces")
    enfants = db.relationship(
        "Espace",
        backref=db.backref("parent", remote_side=[id]),
        cascade="all, delete-orphan",
        order_by="Espace.ordre, Espace.nom",
    )
    occupations = db.relationship(
        "Occupation", back_populates="espace", cascade="all, delete-orphan"
    )
    #: Rattachements « SET NULL » : supprimer un espace ne détruit ni le
    #: matériel qui s'y trouvait, ni les séances qui s'y déroulaient — l'ORM
    #: se contente de vider la référence (SQLite ne le ferait pas seul).
    items_inventaire = db.relationship("InventaireItem", backref="espace")
    seances = db.relationship("SessionActivite", backref="espace")
    creneaux_agenda = db.relationship("AgendaCreneau", backref="espace")
    ateliers = db.relationship("AtelierActivite", backref="espace")

    __table_args__ = (
        db.Index("ix_espace_site_parent", "site_id", "parent_id"),
    )

    # --- Confort d'affichage ---------------------------------------------
    @property
    def type_label(self) -> str:
        return TYPES_ESPACE_LABELS.get(self.type_espace, self.type_espace)

    @property
    def icone(self) -> str:
        return TYPES_ESPACE_ICONES.get(self.type_espace, "🚪")

    @property
    def capacite_affichee(self):
        """Capacité à montrer par défaut : l'usage, sinon le réglementaire."""
        return self.capacite_usage or self.capacite_reglementaire

    def ancetres(self) -> list["Espace"]:
        """Du parent direct jusqu'à la racine. Protégé contre les cycles."""
        chaine, vus, courant = [], {self.id}, self.parent
        while courant is not None and courant.id not in vus:
            chaine.append(courant)
            vus.add(courant.id)
            courant = courant.parent
        return chaine

    def descendants(self) -> list["Espace"]:
        """Tout le sous-arbre, en profondeur. Protégé contre les cycles."""
        trouves, vus, pile = [], {self.id}, list(self.enfants)
        while pile:
            noeud = pile.pop()
            if noeud.id in vus:
                continue
            vus.add(noeud.id)
            trouves.append(noeud)
            pile.extend(noeud.enfants)
        return trouves

    @property
    def chemin(self) -> str:
        """« Centre social › Espace petite enfance › Dortoir »."""
        return " › ".join([e.nom for e in reversed(self.ancetres())] + [self.nom])

    @property
    def profondeur(self) -> int:
        return len(self.ancetres())

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Espace {self.id} {self.nom!r}>"


class Occupation(db.Model):
    """Un espace occupé, un jour, sur une plage horaire — quelle qu'en soit
    la raison.

    Table UNIQUE et volontairement : séances d'atelier, créneaux d'agenda,
    mises à disposition et blocages atterrissent tous ici. La détection de
    conflits n'interroge donc qu'une seule table, et une séance d'atelier
    protège la salle d'une location exactement comme l'inverse.

    Les horaires sont stockés en minutes depuis minuit (entiers) : les
    séances existantes gardent leurs heures en texte libre, impossibles à
    comparer de façon fiable.
    """

    __tablename__ = "occupation"

    id = db.Column(db.Integer, primary_key=True)
    espace_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="CASCADE"), nullable=False, index=True)

    date_jour = db.Column(db.Date, nullable=False, index=True)
    minute_debut = db.Column(db.Integer, nullable=False)
    minute_fin = db.Column(db.Integer, nullable=False)

    origine = db.Column(db.String(20), nullable=False, default="location", index=True)
    statut = db.Column(db.String(20), nullable=False, default="confirme", index=True)

    #: Séance d'atelier à l'origine de l'occupation. Clé étrangère avec
    #: CASCADE : supprimer la séance libère la salle automatiquement.
    session_id = db.Column(
        db.Integer, db.ForeignKey("session_activite.id", ondelete="CASCADE"), nullable=True, index=True
    )
    #: Créneau d'agenda (réunion, préparation, formation). Vraie clé
    #: étrangère, contrairement à ``GoogleAgendaLink`` qui doit survivre au
    #: créneau pour faire le ménage côté Google : ici c'est l'inverse, un
    #: créneau supprimé doit libérer la salle immédiatement.
    creneau_id = db.Column(
        db.Integer, db.ForeignKey("agenda_creneau.id", ondelete="CASCADE"), nullable=True, index=True
    )

    #: Mise à disposition à l'origine de l'occupation. Chaque date retenue
    #: d'une réservation est une ligne ici : la location passe donc par le
    #: même moteur de conflits que les séances et les réunions.
    reservation_id = db.Column(
        db.Integer, db.ForeignKey("reservation.id", ondelete="CASCADE"), nullable=True, index=True
    )
    #: Libellé recopié pour que le planning s'affiche sans aller chercher
    #: la séance, l'atelier et le secteur à chaque case de la grille.
    titre = db.Column(db.String(200), nullable=True)
    secteur = db.Column(db.String(80), nullable=True, index=True)
    effectif_prevu = db.Column(db.Integer, nullable=True)
    note = db.Column(db.String(500), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    espace = db.relationship("Espace", back_populates="occupations")
    session = db.relationship(
        "SessionActivite",
        backref=db.backref("occupations", cascade="all, delete-orphan"),
    )
    creneau = db.relationship(
        "AgendaCreneau",
        backref=db.backref("occupations", cascade="all, delete-orphan"),
    )
    reservation = db.relationship(
        "Reservation",
        backref=db.backref("occupations", cascade="all, delete-orphan",
                           order_by="Occupation.date_jour, Occupation.minute_debut"),
    )

    __table_args__ = (
        db.Index("ix_occupation_espace_jour", "espace_id", "date_jour"),
        db.Index("ix_occupation_jour_plage", "date_jour", "minute_debut", "minute_fin"),
    )

    @property
    def origine_label(self) -> str:
        return ORIGINES_OCCUPATION_LABELS.get(self.origine, self.origine)

    @property
    def statut_label(self) -> str:
        return STATUTS_OCCUPATION_LABELS.get(self.statut, self.statut)

    @property
    def heure_debut(self) -> str:
        return texte_depuis_minutes(self.minute_debut)

    @property
    def heure_fin(self) -> str:
        return texte_depuis_minutes(self.minute_fin)

    @property
    def plage(self) -> str:
        return f"{self.heure_debut} – {self.heure_fin}"

    @property
    def duree_minutes(self) -> int:
        return max(0, int(self.minute_fin or 0) - int(self.minute_debut or 0))

    @property
    def bloquante(self) -> bool:
        """Une occupation annulée ne réserve plus rien."""
        return self.statut != "annule"

    @property
    def pilotee(self) -> bool:
        """Vrai si elle est le reflet d'une séance, d'un créneau ou d'une
        réservation.

        Une occupation pilotée se modifie à sa source : la supprimer depuis
        le planning ne servirait à rien — elle reviendrait toute seule, ou
        laisserait un contrat sans date.
        """
        return self.origine in ORIGINES_PILOTEES or self.reservation_id is not None

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Occupation {self.date_jour} {self.plage} espace={self.espace_id}>"


# =====================================================================
# LOCATIONS : preneurs, tarifs, réservations
# =====================================================================
#
# Le principe qui gouverne tout ce bloc : le PRIX NE SE DISCUTE PAS AU
# COMPTOIR. La grille est saisie une fois, le calcul retient toujours le
# tarif le plus avantageux pour le preneur, et le détail s'affiche ligne
# par ligne. Quand il faut malgré tout s'écarter du barème, c'est possible
# — mais avec un motif obligatoire, tracé et imprimable.

#: Unités de facturation, de la plus fine à la plus large. L'ordre compte :
#: le moteur les essaie toutes et garde la moins chère.
UNITES_TARIF = ["heure", "demi_journee", "journee", "semaine", "mois", "annee"]
UNITES_TARIF_LABELS = {
    "heure": "Heure",
    "demi_journee": "Demi-journée",
    "journee": "Journée",
    "semaine": "Semaine",
    "mois": "Mois",
    "annee": "Année",
}
#: Durée couverte par un forfait, en minutes. Sert à savoir si une
#: occupation « tient » dans le forfait ou le déborde.
UNITES_TARIF_MINUTES = {
    "heure": 60,
    "demi_journee": 4 * 60,
    "journee": 12 * 60,
}
#: Forfaits qui couvrent plusieurs jours : comparés au total, pas à chaque
#: occurrence (une semaine de location, ce n'est pas sept journées).
UNITES_PERIODE_JOURS = {"semaine": 7, "mois": 30, "annee": 365}

#: Conditions déclenchant une majoration. Volontairement peu nombreuses :
#: une règle qu'on ne sait pas expliquer en une phrase au preneur est une
#: règle qui finira en litige.
CONDITIONS_MAJORATION = ["soiree", "samedi", "dimanche", "ferie"]
CONDITIONS_MAJORATION_LABELS = {
    "soiree": "En soirée (à partir d'une heure donnée)",
    "samedi": "Le samedi",
    "dimanche": "Le dimanche",
    "ferie": "Un jour férié",
}

#: Base de facturation d'une prestation annexe.
UNITES_PRESTATION = ["forfait", "heure", "jour"]
UNITES_PRESTATION_LABELS = {
    "forfait": "Au forfait (une fois)",
    "heure": "Par heure",
    "jour": "Par jour",
}

STATUTS_RESERVATION = ["option", "confirmee", "annulee", "realisee"]
STATUTS_RESERVATION_LABELS = {
    "option": "Option (pré-réservation)",
    "confirmee": "Confirmée",
    "annulee": "Annulée",
    "realisee": "Terminée",
}
#: Statuts qui immobilisent réellement la salle.
STATUTS_RESERVATION_BLOQUANTS = ["option", "confirmee", "realisee"]


class CategoriePreneur(db.Model):
    """Qui loue : association du territoire, entreprise, particulier…

    Administrable de bout en bout — chaque structure a ses propres
    catégories, et elles bougent. C'est le second axe de la grille
    tarifaire : une entreprise et une association du quartier ne paient pas
    le même prix pour la même salle.
    """

    __tablename__ = "categorie_preneur"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), nullable=False, unique=True, index=True)
    libelle = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    ordre = db.Column(db.Integer, nullable=False, default=0)
    #: Catégorie dont les mises à disposition sont gratuites par principe
    #: (partenaire conventionné, service interne). Le motif reste demandé :
    #: c'est lui qui justifie la valorisation au compte de résultat.
    gratuit_par_defaut = db.Column(db.Boolean, nullable=False, default=False)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<CategoriePreneur {self.code}>"


class Preneur(db.Model):
    """Une association, une entreprise, un particulier qui occupe les lieux.

    Distinct de ``Partenaire`` (l'annuaire des structures avec qui on
    travaille) : on loue à des gens qui ne sont pas des partenaires, et on
    a des partenaires à qui on ne loue rien. Le lien reste possible pour ne
    pas ressaisir les coordonnées d'une structure déjà connue.
    """

    __tablename__ = "preneur"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(180), nullable=False, index=True)
    categorie_id = db.Column(
        db.Integer, db.ForeignKey("categorie_preneur.id", ondelete="SET NULL"), nullable=True, index=True
    )
    partenaire_id = db.Column(
        db.Integer, db.ForeignKey("partenaire.id", ondelete="SET NULL"), nullable=True, index=True
    )

    contact_nom = db.Column(db.String(160), nullable=True)
    email = db.Column(db.String(180), nullable=True)
    telephone = db.Column(db.String(60), nullable=True)
    adresse = db.Column(db.String(255), nullable=True)
    code_postal = db.Column(db.String(10), nullable=True)
    ville = db.Column(db.String(120), nullable=True)
    siret = db.Column(db.String(20), nullable=True)
    #: Représentant légal, pour les contrats.
    representant = db.Column(db.String(160), nullable=True)

    #: Attestation de responsabilité civile : sans elle, pas de clés. On
    #: stocke la date de fin de validité pour prévenir AVANT le jour J.
    assurance_rc_fin = db.Column(db.Date, nullable=True, index=True)
    assurance_reference = db.Column(db.String(160), nullable=True)

    notes = db.Column(db.Text, nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    categorie = db.relationship("CategoriePreneur")
    partenaire = db.relationship("Partenaire")

    @property
    def assurance_valide_le(self):
        """Renvoie une fonction de test lisible : ``preneur.assurance_ok(jour)``."""
        return self.assurance_rc_fin

    def assurance_ok(self, jour: date) -> bool:
        """Vrai si l'attestation couvre encore ce jour-là.

        Une attestation absente n'est PAS considérée valide : c'est
        justement le cas qu'il faut voir.
        """
        return bool(self.assurance_rc_fin and self.assurance_rc_fin >= jour)

    @property
    def coordonnees(self) -> str:
        morceaux = [self.adresse, " ".join(filter(None, [self.code_postal, self.ville]))]
        return ", ".join(m for m in morceaux if m)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Preneur {self.nom!r}>"


class TarifSalle(db.Model):
    """Le prix d'une salle, pour une unité et une catégorie de preneur.

    Historisé comme ``TarifBareme`` : plusieurs lignes coexistent pour le
    même triplet avec des dates de début différentes, et le tarif retenu
    est celui dont la date de début est la plus récente sans dépasser la
    date de référence. Changer un prix en janvier ne touche donc pas aux
    contrats déjà signés.
    """

    __tablename__ = "tarif_salle"

    id = db.Column(db.Integer, primary_key=True)
    espace_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="CASCADE"), nullable=False, index=True)
    categorie_id = db.Column(
        db.Integer, db.ForeignKey("categorie_preneur.id", ondelete="CASCADE"), nullable=False, index=True
    )
    unite = db.Column(db.String(20), nullable=False, index=True)
    montant = db.Column(db.Float, nullable=False)
    date_debut = db.Column(db.Date, nullable=False, index=True)
    commentaire = db.Column(db.String(255), nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    espace = db.relationship("Espace", backref=db.backref("tarifs", cascade="all, delete-orphan"))
    categorie = db.relationship("CategoriePreneur")

    __table_args__ = (
        db.Index("ix_tarif_salle_lookup", "espace_id", "categorie_id", "unite", "date_debut"),
    )

    @property
    def unite_label(self) -> str:
        return UNITES_TARIF_LABELS.get(self.unite, self.unite)


class PrestationSalle(db.Model):
    """Une prestation annexe facturable : vidéoprojecteur, sono, ménage…"""

    __tablename__ = "prestation_salle"

    id = db.Column(db.Integer, primary_key=True)
    libelle = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    montant = db.Column(db.Float, nullable=False, default=0.0)
    unite = db.Column(db.String(20), nullable=False, default="forfait")
    ordre = db.Column(db.Integer, nullable=False, default=0)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    #: Matériel partagé derrière la prestation, quand il y en a un. Le
    #: vidéoprojecteur se facture ET n'existe qu'en un exemplaire : le
    #: déclarer deux fois serait absurde. Retenir la prestation retient
    #: donc le matériel, et sa disponibilité est vérifiée.
    ressource_id = db.Column(
        db.Integer, db.ForeignKey("ressource_mobile.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    ressource = db.relationship("RessourceMobile")

    @property
    def unite_label(self) -> str:
        return UNITES_PRESTATION_LABELS.get(self.unite, self.unite)


class MajorationSalle(db.Model):
    """Un supplément conditionnel : soirée, week-end, jour férié.

    Exprimé en pourcentage OU en montant fixe, jamais les deux — une règle
    qu'on ne sait pas dire en une phrase au preneur finit en litige.
    """

    __tablename__ = "majoration_salle"

    id = db.Column(db.Integer, primary_key=True)
    libelle = db.Column(db.String(160), nullable=False)
    condition = db.Column(db.String(30), nullable=False, index=True)
    #: Pour la condition « soirée » : heure à partir de laquelle elle
    #: s'applique, en minutes depuis minuit (1200 = 20 h).
    seuil_minute = db.Column(db.Integer, nullable=True)
    pourcentage = db.Column(db.Float, nullable=True)
    montant_fixe = db.Column(db.Float, nullable=True)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    @property
    def condition_label(self) -> str:
        return CONDITIONS_MAJORATION_LABELS.get(self.condition, self.condition)

    @property
    def libelle_complet(self) -> str:
        if self.pourcentage:
            return f"{self.libelle} (+{self.pourcentage:g} %)"
        if self.montant_fixe:
            return f"{self.libelle} (+{self.montant_fixe:g} €)"
        return self.libelle


class Reservation(db.Model):
    """Une mise à disposition : qui, quelle salle, quand, à quel prix.

    Les dates n'ont pas de colonne ici : chaque date retenue devient une
    ``Occupation`` rattachée à cette réservation. C'est ce qui fait
    qu'une location profite du moteur de conflits du lot 1 sans une ligne
    de code supplémentaire, et qu'une réunion d'équipe protège la salle
    contre une location exactement comme l'inverse.
    """

    __tablename__ = "reservation"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(30), nullable=False, unique=True, index=True)
    preneur_id = db.Column(db.Integer, db.ForeignKey("preneur.id", ondelete="RESTRICT"), nullable=False, index=True)
    espace_id = db.Column(db.Integer, db.ForeignKey("espace.id", ondelete="RESTRICT"), nullable=False, index=True)
    #: Catégorie recopiée au moment de la réservation : si le preneur change
    #: de catégorie plus tard, le prix déjà convenu ne doit pas bouger.
    categorie_id = db.Column(
        db.Integer, db.ForeignKey("categorie_preneur.id", ondelete="SET NULL"), nullable=True, index=True
    )

    titre = db.Column(db.String(200), nullable=False)
    effectif = db.Column(db.Integer, nullable=True)
    statut = db.Column(db.String(20), nullable=False, default="option", index=True)
    #: Une option posée au téléphone se libère toute seule à cette date, si
    #: personne n'a rappelé. Sans ça, le planning se remplit de fantômes.
    option_expire_le = db.Column(db.Date, nullable=True, index=True)

    # --- Prix -------------------------------------------------------------
    #: Montant issu du barème, recalculé tant que la réservation est une
    #: option, puis figé à la confirmation.
    montant_calcule = db.Column(db.Float, nullable=False, default=0.0)
    #: Détail du calcul au format JSON, figé lui aussi : c'est ce qui
    #: s'imprime sur le contrat et ce qui explique le prix six mois après.
    detail_json = db.Column(db.Text, nullable=True)
    #: Prix imposé à la main. Toujours accompagné de son motif : on peut
    #: s'écarter du barème, on ne peut pas le faire sans le dire.
    montant_manuel = db.Column(db.Float, nullable=True)
    motif_montant_manuel = db.Column(db.String(255), nullable=True)
    gratuite = db.Column(db.Boolean, nullable=False, default=False)
    motif_gratuite = db.Column(db.String(255), nullable=True)

    # --- Garanties et règlements -----------------------------------------
    caution_montant = db.Column(db.Float, nullable=True)
    caution_encaissee = db.Column(db.Boolean, nullable=False, default=False)
    caution_restituee_le = db.Column(db.Date, nullable=True)
    acompte_montant = db.Column(db.Float, nullable=True)
    acompte_regle_le = db.Column(db.Date, nullable=True)
    solde_regle_le = db.Column(db.Date, nullable=True)

    # --- Logistique -------------------------------------------------------
    referent = db.Column(db.String(160), nullable=True)
    cles_remises_le = db.Column(db.Date, nullable=True)
    cles_rendues_le = db.Column(db.Date, nullable=True)
    conditions_particulieres = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)

    # --- Documents émis ---------------------------------------------------
    #: On garde trace de ce qui est PARTI, pas du fichier lui-même : un
    #: contrat se régénère à l'identique depuis les données, et un fichier
    #: stocké finit toujours par diverger de la base.
    contrat_edite_le = db.Column(db.Date, nullable=True)
    contrat_signe_le = db.Column(db.Date, nullable=True)
    facture_numero = db.Column(db.String(30), nullable=True, unique=True, index=True)
    facture_emise_le = db.Column(db.Date, nullable=True)
    # Facture FIGÉE à l'émission (voir documents_salles.instantane_facture) :
    # c'est elle qu'on réimprime, jamais les données du moment.
    facture_snapshot_json = db.Column(db.Text, nullable=True)
    # Avoir numéroté émis à l'annulation d'une réservation facturée.
    avoir_numero = db.Column(db.String(30), nullable=True, unique=True, index=True)
    avoir_emis_le = db.Column(db.Date, nullable=True)
    avoir_snapshot_json = db.Column(db.Text, nullable=True)
    etat_lieux_entree_le = db.Column(db.Date, nullable=True)
    etat_lieux_sortie_le = db.Column(db.Date, nullable=True)
    degradations_constatees = db.Column(db.Text, nullable=True)

    created_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    preneur = db.relationship("Preneur", backref=db.backref("reservations", lazy="dynamic"))
    espace = db.relationship("Espace")
    categorie = db.relationship("CategoriePreneur")
    prestations = db.relationship(
        "ReservationPrestation", back_populates="reservation", cascade="all, delete-orphan"
    )

    @property
    def statut_label(self) -> str:
        return STATUTS_RESERVATION_LABELS.get(self.statut, self.statut)

    @property
    def bloquante(self) -> bool:
        return self.statut in STATUTS_RESERVATION_BLOQUANTS

    @property
    def montant_du(self) -> float:
        """Le prix réellement dû, dans l'ordre des priorités métier.

        Une fois la facture émise, c'est SON montant qui fait foi (elle ne
        change plus) ; annulée par un avoir, plus rien n'est dû.
        """
        if self.avoir_numero:
            return 0.0
        if self.facture_snapshot_json:
            import json
            return round(float(json.loads(self.facture_snapshot_json)["total"]), 2)
        if self.gratuite:
            return 0.0
        if self.montant_manuel is not None:
            return round(float(self.montant_manuel), 2)
        return round(float(self.montant_calcule or 0.0), 2)

    @property
    def montant_regle(self) -> float:
        """Somme des encaissements de la location (contre-passations déduites).

        Les anciennes dates « acompte réglé le / solde réglé le » ont été
        reprises en encaissements à qualifier : elles ne comptent plus seules.
        """
        return round(sum(float(e.montant or 0) for e in self.encaissements), 2)

    @property
    def reste_du(self) -> float:
        return round(max(0.0, self.montant_du - self.montant_regle), 2)

    @property
    def impayee(self) -> bool:
        """Une mise à disposition terminée dont il reste quelque chose à
        encaisser. C'est la définition de l'écran des impayés."""
        if self.gratuite or self.statut == "annulee" or self.reste_du <= 0.009:
            return False
        derniere = max((o.date_jour for o in self.occupations or []), default=None)
        return bool(derniere and derniere < date.today())

    @property
    def caution_a_restituer(self) -> bool:
        """Caution encaissée, occupation terminée, rien rendu : c'est de
        l'argent qui n'est pas à nous et qu'on oublie facilement."""
        if not self.caution_encaissee or self.caution_restituee_le:
            return False
        derniere = max((o.date_jour for o in self.occupations or []), default=None)
        return bool(derniere and derniere < date.today())

    @property
    def type_document(self) -> str:
        """Une mise à disposition gratuite se formalise par une CONVENTION,
        une location par un CONTRAT. Ce n'est pas cosmétique : on ne signe
        pas la même chose."""
        return "convention" if self.gratuite else "contrat"

    @property
    def ecart_au_bareme(self) -> float | None:
        """De combien on s'écarte du barème, pour le contrôle et la
        valorisation des gratuités consenties."""
        if self.gratuite:
            return round(-float(self.montant_calcule or 0.0), 2)
        if self.montant_manuel is not None:
            return round(float(self.montant_manuel) - float(self.montant_calcule or 0.0), 2)
        return None

    @property
    def detail(self) -> list[dict]:
        """Le détail du calcul, prêt à afficher (jamais None)."""
        if not self.detail_json:
            return []
        try:
            donnees = json.loads(self.detail_json)
        except (TypeError, ValueError):
            return []
        return donnees if isinstance(donnees, list) else []

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Reservation {self.reference} {self.titre!r}>"


class ReservationPrestation(db.Model):
    """Une prestation retenue sur une réservation, avec sa quantité.

    Le libellé et le prix unitaire sont RECOPIÉS : modifier le catalogue
    ne doit pas réécrire le prix d'un contrat déjà signé.
    """

    __tablename__ = "reservation_prestation"

    id = db.Column(db.Integer, primary_key=True)
    reservation_id = db.Column(
        db.Integer, db.ForeignKey("reservation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    prestation_id = db.Column(
        db.Integer, db.ForeignKey("prestation_salle.id", ondelete="SET NULL"), nullable=True, index=True
    )
    libelle = db.Column(db.String(160), nullable=False)
    montant_unitaire = db.Column(db.Float, nullable=False, default=0.0)
    unite = db.Column(db.String(20), nullable=False, default="forfait")
    quantite = db.Column(db.Float, nullable=False, default=1.0)

    reservation = db.relationship("Reservation", back_populates="prestations")
    prestation = db.relationship("PrestationSalle")

    @property
    def total(self) -> float:
        return round(float(self.montant_unitaire or 0) * float(self.quantite or 0), 2)


# ---------------------------------------------------------------------
# RESSOURCES MOBILES : le vidéoprojecteur unique pour quatre salles
# ---------------------------------------------------------------------
#
# Deux salles libres et un seul vidéoprojecteur, c'est un conflit — mais
# pas un conflit de SALLE. On le rattache donc à l'occupation, quelle que
# soit son origine : une séance d'atelier, une réunion et une location se
# disputent le même matériel avec les mêmes règles.


class RessourceMobile(db.Model):
    """Un matériel qui circule entre les salles, en quantité limitée."""

    __tablename__ = "ressource_mobile"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    #: Combien on en possède. C'est ce nombre qui plafonne les réservations
    #: simultanées.
    quantite = db.Column(db.Integer, nullable=False, default=1)
    #: Rattachement facultatif à l'inventaire, pour retrouver la fiche du
    #: matériel, son numéro de série et son emplacement de rangement.
    item_id = db.Column(
        db.Integer, db.ForeignKey("inventaire_item.id", ondelete="SET NULL"), nullable=True, index=True
    )
    ordre = db.Column(db.Integer, nullable=False, default=0)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    item = db.relationship("InventaireItem")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<RessourceMobile {self.nom!r} ×{self.quantite}>"


class OccupationRessource(db.Model):
    """Du matériel mobile retenu sur une occupation précise."""

    __tablename__ = "occupation_ressource"

    id = db.Column(db.Integer, primary_key=True)
    occupation_id = db.Column(
        db.Integer, db.ForeignKey("occupation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ressource_id = db.Column(
        db.Integer, db.ForeignKey("ressource_mobile.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantite = db.Column(db.Integer, nullable=False, default=1)

    occupation = db.relationship(
        "Occupation", backref=db.backref("ressources", cascade="all, delete-orphan")
    )
    ressource = db.relationship("RessourceMobile")

    __table_args__ = (
        db.UniqueConstraint("occupation_id", "ressource_id", name="uq_occupation_ressource"),
    )


# ---------------------------------------------------------------------------
# Répartition de la participation : les arrêtés figés
# ---------------------------------------------------------------------------

class RepartitionArretee(db.Model):
    """Photographie datée de la répartition de la participation.

    Le calcul au prorata des venues est vivant : tant que l'année court, la
    part d'un secteur bouge à chaque séance pointée. C'est juste, mais
    inexploitable tel quel pour engager de l'argent — un référent à qui on
    annonce 420 € en mars ne peut pas en voir 380 € en juin parce que
    quelqu'un a fréquenté un autre secteur entre-temps.

    D'où l'arrêté : à une date choisie (fin de trimestre, 31 août), on
    rejoue l'année telle qu'elle était connue CE JOUR-LÀ — venues et
    versements compris — et on écrit le résultat. Il ne bougera plus.

    Le détail est conservé personne par personne et secteur par secteur :
    c'est ce qui permet de répondre à « pourquoi le Numérique a-t-il
    420 € ? » des mois plus tard, quand la question tombe en réunion.
    """

    __tablename__ = "repartition_arretee"

    id = db.Column(db.Integer, primary_key=True)

    #: Année de rentrée, même convention que les cotisations (2025 -> 2025-2026).
    annee_scolaire = db.Column(db.Integer, nullable=False, index=True)

    #: Date à laquelle l'année est arrêtée (et non la date de création).
    date_arrete = db.Column(db.Date, nullable=False, index=True)

    libelle = db.Column(db.String(160), nullable=True)
    note = db.Column(db.Text, nullable=True)

    #: Totaux recopiés de la somme des lignes, pour lister les arrêtés sans
    #: relire chaque détail. Écrits une fois, à la création, et jamais
    #: recalculés séparément : le détail reste la seule source.
    total_du = db.Column(db.Float, nullable=False, default=0.0)
    total_regle = db.Column(db.Float, nullable=False, default=0.0)

    cree_par_user_id = db.Column(
        db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    cree_par = db.relationship("User")

    @property
    def libelle_annee(self) -> str:
        return f"{self.annee_scolaire}-{self.annee_scolaire + 1}"

    @property
    def intitule(self) -> str:
        if self.libelle:
            return self.libelle
        return f"Arrêté au {self.date_arrete:%d/%m/%Y}"

    def totaux_par_secteur(self) -> dict[str, dict]:
        """Les totaux, TOUJOURS recalculés depuis les lignes conservées.

        Jamais un second stockage par secteur : deux chiffres qui disent la
        même chose finissent par diverger, et plus personne ne sait lequel
        croire.
        """
        par_secteur: dict[str, dict] = {}
        for ligne in self.lignes:
            case = par_secteur.setdefault(
                ligne.secteur, {"du": 0.0, "regle": 0.0, "venues": 0, "nb_personnes": 0}
            )
            case["du"] = round(case["du"] + float(ligne.montant_du or 0), 2)
            case["regle"] = round(case["regle"] + float(ligne.montant_regle or 0), 2)
            case["venues"] += int(ligne.venues or 0)
            case["nb_personnes"] += 1
        return dict(sorted(par_secteur.items(), key=lambda kv: (-kv[1]["regle"], kv[0])))

    __table_args__ = (
        # Deux pièces différentes portant la même date et le même intitulé,
        # c'est la garantie qu'un jour quelqu'un cite la mauvaise.
        db.Index("uq_repartition_arretee_annee_date",
                 "annee_scolaire", "date_arrete", unique=True),
    )

    def __repr__(self):
        return f"<RepartitionArretee {self.libelle_annee} au {self.date_arrete}>"


class RepartitionArreteeLigne(db.Model):
    """Une part figée : ce qu'une personne apporte à un secteur, ce jour-là."""

    __tablename__ = "repartition_arretee_ligne"

    id = db.Column(db.Integer, primary_key=True)
    arrete_id = db.Column(
        db.Integer, db.ForeignKey("repartition_arretee.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    secteur = db.Column(db.String(120), nullable=False, index=True)

    participant_id = db.Column(
        db.Integer, db.ForeignKey("participant.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    #: Le nom AU MOMENT de l'arrêté. Une fiche peut être renommée, fusionnée
    #: ou supprimée ensuite ; un arrêté qui deviendrait illisible pour
    #: autant ne serait pas une pièce justificative.
    participant_nom = db.Column(db.String(240), nullable=True)

    venues = db.Column(db.Integer, nullable=False, default=0)
    montant_du = db.Column(db.Float, nullable=False, default=0.0)
    montant_regle = db.Column(db.Float, nullable=False, default=0.0)

    #: Part attribuée faute de venue : elle est allée au secteur orienteur.
    repli = db.Column(db.Boolean, nullable=False, default=False)

    arrete = db.relationship(
        "RepartitionArretee",
        backref=db.backref("lignes", cascade="all, delete-orphan", lazy="selectin"),
    )
    participant = db.relationship("Participant")

    @property
    def nom_affiche(self) -> str:
        if self.participant is not None:
            return f"{self.participant.nom} {self.participant.prenom}".strip()
        return self.participant_nom or "Fiche supprimée"

    def __repr__(self):
        return f"<RepartitionArreteeLigne {self.secteur} {self.montant_regle}>"
