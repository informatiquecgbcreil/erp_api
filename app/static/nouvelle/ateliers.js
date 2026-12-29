/* Ateliers et salles : relire le formulaire à chaque changement, et montrer les
   gestes possibles sur ce qui est coché. Sans ce fichier, tout s'envoie quand
   même : c'est le serveur qui calcule les dates, les salles libres et les prix. */
(function () {
  'use strict';
  function un(ou, quoi) { return ou.querySelector(quoi); }
  function tous(ou, quoi) { return Array.prototype.slice.call(ou.querySelectorAll(quoi)); }

  /* ---------- Un formulaire que le serveur relit ---------- */
  tous(document, '[data-ni-suivi]').forEach(function (form) {
    var attente = null, numero = 0, page = form.closest('.ni-page');
    var panne = un(page, '[data-ni-panne]'), annonce = un(page, '[data-ni-annonce]');

    function habiller() {
      var manque = !!un(form, '[data-ni-manque]');
      tous(form, '[data-ni-valider]').forEach(function (b) { b.disabled = manque; });
      tous(form, '[data-ni-sans-js]').forEach(function (b) { b.hidden = true; });
    }
    function remplacer(html) {
      var neuf = document.createElement('div'), actif = document.activeElement;
      var garde = actif && form.contains(actif) && actif.name ? [actif.name, actif.value] : null;
      neuf.innerHTML = html;
      tous(neuf, '[data-ni-part]').forEach(function (n) {
        var ici = un(form, '[data-ni-part="' + n.dataset.niPart + '"]');
        if (!ici) { return; }
        var ouverts = tous(ici, 'details').map(function (d) { return d.open; });
        ici.innerHTML = n.innerHTML;
        tous(ici, 'details').forEach(function (d, i) { d.open = !!ouverts[i]; });
      });
      // Le bouton touché vient d'être redessiné : le clavier reste au même endroit,
      // ou suit la réponse si ce bouton n'existe plus.
      if (garde && document.activeElement !== actif) {
        var meme = tous(form, '[name="' + garde[0] + '"]').filter(function (c) { return c.value === garde[1] && c.type !== 'hidden'; })[0]
          || un(form, '[data-ni-dire]');
        if (meme) { meme.focus(); }
      }
      habiller();
      var titre = un(form, '[data-ni-dire]') || un(form, '[data-ni-part] h2');
      if (annonce && titre) { annonce.textContent = titre.textContent.trim(); }
    }
    function relire(bouton) {
      var moi = ++numero, donnees = new FormData(form);
      if (bouton && bouton.name) { donnees.set(bouton.name, bouton.value); }
      // Une photo de facture ne part qu'une fois, à l'enregistrement.
      tous(form, 'input[type=file]').forEach(function (f) { donnees.delete(f.name); });
      fetch(form.dataset.niSuivi, { method: 'POST', body: donnees, headers: { 'X-Appel': '1' }, credentials: 'same-origin' })
        .then(function (r) {
          if (!r.ok || r.redirected) { throw new Error(r.redirected ? 'session' : 'refus'); }
          return r.text();
        }).then(function (html) {
          if (moi !== numero) { return; } // autre chose a changé depuis
          panne.hidden = true;
          remplacer(html);
        }).catch(function (e) {
          if (moi !== numero) { return; }
          panne.hidden = false;
          panne.textContent = e.message === 'session' ? 'Votre session s\'est fermée : rechargez la page.'
            : 'Pas de réponse. Vérifiez la connexion, puis réessayez.';
        });
    }
    function bientot(delai) { numero += 1; clearTimeout(attente); attente = setTimeout(relire, delai); }
    form.addEventListener('click', function (ev) {
      var bouton = ev.target.closest('[data-ni-relire]');
      if (bouton) { ev.preventDefault(); clearTimeout(attente); relire(bouton); }
    });
    form.addEventListener('input', function (ev) { if (!ev.target.closest('[data-ni-libre]')) { bientot(300); } });
    form.addEventListener('change', function (ev) { if (!ev.target.closest('[data-ni-libre]')) { bientot(0); } });
    habiller();
    // « Précédent » remet les champs remplis après coup.
    window.addEventListener('pageshow', function (ev) { if (ev.persisted) { relire(); } else { habiller(); } });
  });

  /* ---------- Les séances cochées d'un atelier ---------- */
  tous(document, '[data-ni-seances]').forEach(function (page) {
    var form = un(page, '#ni-seances'), panneau = un(page, '[data-ni-choisies]');
    if (!panneau) { return; }
    function dresser() {
      var cochees = tous(form, '[name=sid]:checked'), n = cochees.length, seule = n === 1 ? cochees[0] : null;
      var annulees = cochees.filter(function (c) { return 'annulee' in c.dataset; }).length;
      var vides = cochees.filter(function (c) { return 'vide' in c.dataset; }).length;
      panneau.hidden = !n;
      if (!n) { return; }
      un(panneau, '[data-ni-titre]').textContent = seule ? seule.dataset.jour : n + ' séances choisies';
      var annuler = un(panneau, '[data-ni-annuler]'), remettre = un(panneau, '[data-ni-remettre]');
      if (annuler) {
        var passe = 'niSiVide' in annuler.dataset;
        annuler.hidden = annulees === n || (passe && vides !== n);
        annuler.textContent = passe ? (seule ? 'Elle n\'a pas eu lieu' : 'Elles n\'ont pas eu lieu')
          : seule ? 'Annuler cette séance' : 'Annuler ces ' + n + ' séances';
        remettre.hidden = !annulees;
      }
      tous(panneau, '[data-ni-une]').forEach(function (a) {
        var lien = seule && seule.dataset[a.dataset.niUne];
        a.hidden = !lien;
        if (lien) { a.href = lien; }
      });
      var salle = un(panneau, '[data-ni-salle]');
      if (salle) { salle.disabled = !choisie(); }
    }
    function choisie() {
      var r = un(panneau, '[name=espace_id]:checked') || un(panneau, 'select[name=espace_id]');
      return r && r.value !== '';
    }
    panneau.classList.add('ni-choisies--pose');
    page.addEventListener('change', dresser);
    window.addEventListener('pageshow', dresser);
    dresser();
  });

  tous(document, '[data-ni-sans-js]').forEach(function (b) { b.hidden = true; });
})();
