// Große Ansicht des Abstellgleises (docs/gueterbahnhof.md, 6c1): das Schild „Abstellgleis“ im Bahnhof (#schild) tauscht
// alles unter dem Kopf gegen #gleisansicht, Kopf und Zug bleiben. Je Repo ein Gleis mit seinen Wagen (abgestellte,
// neueste zuerst, dann die leeren; Gleise nebeneinander, die nur mit leeren Wagen unter „ohne Änderungen“), gezeichnet mit wagenZeichnen wie im Zug; Klick auf einen Wagen zeigt rechts seine
// Waggon-Details ohne Diff (api/wagendetails: Git-Zustand, Commits, offene Fäden mit Diff-Kontext). #abstellgleis in
// der Adresse hält die Ansicht über F5 (#abstellgleis:<Kennung> samt gewähltem Wagen); zurück mit „→ zum Bahnhof“,
// dem Schild oder Esc.
// Braucht von App: waggon, el, melden, serverWeg, gleis und bewegt (aus zug.js). Stellt bereit: gleisNeu, gleisWaehlen.
(() => {
  const {waggon, el} = App,
    G = App.gleis;
  if (!G) return;
  let offen = false,
    gewaehlt = null, // p des Wagens, dessen Details rechts stehen
    suche = '',
    ansicht = null; // #gleisansicht, solange offen
  const repoVon = w => w.repo || (w.projekt || String(w.p).split('@')[0]).split('/').pop();
  const zeit = iso => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString('de-DE', {dateStyle: 'short', timeStyle: 'short'});
  };

  // Schild im Bahnhof: ein Knopf über dem gezeichneten Wegweiser (anlageZeichnen)
  const szene = document.querySelector('.szene');
  const schild = szene && el('button', {id: 'schild', type: 'button', title: 'Abstellgleis: große Ansicht', onclick: () => umschalten()});
  if (schild) szene.append(schild);
  // Wegweiser „Bahnhof“ rechts oben in der Abstellgleis-Welt (abstellweltZeichnen): führt zurück
  const welt = document.getElementById('abstellwelt');
  if (welt) welt.append(el('button', {id: 'schild-zurueck', type: 'button', title: 'zurück zum Bahnhof (Esc)', onclick: () => umschalten(false)}));

  /** Schwenk (6c): der Kopf bleibt stehen (eigene Ebene „kopf“), alles darunter fährt in ~1 s seitlich hinaus und die
   *  andere Ansicht herein, zum Abstellgleis nach rechts, zurück nach links. Im Kopf fährt der Bahnhof (Halle, Band,
   *  Zug, Stellwerk) ganz hinaus und die Abstellgleis-Welt herein, das Hintergrundbild langsamer (--szb, --schwenk,
   *  review.css). Ohne View Transitions oder bei weniger Bewegung (Klasse html.ruhig) schaltet es sofort um. */
  function umschalten(auf = !offen) {
    if (auf === offen) return;
    const html = document.documentElement;
    if (!document.startViewTransition || !App.bewegt()) return wechseln(auf); // ruhig: ohne Schwenk sofort umschalten
    html.classList.add('schwenkt');
    html.classList.toggle('zurueck', !auf);
    const t = document.startViewTransition(() => wechseln(auf));
    t.finished.finally(() => html.classList.remove('schwenkt', 'zurueck'));
  }
  function wechseln(auf) {
    offen = auf;
    document.body.classList.toggle('gleis-auf', offen);
    if (schild) {
      schild.classList.toggle('auf', offen);
      schild.title = offen ? 'zurück zum Bahnhof (Esc)' : 'Abstellgleis: große Ansicht';
    }
    if (!offen) {
      if (ansicht) ansicht.remove();
      ansicht = null;
      gewaehlt = null;
    }
    adresse();
    if (!offen) return;
    if (!ansicht) bauen();
    zeichnen();
    scrollTo(0, 0);
  }
  addEventListener(
    'keydown',
    e => {
      if (e.key !== 'Escape' || !offen || document.getElementById('wagenkarte')) return;
      if (e.target.closest && e.target.closest('input, textarea, select, dialog')) return;
      umschalten(false);
    },
    true
  );

  /** Adresse: #abstellgleis (offen), dazu :<Kennung> des gewählten Wagens. */
  function adresse() {
    const h = offen ? '#abstellgleis' + (gewaehlt ? ':' + encodeURIComponent(gewaehlt) : '') : '';
    try {
      history.replaceState(history.state, '', location.pathname + location.search + h);
    } catch (_) {}
  }
  function bauen() {
    const feld = el('input', {type: 'search', placeholder: 'Suchen: Name, Repo, Branch', 'aria-label': 'Wagen auf dem Abstellgleis suchen'});
    feld.value = suche;
    feld.addEventListener('input', () => {
      suche = feld.value;
      zeichnen();
    });
    ansicht = el(
      'section',
      {id: 'gleisansicht'},
      el(
        'div',
        {class: 'gkopf'},
        el('h2', {}, 'Abstellgleis'),
        el('span', {class: 'sub zahl'}),
        feld,
        el('button', {type: 'button', class: 'zurueck', title: 'zurück zum Bahnhof (Esc)', onclick: () => umschalten(false)}, '→ zum Bahnhof')
      ),
      el('div', {class: 'gteile'}, el('div', {class: 'gleise'}), el('aside', {class: 'gdetails'}))
    );
    const kopf = document.getElementById('kopf');
    if (kopf) kopf.after(ansicht);
    else document.body.prepend(ansicht);
  }

  /** Gleise neu zeichnen (nach jedem neuen Zug, der Suche, dem Ankuppeln). */
  function zeichnen() {
    if (!ansicht) return;
    const alle = G.wagen()
        .map((w, i) => [w, i])
        .filter(([w]) => G.imGleis(w)),
      q = suche.trim().toLowerCase(),
      treffer = alle.filter(([w]) => [w.name, w.repo, w.branch, w.p].some(t => String(t || '').toLowerCase().includes(q)));
    const n = alle.filter(([w]) => w.abgestellt).length;
    ansicht.querySelector('.zahl').textContent =
      `${n} abgestellt · ${alle.length - n} ohne Änderungen` + (q ? ` · ${treffer.length} passen` : '');
    const gleise = new Map();
    treffer.forEach(t => {
      const r = repoVon(t[0]);
      if (!gleise.has(r)) gleise.set(r, []);
      gleise.get(r).push(t);
    });
    const box = ansicht.querySelector('.gleise');
    box.replaceChildren(
      ...(gleise.size
        ? gruppen([...gleiseSortiert(gleise)])
        : [el('p', {class: 'leer'}, alle.length ? 'Kein Wagen passt.' : 'Das Abstellgleis ist leer.')])
    );
    G.hoererSetzen();
    if (gewaehlt && !alle.some(([w]) => w.p === gewaehlt)) {
      gewaehlt = null;
      ansicht.querySelector('.gdetails').replaceChildren();
      adresse();
    }
  }
  /** Zwei Gruppen von Gleisen, die nebeneinander umbrechen: erst die mit abgestellten Wagen, darunter unter „ohne
   *  Änderungen“ die Repos, deren Gleis nur leere Wagen trägt (bei vielen Projekten die meisten). */
  function gruppen(sortiert) {
    const gleisEl = ([repo, liste]) =>
        el('div', {class: 'gleis'}, el('h3', {}, repo, ' ', el('span', {class: 'sub'}, String(liste.length))), reihe(liste)),
      nurLeer = ([, liste]) => liste.every(([w]) => w.status === 'leer'),
      belegt = sortiert.filter(t => !nurLeer(t)),
      ohne = sortiert.filter(nurLeer);
    return [
      belegt.length ? el('div', {class: 'gruppe'}, ...belegt.map(gleisEl)) : null,
      ohne.length ? el('h3', {class: 'abschnitt'}, 'ohne Änderungen ', el('span', {class: 'sub'}, String(ohne.length))) : null,
      ohne.length ? el('div', {class: 'gruppe ohne'}, ...ohne.map(gleisEl)) : null
    ].filter(Boolean); // replaceChildren machte aus null den Text „null“
  }
  /** Gleise alphabetisch, je Gleis in der Reihenfolge der Leiste (gleisFolge: offene, fertige, leere). */
  function* gleiseSortiert(gleise) {
    for (const repo of [...gleise.keys()].sort((a, b) => a.localeCompare(b)))
      yield [
        repo,
        gleise.get(repo).sort((a, b) => G.gleisFolge(a[0], b[0]))
      ];
  }
  function reihe(liste) {
    const y = 14,
      ns = 'http://www.w3.org/2000/svg';
    return el(
      'div',
      {class: 'reihe'},
      ...liste.map(([w, i]) => {
        const svg = document.createElementNS(ns, 'svg'),
          breite = G.W + G.G + 6;
        svg.setAttribute('width', breite);
        svg.setAttribute('height', y + G.H + 14);
        svg.innerHTML =
          `<line x1="0" y1="${y + G.H + 10}" x2="${breite}" y2="${y + G.H + 10}" class="schiene"/>` +
          G.wagenZeichnen(w, i, 4, y, 'g');
        const g = svg.querySelector('.wg');
        g.classList.toggle('gewaehlt', w.p === gewaehlt);
        g.addEventListener('click', e => G.wagenKlick(g, e));
        return svg;
      })
    );
  }

  /** Klick auf einen Wagen der Ansicht: auswählen und seine Details holen. */
  function waehlen(w) {
    gewaehlt = w.p;
    adresse();
    ansicht.querySelectorAll('.wg').forEach(g => g.classList.toggle('gewaehlt', G.wagen()[+g.dataset.i]?.p === w.p));
    const box = ansicht.querySelector('.gdetails');
    box.replaceChildren(detailKopf(w), el('p', {class: 'sub'}, 'lädt …'));
    fetch('/api/wagendetails?p=' + encodeURIComponent(w.p) + '&k=' + encodeURIComponent(waggon.k || ''))
      .then(r => r.json())
      .then(d => {
        if (gewaehlt !== w.p || !ansicht) return;
        box.replaceChildren(
          ...[
            detailKopf(w),
            d.text ? el('p', {class: 'warn'}, d.text) : null,
            ...(d.ok === false ? [] : [gitTeil(w, d.git), commitTeil(d.commits || []), faedenTeil(d.faeden || [])])
          ].filter(Boolean) // replaceChildren machte aus null den Text „null“
        );
      })
      .catch(() => App.melden(App.serverWeg));
  }

  function detailKopf(w) {
    const leer = w.status === 'leer',
      frisch = () => G.wagen().find(x => x.p === w.p) || w, // nach einem neuen Zug sind die Wagen neue Objekte
      g = () => ansicht.querySelector(`.wg[data-i="${G.wagen().indexOf(frisch())}"]`);
    return el(
      'div',
      {class: 'dkopf'},
      el('h3', {}, w.kern != null ? `${repoVon(w)} · ${w.kern}` : w.name || w.p),
      el('div', {class: 'sub'}, w.branch || w.p),
      el(
        'div',
        {class: 'knoepfe'},
        w.abgestellt && !leer
          ? el('button', {type: 'button', title: 'wieder in den Zug', onclick: () => G.ankuppeln(frisch())}, '⛓ ankuppeln')
          : null,
        !leer && w.datei ? el('a', {class: 'knopf', href: w.datei}, 'Seite öffnen') : null,
        w.projekt && w.quelle === 'lokal'
          ? el('button', {type: 'button', title: 'von/bis des Projekts (Waggon-Karte)', onclick: () => g() && G.karteOeffnen(frisch(), g())}, 'von/bis …')
          : null
      )
    );
  }

  function zeile(name, ...wert) {
    return wert.some(x => x != null && x !== '') ? [el('dt', {}, name), el('dd', {}, ...wert)] : [];
  }
  function gitTeil(w, git) {
    const ort =
        w.ort === 'ausgecheckt'
          ? 'ausgecheckt in ' + (w.ort_pfad || '?')
          : w.ort === 'lokal'
            ? 'lokal, nicht ausgecheckt'
            : w.ort === 'fern'
              ? 'nicht lokal, nur fern'
              : null,
      arbeit = w.ort === 'ausgecheckt' && (w.geaendert || w.neu) ? `${w.geaendert || 0} geändert, ${w.neu || 0} neu` : null,
      remote = w.remote_name
        ? /^https?:\/\//i.test(w.remote_url || '')
          ? el('a', {href: w.remote_url, target: '_blank', rel: 'noopener noreferrer'}, w.remote_name)
          : w.remote_name
        : null,
      stand = w.status === 'leer' ? 'ohne Änderungen' : w.abgegeben ? 'abgegeben' : null,
      abgestellt = w.abgestellt ? zeit(w.abgestellt) + (w.abgegeben ? ' (nach der Abfahrt)' : '') : null;
    const aenderung = el(
      'span',
      {},
      el('span', {class: 'p'}, '+' + (w.plus || 0)),
      ' ',
      el('span', {class: 'm'}, '−' + (w.minus || 0)),
      ` · ${w.dateien || 0} Datei(en) · ${w.commits || 0} Commit(s)`
    );
    const vh =
      git && git.voraus != null ? `${git.voraus} voraus, ${git.hinter} hinter ${git.ziel || 'dem Ziel'}` : null;
    return el(
      'section',
      {class: 'dteil'},
      el('h4', {}, 'Git-Zustand'),
      el(
        'dl',
        {},
        ...zeile('Ort', ort),
        ...zeile('Arbeitsstand', arbeit),
        ...zeile('Remote', remote),
        ...zeile('Klon', git && git.ordner),
        ...zeile('Ziel → Branch', git ? `${git.ziel || '?'} → ${w.branch || w.p}` : null),
        ...zeile('Stand', vh),
        ...zeile('Änderungen', w.status === 'leer' ? null : aenderung),
        ...zeile('Basis · Kopf', git ? `${git.basis} · ${git.kopf}` + (git.arbeitsstand ? ' + Arbeitsstand' : '') : null),
        ...zeile('Abgestellt', abgestellt),
        ...zeile('Zustand', stand)
      )
    );
  }

  function commitTeil(commits) {
    return el(
      'section',
      {class: 'dteil'},
      el('h4', {}, `Commits (${commits.length})`),
      commits.length
        ? el(
            'ol',
            {class: 'dcommits'},
            ...commits.map(c => el('li', {}, el('code', {}, c.sha), ' ', el('span', {class: 'sub'}, c.zeit), ' ', c.betreff))
          )
        : el('p', {class: 'sub'}, 'keine')
    );
  }

  const STATUS = {entwurf: 'Entwurf (nicht gesendet)', wartet: 'wartet auf den Agenten', antwort: 'Antwort da'};
  function faedenTeil(faeden) {
    return el(
      'section',
      {class: 'dteil'},
      el('h4', {}, `Offene Fäden (${faeden.length})`),
      ...(faeden.length ? faeden.map(faden) : [el('p', {class: 'sub'}, 'keine')])
    );
  }
  function faden(f) {
    const n = f.nachrichten || [],
      erste = n[0],
      letzte = n.length > 1 ? n[n.length - 1] : null,
      ort = f.path ? f.path + (f.b ? ':' + (f.ab && f.ab !== f.b ? `${f.ab}–${f.b}` : f.b) : '') : 'allgemein';
    const nachricht = m => el('div', {class: 'nachricht'}, el('b', {}, m.von === 'ich' ? 'ich' : m.von || f.an), ': ', m.text);
    return el(
      'div',
      {class: 'dfaden s-' + (f.stand || '')},
      el(
        'div',
        {class: 'fkopf'},
        el('code', {}, ort),
        ' ',
        el('span', {class: 'sub'}, (STATUS[f.status] || f.status) + (f.an ? ' · an ' + f.an : ''))
      ),
      erste ? nachricht(erste) : null,
      letzte ? el('div', {class: 'sub'}, `… ${n.length - 2 > 0 ? n.length - 2 + ' weitere, ' : ''}zuletzt:`) : null,
      letzte ? nachricht(letzte) : null,
      f.kontext && f.kontext.length ? kontext(f.kontext) : null,
      f.problem ? el('div', {class: 'warn'}, f.problem) : null,
      f.problem && f.damals ? el('div', {class: 'sub'}, 'damals: ', el('code', {}, f.damals)) : null
    );
  }
  function kontext(zeilen) {
    return el(
      'table',
      {class: 'dkontext'},
      el(
        'tbody',
        {},
        ...zeilen.map(([typ, a, b, text, amOrt]) =>
          typ === '…'
            ? el('tr', {class: 'luecke'}, el('td', {colspan: '4'}, '⋯'))
            : el(
                'tr',
                {class: (typ === '+' ? 'ins' : typ === '-' ? 'del' : '') + (amOrt ? ' ort' : '')},
                el('td', {class: 'n'}, a == null ? '' : String(a)),
                el('td', {class: 'n'}, b == null ? '' : String(b)),
                el('td', {class: 't'}, typ === ' ' ? '' : typ),
                el('td', {class: 'c'}, text)
              )
        )
      )
    );
  }

  App.gleisNeu = () => offen && zeichnen();
  App.gleisWaehlen = waehlen;
  const start = /^#abstellgleis(?::(.*))?$/.exec(location.hash);
  if (start) {
    wechseln(true); // nach F5 ohne Schwenk
    let p = null;
    try {
      p = start[1] ? decodeURIComponent(start[1]) : null;
    } catch (_) {}
    const w = p && G.wagen().find(x => x.p === p && G.imGleis(x));
    if (w) waehlen(w);
    else adresse();
  }
})();
