/* Inscriptions, paiements, caisse : chercher au fil des lettres, voir le détail
   à côté de la liste, et faire les additions. Sans ce fichier, tout s'envoie
   quand même : c'est le serveur qui calcule, ici on ne fait que montrer. */
(function () {
  'use strict';
  function un(ou, quoi) { return ou.querySelector(quoi); }
  function tous(ou, quoi) { return Array.prototype.slice.call(ou.querySelectorAll(quoi)); }
  // En centimes : 0,10 + 0,20 ne fait pas 0,30 en nombres à virgule.
  function centimes(champ) { return champ ? Math.round(window.Montants.valeur(champ.value) * 100) : 0; }
  function euros(c) {
    var n = Math.abs(c), reste = n % 100, entier = String(Math.floor(n / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, '\u202f');
    return (c < 0 ? '-' : '') + entier + (reste ? ',' + (reste < 10 ? '0' : '') + reste : '') + '\u00a0€';
  }
  function champEuros(c) { return euros(c).replace(/[\s€]/g, ''); }
  function mode(form) { var m = un(form, '[name=mode]:checked'); return m ? m.value : ''; }
  function demander(url) {
    return fetch(url, { headers: { 'X-Appel': '1' }, credentials: 'same-origin' }).then(function (r) {
      if (!r.ok || r.redirected) { throw new Error(r.redirected ? 'session' : 'refus'); }
      return r.text();
    });
  }

  /* ---------- La liste et le détail à côté ---------- */
  var page = un(document, '[data-ni-guichet]');
  if (page) { guichet(page); }
  function guichet(page) {
    var form = un(page, '[data-ni-qui]'), champ = un(form, '[name=q]'), liste = un(page, '[data-ni-gens]');
    var apercu = un(page, '[data-ni-apercu]'), panne = un(page, '[data-ni-panne]'), annonce = un(page, '[data-ni-annonce]');
    var ici = new URLSearchParams(location.search), filtre = ici.get('filtre') || '', annee = un(form, '[name=annee]').value;
    var large = window.matchMedia('(min-width: 1100px)'), attente = null, numero = 0, ouverte = 0;

    function dire(e) {
      panne.hidden = !e;
      panne.textContent = !e ? '' : e.message === 'session' ? 'Votre session s\'est fermée : rechargez la page.'
        : 'Pas de réponse. Vérifiez la connexion, puis réessayez.';
    }
    function adresse(base, cle) {
      var p = new URLSearchParams({ annee: annee });
      if (champ.value.trim()) { p.set('q', champ.value.trim()); }
      if (filtre) { p.set('filtre', filtre); }
      // Ce que l'adresse demandait déjà : « les dépenses de ce financement ».
      tous(form, '[data-ni-garde]').forEach(function (c) { p.set(c.name, c.value); });
      if (cle) { p.set('i', cle); }
      return base + '?' + p;
    }
    // « Actualiser » ou « Retour » doit retrouver la même liste et le même détail.
    function noter(cle) { try { history.replaceState(null, '', adresse(form.getAttribute('action'), cle)); } catch (e) { /* sans importance */ } }
    function marquer(cle) {
      tous(liste, '[data-ni-personne]').forEach(function (a) {
        if (a.dataset.niCle === cle) { a.setAttribute('aria-current', 'true'); } else { a.removeAttribute('aria-current'); }
      });
    }
    var choisie = ici.get('i') || '';
    marquer(choisie);

    function chercher() {
      clearTimeout(attente);
      var moi = ++numero;
      demander(adresse(form.dataset.niQui)).then(function (html) {
        if (moi !== numero) { return; } // une lettre de plus a été tapée depuis
        dire(null);
        var surFiltre = liste.contains(document.activeElement) && document.activeElement.dataset.niFiltrer;
        liste.innerHTML = html;
        if (surFiltre !== undefined && surFiltre !== false) {
          var garde = un(liste, '[data-ni-filtrer="' + surFiltre + '"]');
          if (garde) { garde.focus(); }
        }
        annonce.textContent = un(liste, 'h2').textContent;
        marquer(choisie);
        noter(choisie);
        var liens = tous(liste, '[data-ni-personne]');
        if (champ.value.trim().length > 1 && liens.length === 1 && large.matches && liens[0].dataset.niCle !== choisie) { montrer(liens[0]); }
      }).catch(function (e) { if (moi === numero) { dire(e); } });
    }
    function montrer(lien) {
      var moi = ++ouverte;
      demander(lien.dataset.niPersonne).then(function (html) {
        if (moi !== ouverte) { return; }
        dire(null);
        choisie = lien.dataset.niCle;
        apercu.innerHTML = html;
        apercu.removeAttribute('data-vide');
        apercu.scrollTop = 0;
        marquer(choisie);
        noter(choisie);
        preparer(apercu);
        annonce.textContent = un(lien, 'strong').textContent + ' : affiché à côté de la liste.';
      }).catch(function () { location.href = lien.href; });
    }
    champ.addEventListener('input', function () { clearTimeout(attente); attente = setTimeout(chercher, 250); });
    form.addEventListener('submit', function (ev) { ev.preventDefault(); ev.stopImmediatePropagation(); chercher(); }, true);
    liste.addEventListener('click', function (ev) {
      if (ev.ctrlKey || ev.metaKey || ev.shiftKey) { return; }
      var tri = ev.target.closest('[data-ni-filtrer]'), lien = ev.target.closest('[data-ni-personne]');
      if (tri) { ev.preventDefault(); filtre = tri.dataset.niFiltrer; chercher(); }
      // Sur un téléphone, le détail prend toute la page : le lien fait très bien l'affaire.
      if (lien && large.matches) { ev.preventDefault(); montrer(lien); }
    });
  }

  /* ---------- Encaisser une somme ---------- */
  function dresser(form) {
    var du = Math.round(Number(form.dataset.reste) * 100), somme = centimes(form.elements.montant), apres = un(form, '[data-ni-apres]');
    apres.textContent = somme > du ? 'C\'est plus que la somme due : notez ' + euros(du) + ' et rendez ' + euros(somme - du) + '.'
      : somme === du ? 'Tout sera réglé.' : 'Il restera ' + euros(du - somme) + '.';
    un(form, '[data-ni-bouton]').textContent = 'Encaisser' + (somme > 0 ? ' ' + euros(somme) : '');
  }
  function preparer(ou) { tous(ou, '[data-ni-encaisser]').forEach(dresser); }
  document.addEventListener('input', function (ev) {
    var form = ev.target.form;
    if (form && form.matches('[data-ni-encaisser]')) { dresser(form); }
  });
  preparer(document);

  /* ---------- Inscrire quelqu'un ---------- */
  var ins = un(document, '[data-ni-inscrire]');
  if (ins) { inscrire(ins); }
  function inscrire(form) {
    var tarifs = JSON.parse(form.dataset.tarifs), membres = un(form, '[data-ni-membres]'), modele = membres.lastElementChild.cloneNode(true);
    var montant = form.elements.montant, touche = !!(montant && montant.value), attente = null, numero = 0, dernier = '';
    tous(modele, 'input').forEach(function (i) { i.value = ''; });

    function famille() { return un(form, '[name=type_inscription]:checked').value === 'familiale'; }
    function lignes() { return tous(membres, '.ni-membre'); }
    function vide(l) { return tous(l, 'input').every(function (i) { return !i.value.trim(); }); }
    function ajouter(prendre) {
      var l = modele.cloneNode(true);
      membres.appendChild(l);
      habiller();
      if (prendre) { un(l, 'input').focus(); }
    }
    function habiller() {
      lignes().forEach(function (l, i) {
        var b = un(l, '[data-ni-retirer]'), qui = un(l, '[name=membre_prenom]').value.trim();
        b.hidden = false;
        b.setAttribute('aria-label', 'Retirer ' + (qui || 'la personne ' + (i + 2)));
        l.setAttribute('aria-label', qui || 'Personne ' + (i + 2));
      });
    }
    function calculer() {
      var fam = famille(), nb = 1 + (fam ? lignes().filter(function (l) { return un(l, '[name=membre_prenom]').value.trim(); }).length : 0);
      var adhesion = tarifs[fam ? 'adhesion_familiale' : 'adhesion_individuelle'], part = tarifs.participation;
      var total = Math.round(((adhesion || 0) + (part || 0) * nb) * 100), haut = un(form, '[data-ni-total]'), prix = un(form, '[data-ni-prix]');
      if (total > 0) {
        haut.hidden = false;
        haut.textContent = euros(total);
        prix.textContent = '';
        [adhesion !== null && 'Adhésion ' + (fam ? 'famille' : 'simple') + ' : ' + euros(Math.round(adhesion * 100)),
          part !== null && 'Participation : ' + euros(Math.round(part * 100)) + (nb > 1 ? ' × ' + nb + ' personnes' : '')].forEach(function (t) {
          if (t) { var li = document.createElement('li'); li.textContent = t; prix.appendChild(li); }
        });
      }
      if (!montant) { return; }
      if (!touche) { montant.value = champEuros(total); }
      var tard = mode(form) === 'plus_tard', recu = tard ? 0 : centimes(montant), dit = un(form, '[data-ni-apres]');
      dit.textContent = recu > total ? 'C\'est plus que la somme due : notez ' + euros(total) + ' et rendez ' + euros(recu - total) + '.'
        : total === 0 ? '' : recu === total ? 'Tout sera réglé.' : 'Restera à payer : ' + euros(total - recu) + '.';
      un(form, '[data-ni-bouton]').textContent = recu > 0 ? 'Inscrire et encaisser ' + euros(recu) : 'Inscrire';
    }
    function reconnaitre() {
      var ou = un(form, '[data-ni-connue]'), prenom = form.elements.prenom.value.trim(), nom = form.elements.nom.value.trim();
      var cle = prenom + '|' + nom, moi = ++numero;
      if (form.elements.participant_id || cle === dernier) { return; }
      dernier = cle;
      if (!prenom || nom.length < 2) { ou.innerHTML = ''; return; }
      demander(form.dataset.ressemblances + '?' + new URLSearchParams({ annee: form.elements.annee.value, prenom: prenom, nom: nom }))
        .then(function (html) { if (moi === numero) { ou.innerHTML = html; } })
        .catch(function () { if (moi === numero) { ou.innerHTML = ''; dernier = ''; } }); // la même question est reposée à l'enregistrement
    }

    form.addEventListener('input', function (ev) {
      if (ev.target === montant) { touche = montant.value.trim() !== ''; }
      if (ev.target.name === 'prenom' || ev.target.name === 'nom') { clearTimeout(attente); attente = setTimeout(reconnaitre, 400); }
      if (ev.target.name === 'membre_prenom') { habiller(); }
      calculer();
    });
    form.addEventListener('change', function (ev) {
      if (ev.target.name === 'type_inscription' && famille() && !lignes().length) { ajouter(false); }
      calculer();
    });
    un(form, '[data-ni-ajouter]').hidden = false;
    un(form, '[data-ni-ajouter]').addEventListener('click', function () { ajouter(true); calculer(); });
    membres.addEventListener('click', function (ev) {
      if (!ev.target.closest('[data-ni-retirer]')) { return; }
      ev.target.closest('.ni-membre').remove();
      habiller();
      calculer();
      un(form, '[data-ni-ajouter]').focus();
    });
    // Les lignes vides n'attendaient que les navigateurs sans JavaScript : une seule suffit.
    lignes().filter(vide).slice(lignes().every(vide) ? 1 : 0).forEach(function (l) { l.remove(); });
    habiller();
    calculer();
    reconnaitre();
    // « Précédent » remet les champs remplis après coup.
    window.addEventListener('pageshow', calculer);
  }

  /* ---------- Compter la caisse ---------- */
  tous(document, '[data-ni-compter]').forEach(function (form) {
    var verdict = un(form, '[data-ni-verdict]'), attendu = Number(form.dataset.attendu);
    function compter() {
      var total = 0, rempli = false;
      tous(form, '[data-ni-valeur]').forEach(function (champ) {
        var nb = /^\d+$/.test(champ.value) ? Number(champ.value) : 0, sous = nb * Number(champ.dataset.niValeur);
        if (champ.value !== '') { rempli = true; }
        total += sous;
        un(champ.closest('.ni-piece'), '[data-ni-ligne]').textContent = nb ? euros(sous) : '';
      });
      verdict.hidden = !rempli;
      un(form, '[data-ni-somme]').textContent = euros(total);
      un(form, '[data-ni-ecart]').textContent = total === attendu ? 'Le compte est bon.'
        : total < attendu ? 'Il manque ' + euros(attendu - total) + '. Recomptez une fois avant d\'enregistrer.'
          : 'Il y a ' + euros(total - attendu) + ' en trop. Recomptez une fois avant d\'enregistrer.';
      verdict.classList.toggle('ni-verdict--bon', total === attendu);
    }
    form.addEventListener('input', compter);
    // La molette de la souris change un nombre sans qu'on le voie.
    form.addEventListener('wheel', function (ev) { if (ev.target === document.activeElement && ev.target.type === 'number') { ev.target.blur(); } }, { passive: true });
    window.addEventListener('pageshow', compter);
    compter();
  });

  /* ---------- Aller à la banque ---------- */
  tous(document, '[data-ni-deposer]').forEach(function (form) {
    function ajouter() {
      var coches = tous(form, '[name=cheque]:checked'), especes = centimes(form.elements.montant_especes);
      var total = coches.reduce(function (t, c) { return t + Math.round(Number(c.dataset.niMontant) * 100); }, 0);
      un(form, '[data-ni-verdict]').hidden = !(especes || total);
      un(form, '[data-ni-somme]').textContent = euros(especes + total);
      un(form, '[data-ni-ecart]').textContent = euros(especes) + ' en espèces' + (coches.length
        ? ' et ' + coches.length + (coches.length > 1 ? ' chèques' : ' chèque') + ' pour ' + euros(total) + '.' : ', sans chèque.');
    }
    form.addEventListener('input', ajouter);
    window.addEventListener('pageshow', ajouter);
    ajouter();
  });

  tous(document, '[data-ni-envoyer]').forEach(function (s) { s.addEventListener('change', function () { s.form.submit(); }); });
  tous(document, '[data-ni-sans-js]').forEach(function (b) { b.hidden = true; });
})();
