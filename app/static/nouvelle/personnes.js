/* Chercher une personne au fil des lettres, et voir l'essentiel de sa fiche à
   côté de la liste. Sans ce fichier : le bouton « Chercher » et les fiches. */
(function () {
  'use strict';
  var page = document.querySelector('.ni-personnes');
  if (!page) { return; }
  var form = page.querySelector('[data-ni-qui]'), champ = form.querySelector('input'), liste = page.querySelector('[data-ni-gens]');
  var apercu = page.querySelector('[data-ni-apercu]'), panne = page.querySelector('[data-ni-panne]'), annonce = page.querySelector('[data-ni-annonce]');
  var accueil = apercu.innerHTML, attente = null, numero = 0, ouverte = 0;
  var large = window.matchMedia('(min-width: 1100px)');

  function demander(url) {
    return fetch(url, { headers: { 'X-Appel': '1' }, credentials: 'same-origin' }).then(function (r) {
      if (!r.ok || r.redirected) { throw new Error(r.redirected ? 'session' : 'refus'); }
      return r.text();
    });
  }
  function dire(e) {
    panne.hidden = !e;
    panne.textContent = !e ? '' : e.message === 'session' ? 'Votre session s\'est fermée : rechargez la page.'
      : 'Pas de réponse. Vérifiez la connexion, puis réessayez.';
  }

  function chercher() {
    clearTimeout(attente);
    var q = champ.value.trim(), moi = ++numero;
    demander(form.dataset.niQui + '?q=' + encodeURIComponent(q)).then(function (html) {
      if (moi !== numero) { return; } // une lettre de plus a été tapée depuis
      dire(null);
      liste.innerHTML = html;
      annonce.textContent = liste.querySelector('h2').textContent;
      // « Retour » depuis une fiche doit retrouver cette recherche.
      try { history.replaceState(null, '', form.getAttribute('action') + (q ? '?q=' + encodeURIComponent(q) : '')); } catch (e) { /* sans importance */ }
      var liens = liste.querySelectorAll('[data-ni-personne]');
      vider();
      if (q.length > 1 && liens.length === 1 && large.matches) { montrer(liens[0]); }
    }).catch(function (e) { if (moi === numero) { dire(e); } });
  }

  function vider() { ouverte += 1; apercu.innerHTML = accueil; }
  function montrer(lien) {
    var moi = ++ouverte;
    liste.querySelectorAll('[aria-current]').forEach(function (a) { a.removeAttribute('aria-current'); });
    lien.setAttribute('aria-current', 'true');
    demander(lien.dataset.niPersonne).then(function (html) {
      if (moi !== ouverte) { return; }
      dire(null);
      apercu.innerHTML = html;
      apercu.scrollTop = 0;
      annonce.textContent = 'Fiche de ' + lien.querySelector('strong').textContent + ' affichée à côté de la liste.';
    }).catch(function () { location.href = lien.href; }); // au pire, la fiche elle-même
  }

  champ.addEventListener('input', function () { clearTimeout(attente); attente = setTimeout(chercher, 250); });
  form.addEventListener('submit', function (ev) { ev.preventDefault(); ev.stopImmediatePropagation(); chercher(); }, true);
  liste.addEventListener('click', function (ev) {
    var lien = ev.target.closest('[data-ni-personne]');
    // Un deuxième clic sur la même personne ouvre sa fiche.
    if (!lien || !large.matches || ev.ctrlKey || ev.metaKey || ev.shiftKey || lien.hasAttribute('aria-current')) { return; }
    ev.preventDefault();
    montrer(lien);
  });

  function adapter() { apercu.hidden = !large.matches; }
  large.addEventListener('change', adapter);
  adapter();
  page.querySelectorAll('[data-ni-sans-js]').forEach(function (b) { b.hidden = true; });
})();
