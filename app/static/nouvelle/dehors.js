/* « Travailler hors du centre » : copier une adresse, et guetter ce qui change
   sur le serveur. Sans ce fichier, il suffit de recharger la page. */
(function () {
  'use strict';
  document.querySelectorAll('[data-ni-copier]').forEach(function (b) {
    b.hidden = false;
    b.addEventListener('click', function () {
      var zone = document.createRange(), choix = window.getSelection(), fait = false;
      zone.selectNodeContents(document.getElementById(b.dataset.niCopier));
      choix.removeAllRanges(); choix.addRange(zone);
      try { fait = document.execCommand('copy'); } catch (e) { /* sélectionné : reste Ctrl+C */ }
      b.textContent = fait ? 'Copié' : 'Sélectionné : faites Ctrl+C';
    });
  });

  var page = document.querySelector('[data-ni-dehors]');
  if (!page) { return; }
  // Une page oubliée toute la nuit ne doit pas garder la session ouverte.
  var fin = Date.now() + 30 * 60 * 1000;
  var horloge = setInterval(function () {
    if (Date.now() > fin) {
      clearInterval(horloge);
      var mot = page.querySelector('[data-ni-guette]');
      if (mot) { mot.textContent = 'Rechargez la page pour regarder de nouveau.'; }
      return;
    }
    fetch(page.dataset.niDehors, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { if (d && d.signature !== page.dataset.niSignature) { location.reload(); } })
      .catch(function () { /* le serveur redémarre : on réessaie */ });
  }, 5000);
})();
