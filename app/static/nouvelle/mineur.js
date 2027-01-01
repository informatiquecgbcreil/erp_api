/* Le dossier d'un enfant : ajouter une ligne sans recharger, dire où on en est,
   et prévenir avant l'envoi (une page rechargée perdrait la signature). Sans ce
   fichier, tout marche : c'est le serveur qui vérifie. */
(function () {
  'use strict';
  var form = document.querySelector('[data-ni-mineur]');
  if (!form) { return; }
  var liste = form.querySelector('[data-ni-proches]'), dire = form.querySelector('[data-ni-resume]');
  var probleme = document.querySelector('[data-ni-probleme]'), ajouter = form.querySelector('[data-ni-ajouter-proche]');
  var mots = form.dataset;
  function un(ou, nom) { return ou.querySelector('[name="' + nom + '"]'); }
  function texte(ou, nom) { var c = un(ou, nom); return c ? c.value.trim() : ''; }
  function coche(nom) { var c = un(form, nom); return !!(c && c.checked); }
  function choisi(nom) { var c = form.querySelector('[name="' + nom + '"]:checked'); return c ? c.value : ''; }
  function lignes() { return Array.prototype.slice.call(liste.querySelectorAll('[data-ni-proche]')); }

  function resumer() {
    var la = lignes().filter(function (l) { return texte(l, 'proche_nom') && texte(l, 'proche_telephone'); });
    var viennent = la.filter(function (l) { return un(l, 'proche_vient').checked; }).length, signe = choisi('signe');
    dire.textContent = (la.length ? la.length + (la.length > 1 ? ' personnes' : ' personne') + ' à prévenir' : 'Personne à prévenir')
      + ', ' + (choisi('depart') === 'seul' ? mots.il + ' rentre ' + mots.seul
        : viennent ? viennent + (viennent > 1 ? ' peuvent' : ' peut') + ' venir ' + mots.le + ' chercher' : 'personne pour venir ' + mots.le + ' chercher')
      + ', ' + (signe === 'retire' ? 'accord retiré' : signe ? 'accord signé' : 'accord à signer') + '.';
  }

  ajouter && ajouter.addEventListener('click', function (ev) {
    ev.preventDefault();
    var n = lignes().length, modele = lignes()[n - 1], copie = modele.cloneNode(true);
    copie.querySelectorAll('input').forEach(function (c) {
      if (c.type === 'checkbox') { c.checked = false; c.value = n; } else { c.value = ''; }
    });
    copie.querySelector('[data-ni-rang]').textContent = n > 1 ? 'Et encore' : 'Ensuite';
    liste.appendChild(copie);
    un(copie, 'proche_nom').focus();
    ajouter.hidden = n + 1 >= +mots.maxi;
    resumer();
  });

  /* Le nom du premier proche est presque toujours celui qui signe : on le propose. */
  var signataire = form.querySelector('[data-ni-signataire]');
  form.addEventListener('change', function (ev) {
    if (ev.target.name === 'signe' && signataire && !signataire.value.trim()) { signataire.value = texte(lignes()[0], 'proche_nom'); }
    // Le cadre caché n'a pas de largeur : signature-rh.js le mesure à l'affichage.
    if (ev.target.name === 'signe' && ev.target.value === 'doigt') { mesurer(); }
  });

  function mesurer() {
    var toile = form.querySelector('[data-signature] canvas'), largeur = Math.round(toile.clientWidth);
    if (largeur > 0 && toile.width !== largeur && !un(form, 'signature_data').value) {
      toile.width = largeur;
      var encre = toile.getContext('2d');
      encre.fillStyle = '#ffffff';
      encre.fillRect(0, 0, toile.width, toile.height);
    }
  }

  function manque() {
    var l = lignes(), seule = l.filter(function (x) { return !texte(x, 'proche_nom') !== !texte(x, 'proche_telephone'); })[0];
    if (!l.some(function (x) { return texte(x, 'proche_nom') && texte(x, 'proche_telephone'); })) {
      return ['Indiquez au moins une personne à prévenir, avec son téléphone.', un(l[0], texte(l[0], 'proche_nom') ? 'proche_telephone' : 'proche_nom')];
    }
    if (seule) {
      return texte(seule, 'proche_nom') ? ['Il manque le téléphone de ' + texte(seule, 'proche_nom') + '.', un(seule, 'proche_telephone')]
        : ['Il manque le nom de la personne qui répond au ' + texte(seule, 'proche_telephone') + '.', un(seule, 'proche_nom')];
    }
    if (choisi('sante') === 'consigne') {
      if (!texte(form, 'consigne') && !coche('pai')) { return ['Écrivez la consigne, ou choisissez « Rien à signaler ».', un(form, 'consigne')]; }
      if (!coche('consigne_accord')) { return ['Sans l\'accord des parents, cette consigne ne peut pas être enregistrée.', un(form, 'consigne_accord')]; }
    }
    var signe = choisi('signe');
    if ((signe === 'doigt' || signe === 'papier') && !coche('activites')) {
      return ['Cochez ce que les parents acceptent : au moins « participer aux activités ».', un(form, 'activites')];
    }
    if ((signe === 'doigt' || signe === 'papier') && !texte(form, 'accord_par')) { return ['Écrivez le nom de la personne qui signe.', un(form, 'accord_par')]; }
    if (signe === 'doigt' && !un(form, 'signature_data').value) {
      return ['Le parent n\'a pas signé : signez dans le cadre, ou choisissez « Plus tard ».', form.querySelector('[data-signature-clear]')];
    }
    return null;
  }

  /* À la descente, depuis la fenêtre : feedback-kit.js grise le bouton dès que le
     document reçoit l'envoi. Refuser après lui laisserait un bouton mort. */
  window.addEventListener('submit', function (ev) {
    if (ev.target !== form) { return; }
    var dit = manque();
    probleme.hidden = !dit;
    if (!dit) { return; }
    ev.preventDefault();
    ev.stopImmediatePropagation();
    probleme.textContent = dit[0];
    dit[1].focus({ preventScroll: true });
    probleme.scrollIntoView({ block: 'center' });
  }, true);

  form.addEventListener('input', resumer);
  form.addEventListener('change', resumer);
  window.addEventListener('pageshow', function () { resumer(); if (choisi('signe') === 'doigt') { mesurer(); } });
  resumer();
})();
