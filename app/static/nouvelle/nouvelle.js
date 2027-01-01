/* Nouvelle interface : fenêtres, menu du téléphone, confort de lecture,
   recherche de pages. Les réglages restent sur l'appareil (localStorage). */
(function () {
  'use strict';
  var racine = document.documentElement;
  var parId = function (id) { return document.getElementById(id); };
  var lire = function (cle, defaut) { try { return localStorage.getItem(cle) || defaut; } catch (e) { return defaut; } };
  var ecrire = function (cle, valeur) { try { localStorage.setItem(cle, valeur); } catch (e) { /* mode privé */ } };

  /* ---------- Confort de lecture ---------- */
  var sombreOrdinateur = window.matchMedia ? matchMedia('(prefers-color-scheme: dark)') : null;

  function attribut(nom, valeur) {
    if (valeur) { racine.setAttribute(nom, valeur); } else { racine.removeAttribute(nom); }
  }
  function appliquer() {
    var choix = lire('ni-ambiance', racine.getAttribute('data-ambiance') || 'clair');
    var ambiance = choix === 'ordinateur' ? (sombreOrdinateur && sombreOrdinateur.matches ? 'sombre' : 'clair') : choix;
    attribut('data-ambiance', ambiance);
    attribut('data-theme', ambiance === 'sombre' || ambiance === 'contraste' ? 'dark' : 'light');
    attribut('data-contrast', ambiance === 'contraste' ? 'more' : '');
    var taille = lire('a11y-text-size', 'normal'), ecriture = lire('ni-ecriture', 'normale');
    attribut('data-text-size', taille === 'normal' ? '' : taille);
    attribut('data-ecriture', ecriture === 'normale' ? '' : ecriture);
    var confort = parId('ni-confort');
    if (!confort) { return; }
    var etat = { 'ni-ambiance': ambiance, 'a11y-text-size': taille, 'ni-ecriture': ecriture };
    confort.querySelectorAll('input[type="radio"]').forEach(function (r) { r.checked = etat[r.name] === r.value; });
    confort.querySelector('[name="ni-ordinateur"]').checked = choix === 'ordinateur';
    confort.querySelector('[name="ni-pause"]').checked = lire('ni-pause', '') === 'oui';
  }

  var confort = parId('ni-confort');
  if (confort) {
    confort.addEventListener('change', function (ev) {
      var champ = ev.target;
      if (champ.type === 'radio') { ecrire(champ.name, champ.value); }
      if (champ.name === 'ni-ordinateur') { ecrire('ni-ambiance', champ.checked ? 'ordinateur' : racine.getAttribute('data-ambiance')); }
      if (champ.name === 'ni-pause') { ecrire('ni-pause', champ.checked ? 'oui' : 'non'); ecrire('ni-pause-depuis', String(Date.now())); }
      appliquer();
    });
    confort.querySelector('[data-ni-remettre]').addEventListener('click', function () {
      ecrire('ni-ambiance', 'clair'); ecrire('a11y-text-size', 'normal'); ecrire('ni-ecriture', 'normale'); ecrire('ni-pause', 'non');
      appliquer();
    });
  }
  if (sombreOrdinateur && sombreOrdinateur.addEventListener) { sombreOrdinateur.addEventListener('change', appliquer); }
  // Réglage changé dans un autre onglet : celui-ci suit.
  window.addEventListener('storage', appliquer);
  appliquer();

  /* ---------- Pause pour les yeux ---------- */
  var HEURE = 60 * 60 * 1000;
  setInterval(function () {
    if (lire('ni-pause', '') !== 'oui' || document.hidden || document.querySelector('.ni-pause')) { return; }
    if (Date.now() - Number(lire('ni-pause-depuis', '0')) < HEURE) { return; }
    var boite = document.createElement('div');
    boite.className = 'ni-pause no-print';
    boite.setAttribute('role', 'status');
    boite.innerHTML = '<p><strong>Une heure d\'écran.</strong> Regardez au loin pendant vingt secondes.</p><button type="button" class="ni-bouton">C\'est fait</button>';
    boite.querySelector('button').addEventListener('click', function () { ecrire('ni-pause-depuis', String(Date.now())); boite.remove(); });
    document.body.appendChild(boite);
  }, 60 * 1000);

  /* ---------- Menu du téléphone ---------- */
  var menu = parId('ni-menu'), boutonMenu = document.querySelector('[data-ni-ouvrir-menu]');
  function basculerMenu(ouvert) {
    if (!menu || !boutonMenu) { return; }
    attribut('data-menu-ouvert', ouvert ? 'oui' : '');
    boutonMenu.setAttribute('aria-expanded', ouvert ? 'true' : 'false');
    // Le reste de la page ne doit plus répondre derrière le menu.
    ['main-content'].forEach(function (id) { if (parId(id)) { parId(id).inert = ouvert; } });
    if (ouvert) { menu.querySelector('[data-ni-fermer-menu]').focus(); } else { boutonMenu.focus(); }
  }
  if (menu && boutonMenu) {
    boutonMenu.addEventListener('click', function () { basculerMenu(true); });
    menu.querySelector('[data-ni-fermer-menu]').addEventListener('click', function () { basculerMenu(false); });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && racine.hasAttribute('data-menu-ouvert') && !document.querySelector('dialog[open]')) { basculerMenu(false); }
    });
    matchMedia('(min-width: 901px)').addEventListener('change', function (ev) {
      if (ev.matches && racine.hasAttribute('data-menu-ouvert')) { basculerMenu(false); }
    });
  }

  /* ---------- Fenêtres ---------- */
  function ouvrir(id) {
    var fenetre = parId(id);
    if (!fenetre || fenetre.open) { return; }
    fenetre.showModal();
    var champ = fenetre.querySelector('input[type="search"]');
    if (champ) { champ.focus(); champ.select(); chargerPages(); }
  }
  document.addEventListener('click', function (ev) {
    var bouton = ev.target.closest('[data-ni-ouvrir],[data-ni-fermer]');
    if (bouton && bouton.hasAttribute('data-ni-ouvrir')) { ouvrir(bouton.getAttribute('data-ni-ouvrir')); return; }
    if (bouton) { bouton.closest('dialog').close(); return; }
    // Un clic sur le voile, hors de la fenêtre, la ferme.
    if (ev.target.matches && ev.target.matches('dialog.ni-fenetre')) {
      var r = ev.target.getBoundingClientRect();
      if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) { ev.target.close(); }
    }
  });
  // « Régler mon confort » (premiers gestes) recharge la page : la fenêtre s'ouvre à l'arrivée, une fois.
  if (location.hash === '#ni-confort') { history.replaceState(null, '', location.pathname + location.search); ouvrir('ni-confort'); }
  // Avant l'écouteur commun, qui voudrait placer le curseur dans une fenêtre fermée.
  document.addEventListener('keydown', function (ev) {
    if ((ev.ctrlKey || ev.metaKey) && (ev.key || '').toLowerCase() === 'k' && parId('ni-chercher')) { ev.preventDefault(); ouvrir('ni-chercher'); }
  }, true);

  /* ---------- Trouver une page : sans accents, tous les mots tapés ---------- */
  function simplifier(texte) {
    return (texte || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[’']/g, ' ').trim();
  }
  function correspond(lien, mots) {
    var texte = simplifier(lien.textContent + ' ' + (lien.getAttribute('data-mots') || ''));
    return mots.every(function (mot) { return texte.indexOf(mot) >= 0; });
  }
  // « faire l'appel » et « note de frais » doivent trouver comme « appel » et « frais ».
  var PETITS_MOTS = ' a au aux ce ces comment d dans de des du en et faire je l la le les leur leurs ma mes mon nos notre ou ouvrir par pour qu que sa ses son sur un une veux voir vos votre ';
  function decouper(texte) {
    var mots = simplifier(texte).split(/\s+/).filter(Boolean);
    var utiles = mots.filter(function (mot) { return PETITS_MOTS.indexOf(' ' + mot + ' ') < 0; });
    return utiles.length ? utiles : mots;
  }
  // D'abord les pages dont le NOM commence un mot par ce qui est tapé :
  // « appel » mène à « Séances et appel » avant « À traiter » (rappel).
  function rang(lien, mots) {
    var nom = ' ' + simplifier(lien.textContent);
    return mots.reduce(function (total, mot) { return total + (nom.indexOf(' ' + mot) >= 0 ? 0 : nom.indexOf(mot) >= 0 ? 1 : 2); }, 0);
  }

  document.querySelectorAll('[data-ni-filtre]').forEach(function (champ) {
    var zone = parId(champ.getAttribute('data-ni-filtre')), compte = document.querySelector('[data-ni-compte]');
    var depart = compte ? compte.textContent : '', mot = champ.getAttribute('data-ni-mot');
    var un = mot ? ' ' + mot + ' trouvé' : ' page trouvée', plusieurs = mot ? ' ' + mot + 's trouvés' : ' pages trouvées';
    champ.addEventListener('input', function () {
      var mots = decouper(champ.value), total = 0;
      zone.querySelectorAll('section').forEach(function (theme) {
        var ici = 0;
        theme.querySelectorAll('li').forEach(function (li) {
          li.hidden = !correspond(li.querySelector('a'), mots);
          if (!li.hidden) { ici += 1; }
        });
        theme.hidden = !ici;
        total += ici;
      });
      if (compte) {
        compte.textContent = !mots.length ? depart : total ? total + (total > 1 ? plusieurs : un) : 'Aucun' + (mot ? '' : 'e') + un + '. Essayez un autre mot.';
      }
    });
  });

  var bloc = document.querySelector('[data-ni-pages]'), pages = null;
  function montrerPages() {
    if (!bloc || !pages) { return; }
    var mots = decouper(parId('global-search-input').value), liste = bloc.querySelector('ul');
    var trouvees = mots.length && mots.join('').length > 1 ? pages.filter(function (a) { return correspond(a, mots); })
      .sort(function (a, b) { return rang(a, mots) - rang(b, mots); }).slice(0, 6) : [];
    liste.replaceChildren.apply(liste, trouvees.map(function (a) {
      var li = document.createElement('li'); li.appendChild(a.cloneNode(true)); return li;
    }));
    bloc.hidden = !trouvees.length;
  }
  // La liste n'est demandée qu'à la première recherche : elle n'alourdit pas chaque page.
  function chargerPages() {
    if (!bloc || pages) { return; }
    fetch(bloc.getAttribute('data-ni-pages'), { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.text() : ''; }).then(function (html) {
      pages = Array.from(new DOMParser().parseFromString(html, 'text/html').querySelectorAll('#ni-themes a'));
      montrerPages();
    }).catch(function () { /* la recherche de personnes marche quand même */ });
  }
  if (bloc && parId('global-search-input')) {
    parId('global-search-input').addEventListener('input', montrerPages);
    // Entrée ouvre la première page, seulement quand la recherche a fini et n'a trouvé aucune fiche.
    parId('global-search-input').addEventListener('keydown', function (ev) {
      var page = bloc.querySelector('a');
      if (ev.key === 'Enter' && page && !bloc.hidden && parId('global-search-results').querySelector('[data-aucune-fiche]')) { ev.preventDefault(); page.click(); }
    });
  }
})();
