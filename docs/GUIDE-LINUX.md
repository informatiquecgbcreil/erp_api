# Mon Centre Social — installation sous Linux

Pour un serveur **Ubuntu 24.04** ou **Debian 13** (ou plus récent), tenu par
quelqu'un à l'aise avec un terminal. Sans cette personne au centre, prenez
l'installateur Windows : [`GUIDE-WINDOWS.md`](GUIDE-WINDOWS.md) fait tout seul ce
qui suit.

À la fin : l'application démarre avec le serveur, répond en HTTPS sur le réseau
du centre, et se sauvegarde chaque nuit. Comptez une demi-heure. Il faut 2 Go de
mémoire, 10 Go de disque et Python 3.12 au minimum (Ubuntu 22.04 et Debian 12 sont
donc trop anciens).

Ne publiez pas ce serveur sur Internet. Pour travailler hors du centre, passez par
un VPN : Réglages > Travailler hors du centre.

| Quoi | Où |
|---|---|
| Le programme, remplacé à chaque mise à jour | `/opt/app-gestion` |
| Les réglages et mots de passe | `/opt/app-gestion/.env` |
| Les données : documents, sauvegardes, registres | `/var/lib/app-gestion` |
| Les fiches, présences, comptes | PostgreSQL, base `app_gestion` |
| Le journal des erreurs | `/var/log/app-gestion/erreurs.log` |

## Installer

Toutes les commandes se tapent en administrateur : commencez par `sudo -i`.

### 1. Les logiciels et le compte

```bash
timedatectl set-timezone Europe/Paris
apt update
apt install -y git python3-venv postgresql nginx openssl
adduser --system --group --home /var/lib/app-gestion appgestion
install -d -o appgestion -g appgestion -m 750 /var/lib/app-gestion /var/log/app-gestion
```

Hors de la métropole, mettez votre fuseau : l'application date les présences à
l'heure du serveur.

Le compte `appgestion` fait tourner l'application. Il ne peut ni se connecter au
serveur, ni modifier le programme.

### 2. Le programme

```bash
git clone https://github.com/informatiquecgbcreil/erp_api.git /opt/app-gestion
cd /opt/app-gestion
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m compileall -q app migrations config.py
```

### 3. La base de données

```bash
MDP=$(openssl rand -hex 24)
runuser -u postgres -- psql -c "CREATE ROLE appgestion LOGIN PASSWORD '$MDP'"
runuser -u postgres -- createdb -O appgestion -E UTF8 -l C.UTF-8 -T template0 app_gestion
```

Gardez ce terminal ouvert : l'étape suivante réutilise `$MDP`.

### 4. Les réglages

Remplacez `gestion.mon-centre.fr` par le nom que taperont les collègues.

```bash
NOM=gestion.mon-centre.fr
cp deploy/linux/app-gestion.env .env
sed -i "s|<clé>|$(openssl rand -hex 32)|; s|<mot-de-passe>|$MDP|; s|<nom-du-serveur>|$NOM|" .env
chown root:appgestion .env && chmod 640 .env
runuser -u appgestion -- .venv/bin/python tools/preflight_deploy.py
```

Le contrôle doit finir par **Statut: OK**. Il rappelle qu'il manque une copie des
sauvegardes hors du serveur : c'est l'étape 8.

Rangez une copie du fichier `.env` dans le coffre à mots de passe du centre. Il
n'est dans aucune sauvegarde.

### 5. Le démarrage automatique

```bash
cp deploy/linux/systemd/app-gestion* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now app-gestion.service app-gestion-sauvegarde.timer
curl http://127.0.0.1:8000/healthz
```

La première fois, la base se crée : attendez une dizaine de secondes. La réponse
attendue est `{"status":"ok"}`.

### 6. Le HTTPS

**Le nom est réservé au centre** (le cas courant) : fabriquez un certificat.

```bash
install -d -m 700 /etc/ssl/app-gestion
openssl req -x509 -newkey rsa:3072 -nodes -days 1825 -subj "/CN=$NOM" \
  -addext "subjectAltName=DNS:$NOM" \
  -keyout /etc/ssl/app-gestion/privkey.pem -out /etc/ssl/app-gestion/fullchain.pem
```

Installez ensuite `fullchain.pem` sur chaque poste, dans les **autorités de
certification racines de confiance**. Sans cela, le navigateur affiche « Votre
connexion n'est pas privée ». Ne copiez jamais `privkey.pem`.

