// Diff-Seiten: Dateien des Diffs und ihre Liste – markieren beim Scrollen, Tasten j/k (Datei), i (inline), m
// (Markdown-Vorschau/Quelltext), z (alle zu/auf), c (Commits), Inline-Tabellen aus den Tabellen nebeneinander bauen,
// Filter der Liste (abgehakt, Endungen), Links der Markdown-Vorschau (im Diff: hinspringen, sonst Popup),
// Einrichtung je Datei (jedeDatei). Braucht von App: el, waggon, zeichnen, popup, schliessen (später geladen).
// Stellt bereit: dateien, dateiLinks, kopfhoeheSetzen, jedeDatei, dateiEinrichten, dateienNeu, dateiFesthalten,
// dateienFiltern, dateiBegonnen, naechsteOffene, mdQuelltext.
(() => {
  // die Dateien des Diffs (<details class="datei">) und ihre Links in der Liste links. Andere Skripte halten dieselben
  // Arrays: ein neuer Diff ersetzt nur ihren Inhalt (dateienNeu)
  const dateien = [...document.querySelectorAll('main .datei')],
    dateiLinks = [...document.querySelectorAll('#liste a')],
    kopf = document.getElementById('kopf');
  // ---- Einrichtung je Datei: was jede Datei braucht (Inline-Tabelle, Knöpfe der Lücken, Haken …), an einem Haken.
  // Eine neue oder neu gefüllte Datei (nachgeladen, getauscht) läuft ihn wieder durch; jede Einrichtung verträgt das.
  const einrichtungen = [];
  /** f(d) für jede Datei: gleich für die vorhandenen, später für jede neue bzw. neu gefüllte (dateiEinrichten) */
  function jedeDatei(f) {
    einrichtungen.push(f);
    dateien.forEach(d => f(d));
  }
  /** Datei d einrichten wie beim Laden der Seite (Filter und Boxen danach: dateienFiltern, App.zeichnen) */
  function dateiEinrichten(d) {
    einrichtungen.forEach(f => f(d));
  }
  function kopfHoehe() {
    return kopf.offsetHeight - (parseFloat(getComputedStyle(kopf).getPropertyValue('--himmel')) || 0);
  } // ohne den weggerutschten Himmel
  function kopfhoeheSetzen() {
    document.documentElement.style.setProperty('--kopfh', kopfHoehe() + 'px');
  }
  kopfhoeheSetzen();
  addEventListener('resize', kopfhoeheSetzen);
  document.getElementById('commits').addEventListener('toggle', kopfhoeheSetzen);
  function aktuelleDatei() {
    const g = kopf.getBoundingClientRect().bottom + 20;
    let k = 0;
    dateien.forEach((d, j) => {
      if (!d.closest('#popup') && !d.classList.contains('ausgefiltert') && d.getBoundingClientRect().top <= g) k = j;
    });
    return k;
  }
  let festeDatei = null;
  ['wheel', 'touchmove', 'keydown', 'mousedown'].forEach(t =>
    addEventListener(
      t,
      () => {
        festeDatei = null;
      },
      {passive: true, capture: true}
    )
  );
  const himmel = parseFloat(getComputedStyle(kopf).getPropertyValue('--himmel')) || 0;
  let markiert = null,
    zuSehen = null;
  const leiste = document.querySelector('.seite');
  function listeMarkieren() {
    // ganz oben steht der Himmel des Bahnhofs noch über dem Kopf: die Seitenleiste ist um ihn kürzer. Nur an der
    // Leiste setzen und nur bei Änderung: an <html> berechnet jede Änderung den Stil aller Elemente neu (großer
    // Diff: ~180 000, 15 ms je Scroll-Ereignis, ruckelt beim Wegrutschen des Himmels)
    const s = Math.max(0, himmel - scrollY);
    if (leiste && s !== zuSehen) leiste.style.setProperty('--himmel-zu-sehen', (zuSehen = s) + 'px');
    const k = festeDatei != null && dateien[festeDatei] ? festeDatei : aktuelleDatei();
    if (k === markiert) return; // Liste nur nachziehen, wenn die Datei wechselt: selbst gescrollt bleibt sie stehen
    markiert = k;
    dateiLinks.forEach((a, j) => a.classList.toggle('akt', j === k));
    const a = dateiLinks[k],
      nav = a && a.closest('nav');
    if (nav) {
      const r = a.getBoundingClientRect(),
        p = nav.getBoundingClientRect(),
        h = nav.querySelector('h2'),
        oben = p.top + (h ? h.offsetHeight : 0);
      if (r.top < oben) nav.scrollTop -= oben - r.top + 4;
      else if (r.bottom > p.bottom) nav.scrollTop += r.bottom - p.bottom + 4;
    }
  } // nur die Liste scrollen, nie das Fenster (sonst Rückkopplung mit dem Scroll-Event)
  addEventListener('scroll', listeMarkieren, {passive: true});
  listeMarkieren();
  function zuDatei(k, richtung = 1) {
    if (!dateien.length) return;
    while (dateien[k] && dateien[k].classList.contains('ausgefiltert')) k += richtung; // ausgefilterte überspringen
    if (!dateien[k]) return;
    dateien[k].open = true;
    dateien[k].scrollIntoView({block: 'start'});
  }
  document.addEventListener('keydown', e => {
    if (e.ctrlKey || e.altKey || e.metaKey || /INPUT|TEXTAREA/.test(e.target.tagName)) return;
    const k = aktuelleDatei();
    if (e.key === 'j' || e.key === 'ArrowRight') {
      e.preventDefault();
      zuDatei(dateien[k] && dateien[k].getBoundingClientRect().top > kopfHoehe() + 30 ? k : k + 1);
    } else if (e.key === 'k' || e.key === 'ArrowLeft') {
      e.preventDefault();
      zuDatei(dateien[k] && dateiBegonnen(dateien[k]) ? k : k - 1, -1);
    } else if (e.key === 'i') {
      if (document.body.classList.toggle('inline')) dateien.forEach(dateiEinrichten); // baut die Inline-Tabellen
      try {
        localStorage.inline = document.body.classList.contains('inline') ? 1 : '';
      } catch (_) {}
      App.zeichnen?.(); // offene Eingabefelder wandern in die sichtbare Tabelle
    } else if (e.key === 'm') {
      mdUmschalten(); // Markdown-Vorschau ↔ Quelltext, für alle Markdown-Dateien
    } else if (e.key === 'z') {
      const zu = dateien.some(d => d.open);
      dateien.forEach(d => (d.open = !zu));
    } else if (e.key === 'c') {
      const c = document.getElementById('commits');
      c.open = !c.open;
    }
  });
  /** Inline-Tabelle aus der Tabelle nebeneinander bauen (spart die Hälfte der Seite) – nur, wenn inline gezeigt wird */
  function inlineBauen(d) {
    if (!document.body.classList.contains('inline')) return;
    const s = d.querySelector('table.sbs');
    if (!s || d.querySelector('table.inl')) return;
    const out = [],
      weg = [],
      dazu = [],
      leeren = () => {
        out.push(...weg, ...dazu);
        weg.length = dazu.length = 0;
      };
    const zeile = (a, b, h, cl, kl) =>
      '<tr' +
      (kl ? ' class="' + kl + '"' : '') +
      (a != null ? ' data-a="' + a + '"' : '') +
      (b != null ? ' data-b="' + b + '"' : '') +
      '><td class="n">' +
      (a == null ? '' : a) +
      '</td><td class="n">' +
      (b == null ? '' : b) +
      '</td><td class="c' +
      (cl ? ' ' + cl : '') +
      '">' +
      h +
      '</td></tr>';
    for (const r of s.rows) {
      const cl = r.classList;
      if (cl.contains('kr')) continue;
      if (cl.contains('hk')) {
        leeren();
        out.push('<tr class="hk"><td></td><td></td><td>' + r.lastElementChild.innerHTML + '</td></tr>');
        continue;
      }
      if (cl.contains('lu')) {
        leeren();
        const x = r.dataset;
        out.push(
          '<tr class="lu" data-von="' +
            x.von +
            '" data-bis="' +
            x.bis +
            '" data-d="' +
            x.d +
            '"><td class="n"></td><td colspan="2"></td></tr>'
        );
        continue;
      }
      const c = r.cells;
      if (c.length < 4) continue;
      const w = c[1].classList.contains('weg'),
        z = c[3].classList.contains('dazu');
      if (!w && !z && !c[1].classList.contains('nix')) {
        leeren();
        out.push(zeile(r.dataset.a, r.dataset.b, c[3].innerHTML, '', r.className));
        continue;
      }
      if (w) weg.push(zeile(r.dataset.a, null, c[1].innerHTML, 'weg'));
      if (z) dazu.push(zeile(null, r.dataset.b, c[3].innerHTML, 'dazu'));
    }
    leeren();
    const t = document.createElement('table');
    t.className = 'inl';
    t.innerHTML = '<colgroup><col class="cn"><col class="cn"><col></colgroup><tbody>' + out.join('') + '</tbody>';
    s.after(t);
  }
  try {
    // Ohne eigene Wahl (noch nie Taste i) gilt der Default aus der Einstellung (KONF „darstellung“, als body-Klasse
    // gerendert); wer einmal umgeschaltet hat ('1' = inline, "" = nebeneinander), gilt für diesen Browser.
    if (localStorage.inline !== undefined) document.body.classList.toggle('inline', !!localStorage.inline);
  } catch (_) {}
  jedeDatei(inlineBauen); // zuerst: die Einrichtungen danach sehen beide Tabellen

  // ---- Markdown-Vorschau (md_diff auf dem Server): je Markdown-Datei eine gerenderte Ansicht (.md-vorschau)
  // neben dem Quelltext-Diff; sichtbar ist je nach Klasse md-quelltext am <details> entweder Tabelle oder Vorschau
  // (CSS in review.css). Standard ist die Vorschau; die Wahl gilt für alle Markdown-Dateien der Seite und liegt in
  // localStorage.mdVorschau ('1' = Vorschau, '0' = Quelltext – wie localStorage.inline). Taste m und der Knopf
  // .md-umschalter im Kopf schalten um. Zu große Dateien (md-zu-gross) hat der Server auf Quelltext vorgewählt:
  // beim Einrichten wird ihnen die gemerkte Wahl nicht angetan, umgeschaltet wird ihnen nur von Hand.
  function mdVorschauAn() {
    try {
      return localStorage.mdVorschau !== '0';
    } catch (_) {
      return true;
    }
  }
  function mdKnopfSetzen(d) {
    const k = d.querySelector('.md-umschalter');
    if (k) k.textContent = d.classList.contains('md-quelltext') ? '📄 Vorschau' : '⌨ Quelltext';
  }
  function mdAnwenden(vorschau) {
    dateien.forEach(d => {
      if (d.classList.contains('md')) {
        d.classList.toggle('md-quelltext', !vorschau);
        mdKnopfSetzen(d);
      }
    });
  }
  /** Alle Markdown-Dateien umschalten (Taste m, Knopf .md-umschalter): Vorschau ↔ Quelltext, die Wahl merken */
  function mdUmschalten() {
    const vorschau = !mdVorschauAn();
    try {
      localStorage.mdVorschau = vorschau ? '1' : '0';
    } catch (_) {}
    mdAnwenden(vorschau);
  }
  jedeDatei(d => {
    // beim Laden und nach Tausch/Nachladen: die gemerkte Wahl anwenden – so bleibt sie auch beim Tausch erhalten
    if (d.classList.contains('md') && !d.querySelector('.md-zu-gross')) {
      d.classList.toggle('md-quelltext', !mdVorschauAn());
      mdKnopfSetzen(d);
    }
  });
  document.querySelector('main').addEventListener('click', e => {
    const k = e.target.closest('button.md-umschalter');
    if (k) {
      e.preventDefault(); // sonst klappt der <details> im Kopf mit zu/auf
      mdUmschalten();
    }
  });
  // ---- Links in der Markdown-Vorschau: relativ zum Ordner der verlinkten Datei aufgelöst („../" etc.). Liegt die
  // Datei im Diff, springt die Seite hin; sonst öffnet das Popup (diff.js) die ganze Datei aus dem Head-Stand. Externe
  // Links (http…, mailto…), reine Anker (#…) und Klicks mit Modifier-Taste bleiben dem Browser überlassen.
  document.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest('.md-vorschau a[href]');
    if (!a) return;
    const href = a.getAttribute('href');
    if (!href || href.startsWith('#') || href.startsWith('//') || /^[a-z][a-z0-9+.-]*:/i.test(href)) return;
    const d = a.closest('.datei');
    if (!d) return;
    let pfad = href.split('#')[0].split('?')[0];
    try {
      pfad = decodeURIComponent(pfad); // markdown-it kodiert Leerzeichen und Umlaute (%20, %C3%BC), data-pfad nicht
    } catch (_) {}
    const teile = pfad.startsWith('/') ? [] : d.dataset.pfad.split('/').slice(0, -1),
      ziel = [];
    teile.concat(pfad.split('/')).forEach(t => (t === '..' ? ziel.pop() : (t && t !== '.' && ziel.push(t))));
    const z = ziel.join('/');
    if (!z) return;
    e.preventDefault();
    const k = dateien.findIndex(x => x.dataset.pfad === z);
    if (k >= 0) {
      App.schliessen?.(); // ein offenes Popup würde den Sprung verdecken
      zuDatei(k);
    } else App.popup(z, null, 'aus der Vorschau', null, null, true); // ganze Datei, ohne Zeilenwahl
  });

  // ---- Filter der Dateiliste: abgehakte Dateien und Endungen ausblenden (in der Liste und im Diff), je Waggon im
  // Browser gemerkt. Im Titel der Liste: Häkchen „abgehakte“ (oft gebraucht, daher außen) und das Klappmenü „Filter ▾“
  // mit je einem Häkchen pro Endung (an = gezeigt).
  const endung = d => {
    const n = d.dataset.pfad.split('/').pop(),
      i = n.lastIndexOf('.');
    return i > 0 ? n.slice(i).toLowerCase() : '(ohne)';
  };
  const FILTER = 'filter:dateien:' + App.waggon.id;
  function dateiFilter(neu) {
    try {
      if (neu) localStorage[FILTER] = JSON.stringify(neu);
      return JSON.parse(localStorage[FILTER] || '[]');
    } catch (_) {
      return neu || [];
    }
  }
  const liste = document.getElementById('liste'),
    titel = liste && liste.querySelector('h2'),
    menue = App.el('div', {class: 'dfilter-menue', hidden: ''}),
    filterKnopf = App.el(
      'button',
      {
        class: 'dfilter',
        title: 'Dateien filtern: abgehakte, Endungen',
        onclick: e => {
          e.stopPropagation();
          menue.hidden = !menue.hidden;
          // fest unter dem Knopf (nicht in der scrollenden Liste), nach links aufgeklappt: bleibt über der Liste, nicht
          // über dem Diff mit seinen klebenden Köpfen
          const r = filterKnopf.getBoundingClientRect();
          menue.style.top = r.bottom + 4 + 'px';
          menue.style.left = Math.max(4, r.right - menue.offsetWidth) + 'px';
        }
      },
      'Filter ▾'
    );
  // einmal angelegt, danach nur Zustand und Zahl: neu gebaut ginge ein Klick verloren, der gerade läuft
  const abgehaktHaken = App.el('input', {type: 'checkbox', 'data-filter': 'abgehakt'}),
    abgehaktZahl = App.el('span', {class: 'sub'}),
    abgehaktHalter = App.el(
      'label',
      {class: 'dabgehakt', title: 'abgehakte Dateien zeigen (Haken weg: ausblenden)'},
      abgehaktHaken,
      ' abgehakte',
      abgehaktZahl
    );
  abgehaktHaken.addEventListener('change', () => {
    const aus = dateiFilter().filter(x => x !== 'abgehakt'),
      an = abgehaktHaken.checked;
    dateiFilter(an ? aus : [...aus, 'abgehakt']);
    dateien.forEach(d => d.classList.contains('abgehakt') && (d.open = an)); // eingeblendet: auf, ausgeblendet: zu
    dateienFiltern();
  });
  if (titel) titel.append(abgehaktHalter, filterKnopf, menue);
  document.addEventListener('click', e => {
    if (!menue.hidden && !e.composedPath().includes(menue)) menue.hidden = true; // Häkchen baut das Menü neu: Pfad statt contains
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') menue.hidden = true;
  });
  function filterZeile(schluessel, text, anzahl, aus) {
    const c = App.el('input', {type: 'checkbox', 'data-filter': schluessel});
    c.checked = !aus.includes(schluessel);
    c.addEventListener('change', () => {
      dateiFilter(c.checked ? aus.filter(x => x !== schluessel) : [...aus, schluessel]);
      dateienFiltern();
    });
    return App.el('label', {}, c, ' ' + text, App.el('span', {class: 'sub'}, ' ' + anzahl));
  }
  /** Filter auf Liste und Diff anwenden. zeigen: diese Datei trotz Filter zeigen, bis zum nächsten Filtern (aufdecken) */
  function dateienFiltern(zeigen) {
    if (!titel) return;
    const aus = dateiFilter(),
      zahl = {};
    let gezeigt = 0;
    dateien.forEach((d, i) => {
      const e = endung(d),
        weg =
          d !== zeigen && (aus.includes(e) || (aus.includes('abgehakt') && d.classList.contains('abgehakt')));
      zahl[e] = (zahl[e] || 0) + 1;
      d.classList.toggle('ausgefiltert', weg);
      dateiLinks[i]?.classList.toggle('ausgefiltert', weg);
      if (!weg) gezeigt++;
    });
    // Ordner-Zeilen der Liste ohne gezeigte Datei darunter ausblenden
    let ordner = null;
    [...liste.children].forEach(c => {
      if (c.tagName === 'DIV') {
        ordner = c;
        c.classList.add('ausgefiltert');
      } else if (c.tagName === 'A' && ordner && !c.classList.contains('ausgefiltert')) ordner.classList.remove('ausgefiltert');
    });
    titel.firstChild.textContent =
      'Dateien (' + (gezeigt < dateien.length ? gezeigt + '/' + dateien.length : dateien.length) + ')';
    const endAus = aus.filter(x => x !== 'abgehakt').length;
    filterKnopf.textContent = endAus ? 'Filter (' + endAus + ') ▾' : 'Filter ▾';
    filterKnopf.classList.toggle('an', endAus > 0);
    const abgehakt = dateien.filter(d => d.classList.contains('abgehakt')).length,
      endungen = Object.keys(zahl).sort((a, b) => zahl[b] - zahl[a] || a.localeCompare(b));
    abgehaktHaken.checked = !aus.includes('abgehakt');
    abgehaktZahl.textContent = ' ' + abgehakt;
    menue.replaceChildren(
      ...endungen.map(e => filterZeile(e, e, zahl[e], aus)),
      ...(endAus // (replaceChildren macht aus null den Text „null“)
        ? [App.el(
            'button',
            {
              onclick: () => {
                dateiFilter(aus.filter(x => x === 'abgehakt'));
                dateienFiltern();
              }
            },
            'alle Endungen zeigen'
          )]
        : [])
    );
    markiert = null;
    listeMarkieren();
  }
  dateienFiltern();

  /** Liest man in Datei d (ihr Anfang liegt über dem Kopf)? Dann springt die Seite nach dem Abhaken (diff.js), und k
   *  springt an ihren Anfang statt zur Datei davor. */
  function dateiBegonnen(d) {
    return d.getBoundingClientRect().top < kopfHoehe() - 5;
  }
  /** Neuer Diff im DOM (Dateien getauscht, dazu, weg): dateien und dateiLinks an Ort und Stelle neu füllen (dieselben
   *  Arrays, die andere Skripte halten), dann filtern. Einrichten und Boxen zeichnen macht, wer getauscht hat. */
  function dateienNeu() {
    dateien.splice(0, dateien.length, ...document.querySelectorAll('main .datei'));
    dateiLinks.splice(0, dateiLinks.length, ...document.querySelectorAll('#liste a'));
    festeDatei = null;
    dateienFiltern();
  }

  Object.assign(App, {dateien, dateiLinks, kopfhoeheSetzen, jedeDatei, dateiEinrichten, dateienNeu, dateiBegonnen});
  App.dateienFiltern = dateienFiltern; // nach dem Abhaken (diff.js), aufdecken (app.js)
  /** Datei i in der Liste markieren und festhalten, bis der Nutzer selbst scrollt (Sprung aus der Kommentarliste) */
  App.dateiFesthalten = i => {
    festeDatei = i;
    listeMarkieren();
  };
  /** Nach dem Abhaken von d: die nächste offene Datei (nicht ausgefiltert, nicht abgehakt) oben unter den Kopf wie
   *  mit j, sonst der Kopf der zugeklappten d – sonst stünde man irgendwo weiter unten (Issue #4). */
  App.naechsteOffene = d => {
    let k = dateien.indexOf(d) + 1;
    while (dateien[k] && /\b(ausgefiltert|abgehakt)\b/.test(dateien[k].className)) k++;
    if (dateien[k]) zuDatei(k);
    else if (!d.classList.contains('ausgefiltert')) d.scrollIntoView({block: 'start'});
  };
  /** Eine Markdown-Datei auf Quelltext stellen (Faden-Sprung: zeileZeigen in diff.js) – der Faden hängt am
   *  Quelltext, die Vorschau ist nur zum Lesen. Die gemerkte Wahl (localStorage) bleibt, was diese Datei angeht. */
  App.mdQuelltext = d => {
    if (d && d.classList.contains('md')) {
      d.classList.add('md-quelltext');
      mdKnopfSetzen(d);
    }
  };
})();
