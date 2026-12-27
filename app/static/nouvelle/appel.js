/* L'appel sans rechargement. Chaque formulaire marche aussi sans ce fichier :
   ici, on l'envoie sur place et on remplace la liste par la réponse. */
(function () {
  'use strict';
  var page = document.querySelector('.ni-appel');
  if (!page) { return; }

  // Un ancien lien vers une partie de la feuille complète (« #bilan-seance »…).
  var ancre = location.hash.slice(1);
  if (ancre && !/^(p-|main-content)/.test(ancre) && !document.getElementById(ancre)) {
    location.replace(page.dataset.complete + location.hash);
    return;
  }

  var zone = document.getElementById('ni-appel');
  var fenetre = document.getElementById('ni-ajout'), signer = document.getElementById('ni-signer');
  var file = [], occupe = false, rates = [], derniere = null;

  function dire(texte, erreur) {
    var ouverte = document.querySelector('dialog.ni-fenetre[open]');
    [page, fenetre, signer].forEach(function (lieu) {
      var boite = lieu && lieu.querySelector('[data-ni-message]');
      if (!boite) { return; }
      var ici = (ouverte || page) === lieu;
      boite.hidden = !ici || !texte;
      boite.classList.toggle('ni-message--erreur', !!erreur);
      boite.textContent = ici ? texte : '';
    });
  }

  function preparer() {
    document.querySelectorAll('[data-ni-signer]').forEach(function (b) { b.hidden = false; });
  }

  /* Remplacer la liste sans que l'écran bouge ni que le curseur se perde. */
  function remplacer(html, bougee) {
    var actif = document.activeElement, focus = null;
    if (actif && zone.contains(actif)) {
      var pli = actif.closest('details');
      focus = pli ? '#' + pli.id + ' summary' : actif.id ? '#' + actif.id : null;
    }
    var ouverts = Array.prototype.map.call(zone.querySelectorAll('details[open]'), function (d) { return d.id; });
    var ligne = bougee && document.getElementById(bougee), repere = ligne && ligne.nextElementSibling;
    var avant = repere && repere.getBoundingClientRect().top;
    zone.innerHTML = html;
    preparer();
    ouverts.forEach(function (id) { var d = document.getElementById(id); if (d) { d.open = true; } });
    var apres = repere && document.getElementById(repere.id);
    if (apres) { window.scrollBy({ top: apres.getBoundingClientRect().top - avant, behavior: 'instant' }); }
    var cible = focus && zone.querySelector(focus);
    if (cible) { cible.focus({ preventScroll: true }); }
  }

  /* L'appui se voit tout de suite ; l'enregistrement suit, un par un et dans
     l'ordre, même si on appuie plus vite que le réseau. */
  function montrer(bouton) {
    if (!bouton || !bouton.classList.contains('ni-gens__bouton')) { return function () {}; }
    var ligne = bouton.closest('li'), mot = bouton.querySelector('.ni-gens__etat');
    var avant = [bouton.value, bouton.getAttribute('aria-pressed'), mot.textContent, ligne.dataset.etat];
    var la = bouton.value === 'present';
    bouton.value = la ? 'retirer' : 'present';
    bouton.setAttribute('aria-pressed', la ? 'true' : 'false');
    mot.textContent = la ? 'Présent' : 'À noter';
    ligne.dataset.etat = la ? 'present' : 'vide';
    return function () {
      bouton.value = avant[0]; bouton.setAttribute('aria-pressed', avant[1]); mot.textContent = avant[2]; ligne.dataset.etat = avant[3];
    };
  }

  function envoyer(form, bouton) {
    var donnees = new FormData(form), ligne = form.closest('li[id]');
    if (bouton && bouton.name) { donnees.set(bouton.name, bouton.value); }
    var nom = ligne ? ligne.querySelector('.ni-gens__nom strong').textContent : '';
    var pli = form.closest('.ni-gens__autre');
    if (pli) { pli.querySelector('summary').focus({ preventScroll: true }); pli.open = false; }
    file.push({ url: form.getAttribute('action'), donnees: donnees, nom: nom, ligne: ligne && ligne.id,
                fenetre: form.closest('dialog'), annuler: montrer(bouton) });
    avancer();
  }

  function avancer() {
    if (occupe || !file.length) { return; }
    occupe = true;
    var tache = file.shift();
    fetch(tache.url, { method: 'POST', body: tache.donnees, headers: { 'X-Appel': '1' }, credentials: 'same-origin' })
      .then(function (r) {
        if (r.redirected || (r.headers.get('content-type') || '').indexOf('json') < 0) {
          throw new Error(r.redirected || r.status === 400 ? 'session' : 'refus');
        }
        return r.json();
      })
      .then(function (rep) {
        occupe = false;
        if (rep.ajout) { fenetre.querySelector('[data-ni-ajout]').innerHTML = rep.ajout; equiper(); dire(''); avancer(); return; }
        derniere = rep;
        if (rep.erreur) { tache.annuler(); }
        // Tant qu'il reste des appuis en route, la liste reçue est déjà en retard.
        if (!file.length) { remplacer(rep.liste, tache.ligne); }
        if (tache.fenetre && !rep.erreur) {
          if (tache.fenetre === signer) { signer.close(); } else { vider(); }
        }
        // Une personne ratée reste annoncée tant qu'elle n'est pas enregistrée.
        rates = tache.nom ? rates.filter(function (n) { return n !== tache.nom; }) : tache.fenetre ? rates : [];
        if (!rates.length || rep.erreur || tache.fenetre) { dire(rep.message, rep.erreur); }
        avancer();
      })
      .catch(function (e) {
        occupe = false;
        tache.annuler();
        if (tache.nom && rates.indexOf(tache.nom) < 0) { rates.push(tache.nom); }
        var qui = rates.length ? 'Pas enregistré : ' + rates.join(', ') + '. ' : 'Rien n\'est enregistré. ';
        dire(qui + (e.message === 'session' ? 'Votre session s\'est fermée : rechargez la page.'
          : e.message === 'refus' ? 'Rechargez la page, puis réessayez.' : 'Vérifiez la connexion, puis réessayez.'), true);
        if (!file.length && derniere) { remplacer(derniere.liste); }
        avancer();
      });
  }

  // Sur « window » : avant le script commun, qui désactive le bouton cliqué.
  window.addEventListener('submit', function (ev) {
    var form = ev.target;
    if (form.matches('[data-ni-appel]')) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      envoyer(form, ev.submitter);
    } else if (form.matches('[data-ni-signature]')) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      if (!trace) { dire('Le cadre est vide : signez, puis validez.', true); return; }
      form.elements.signature_data.value = cadre.toDataURL('image/png');
      envoyer(form, null);
    } else if (form.matches('[data-ni-chercher]') && fenetre) {
      ev.preventDefault(); ev.stopImmediatePropagation();
      chercher();
    }
  }, true);

  window.addEventListener('beforeunload', function (ev) { if (occupe || file.length) { ev.preventDefault(); } });

  /* ---------- Quelqu'un en plus ---------- */
  var attente = null, numero = 0;
  function champ() { return fenetre.querySelector('#ni-qui'); }
  function chercher() {
    clearTimeout(attente);
    var q = champ().value.trim(), moi = ++numero;
    fetch(fenetre.querySelector('[data-ni-chercher]').getAttribute('action') + '?q=' + encodeURIComponent(q),
          { headers: { 'X-Appel': '1' }, credentials: 'same-origin' })
      .then(function (r) { if (!r.ok || r.redirected) { throw new Error(); } return r.text(); })
      .then(function (html) {
        if (moi !== numero) { return; } // une lettre de plus a été tapée depuis
        var recu = document.createElement('div');
        recu.innerHTML = html;
        fenetre.querySelector('[data-ni-trouves]').replaceWith(recu.querySelector('[data-ni-trouves]'));
      })
      .catch(function () { if (moi === numero) { dire('La recherche n\'a pas répondu. Vérifiez la connexion.', true); } });
  }
  function equiper() {
    fenetre.querySelectorAll('[data-ni-sans-js]').forEach(function (b) { b.hidden = true; });
    champ().addEventListener('input', function () { dire(''); clearTimeout(attente); attente = setTimeout(chercher, 250); });
  }
  function vider() {
    numero += 1; clearTimeout(attente);
    fenetre.querySelector('[data-ni-trouves]').replaceChildren();
    champ().value = '';
    champ().focus();
  }

  document.addEventListener('click', function (ev) {
    var plus = ev.target.closest('[data-ni-en-plus]'), stylo = ev.target.closest('[data-ni-signer]');
    if (plus) { ev.preventDefault(); fenetre.showModal(); dire(''); vider(); }
    if (stylo) {
      signer.querySelector('h2').textContent = 'Signature de ' + stylo.dataset.nom;
      signer.querySelector('form').elements.participant_id.value = stylo.dataset.niSigner;
      signer.showModal(); dire(''); effacer();
    }
    if (ev.target.closest('[data-ni-effacer]')) { effacer(); }
  });

  /* ---------- Signature ---------- */
  var cadre = signer && signer.querySelector('canvas'), encre = cadre && cadre.getContext('2d'), dernier = null, trace = false;
  function effacer() { encre.fillStyle = '#fff'; encre.fillRect(0, 0, cadre.width, cadre.height); trace = false; }
  function ou(ev) {
    var r = cadre.getBoundingClientRect();
    return [(ev.clientX - r.left) * cadre.width / r.width, (ev.clientY - r.top) * cadre.height / r.height];
  }
  if (cadre) {
    cadre.addEventListener('pointerdown', function (ev) { dernier = ou(ev); cadre.setPointerCapture(ev.pointerId); ev.preventDefault(); });
    cadre.addEventListener('pointermove', function (ev) {
      if (!dernier) { return; }
      var ici = ou(ev);
      encre.strokeStyle = '#000'; encre.lineWidth = 5; encre.lineCap = 'round';
      encre.beginPath(); encre.moveTo(dernier[0], dernier[1]); encre.lineTo(ici[0], ici[1]); encre.stroke();
      dernier = ici; trace = true;
    });
    ['pointerup', 'pointercancel'].forEach(function (nom) { cadre.addEventListener(nom, function () { dernier = null; }); });
  }

  preparer();
  if (fenetre) { equiper(); }
})();