**Le nom existe sur Internet** : un certificat Let's Encrypt est reconnu partout,
sans rien installer sur les postes. Demandez-le avec une vérification par DNS, qui
n'oblige pas à ouvrir le serveur, puis indiquez ses deux fichiers dans la
configuration de nginx.

Puis, dans les deux cas :

```bash
sed "s|app-gestion.example.org|$NOM|" deploy/linux/nginx/app-gestion.conf > /etc/nginx/sites-available/app-gestion
ln -sf /etc/nginx/sites-available/app-gestion /etc/nginx/sites-enabled/app-gestion
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
```

Le nom doit mener au serveur depuis les postes : réglez-le sur la box, sur le DNS
du centre, ou dans le fichier `hosts` de chaque poste.

### 7. Le premier compte

Ouvrez tout de suite `https://gestion.mon-centre.fr` : l'assistant crée le compte
de direction. **Tant que ce n'est pas fait, la première personne qui ouvre la page
peut le faire à votre place.**

### 8. Les sauvegardes

Une sauvegarde se fait chaque nuit à 2 h 30, ou au démarrage si le serveur était
éteint. Il lui faut un second endroit : un disque externe ou un partage réseau,
déjà monté, où le compte `appgestion` peut écrire.

```bash
install -d -o appgestion -g appgestion -m 750 /mnt/disque-externe/app-gestion
sed -i "s|^BACKUP_OFFSITE_DIRS=.*|BACKUP_OFFSITE_DIRS=/mnt/disque-externe/app-gestion|" .env
systemctl restart app-gestion
systemctl start app-gestion-sauvegarde && journalctl -u app-gestion-sauvegarde -n 15
```

La dernière commande fait une sauvegarde tout de suite et montre le résultat.
L'application l'affiche aussi dans Administration > Sauvegardes, et vous alerte si
plus rien n'arrive depuis deux jours.

## Mettre à jour

Seulement vers une version dont les tests sont verts sur GitHub.

```bash
sudo -i
cd /opt/app-gestion
systemctl start app-gestion-sauvegarde && git rev-parse HEAD
git pull --ff-only
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m compileall -q app migrations config.py
cp deploy/linux/systemd/app-gestion* /etc/systemd/system/ && systemctl daemon-reload
systemctl restart app-gestion
curl http://127.0.0.1:8000/healthz
```

Si la sauvegarde échoue, arrêtez-vous là. Notez le numéro affiché par
`git rev-parse HEAD` : c'est la version à laquelle revenir en cas de problème.

**Revenir en arrière** : `git checkout <numéro noté>`, réinstallez
`requirements.txt`, puis restaurez la sauvegarde faite juste avant. Ne lancez jamais
un ancien programme sur une base plus récente.

## Restaurer une sauvegarde

Si l'application s'ouvre encore, passez par Administration > Sauvegardes : c'est
le chemin le plus sûr. Sinon, ou sur un serveur neuf après les étapes 1 à 6 :

```bash
sudo -i
cd /opt/app-gestion
systemctl stop app-gestion
LOT=/var/lib/app-gestion/backups/<nom de la sauvegarde, sans .sql>
chown appgestion:appgestion "$LOT"*
runuser -u appgestion -- .venv/bin/python tools/restore_instance.py --db "$LOT.sql" --uploads "${LOT}_uploads.zip"
systemctl start app-gestion
```

Une sauvegarde, ce sont des fichiers de même nom : `.sql`, `_uploads.zip`,
`.sha256` et `_registres.json`. Copiez-les ensemble, sans les renommer. L'état
d'avant est gardé dans une sauvegarde de sécurité.

Essayez une restauration sur une autre machine avant d'en avoir besoin.

## Quand ça ne marche pas

| Ce que vous voyez | À regarder |
|---|---|
| La page ne s'ouvre pas | `systemctl status app-gestion nginx` |
| « 502 Bad Gateway » | L'application est arrêtée ou démarre : `journalctl -u app-gestion -n 50` |
| Une page d'erreur de l'application | `/var/log/app-gestion/erreurs.log` |
| Pas de sauvegarde récente | `systemctl --failed`, puis `journalctl -u app-gestion-sauvegarde` |
| « Trop de tentatives » pour tout le monde | `ERP_TRUSTED_PROXY=127.0.0.1` manque dans `.env` |
| Un réglage de `.env` reste sans effet | `systemctl restart app-gestion` |
