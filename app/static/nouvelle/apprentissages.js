/* Apprentissages. Tout marche aussi sans ce fichier, page après page : ici, on
   évite les rechargements et on montre l'appui tout de suite. */
(function () {
  'use strict';
  var page = document.querySelector('.ni-page');
  if (!page) { return; }
  var panne = page.querySelector('[data-ni-panne]');
  page.querySelectorAll('[data-ni-sans-js]').forEach(function (b) { b.hidden = true; });

  function dire(texte) { if (panne) { panne.hidden = !texte; panne.textContent = texte || ''; } }
  function pourquoi(e) {
    return e.message === 'session' ? 'Votre session s\'est fermée : rechargez la page.'
      : e.message === 'refus' ? 'Rechargez la page, puis réessayez.' : 'Vérifiez la connexion, puis réessayez.';
  }

  /* ---------- Copier un paragraphe ---------- */
  page.querySelectorAll('[data-ni-copier]').forEach(function (b) {
    b.hidden = false;
    b.addEventListener('click', function () {
      // Sur le réseau du centre (http), le presse-papiers moderne est refusé :
      // on passe par la sélection, qui marche partout.
      var zone = document.createRange(), choix = window.getSelection();
      zone.selectNodeContents(document.getElementById(b.dataset.niCopier));
      choix.removeAllRanges(); choix.addRange(zone);
      var fait = false;
      try { fait = document.execCommand('copy'); } catch (e) { /* sélectionné : reste Ctrl+C */ }
      b.textContent = fait ? 'Copié' : 'Sélectionné : faites Ctrl+C';
    });
  });

  /* ---------- Qui pourra lire la phrase ---------- */
  function lecture(form) {
    var choisi = form.querySelector('[name="lecteur"]:checked'), mot = form.querySelector('[data-ni-lecture]');
    if (choisi && mot) { mot.textContent = choisi.dataset.niDit; }
  }
  page.querySelectorAll('[data-ni-lecture]').forEach(function (m) { lecture(m.closest('form')); });
  page.addEventListener('change', function (ev) { if (ev.target.name === 'lecteur') { lecture(ev.target.form); } });

  /* ---------- Sa place au centre : rien n'est changé avant le bouton ---------- */
  var place = page.querySelector('[data-ni-place]');
  if (place) {
    var gestes = place.querySelector('[data-ni-placer]'), nom = place.querySelector('[data-ni-marche]'), dit = place.querySelector('[data-ni-marche-dit]');
    var avant = [nom.innerHTML, dit.textContent], depart = place.dataset.niPlace;
    var montrer = function () {
      var r = place.querySelector('[name="niveau"]:checked'), neuve = r && r.value !== depart;
      place.querySelectorAll('.ni-escalier label').forEach(function (l) {
        l.classList.toggle('ni-passee', !!r && Number(l.querySelector('input').value) < Number(r.value));
      });
      if (gestes) { gestes.hidden = !neuve; if (neuve) { gestes.firstElementChild.textContent = 'Placer sur la marche ' + r.value; } }
      if (neuve) {
        nom.textContent = '«\u00a0' + r.dataset.niNom + '\u00a0»';
        dit.textContent = r.dataset.niAide + ' Marche ' + r.value + ' sur 8' + (depart === '0' ? '.' : ', au lieu de ' + depart + '.');
      } else { nom.innerHTML = avant[0]; dit.textContent = avant[1]; }
    };
    place.addEventListener('change', montrer);
    place.addEventListener('reset', function () { setTimeout(montrer, 0); });
    montrer();
  }

  /* ---------- Ouvrir un passeport, au fil des lettres ---------- */
  var qui = page.querySelector('[data-ni-qui]');
  if (qui) {
    var champ = qui.querySelector('input[type="search"]'), liste = page.querySelector('[data-ni-gens]'), attente = null, numero = 0;
    var chercher = function () {
      clearTimeout(attente);
      var q = champ.value.trim(), moi = ++numero;
      fetch(qui.dataset.niQui + '?q=' + encodeURIComponent(q), { headers: { 'X-Appel': '1' }, credentials: 'same-origin' })
        .then(function (r) { if (!r.ok || r.redirected) { throw new Error(r.redirected ? 'session' : 'refus'); } return r.text(); })
        .then(function (html) {
          if (moi !== numero) { return; } // une lettre de plus a été tapée depuis
          dire('');
          liste.innerHTML = html;
          page.querySelector('[data-ni-annonce]').textContent = liste.querySelector('[data-ni-trouve]').textContent;
        }).catch(function (e) { if (moi === numero) { dire('Pas de réponse. ' + pourquoi(e)); } });
    };
    champ.addEventListener('input', function () { clearTimeout(attente); attente = setTimeout(chercher, 250); });
  }

  /* ---------- Faire répondre : le lien suit la séance choisie ---------- */
  var avec = page.querySelector('[data-ni-lien-avec]');
  if (avec) {
    var suivre = function () { var r = page.querySelector('[data-ni-avec]:checked'); if (r) { avec.href = r.dataset.niAvec; } };
    page.addEventListener('change', suivre);
    window.addEventListener('pageshow', suivre);
  }

  /* ---------- Préparer un questionnaire ----------
     « ateliers.js » redemande l'aperçu au serveur ; ici, on suit la question en
     cours, la seule dont les réglages sont dépliés. */
  var preparer = page.querySelector('[data-ni-preparer]');
  if (preparer) {
    page.classList.add('ni-preparer--suivi');
    preparer.addEventListener('focusin', function (ev) {
      var q = ev.target.closest('[data-ni-question]'), voir = preparer.elements.voir;
      if (!q || !voir || voir.value === q.dataset.niQuestion) { return; }
      preparer.querySelectorAll('.ni-question--ici').forEach(function (x) { x.classList.remove('ni-question--ici'); });
      q.classList.add('ni-question--ici');
      voir.value = q.dataset.niQuestion;
      voir.dispatchEvent(new Event('change', { bubbles: true }));
    });
    // Entrée dans une question ne doit pas enregistrer un questionnaire à moitié écrit.
    preparer.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter' && ev.target.matches('input:not([type="checkbox"],[type="radio"])')) { ev.preventDefault(); }
    });
    var tous = preparer.querySelector('[name="tous"]');
    preparer.querySelector('[data-ni-tous]').addEventListener('change', function (ev) {
      var coches = preparer.querySelectorAll('[name="atelier_id"]:checked');
      if (ev.target === tous && tous.checked) { coches.forEach(function (c) { c.checked = false; }); }
      else { tous.checked = !preparer.querySelector('[name="atelier_id"]:checked'); }
    });
  }

  /* ---------- Évaluer : l'appui se voit tout de suite, l'enregistrement suit,
     un par un et dans l'ordre, même si on appuie plus vite que le réseau. ---------- */
  var file = [], occupe = false, rates = [];

  function peindre(form, niveau) {
    form.querySelectorAll('[data-ni-niveau]').forEach(function (b) {
      var ici = b.dataset.niNiveau === niveau;
      b.setAttribute('aria-pressed', ici ? 'true' : 'false');
      b.value = ici ? 'efface' : b.dataset.niNiveau;
    });
  }
  function niveauDe(form) { var b = form.querySelector('[aria-pressed="true"]'); return b ? b.dataset.niNiveau : ''; }

  function noter(form, bouton) {
    var donnees = new FormData(form);
    donnees.set('etat', bouton.value);
    var avant = 'niSur' in form.dataset ? form.dataset.niSur : niveauDe(form);
    form.dataset.niSur = avant; // le dernier niveau vraiment enregistré
    var voulu = bouton.value === 'efface' ? '' : bouton.value;
    peindre(form, voulu);
    file.push({ form: form, donnees: donnees, voulu: voulu });
    avancer();
  }

  function garder(form) {
    file.push({ form: form, donnees: new FormData(form), phrase: true, texte: form.elements.contenu.value });
    avancer();
  }

  function avancer() {
    if (occupe || !file.length) { return; }
    occupe = true;
    var t = file.shift(), nom = t.form.dataset.niNom;
    function rate(e) {
      occupe = false;
      if (!t.phrase && !file.some(function (x) { return x.form === t.form; })) { peindre(t.form, t.form.dataset.niSur); }
      if (rates.indexOf(nom) < 0) { rates.push(nom); }
      dire('Pas enregistré : ' + rates.join(', ') + '. ' + e);
      avancer();
    }
    fetch(t.form.getAttribute('action'), { method: 'POST', body: t.donnees, headers: { 'X-Appel': '1' }, credentials: 'same-origin' })
      .then(function (r) {
        if (r.redirected || (r.headers.get('content-type') || '').indexOf('json') < 0) {
          throw new Error(r.redirected || r.status === 400 ? 'session' : 'refus');
        }
        return r.json();
      })
      .then(function (rep) {
        if (rep.erreur) { rate(rep.message); return; }
        occupe = false;
        rates = rates.filter(function (n) { return n !== nom; });
        dire(rates.length ? 'Pas enregistré : ' + rates.join(', ') + '. Réessayez.' : '');
        if (t.phrase) {
          t.form.closest('li').querySelector('[data-ni-phrases]').innerHTML = rep.phrases;
          // Une phrase commencée pendant l'envoi ne doit pas être effacée.
          if (t.form.elements.contenu.value === t.texte) {
            var pli = t.form.closest('details');
            t.form.reset(); lecture(t.form);
            pli.open = false; pli.querySelector('summary').focus({ preventScroll: true });
          }
          page.querySelector('[data-ni-reste]').textContent = rep.message;
        } else {
          t.form.dataset.niSur = t.voulu;
          // Tant qu'il reste des appuis en route, le compte reçu est déjà en retard.
          if (!file.length) {
            page.querySelector('[data-ni-bilan]').textContent = rep.bilan;
            page.querySelector('[data-ni-reste]').textContent = rep.reste;
            Object.keys(rep.comptes).forEach(function (id) {
              var c = page.querySelector('[data-ni-compte="' + id + '"]');
              if (c) { c.textContent = rep.comptes[id]; }
            });
          }
        }
        avancer();
      })
      .catch(function (e) { rate(pourquoi(e)); });
  }

  // Sur « window » : avant le script commun, qui désactive le bouton cliqué.
  window.addEventListener('submit', function (ev) {
    var form = ev.target;
    if (form.matches('[data-ni-niveaux]') && ev.submitter) { ev.preventDefault(); ev.stopImmediatePropagation(); noter(form, ev.submitter); }
    else if (form.matches('[data-ni-phrase]')) { ev.preventDefault(); ev.stopImmediatePropagation(); garder(form); }
    else if (form === qui) { ev.preventDefault(); ev.stopImmediatePropagation(); chercher(); }
  }, true);

  window.addEventListener('beforeunload', function (ev) {
    var ecrit = Array.prototype.some.call(page.querySelectorAll('[data-ni-phrase] textarea'), function (t) { return t.value.trim(); });
    if (occupe || file.length || ecrit) { ev.preventDefault(); }
  });
})();
