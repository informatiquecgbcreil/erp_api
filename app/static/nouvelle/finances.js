/* Finances : la feuille suit les cases et le mot ; une dépense ne part qu'une fois.
   Sans ce fichier, tout s'envoie quand même. */
(function () {
  'use strict';
  var feuille = document.querySelector('[data-ni-justificatif]');
  if (feuille) {
    var mot = feuille.querySelector('[data-ni-mot]'), champ = feuille.querySelector('[name=mot]');
    var suivre = function () {
      feuille.querySelectorAll('[name=b]').forEach(function (c) {
        feuille.querySelector('[data-ni-bloc="' + c.value + '"]').hidden = !c.checked;
      });
      if (champ) { mot.textContent = champ.value.trim(); mot.hidden = !champ.value.trim(); }
    };
    feuille.addEventListener('input', suivre);
    feuille.addEventListener('change', suivre);
    window.addEventListener('pageshow', suivre);
    feuille.querySelectorAll('[data-ni-sans-js]').forEach(function (b) { b.hidden = true; });
  }
  document.querySelectorAll('[data-ni-une-fois]').forEach(function (form) {
    form.addEventListener('submit', function (ev) {
      if (form.dataset.parti) { ev.preventDefault(); return; }
      if (!ev.defaultPrevented) { form.dataset.parti = '1'; }
    });
    window.addEventListener('pageshow', function () { delete form.dataset.parti; });
  });
  // « Noter le versement », « Noter la réponse » : le lien ouvre le bon volet.
  var volet = location.hash && document.getElementById(location.hash.slice(1));
  if (volet && volet.tagName === 'DETAILS') { volet.open = true; volet.scrollIntoView(); }
})();
