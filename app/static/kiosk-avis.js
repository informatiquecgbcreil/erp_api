/* Le questionnaire de la tablette, une question par écran (la lecture à voix
   haute est dans kiosk.js, commune à toutes les pages). Sans ce fichier : toutes
   les questions sur la même page. */
(function () {
  'use strict';
  var form = document.querySelector('[data-k-avis]');
  if (!form) { return; }
  function tous(quoi, ou) { return Array.prototype.slice.call((ou || document).querySelectorAll(quoi)); }
  var questions = tous('[data-k-question]', form), debut = tous('[data-k-debut]');
  var avant = form.querySelector('[data-k-avant]'), apres = form.querySelector('[data-k-apres]'), envoyer = form.querySelector('[data-k-envoyer]');
  var manque = form.querySelector('[data-k-manque]'), annonce = form.querySelector('[data-k-annonce]'), ici = 0;

  /* ---------- Commencé puis abandonné ---------- */
  var commence = !!form.querySelector('input:checked') || tous('textarea', form).some(function (t) { return t.value.trim(); });
  form.addEventListener('input', function () { commence = true; });
  form.addEventListener('change', function () { commence = true; });
  form.addEventListener('click', function () { commence = true; });  // « Suivant » sans répondre compte aussi
  window.Kiosque.oublierSiAbandon({
    commence: function () { return commence; },
    surPlace: function () {
      tous('input[type="radio"], input[type="checkbox"]', form).forEach(function (c) { c.checked = false; });
      tous('textarea', form).forEach(function (t) { t.value = ''; });
      form.querySelector('[name="participant_id"]').value = '';
      commence = false;
      if (questions.length > 1) { montrer(0, false); }
    }
  });

  /* ---------- Refuser et répondre s'excluent ---------- */
  form.addEventListener('change', function (ev) {
    var q = ev.target.closest('[data-k-question]');
    if (!q || ev.target.type === 'radio') { return; }
    var refus = q.querySelector('[name^="refus_"]');
    if (!refus) { return; }
    if (ev.target === refus) {
      if (refus.checked) {
        tous('input[type="checkbox"]', q).forEach(function (c) { if (c !== refus) { c.checked = false; } });
        tous('textarea', q).forEach(function (t) { t.value = ''; });
      }
    } else if (ev.target.checked) { refus.checked = false; }
  });
  form.addEventListener('input', function (ev) {
    if (ev.target.matches('textarea') && ev.target.value.trim()) {
      var refus = ev.target.closest('[data-k-question]').querySelector('[name^="refus_"]');
      if (refus) { refus.checked = false; }
    }
  });

  if (questions.length < 2) { return; }

  /* ---------- Une question par écran ---------- */
  function repondue(q) {
    return !!q.querySelector('input:checked') || tous('textarea', q).some(function (t) { return t.value.trim(); });
  }
  function montrer(n, suivre) {
    window.Kiosque.taire();
    ici = n;
    questions.forEach(function (q, i) { q.hidden = i !== n; });
    debut.forEach(function (d) { d.hidden = n > 0; });
    avant.hidden = n === 0;
    apres.hidden = n === questions.length - 1;
    envoyer.hidden = !apres.hidden;
    manque.hidden = true;
    if (suivre) {
      annonce.textContent = questions[n].querySelector('[data-k-rang]').textContent;
      questions[n].focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }
  function avancer() {
    var q = questions[ici];
    if (q.querySelector('.k-obligatoire') && !repondue(q)) {
      manque.textContent = 'Répondez à cette question, ou choisissez « Je ne souhaite pas répondre ».';
      manque.hidden = false;
      return false;
    }
    if (ici < questions.length - 1) { montrer(ici + 1, true); return false; }
    return true;
  }
  questions.forEach(function (q) { q.tabIndex = -1; q.querySelector('[data-k-rang]').hidden = false; });
  apres.addEventListener('click', avancer);
  avant.addEventListener('click', function () { montrer(ici - 1, true); });
  // « Entrée » avant la dernière question : on avance, on n'envoie pas.
  form.addEventListener('submit', function (ev) { if (!avancer()) { ev.preventDefault(); } });
  // Après un oubli, on revient à la première question oubliée.
  var oubliee = questions.indexOf(form.querySelector('.k-question--oubli'));
  montrer(oubliee < 0 ? 0 : oubliee, false);
})();
