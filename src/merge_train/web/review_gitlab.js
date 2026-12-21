// Diff-Seiten: GitLab-Teil des Reviews (GL3a aus review.js getrennt): Aktionen an GitLab-Diskussionen
// (GITLAB_AKTIONEN – führt ziel(k) in review.js aus), „Review abschließen“ mit Urteil (Split-Knopf), der
// Antwortentwurf-Marker einer Diskussion (antwortAuf) und der Auscheck-Hinweis für den MR-Quell-Branch
// (auscheckHinweis, den Knopf richtet bahnhof.js ein). Braucht von App: el, sofort, posten, komfortPopup,
// review, zeichnen, direkt (review.js); melden (app.js/toasts.js), zugHolen (bahnhof.js). Stellt bereit:
// GITLAB_AKTIONEN, abschliessenStand, antwortAuf, auscheckHinweis.
(() => {
  const {el, sofort, posten: post, komfortPopup, review, zeichnen, direkt} = App;
  // Aktionen an einer GitLab-Diskussion (k.ziel === 'gitlab'): Payload für /api/kommentar (kommentarAktion in
  // review.js sendet ihn). „antworten“ trägt das „sofort senden“ (Komfort) mit.
  const GITLAB_AKTIONEN = {
    antworten: (k, d) => ({aktion: 'antworten', diskussion: k.diskussion, text: d.text, sofort: sofort() ? 1 : ''}),
    erledigt: k => ({aktion: 'erledigen', diskussion: k.diskussion}),
    oeffnen: k => ({aktion: 'wiedereroeffnen', diskussion: k.diskussion}),
    abhaken: k => ({aktion: 'abhaken', diskussion: k.diskussion}), // lokal erledigt, GitLab bleibt offen
    aufhaken: k => ({aktion: 'aufhaken', diskussion: k.diskussion}),
    aendern: (_k, d) => ({aktion: 'aendern', id: d.nid, text: d.text}), // Antwort-Entwurf = Review-Kommentar
    loeschen: (_k, d) => ({aktion: 'loeschen', id: d.nid})
  };
  /** Antwortentwurf (Marker reply_to): auf welche GitLab-Diskussion er antwortet, mit ihrem ersten Beitrag. */
  function antwortAuf(did) {
    if (!did) return null;
    const d = review.diskussionen.find(x => String(x.diskussion) === String(did)),
      m = d && d.nachrichten[0];
    return el(
      'div',
      {class: 'sub antwortauf'},
      m
        ? '↩ Antwort auf ' + (m.wer || 'GitLab') + ': „' + (m.text.length > 120 ? m.text.slice(0, 120) + '…' : m.text) + '“'
        : '↩ Antwort auf eine Diskussion, die es nicht mehr gibt (↻ MR-Daten)'
    );
  }
  const abschliessenKnopf = document.getElementById('abschliessen');
  // Urteil des Reviews (Split-Knopf „▾“ rechts): kommentieren ist der Standard, genehmigen und ändern lassen gelten nur
  // für das nächste Abschließen (nicht gespeichert – ein versehentliches Genehmigen soll nicht hängen bleiben)
  const URTEILE = {
    kommentieren: ['Review abschließen → GitLab', 'Kommentieren', 'nur die Kommentare senden (Standard)'],
    genehmigen: ['Genehmigen → GitLab', 'Genehmigen', 'Kommentare senden und den MR genehmigen (Approve) – auch ohne Kommentar'],
    aendern: ['Ändern lassen → GitLab', 'Ändern lassen', 'Kommentare senden und Änderungen anfordern (Request changes)']
  };
  let urteil = 'kommentieren';
  function urteilSetzen(u) {
    urteil = u;
    abschliessenKnopf.textContent = URTEILE[u][0];
    abschliessenKnopf.parentNode.classList.toggle('u-aendern', u === 'aendern');
    abschliessenStand();
  }
  if (abschliessenKnopf) {
    const menue = el('div', {class: 'urteilmenue', hidden: true}),
      auf = el('button', {class: 'urteilauf', title: 'Urteil wählen: kommentieren, genehmigen, ändern lassen'}, '▾'),
      split = el('span', {class: 'split'});
    for (const [u, [, name, titel]] of Object.entries(URTEILE)) {
      const b = el('button', {title: titel}, name);
      b.dataset.u = u;
      b.addEventListener('click', () => {
        menue.hidden = true;
        urteilSetzen(u);
      });
      menue.append(b);
    }
    auf.addEventListener('click', e => {
      e.stopPropagation();
      menue.hidden = !menue.hidden;
      menue.querySelectorAll('button').forEach(b => b.classList.toggle('akt', b.dataset.u === urteil));
    });
    document.addEventListener('click', e => {
      if (!menue.hidden && !split.contains(e.target)) menue.hidden = true;
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') menue.hidden = true;
    });
    abschliessenKnopf.replaceWith(split);
    split.append(abschliessenKnopf, auf, menue);
    if (abschliessenKnopf.hidden) split.hidden = true;
  }
  /** „Review abschließen“ nur, wenn es lokale Entwürfe (staged) gibt – mit Urteil (genehmigen …) immer. */
  function abschliessenStand() {
    if (!abschliessenKnopf || abschliessenKnopf.dataset.laeuft) return;
    const inGitlab = direkt() ? review.in_gitlab || 0 : 0;
    abschliessenKnopf.disabled = !review.ausstehend && !inGitlab && urteil === 'kommentieren';
    abschliessenKnopf.title =
      urteil !== 'kommentieren'
        ? URTEILE[urteil][2] +
          (review.ausstehend ? ' (' + review.ausstehend + ' lokale Entwürfe' + (direkt() ? ', veröffentlicht)' : ' als Entwürfe)') : '')
        : review.ausstehend || inGitlab
        ? (review.ausstehend ? review.ausstehend + ' lokale Entwürfe ' : '') +
          (inGitlab ? (review.ausstehend ? 'und ' : '') + inGitlab + ' Entwürfe in GitLab ' : '') +
          (direkt()
            ? 'in GitLab veröffentlichen (eine Benachrichtigung)'
            : 'als Entwürfe („Review starten“) in den MR übertragen – veröffentlicht wird erst in GitLab')
        : 'keine lokalen Entwürfe – nichts zu übertragen';
  }
  if (abschliessenKnopf)
    // Veröffentlichungs-Entscheidung (Komfort): solange offen, kommt das Popup zuerst – der Versand wartet
    abschliessenKnopf.addEventListener('click', () => komfortPopup(() => {
      abschliessenKnopf.dataset.laeuft = 1;
      abschliessenKnopf.disabled = true;
      App.melden(
        urteil !== 'kommentieren'
          ? URTEILE[urteil][1] + ' in GitLab …'
          : direkt()
            ? 'veröffentlicht in GitLab …'
            : 'überträgt Entwürfe nach GitLab …'
      );
      post('/api/abschliessen', {direkt: direkt() ? 1 : '', urteil}).then(d => {
        delete abschliessenKnopf.dataset.laeuft;
        abschliessenKnopf.disabled = false;
        if (d.ok) urteilSetzen('kommentieren');
        else abschliessenStand();
        App.melden((d.text || '') + (d.web_url ? ' → in GitLab prüfen ↗' : ''));
        if (d.review) {
          Object.assign(review, d.review);
          zeichnen();
        }
        App.zugHolen();
      });
      }));
  // Quell-Branch des MR nicht ausgecheckt (api/stand, auscheck_hinweis): Hinweis „nur lesen“ unter den Commits, mit
  // Knopf „auschecken“ (data-g, bahnhof.js); weg, sobald er ausgecheckt ist
  function auscheckHinweis(h) {
    let e = document.getElementById('auscheck');
    if (!h) return e && e.remove();
    if (!e) {
      e = el('div', {id: 'auscheck', class: 'warn lokal'});
      document.getElementById('nachcommits').after(e);
    }
    if (e.dataset.text === h.text) return;
    e.dataset.text = h.text;
    e.replaceChildren(
      h.text + ' ',
      el('button', {'data-g': 'auschecken', 'data-meldung': 'checkt ' + h.branch + ' aus …',
        title: 'Nur bei sauberem Arbeitsverzeichnis; fehlt der Branch lokal, entsteht er aus origin'}, '⎇ ' + h.branch + ' auschecken')
    );
  }
  Object.assign(App, {
    GITLAB_AKTIONEN,
    abschliessenStand,
    antwortAuf,
    auscheckHinweis
  });
})();
