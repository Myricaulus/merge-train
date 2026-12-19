// Der Zug im Kopf: ein Waggon je Projekt/MR (Klick wechselt), „fertig ✓“ (lokale Waggons), weiter zum nächsten (n,
// Enter), Abfahrt mit Daumen-Regen, wenn der letzte fertig ist (der volle Zug fährt hinaus, die fertigen und abgegebenen
// Wagen stehen danach auf dem Abstellgleis, die leere Lok kommt von links). Lokale Waggons klappen mit „▸“ auf (Waggon-Karte):
// Projektinfos und von/bis des Projekts zur Auswahl (api/projekt). Füllung aus den abgehakten Dateien; ist erst ein
// Teil abgehakt, heißt der Knopf „abgeben“ (Teilstand <von>-wip, zählt wie fertig für die Abfahrt).
// Braucht von App: waggon, el, melden, lokSvg, anlageZeichnen, kopfhoeheSetzen (nur Diff-Seiten), review (nur
// Diff-Seiten), serverWeg, neuHolen, gleisNeu und gleisWaehlen (gleisansicht.js, optional). Stellt bereit: zugSetzen,
// wagenFuellen, gleis (Bausteine für die große Ansicht des Abstellgleises), zugLadeFehler und zugMarkieren
// (bahnhof.js), dazu bewegt und ruhigSetzen (die Klasse html.ruhig für CSS und Tafel).
// Kopfhörer auf dem Waggondach: wer an dem Waggon zuhört (api/zuhoerer, alle 5 s) und was er gerade tut.
// Neu angemeldet (Feld fassung, wagen_eintrag): nach einer neuen Nummer des Zugs wechselt die Seite zu einem offenen
// Wagen, der mit fassung neu dazukommt oder dessen fassung sich ändert (nachVorn); tippt die Person gerade, blinkt er nur.
// Abstellgleis: die Kupplung ⛓ hinter einem Wagen stellt ihn ab (api/abstellen), er fährt nach links weg; das Auge im
// Gebäude (#auge, mit Zahl) klappt die Leiste der abgestellten Wagen auf (neueste oben, Suche, Repo-Chips, je Wagen
// „ankuppeln“; gezeichnet mit wagenZeichnen wie im Zug). Ändert sich ein abgestellter von außen,
// kuppelt der Server ihn an (Feld angekuppelt) und er kommt von links wieder herein. In der Leiste stehen auch die
// Wagen der Projekte ohne Änderungen (status „leer“, blass, ohne ankuppeln, Klick öffnet die Karte) und nach der Abfahrt
// die abgegebenen (der Server stellt sie ab, Bildchen „abgegeben“).
// Lädt der Server den Zug im Hintergrund neu (Feld nachladen von /zug.js), kommt das nur beim Site-Reload vor
// (erster Aufruf im Tab zählt wie ein Reload): dann zeigt die Seite statt des alten Zugs ein Lade-Icon am Eingang –
// an der Schurre, wo der frische Zug anhält (QR2): Sprechblase mit Mini-Lok, deren Hintergrund sich tortenstück artig
// nach dem Bau-Fortschritt füllt (api/zug?fortschritt=1); Bahnhof, Schild und Band stehen dabei (die Kulisse wird
// gezeichnet wie beim Zug). Das Auge (#auge) liegt der Blase im Weg und den Waggons während der Einfahrt über die
// Namen: es bleibt verborgen, bis der frische Zug steht. Ist der frische Zug da, fährt er von links herein. Beim
// Waggon-Wechsel bleibt der Zug stehen: er trägt bis zum frischen Zug „wird aktualisiert“ und fährt zügig
// (höchstens ~700 ms) zum Ladepunkt, bis der neue aktive Waggon unter der Schurre steht (Nutzer-Entscheidung, QR1).
// Nicht erreichbar ist der Server:
// steht der alte Zug da. Fragt jemand einen Leitstand-Knopf, trägt jeder Waggon ein „wird aktualisiert“-Zeichen,
// bis der frische Zug zeichnet.
(() => {
  const {waggon, el} = App;
  let zugWagen = (window.MR_ZUG || {wagen: []}).wagen; // die Waggons des Zugs (/zug.js bzw. /api/zug)
  let vornWagen = null; // p des neu angemeldeten Wagens, der blinkt (nachVorn)
  let abfahrend = false; // der Zug fährt gerade hinaus (abfahrtFeiern)
  // Site-Reload oder Waggon-Wechsel (Nutzer-Entscheidung, QR1): Hereinfahren (Lade-Icon am Eingang, Zufahrt von
  // links) nur beim Site-Reload – der erste Aufruf in diesem Tab zählt wie ein Reload, auch die Navigation auf die
  // eigene Seite (Glossar „Site-Reload“). Beim Waggon-Wechsel bleibt der Zug stehen und fährt zügig zum Ladepunkt
  // (zugFahrtZumLadepunkt), bis der neue aktive Waggon unter der Schurre steht.
  const siteReload = (() => {
    try {
      const neu = !sessionStorage.zugDa,
        nav = performance.getEntriesByType('navigation')[0],
        gleicheSeite = sessionStorage.zugPfad === location.pathname + location.search;
      sessionStorage.zugDa = '1';
      return neu || gleicheSeite || (nav ? nav.type === 'reload' : false);
    } catch (_) {
      return true; // kein sessionStorage: sich wie ein Reload verhalten (wie bisher)
    }
  })();
  let zugLaedt = !!((window.MR_ZUG || {}).nachladen) && siteReload; // baut der Server neu (und es ist ein Site-Reload): Lade-Icon am Eingang statt des alten Zugs
  let ladepunkt = !!((window.MR_ZUG || {}).nachladen) && !siteReload; // Waggon-Wechsel: der Zug bleibt stehen, fährt zum Ladepunkt
  let ladepunktFahrt = null; // die Fahrt zum Ladepunkt läuft (zugSetzen zeichnet erst nach ihr neu)
  let verhuellt = false; // das Auge (#auge) verborgen: solange das Lade-Icon steht und der frische Zug hereinfährt
  let ladeTimer = null; // Takt der Fortschritts-Frage (fortschrittFragen)
  // Vor dem Wechsel war dieser Waggon aktiv (sessionStorage): pagehide deckt alle Sprünge ab (Waggon-Klick, „n“,
  // nachVorn, HUD). Auf der neuen Seite steht zuerst er unter der Schurre, dann fährt der Zug zu dem neuen.
  // Mitgemerkt werden außerdem der Pfad (war die alte Seite dieselbe? – Glossar „Site-Reload“) und der Scrollstand
  // des Zug-Kastens: der Seitensprung kommt von dort (zugZeichnen setzt box.scrollLeft auf den aktiven Waggon),
  // nicht von den Waggon-Positionen im SVG.
  addEventListener('pagehide', () => {
    try {
      if (waggon && waggon.projekt) sessionStorage.zugVorher = waggon.projekt;
      sessionStorage.zugPfad = location.pathname + location.search;
      const box = document.getElementById('zug');
      if (box) sessionStorage.zugScroll = String(box.scrollLeft);
    } catch (_) {}
  });
  // Weniger Bewegung (QR3): die Geräte-Einstellung (prefers-reduced-motion) oder die Tafel (localStorage.bewegung) –
  // dann fährt nichts herein und hinaus, der Daumen-Regen bleibt aus, Band und Schwenk ruhen. Kurze Signale
  // (Blinken neuer Kommentare) und die Torte des Lade-Icons bleiben: sie melden etwas, sie unterhalten nicht.
  const bewegt = () => {
    try {
      if (localStorage.bewegung === '1') return false;
    } catch (_) {}
    return !matchMedia('(prefers-reduced-motion: reduce)').matches;
  };
  // Eine Quelle für „ruhig“: die Klasse html.ruhig am <html>. Die CSS-Regeln gegen die Fahrten hängen an ihr
  // (basis.css, review.css), bewegt() und die Tafel lesen dieselben beiden Signale. Setzt wird sie beim Laden
  // (dieses Skript läuft im Kopf, vor dem ersten Malen), beim Umschalten in der Tafel (App.ruhigSetzen) und wenn
  // sich die Geräte-Einstellung ändert – so wirkt das Häkchen sofort, ohne Neuladen.
  const ruhigSetzen = () => {
    try {
      document.documentElement.classList.toggle('ruhig', !bewegt());
    } catch (_) {}
  };
  App.bewegt = bewegt;
  App.ruhigSetzen = ruhigSetzen;
  try {
    matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', ruhigSetzen);
  } catch (_) {}
  ruhigSetzen();
  let augeAuf = false; // Auge offen: die Leiste mit den abgestellten Wagen ist aufgeklappt
  let leiste = null; // die Leiste (#abstell) samt Suche und Repo-Chips, solange sie offen ist
  let leisteSuche = '',
    leisteRepo = ''; // Suchtext und gewählter Repo-Filter der Leiste
  const imGleis = w => w.abgestellt || w.status === 'leer'; // steht auf dem Abstellgleis statt im Zug
  /** Reihenfolge auf dem Abstellgleis (Leiste und große Ansicht): offene, dann fertige, dann leere; je Gruppe die
   * neueste Abstellzeit oben, sonst nach Repo und Branch. */
  const gleisRang = w => (w.status === 'leer' ? 2 : w.status === 'fertig' ? 1 : 0);
  const gleisFolge = (a, b) =>
    gleisRang(a) - gleisRang(b) ||
    String(b.abgestellt || '').localeCompare(String(a.abgestellt || '')) ||
    String(a.repo || '').localeCompare(String(b.repo || '')) ||
    String(a.branch || a.p).localeCompare(String(b.branch || b.p));
  const esc = t =>
    String(t == null ? '' : t).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'})[c]);
  // Kopfhörer: alle .hoerer[data-tut] (Waggons, HUD) wechselt ein Takt. hoert → meist 🎧, ab und zu Freizeit oder
  // Langeweile (auch mal zwei); arbeitet → wechselnde Arbeits-Emojis, die wackeln
  const LANGEWEILE = ['🥱', '😴', '🙄', '😑', '🫠', '🎮', '🎣', '☕', '🧶', '🎲', '🪀', '🏓', '🎸', '📺', '🍿', '🧩', '🎯',
      '🛹', '🪁', '🏖️', '🃏', '🎨'],
    ARBEIT = ['⚙️', '🔧', '🔨', '🛠️', '💻', '⌨️', '🧠', '📝', '🔩', '⛏️', '🧪', '🔍'],
    HOERER_TITEL = {
      hoert: wer => wer + ' hört nur hier zu und langweilt sich',
      arbeitet: wer => wer + ' ist grad beschäftigt'
    };
  const zufall = n => {
    n = Math.imul(n ^ (n >>> 15), 2246822519);
    n = Math.imul(n ^ (n >>> 13), 3266489917);
    return (n ^ (n >>> 16)) >>> 0;
  };
  function hoererZeichen(tut, versatz) {
    const t = Date.now() / 1000 + versatz;
    if (tut === 'arbeitet') return ARBEIT[zufall(Math.floor(t / 1.2)) % ARBEIT.length];
    const runde = Math.floor(t / 9);
    if (t % 9 > 2.7 || zufall(runde) % 2) return '🎧'; // etwa alle 18 s knapp 3 s lang etwas anderes
    const r = zufall(runde * 7 + 1);
    return LANGEWEILE[r % LANGEWEILE.length] + (r % 4 ? '' : LANGEWEILE[(r >>> 8) % LANGEWEILE.length]);
  }
  function hoererTakt() {
    document.querySelectorAll('.hoerer[data-tut]').forEach(e => {
      const z = hoererZeichen(e.dataset.tut, +e.dataset.versatz || 0);
      if (e.textContent !== z) e.textContent = z;
    });
  }
  setInterval(hoererTakt, 300);
  let hoererStand = {}; // Kennung → {wer, tut}
  const kennung = w => w.p; // Kennung des Waggons (repo@branch, <art>:… aus einem Plugin, MR ohne MR-Daten: host/gruppe/projekt/42)
  function hoererSetzen() {
    document.querySelectorAll('#zug .hoerer-g, #abstell .hoerer-g, #gleisansicht .hoerer-g').forEach(g => {
      const w = zugWagen[+g.dataset.i],
        z = w && hoererStand[kennung(w)],
        t = g.querySelector('.hoerer');
      if (z) t.dataset.tut = z.tut;
      else {
        delete t.dataset.tut;
        t.textContent = '';
      }
      g.querySelector('title').textContent = z ? HOERER_TITEL[z.tut](z.wer) : '';
      g.classList.toggle('arbeitet', !!z && z.tut === 'arbeitet');
    });
    hoererTakt();
  }
  function hoererHolen() {
    if (!zugWagen.length || document.hidden) return;
    fetch('/api/zuhoerer?ids=' + encodeURIComponent(zugWagen.map(kennung).join(',')))
      .then(r => r.json())
      .then(d => {
        hoererStand = d;
        hoererSetzen();
      })
      .catch(() => {});
  }
  setInterval(hoererHolen, 5000);
  setTimeout(hoererHolen, 200);
  function naechsterWagen(wagen = zugWagen) {
    const i = wagen.findIndex(w => w.p === waggon.projekt);
    const offen = wagen.filter(w => w.status === 'offen' && !w.abgegeben && !w.abgestellt && w.p !== waggon.projekt);
    return offen.find(w => wagen.indexOf(w) > i) || offen[0] || null;
  }
  const W = 170,
    H = 56,
    G = 14;
  // Bildchen der Wagen (14 × 14, Farben für hell und dunkel über die CSS-Variablen der Seite)
  const BILD = {
    feature: '<path d="M7 1 8.6 5.4 13 7 8.6 8.6 7 13 5.4 8.6 1 7 5.4 5.4z" fill="#d4a017"/>',
    bugfix:
      '<ellipse cx="7" cy="8.2" rx="3.2" ry="4" fill="#cf222e"/><circle cx="7" cy="3.6" r="1.8" fill="#6e1a1f"/>' +
      '<path d="M7 4.5v7.5M1.5 6l2.5 1.3M12.5 6 10 7.3M1.5 10.5l2.6-1.4M12.5 10.5 9.9 9.1M4.6 2 5.6 3.2M9.4 2 8.4 3.2" stroke="#6e1a1f" stroke-width="1" fill="none"/>',
    chore:
      '<path d="M9.6 1 11 1.6 8.6 7" stroke="#8a5a2b" stroke-width="1.4" fill="none"/><path d="M5.2 6.6 9 6.4l2.6 6.2H2.4z" fill="#e0a526"/>' +
      '<path d="M5.4 8.2l-.5 4M7 8.2v4.2M8.6 8.2l.5 4" stroke="#8a5a2b" stroke-width=".8"/>',
    hotfix:
      '<path d="M7 1c.4 2.2 3.8 3.6 3.8 7a3.8 3.8 0 0 1-7.6 0c0-1.5.7-2.4 1.5-3.2.1 1 .6 1.5 1.1 1.7C6 4.6 6.2 2.6 7 1z" fill="#e8590c"/>' +
      '<path d="M7 7.4c.9 1 1.6 1.7 1.6 2.7a1.6 1.6 0 0 1-3.2 0c0-.9.7-1.6 1.6-2.7z" fill="#ffd43b"/>',
    release:
      '<path d="M3 1.5v11" stroke="#656d76" stroke-width="1.4"/><path d="M3.7 2.2h7.6l-1.9 2.8 1.9 2.8H3.7z" fill="#1a7f37"/>',
    docs:
      '<path d="M3 1.5h5.6L11.5 4.4V12.5H3z" fill="#fff" stroke="#656d76" stroke-width="1.2" stroke-linejoin="round"/>' +
      '<path d="M5 6.2h4.5M5 8.2h4.5M5 10.2h3" stroke="#0969da" stroke-width="1"/>',
    ticket:
      '<path d="M2 4.5h10v1.7a1 1 0 0 0 0 1.9v1.7H2V8.1a1 1 0 0 0 0-1.9z" fill="currentColor" opacity=".3" stroke="currentColor" stroke-width="1.2"/>' +
      '<path d="M5.2 5.8v2.6" stroke="currentColor" stroke-width="1.2" stroke-dasharray="1 .8"/>',
    mr:
      '<circle cx="3.5" cy="3" r="1.7" fill="none" stroke="currentColor" stroke-width="1.3"/><circle cx="3.5" cy="11" r="1.7" fill="none" stroke="currentColor" stroke-width="1.3"/>' +
      '<circle cx="10.5" cy="11" r="1.7" fill="none" stroke="currentColor" stroke-width="1.3"/>' +
      '<path d="M3.5 4.7v4.6M10.5 9.3V5.5a2 2 0 0 0-2-2H7M8.4 1.8 6.8 3.5l1.6 1.7" fill="none" stroke="currentColor" stroke-width="1.3"/>',
    sprech:
      '<path d="M1.5 2.5h11v7h-5l-3 2.5v-2.5h-3z" fill="currentColor" opacity=".25" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/>',
    todo:
      '<rect x="2" y="2" width="10" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M4.5 5.2h5M4.5 7.2h5M4.5 9.2h3" stroke="currentColor" stroke-width="1.1"/>',
    fertig:
      '<circle cx="7" cy="7" r="6.5" fill="var(--p)"/><path d="M4 7.2l2.2 2.4L10 4.8" stroke="#fff" stroke-width="1.8" fill="none"/>',
    abgegeben:
      '<circle cx="7" cy="7" r="6.2" fill="none" stroke="var(--p)" stroke-width="1.5" stroke-dasharray="3 2"/><path d="M4 7.2l2.2 2.4L10 4.8" stroke="var(--p)" stroke-width="1.8" fill="none"/>',
    gitlab:
      '<path d="M7 12.5 1.6 8.2 2.6 4.6 4 8.2h6l1.4-3.6 1 3.6z" fill="#e24329"/><path d="M2.6 4.6 3.7 1.5 5 5.2M11.4 4.6 10.3 1.5 9 5.2" fill="#fc6d26" stroke="#fc6d26" stroke-width=".6"/>',
    github:
      '<circle cx="7" cy="7.6" r="5" fill="currentColor"/><path d="M2.6 5 2.4 1.6 5.3 3.2M11.4 5 11.6 1.6 8.7 3.2" fill="currentColor"/>' +
      '<circle cx="5.2" cy="7" r=".9" fill="var(--bg)"/><circle cx="8.8" cy="7" r=".9" fill="var(--bg)"/><path d="M6.3 8.8h1.4L7 9.6z" fill="var(--bg)"/>',
    gitea:
      '<path d="M1.5 4h8v4.5a3 3 0 0 1-3 3h-2a3 3 0 0 1-3-3z" fill="#609926"/><path d="M9.5 5h1.6a1.6 1.6 0 0 1 0 3.2H9.2" fill="none" stroke="#609926" stroke-width="1.3"/>' +
      '<path d="M4 1.2c-.6.8.6 1.2 0 2M6.5 1.2c-.6.8.6 1.2 0 2" stroke="var(--muted)" stroke-width=".9" fill="none"/>',
    fremd:
      '<path d="M3.8 11.5a2.7 2.7 0 0 1-.3-5.4 3.6 3.6 0 0 1 7 .6 2.4 2.4 0 0 1-.3 4.8z" fill="currentColor" opacity=".25" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/>',
    lokal:
      '<path d="M1.5 7 7 2l5.5 5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M3 6.6V12h8V6.6" fill="none" stroke="currentColor" stroke-width="1.4"/><rect x="5.7" y="8.4" width="2.6" height="3.6" fill="currentColor"/>',
    fehlt:
      '<path d="M7 1.2 13.2 12.2H.8z" fill="#e0a526" stroke="#8a5a2b" stroke-width="1" stroke-linejoin="round"/><path d="M7 5v3.6" stroke="#3b2a10" stroke-width="1.4"/><circle cx="7" cy="10.4" r=".8" fill="#3b2a10"/>'
  };
  const TK_SYSTEME = ['jira', 'gitlab', 'github', 'gitea', 'git-bug'],
    TK_ZUSTAENDE = ['offen', 'in_arbeit', 'review', 'zu'],
    TK_ZUSTAND_NAME = {offen: 'offen', in_arbeit: 'in Arbeit', review: 'in Review', zu: 'zu'};
  const ARTEN = ['feature', 'bugfix', 'chore', 'hotfix', 'release', 'docs'];
  /** Ein 14-px-Bildchen an (x, y) mit eigenem Tooltip; farbe: Wert für CSS color (Bildchen mit currentColor). */
  const bild = (name, x, y, tip, farbe) =>
    `<svg class="bild" x="${x}" y="${y}" width="14" height="14" viewBox="0 0 14 14"${farbe ? ` style="color:${farbe}"` : ''}>` +
    `<title>${esc(tip)}</title>${BILD[name]}</svg>`;
  /** Ein Wagen als SVG-Text mit linker Kante x und Oberkante y (i: Platz in zugWagen); gemeinsam für den Zug und die
   * Leiste am Auge (liste: statt der Kupplung ein ⛓ „ankuppeln“ an der Kupplungsstelle). Drei Zeilen: Art-Bildchen und
   * „repo · kern“; Bildchen der Zustände (Ticket, MR, 💬, todo, Stand) und ▸ für die Karte; Balken +n/−n. */
  function wagenZeichnen(w, i, x, y, liste) {
    const akt = w.p === waggon.projekt,
      vorn = w.p === vornWagen,
      f = w.status === 'fertig',
      mr = w.quelle && w.quelle !== 'lokal',
      fehlt = w.status === 'fehlt',
      leer = w.status === 'leer',
      branch = w.kern != null; // Plugin-Wagen haben kein kern: sie behalten ihren Titel
    const todos = w.todos || [],
      repo = (w.projekt || String(w.p).split('@')[0]).split('/').pop(),
      art = ARTEN.includes(w.art) ? w.art : null,
      id = `wc${typeof liste === 'string' ? liste : liste ? 'l' : 'z'}${i}`; // liste als Text: eigene ids (große Ansicht)
    // Zeile 1: Art-Bildchen (3 px Abstand zum Text), Text hart abgeschnitten (clipPath) bis zum rechten Rand
    const tx = x + (art ? 25 : 10),
      rechts = x + W - 8,
      text = branch ? `${repo} · ${w.kern}` : w.name || w.p;
    const zeile1 =
      (art ? bild(art, x + 8, y + 4, 'Art: ' + art) : '') +
      `<clipPath id="${id}"><rect x="${tx}" y="${y}" width="${Math.max(0, rechts - tx)}" height="20"/></clipPath>` +
      `<text x="${tx}" y="${y + 15}" font-weight="600" clip-path="url(#${id})">${esc(text)}</text>`;
    // Zeile 2: Bildchen zu je 14 px, Zahlen daneben; ganz rechts ▸ (Karte)
    const cy = y + 22;
    let cx = x + 8,
      z2 = '';
    // Beginn einer Gruppe um ein Bildchen: mit Klick-Link, wenn der Wagen unter feld eine http(s)-Adresse hat (wagenKlick)
    const link = (url, feld) => `<g${/^https?:\/\//i.test(url || '') ? ` class="link" data-feld="${feld}"` : ''}>`;
    const ic = (name, tip, farbe) => {
      z2 += bild(name, cx, cy, tip, farbe);
      cx += 18;
    };
    const zahl = (n, farbe, tip) => {
      z2 += `<text x="${cx - 3}" y="${cy + 11}" class="n" style="fill:${farbe}"><title>${esc(tip)}</title>${n}</text>`;
      cx += String(n).length * 7 + 4;
    };
    if (branch) {
      // Remote-Bildchen: wo der Branch liegt (Tooltip host/owner/repo), Klick öffnet remote_url (wagenKlick)
      // MR-Wagen ohne Klon und ohne gitlab_host: Fuchs ohne Link statt Haus
      const mrOhne = !w.remote_art && w.quelle === 'gitlab',
        ra = mrOhne ? 'gitlab' : w.remote_art in BILD ? w.remote_art : w.remote_art ? 'fremd' : 'lokal';
      // Ort des Branches (ort, ort_pfad, geaendert, neu): ausgecheckt = grüner Hintergrund (orange Punkt bei Arbeitsstand),
      // lokal = nichts, fern = blass. Ohne ort (Plugin-Wagen) nichts davon.
      const ort = w.ort,
        offen = (w.geaendert || 0) + (w.neu || 0),
        ortTip =
          ort === 'ausgecheckt'
            ? `ausgecheckt in ${w.ort_pfad}` + (offen ? `, ${w.geaendert} geändert, ${w.neu} neu` : '')
            : ort === 'lokal'
              ? 'lokal, nicht ausgecheckt'
              : ort === 'fern'
                ? 'nicht lokal, nur in GitLab'
                : '',
        remoteTip = mrOhne ? 'GitLab-MR, Host unbekannt' : w.remote_name ? 'Remote: ' + w.remote_name : 'kein Remote (nur lokal)';
      z2 += link(w.remote_url, 'remote_url');
      if (ort === 'ausgecheckt') z2 += `<rect x="${cx - 1}" y="${cy - 1}" width="16" height="16" rx="3" class="ort-aus"/>`;
      if (ort === 'fern') z2 += '<g class="ort-fern">';
      ic(ra, [ortTip, remoteTip].filter(Boolean).join('\n'), ra === 'github' || ra === 'fremd' || ra === 'lokal' ? 'var(--muted)' : null);
      if (ort === 'fern') z2 += '</g>';
      if (ort === 'ausgecheckt' && offen) z2 += `<circle cx="${cx - 4}" cy="${cy + 1}" r="3" class="ort-punkt"><title>${offen} Datei(en) im Arbeitsstand</title></circle>`;
      z2 += '</g>';
    }
    const c0 = cx; // ab hier die Bildchen des Zustands; ohne sie steht in Zeile 2 Text
    if (w.ticket) {
      // Rahmen nach System, Hintergrund nach Zustand (Klassen sys-…/zu-…, Farben in basis.css); Klick: ticket_url
      const sys = TK_SYSTEME.includes(w.ticket_system) ? w.ticket_system : 'unbekannt',
        zu = TK_ZUSTAENDE.includes(w.ticket_zustand) ? w.ticket_zustand : 'unbekannt',
        tip = [w.ticket, w.ticket_system, w.ticket_zustand && TK_ZUSTAND_NAME[zu], w.ticket_titel].filter(Boolean).join(' · ');
      z2 += link(w.ticket_url, 'ticket_url');
      z2 += `<rect x="${cx - 1}" y="${cy - 1}" width="16" height="16" rx="3" class="tkrahmen sys-${sys} zu-${zu}"/>`;
      ic('ticket', tip, 'var(--muted)');
      z2 += '</g>';
    }
    if (mr) ic('mr', (w.quelle === 'github' ? 'PR' : 'MR') + ': ' + (w.name || w.p), 'var(--tt)');
    if (w.gs) {
      const neu = w.gs_neu || 0;
      ic('sprech', `${w.gs} Diskussion(en)` + (neu ? `, ${neu} neu` : ''), 'var(--tn)');
      if (neu) z2 += `<circle cx="${cx - 7}" cy="${cy + 1}" r="3" fill="var(--m)"><title>${neu} neu</title></circle>`; // Ecke des Bildchens, nicht über der Zahl
      zahl(w.gs, 'var(--tn)', 'Diskussionen');
    }
    if (todos.length) {
      ic('todo', `${todos.length} todo(s): ${todos.join(', ')}`, 'var(--tb)');
      zahl(todos.length, 'var(--tb)', 'todos');
    }
    if (f) ic('fertig', w.marke || 'fertig');
    else if (w.abgegeben) ic('abgegeben', 'abgegeben');
    else if (fehlt) ic('fehlt', 'fehlt: der Branch ist nicht mehr da');
    if (cx === c0 && (w.zeile2 != null || (!branch && w.marke))) {
      // Plugin-Wagen (Frachtbrief-Marke): Text statt Bildchen
      const t = [w.zeile2, w.marke].filter(Boolean).join(' · ');
      z2 += `<clipPath id="${id}t"><rect x="${c0}" y="${cy}" width="${W - 32 - (c0 - x)}" height="16"/></clipPath>` +
        `<text x="${c0 + 2}" y="${cy + 11}" class="klein" clip-path="url(#${id}t)">${esc(t)}</text>`;
    }
    const auf = mr
      ? ''
      : `<g class="auf"><title>Waggon-Karte öffnen</title><rect x="${x + W - 24}" y="${cy - 1}" width="18" height="16" rx="3"/>` +
        `<text x="${x + W - 15}" y="${cy + 11}" text-anchor="middle">▸</text></g>`;
    // Zeile 3: Balken mit +n links auf Grün, −n rechts auf Rot (jede Seite so breit, dass ihre Zahl passt)
    let balken = '';
    if (w.plus + w.minus > 0) {
      const bx = x + 8,
        by = y + 41,
        bw = W - 16,
        lp = `+${w.plus}`,
        lm = `−${w.minus}`,
        mp = lp.length * 6 + 6,
        mm = lm.length * 6 + 6,
        bp = Math.max(mp, Math.min(bw - mm, Math.round((bw * w.plus) / (w.plus + w.minus))));
      balken =
        `<rect x="${bx}" y="${by}" width="${bp}" height="11" rx="2" class="tp"/>` +
        `<rect x="${bx + bp}" y="${by}" width="${bw - bp}" height="11" rx="2" class="tm"/>` +
        `<text x="${bx + 3}" y="${by + 8.6}" class="bt">${lp}</text>` +
        `<text x="${bx + bw - 3}" y="${by + 8.6}" class="bt" text-anchor="end">${lm}</text>`;
    }
    const titel = esc(
      w.titel ||
        (w.branch || String(w.p).split('@').slice(1).join('@') || w.p) +
          `\nRepo: ${repo}\n+${w.plus} −${w.minus}, ${w.dateien} Datei(en), ${w.commits} Commit(s)` +
          (w.ticket ? '\nTicket: ' + w.ticket : '') +
          (todos.length ? '\ntodos: ' + todos.join(', ') : '')
    );
    const klassen =
      `wg ${akt ? 'akt' : ''} ${vorn ? 'vorn' : ''} ${f ? 'fertig' : ''} ${w.abgegeben ? 'abgegeben' : ''} ${mr ? 'mr' : ''} ` +
      `${fehlt ? 'fehlt' : ''} ${leer ? 'leerwagen' : ''}`;
    // Kupplung hinter dem Wagen (zur Lok hin): abstellen; in der Leiste am Auge steht an derselben Stelle „ankuppeln“
    const kx = x + W + G / 2,
      kupplung = leer
        ? ''
        : liste
        ? `<g class="ankuppeln"><title>wieder in den Zug</title><circle cx="${kx}" cy="${y + H - 8}" r="7"/>` +
          `<text x="${kx}" y="${y + H - 4}" text-anchor="middle">⛓</text></g>`
        : !w.fingerabdruck // ohne: keine Akte (etwa ein MR ohne MR-Daten, dessen Branch die Liste nicht nennt)
          ? ''
          : `<g class="kupplung"><title>abkuppeln: aufs Abstellgleis – der Wagen verschwindet, bis sich von außen etwas an ihm
ändert (Commits, MR, Diskussionen, Antwort des Agenten)</title><circle cx="${kx}" cy="${y + H - 8}" r="7"/>
   <text x="${kx}" y="${y + H - 4}" text-anchor="middle">⛓</text></g>`;
    const fa = w.fuellung && !f ? Math.min(1, w.fuellung.anteil) : 0, // Füllung aus den abgehakten Dateien
      fh = fa ? Math.max(2, Math.round((H - 3) * fa)) : 0,
      fuell = fh
        ? `<rect class="fuell" x="${x + 1.5}" y="${y + H - 1.5 - fh}" width="${W - 3}" height="${fh}" rx="3.5"/>`
        : '';
    return `<g class="${klassen}" data-i="${i}"><title>${titel}${
      fa ? esc(`\nabgehakt: ${w.fuellung.fertig} von ${w.fuellung.dateien} Dateien (${Math.round(fa * 100)} %)`) : ''
    }</title>
 <rect class="kasten" x="${x}" y="${y}" width="${W}" height="${H}" rx="5"/>${fuell}
 ${zeile1}${z2}${auf}${balken}
 <g class="hoerer-g" data-i="${i}"><title></title><text class="hoerer" data-versatz="${(i * 3.7) % 9}"
   x="${x + W - 16}" y="${y - 5}" text-anchor="middle"></text></g>
 <circle cx="${x + 24}" cy="${y + H + 4}" r="6" class="rad"/>
 <circle cx="${x + W - 24}" cy="${y + H + 4}" r="6" class="rad"/>
 <line x1="${x + W}" y1="${y + H - 8}" x2="${x + W + G}" y2="${y + H - 8}" class="rad"
   stroke="currentColor" stroke-width="2"/>${kupplung}</g>`;
  }
  /** Klick auf einen gezeichneten Wagen (Zug und Leiste). */
  function wagenKlick(g, e) {
    const w = zugWagen[+g.dataset.i];
    if (!w) return;
    const rl = e.target.closest('.link');
    if (rl) {
      const url = w[rl.dataset.feld] || '';
      if (/^https?:\/\//i.test(url)) window.open(url, '_blank', 'noopener,noreferrer');
      return;
    }
    if (e.target.closest('.kupplung')) return abstellen(w, g);
    if (e.target.closest('.ankuppeln')) return ankuppeln(w);
    if (e.target.closest('.auf')) return w.projekt ? karteOeffnen(w, g) : undefined; // Karte: von/bis des Projekt-Ordners
    if (g.closest('#gleisansicht')) return App.gleisWaehlen(w); // große Ansicht: Details statt Seitenwechsel
    if (w.status === 'fehlt' || w.status === 'leer') return w.projekt ? karteOeffnen(w, g) : undefined;
    if (w.p !== waggon.projekt && (w.status === 'offen' || (w.quelle && w.quelle !== 'lokal')))
      location.href = w.datei;
  }
  function zugZeichnen() {
    const box = document.getElementById('zug');
    if (!box || abfahrend || zugLaedt) return; // während der Ausfahrt nicht neu zeichnen (der Zug stünde wieder in der
                                              // Mitte); solange der frische Zug nachlädt, steht das Lade-Icon da
    box.innerHTML = '';
    augeSetzen();
    const zeigen = zugWagen.map((w, i) => [w, i]).filter(([w]) => !imGleis(w));
    if (!zugWagen.length) {
      App.anlageZeichnen();
      return;
    } // leer: altes Bild weg (sonst zeigen dessen Waggons ins Leere)
    const y = 22,
      LW = 200,
      yr = y + H + 10,
      ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg'),
      breite = 4 + zeigen.length * (W + G) + LW + 6;
    svg.setAttribute('width', breite);
    svg.setAttribute('height', yr + 4);
    let s = `<line x1="0" y1="${yr}" x2="${breite}" y2="${yr}" class="schiene"/>`;
    zeigen.forEach(([w, i], platz) => {
      s += wagenZeichnen(w, i, 4 + platz * (W + G), y, false);
    });
    s += `<g transform="translate(${4 + zeigen.length * (W + G)},${yr - 70})">${App.lokSvg()}</g>`;
    svg.innerHTML = s;
    box.appendChild(svg);
    hoererSetzen();
    svg.querySelectorAll('.wg').forEach(g => g.addEventListener('click', e => wagenKlick(g, e))); // MRs auch nach dem Abschließen anklickbar
    const cx = App.anlageZeichnen(),
      a = svg.querySelector('.akt') || [...svg.querySelectorAll('.wg')].pop();
    if (cx != null) {
      svg.style.marginLeft = cx + 'px';
      svg.style.marginRight = box.clientWidth - cx + 'px';
    }
    if (a) {
      const x = +a.querySelector('.kasten').getAttribute('x');
      box.scrollLeft = Math.max(0, x + W / 2 - (cx != null ? 0 : box.clientWidth / 2));
    }
    ankunft(svg);
  }
  // Abstellgleis
  function augeSetzen() {
    const n = zugWagen.filter(w => w.abgestellt).length,
      leere = zugWagen.filter(w => w.status === 'leer').length;
    if (!n && !leere) augeAuf = false;
    let auge = document.getElementById('auge');
    if (!auge) {
      const ort = document.querySelector('.szene');
      if (!ort) return;
      auge = el('button', {id: 'auge', type: 'button'});
      auge.addEventListener('click', () => {
        augeAuf = !augeAuf;
        augeSetzen();
      });
      ort.append(auge);
    }
    auge.hidden = (!n && !leere) || verhuellt; // verhuellt: das Icon steht (QR2) – das Auge läge der Blase bzw. den
                                               // Waggons über die Namen
    auge.classList.toggle('auf', augeAuf);
    auge.textContent = (augeAuf ? '👁' : '◉') + ' ' + n;
    auge.title =
      `${n} Wagen auf dem Abstellgleis` + (leere ? `, dazu ${leere} Projekt(e) ohne Änderungen` : '') +
      ` – ${augeAuf ? 'Liste zuklappen' : 'Liste aufklappen'}`;
    leisteSetzen();
    App.gleisNeu?.(); // große Ansicht (gleisansicht.js), wenn offen
  }
  /** Leiste am Auge: auf- und zuklappen; der Rumpf (Suchfeld) bleibt beim Neufüllen stehen, damit das Tippen nicht abreißt. */
  function leisteSetzen() {
    if (!augeAuf) {
      if (leiste) leiste.remove();
      leiste = null;
      return;
    }
    if (!leiste) {
      const suche = el('input', {type: 'search', placeholder: 'Suchen: Name, Repo, Branch', 'aria-label': 'Abgestellte Wagen suchen'});
      suche.value = leisteSuche;
      suche.addEventListener('input', () => {
        leisteSuche = suche.value;
        leisteFuellen();
      });
      leiste = el('div', {id: 'abstell'}, suche, el('div', {class: 'chips'}), el('div', {class: 'wagen'}));
      (document.getElementById('kopf') || document.body).append(leiste);
    }
    leisteFuellen();
  }
  function repoWaehlen(r) {
    leisteRepo = r;
    leisteFuellen();
  }
  function leisteFuellen() {
    const alle = zugWagen.map((w, i) => [w, i]).filter(([w]) => imGleis(w)),
      repos = [...new Set(alle.map(([w]) => w.repo).filter(Boolean))].sort();
    if (!repos.includes(leisteRepo)) leisteRepo = '';
    const chips = leiste.querySelector('.chips');
    chips.hidden = repos.length < 2;
    chips.replaceChildren(
      ...['', ...repos].map(r =>
        el(
          'button',
          {type: 'button', class: r === leisteRepo ? 'an' : '', onclick: () => repoWaehlen(r)},
          r || 'alle'
        )
      )
    );
    const q = leisteSuche.trim().toLowerCase(),
      treffer = alle
        .filter(([w]) => !leisteRepo || w.repo === leisteRepo)
        .filter(([w]) => [w.name, w.repo, w.branch, w.p].some(t => String(t || '').toLowerCase().includes(q)))
        .sort((a, b) => gleisFolge(a[0], b[0])); // offene, fertige, leere
    const y = 14,
      box = leiste.querySelector('.wagen'),
      svgs = treffer.map(([w, i]) => {
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('width', W + 20); // Platz für das ⛓ an der Kupplungsstelle
        svg.setAttribute('height', y + H + 14);
        svg.innerHTML = wagenZeichnen(w, i, 4, y, true);
        svg.querySelector('.wg').addEventListener('click', e => wagenKlick(svg.querySelector('.wg'), e));
        return svg;
      });
    box.replaceChildren(...(svgs.length ? svgs : [el('p', {class: 'leer'}, 'Kein Wagen auf dem Abstellgleis passt.')]));
    hoererSetzen();
  }
  function abstellenSenden(w, ab) {
    return fetch('/api/abstellen', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({p: w.p, ab, fingerabdruck: w.fingerabdruck, k: waggon.k})
    })
      .then(r => r.json())
      .then(d => {
        App.melden(d.ok ? (w.name || w.projekt || w.p) + ': ' + d.text : d.text);
        return d.ok && d;
      })
      .catch(() => {
        App.melden(App.serverWeg);
        return false;
      });
  }
  /** Wagen abkuppeln: er fährt nach links weg (ins Gebäude), dann fehlt er im Zug. */
  function abstellen(w, g) {
    g.style.pointerEvents = 'none';
    const weg = bewegt()
      ? g.animate([{transform: 'none', opacity: 1}, {transform: 'translateX(-90px)', opacity: 0}], {
        duration: 450,
        easing: 'ease-in',
        fill: 'forwards'
      })
      : {finished: Promise.resolve()}; // ohne Bewegung: der Waggon fehlt erst beim Neuzeichnen
    Promise.all([abstellenSenden(w, true), weg.finished]).then(([ok]) => {
      if (ok) Object.assign(w, {abgestellt: ok.zeit, repo: ok.repo, branch: ok.branch});
      zugZeichnen();
    });
  }
  function ankuppeln(w) {
    abstellenSenden(w, false).then(ok => {
      if (!ok) return;
      w.abgestellt = false;
      w.angekuppelt = true;
      zugZeichnen();
    });
  }
  /** Wagen, die gerade (wieder) angekuppelt sind, kommen von links herein: von Hand (angekuppelt true) oder von selbst
   * (Zeit vom Server, je Ankunft einmal, auch über Tabs und Seiten hinweg; mit Meldung). */
  function ankunft(svg) {
    let gesehen = [];
    try {
      gesehen = JSON.parse(localStorage.ankunft || '[]');
    } catch (_) {}
    const neu = zugWagen.filter(
      w => w.angekuppelt && !w.abgestellt && (w.angekuppelt === true || !gesehen.includes(w.p + ' ' + w.angekuppelt))
    );
    const vonSelbst = neu.filter(w => w.angekuppelt !== true);
    if (vonSelbst.length) {
      App.melden?.('wieder im Zug, von außen geändert: ' + vonSelbst.map(w => w.name || w.projekt || w.p).join(', '));
      try {
        localStorage.ankunft = JSON.stringify(
          [...gesehen, ...vonSelbst.map(w => w.p + ' ' + w.angekuppelt)].slice(-50)
        );
      } catch (_) {}
    }
    neu.forEach(w => {
      w.angekuppelt = false;
      const g = svg.querySelector(`.wg[data-i="${zugWagen.indexOf(w)}"]`);
      if (g && bewegt())
        g.animate([{transform: 'translateX(-90px)', opacity: 0}, {transform: 'none', opacity: 1}], {
          duration: 600,
          easing: 'ease-out'
        });
    });
  }
  // ---- Zug nachlädt: Lade-Icon am Eingang, Ankunft von links, „wird aktualisiert“ an den Waggons
  // Die Seite hat schon einen Zug (/zug.js lieferte den zuletzt gebauten sofort) und der baut im Hintergrund neu
  // (nachladen). Bei einem Site-Reload steht, bis der frisch ist, ein Lade-Icon am Eingang: Sprechblase mit Mini-Lok,
  // deren Hintergrund sich als Torte nach dem Fortschritt des Server-Baus füllt (alle 300 s gefragt); ist der Zug
  // da (zugSetzen), fährt er von links herein. Beim Waggon-Wechsel bleibt der Zug stehen (alter Zug + Marke
  // „wird aktualisiert“) und fährt zum Ladepunkt (zugFahrtZumLadepunkt). Schlägt das Nachladen fehl, steht der
  // alte Zug da.
  const LADE_H = 92; // so hoch das Zug-SVG (Waggons + Schiene): der Kopf springt zwischen Icon und Zug nicht
  /** Mini-Lok (Seitenansicht, nach rechts), um (0,0) zentriert – für die Torte (r = 15) in ladeInhalt. */
  function miniLok() {
    return '<g class="lade-lok">' +
      '<rect x="-10.5" y="-10" width="4" height="5.5" rx="1" class="ld"/>' + // Schornstein
      '<rect x="-12.5" y="-4.5" width="15" height="8.5" rx="3" class="ld"/>' + // Kessel
      '<rect x="2.5" y="-9" width="9.5" height="13" rx="2" class="ld"/>' + // Führerhaus
      '<rect x="4.3" y="-7.2" width="5.9" height="5.4" rx="1" class="lf"/>' + // Fenster
      [-7.5, 0.5, 8].map(x =>
        `<circle cx="${x}" cy="6" r="2.7" class="ld"/><circle cx="${x}" cy="6" r="1" class="lf"/>`).join('') +
      '<line x1="-9" y1="10" x2="9" y2="10" class="ls"/>' + // Schiene
      '</g>';
  }
  /** Die Torte: Füllung als Sektor von 12 Uhr im Uhrzeigersinn, p = 0 … 1 (0: nichts, 1: ganze Scheibe). */
  function torte(cx, cy, r, p) {
    if (p <= 0) return '';
    if (p >= 1) return `<circle cx="${cx}" cy="${cy}" r="${r}" class="lade-torte"/>`;
    const a = p * 2 * Math.PI - Math.PI / 2,
      x = (cx + r * Math.cos(a)).toFixed(1),
      y = (cy + r * Math.sin(a)).toFixed(1);
    return `<path class="lade-torte" d="M${cx} ${cy} L${cx} ${cy - r} A${r} ${r} 0 ${p > 0.5 ? 1 : 0} 1 ${x} ${y} Z"/>`;
  }
  /** Inhalt des Lade-Icons (Sprechblase, Torte, Mini-Lok, Text); f: {phase, done, total} von api/zug?fortschritt=1. */
  function ladeInhalt(f) {
    const p = f && f.total > 0 ? Math.max(0, Math.min(1, f.done / f.total)) : 0,
      phase = (f && f.phase) || 'legt los',
      prozent = Math.round(p * 100);
    return `<title>Zug wird neu geladen: ${esc(phase)} (${prozent} %)</title>` +
      '<path class="lade-blase" d="M16 22 H166 A10 10 0 0 1 176 32 V56 A10 10 0 0 1 166 66 H34 L15 79 L22 66 ' +
      'H16 A10 10 0 0 1 6 56 V32 A10 10 0 0 1 16 22 Z"/>' +
      '<circle cx="34" cy="44" r="15" class="lade-torte-bg"/>' +
      torte(34, 44, 15, p) +
      `<g transform="translate(34 43)">${miniLok()}</g>` +
      '<text x="58" y="40" class="lade-titel">Zug lädt …</text>' +
      `<text x="58" y="56" class="lade-phase">${esc(phase)} · ${prozent} %</text>`;
  }
  function zugLadeZeichnen() {
    const box = document.getElementById('zug');
    if (!box || abfahrend) return;
    box.innerHTML = '';
    verhuellt = true; // das Auge kommt erst nach der Einfahrt wieder (QR2), bis dahin liegt es der Blase im Weg
    augeSetzen(); // das Abstellgleis gibt es auch, während der Zug nachlädt (Zahl aus dem alten Zug)
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'zug-lade');
    svg.setAttribute('width', 240);
    svg.setAttribute('height', LADE_H);
    svg.innerHTML = ladeInhalt(null);
    box.appendChild(svg);
    const cx = App.anlageZeichnen(); // Bahnhof, Schild und Band stehen auch, solange der Zug nachlädt (QR2)
    if (cx != null) // das Icon steht am Eingang (Schurre), wo der frische Zug anhält
      svg.style.marginLeft = Math.max(0, Math.min(cx - 120, box.clientWidth - 240)) + 'px';
    fortschrittFragen();
  }
  /** Den Bau-Fortschritt fragen (Torte und Text), solange das Icon steht. */
  function fortschrittFragen() {
    clearTimeout(ladeTimer);
    ladeTimer = setTimeout(() => {
      fetch('/api/zug?fortschritt=1')
        .then(r => r.json())
        .then(d => {
          if (!zugLaedt) return;
          const svg = document.querySelector('#zug svg.zug-lade');
          if (svg) svg.innerHTML = ladeInhalt(d);
        })
        .catch(() => {})
        .then(() => {
          if (zugLaedt) fortschrittFragen();
        });
    }, 300);
  }
  /** Der frische Zug ist gezeichnet: er fährt von links herein – vom Eingang, wo das Lade-Icon stand. */
  function zugAnkommen(svg) {
    if (!svg || !bewegt()) {
      verhuellt = false;
      augeSetzen();
      return;
    }
    const box = svg.parentElement,
      versatz = svg.getBoundingClientRect().left - box.getBoundingClientRect().left,
      breit = svg.getBoundingClientRect().width;
    const fahrt = svg.animate([{transform: `translateX(${-(breit + versatz + 20)}px)`}, {transform: 'none'}],
      {duration: 1500, easing: 'ease-out'});
    // Das Auge kommt erst zurück, wenn der Zug steht (QR2): während der Einfahrt liegt es den Waggons über die Namen
    fahrt.finished.catch(() => {}).then(() => {
      verhuellt = false;
      augeSetzen();
    });
  }
  /** Waggon-Wechsel (kein Site-Reload): der Zug bleibt stehen. Er trägt bis zum frischen Zug „wird aktualisiert“
   * und fährt – falls der vorher aktive Waggon (sessionStorage.zugVorher, bei pagehide gemerkt) noch im Zug steht –
   * zügig weiter, bis der neue aktive Waggon unter der Schurre steht (höchstens ~700 ms, ease-in-out; ohne Bewegung
   * sofort in die Endstellung). Der Weg ist der Unterschied der Scrollstände (zugZeichnen setzt box.scrollLeft auf
   * den aktiven Waggon; bei angeklemmtem Scrollstand springt visuell nichts, dann gibt es keine Fahrt). Fehlt der
   * vorherige Waggon, wird ohne Fahrt gezeichnet. */
  function zugFahrtZumLadepunkt() {
    zugMarkieren(true);
    let vorher = null,
      scrollAlt = null;
    try {
      vorher = sessionStorage.zugVorher;
      scrollAlt = sessionStorage.zugScroll;
    } catch (_) {}
    if (!vorher || scrollAlt == null || !bewegt()) return;
    const svg = document.querySelector('#zug svg'),
      box = document.getElementById('zug'),
      iAlt = zugWagen.findIndex(w => w.p === vorher);
    if (!svg || !box || iAlt < 0 || !svg.querySelector(`.wg[data-i="${iAlt}"]`)) return; // ohne den alten Waggon nicht
    const delta = box.scrollLeft - +scrollAlt;
    if (!delta) return; // visuell unverändert: keine Fahrt
    ladepunktFahrt = svg.animate([{transform: `translateX(${delta}px)`}, {transform: 'none'}],
      {duration: Math.max(350, Math.min(700, Math.abs(delta))), easing: 'ease-in-out'});
    ladepunktFahrt.finished.catch(() => {}).then(() => (ladepunktFahrt = null));
  }
  /** Nachladen nicht erreichbar: nicht länger warten – den alten Zug zeichnen, die Marke „wird aktualisiert“ ab. */
  App.zugLadeFehler = () => {
    if (!zugLaedt && !ladepunkt) return;
    zugLaedt = false;
    ladepunkt = false;
    clearTimeout(ladeTimer);
    verhuellt = false; // der alte Zug steht da: das Auge darf zurück
    zugMarkieren(false);
    zugZeichnen();
  };
  /** „wird aktualisiert“: fragt jemand einen Leitstand-Knopf (bahnhof.js), trägt jeder Waggon im Zug ein Zeichen
   * (drehender Wirbel), bis der frische Zug zeichnet – die Neuzeichnung nimmt es einfach mit sich weg. */
  function zugMarkieren(an) {
    document.querySelectorAll('#zug .wg').forEach(g => {
      const alt = g.querySelector('.aktualisierung');
      if (an && !alt) {
        const k = g.querySelector('.kasten');
        if (!k) return;
        g.insertAdjacentHTML('beforeend',
          `<g class="aktualisierung" transform="translate(${+k.getAttribute('x') + W - 3} ${+k.getAttribute('y') + 3})">` +
          '<title>wird aktualisiert …</title><circle r="6.5" class="akgrund"/><circle r="3.4" class="akwirbel"/></g>');
      } else if (!an && alt) alt.remove();
    });
  }
  App.zugMarkieren = zugMarkieren;
  // Waggon-Karte (aufgeklappter lokaler Waggon): Projektinfos, von/bis wählen (gespeichert in der Akte des Projekts),
  // „↺ Standard“ = wie in der Einstellung
  let karte = null;
  function karteZu() {
    if (karte) karte.remove();
    karte = null;
  }
  addEventListener('keydown', e => e.key === 'Escape' && karteZu());
  document.addEventListener('mousedown', e => {
    if (karte && !karte.contains(e.target) && !e.target.closest('.wg .auf')) karteZu();
  });
  function zweigWahl(name, wert, d, mitArbeitsstand) {
    const opt = (v, t) => el('option', {value: v, selected: v === wert ? '' : null}, t || v);
    const gruppe = (t, liste) => (liste.length ? el('optgroup', {label: t}, ...liste.map(b => opt(b))) : null);
    const bekannt = [...d.lokal, ...d.remote, d.arbeitsstand].includes(wert);
    return el(
      'label',
      {},
      name + ' ',
      el(
        'select',
        {name},
        bekannt ? null : opt(wert, wert + ' (fehlt)'),
        mitArbeitsstand ? opt(d.arbeitsstand, 'arbeitsstand (Arbeitsverzeichnis, auch nicht Committetes)') : null,
        gruppe('lokal', d.lokal),
        gruppe('remote', d.remote)
      )
    );
  }
  function karteOeffnen(w, g) {
    const offen = karte && karte.dataset.p === w.p;
    karteZu();
    if (offen) return;
    karte = el('div', {id: 'wagenkarte', 'data-p': w.p}, el('div', {class: 'sub'}, w.p + ' …'));
    document.body.append(karte);
    const r = g.querySelector('.kasten').getBoundingClientRect();
    karte.style.top = r.bottom + 14 + 'px';
    karte.style.left = Math.max(8, Math.min(r.left, innerWidth - karte.offsetWidth - 8)) + 'px';
    const k = karte;
    fetch('/api/projekt?p=' + encodeURIComponent(w.projekt) + '&k=' + encodeURIComponent(waggon.k || ''))
      .then(r => r.json())
      .then(d => {
        if (karte !== k) return;
        if (d.ok === false || d.text) {
          k.replaceChildren(el('div', {class: 'warn'}, d.text || 'Projekt nicht gefunden'));
          return;
        }
        const std = d.standard,
          vonWahl = zweigWahl('von', d.von, d, false),
          bisWahl = zweigWahl('bis', d.bis, d, true);
        const senden = (von, bis) =>
          fetch('/api/projekt', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({p: d.p, von, bis, akt: waggon.id, k: waggon.k})
          })
            .then(r => r.json())
            .then(e => {
              App.melden(e.text);
              if (!e.ok) return;
              karteZu();
              if (d.p === waggon.ordner_projekt) App.neuHolen(e.text);
              else zugSetzen(e.wagen || zugWagen);
            })
            .catch(() => App.melden(App.serverWeg));
        const l = d.letzter;
        k.replaceChildren(
          el('button', {class: 'zu', title: 'zuklappen (Esc)', onclick: karteZu}, '✕'),
          el('div', {class: 'kopf'}, el('b', {}, d.p), ' ', el('span', {class: 'sub'}, d.ordner)),
          d.origin ? el('div', {class: 'sub'}, 'origin ' + d.origin) : null,
          el('div', {}, 'ausgecheckt: ', el('code', {}, d.ausgecheckt)),
          l
            ? el(
                'div',
                {class: 'sub'},
                `letzter Commit ${d.bis === d.arbeitsstand ? '(HEAD)' : 'von ' + d.bis}: ${l.sha} · ${l.zeit} · ${l.betreff}`
              )
            : null,
          d.fehlt.length
            ? el('div', {class: 'warn'}, '⚠ fehlt im Klon: ' + d.fehlt.join(', '))
            : d.ohne_basis
              ? el('div', {class: 'warn'}, `⚠ ${d.bis} und ${d.von} haben keinen gemeinsamen Vorgänger (Rebase?)`)
              : el(
                'div',
                {},
                el('span', {class: 'p'}, '+' + d.plus),
                ' ',
                el('span', {class: 'm'}, '−' + d.minus),
                ` · ${d.dateien} Datei(en) · ${d.commits} Commit(s)`
              ),
          el('div', {class: 'wahl'}, bisWahl, ' → ', vonWahl),
          el(
            'div',
            {class: 'knoepfe'},
            el(
              'button',
              {
                onclick: () => senden(vonWahl.querySelector('select').value, bisWahl.querySelector('select').value)
              },
              'übernehmen'
            ),
            el(
              'button',
              {
                disabled: d.gewaehlt ? null : '',
                title: 'wie in der Einstellung: ' + std.bis + ' → ' + std.von,
                onclick: () => senden('', '')
              },
              '↺ Standard'
            )
          ),
          el(
            'div',
            {class: 'sub'},
            (d.gewaehlt ? 'auf der Seite gewählt · ' : 'aus der Einstellung · ') +
              (d.fertig ? '„fertig ✓“ setzt ' + d.von : '„fertig ✓“ nur mit lokalen Branches (nicht origin/…, arbeitsstand)')
          )
        );
        k.style.left = Math.max(8, Math.min(r.left, innerWidth - k.offsetWidth - 8)) + 'px';
      })
      .catch(() => App.melden(App.serverWeg));
  }
  if (zugLaedt) zugLadeZeichnen();
  else {
    zugZeichnen();
    if (ladepunkt) zugFahrtZumLadepunkt(); // Waggon-Wechsel: Zug steht, fährt zum Ladepunkt
  }
  App.kopfhoeheSetzen?.();
  addEventListener('resize', () => {
    karteZu();
    if (zugLaedt) zugLadeZeichnen();
    else zugZeichnen();
  });
  /** Offener Wagen mit fassung, der neu im Zug ist oder dessen fassung sich geändert hat (nicht der eigene). */
  function neuAngemeldet(alt, neu) {
    const vorher = new Map(alt.map(w => [w.p, w.fassung]));
    return neu.find(w => w.fassung && w.status === 'offen' && w.p !== waggon.projekt && vorher.get(w.p) !== w.fassung);
  }
  /** Ein neu angemeldeter Wagen kommt nach vorn: die Seite wechselt zu ihm. Tippt die Person gerade (Eingabefeld, Dialog,
   * Waggon-Karte) oder hat ein anderer Tab diese Fassung schon geholt, blinkt er nur, mit Meldung. */
  function nachVorn(w) {
    const name = w.name || w.p,
      schluessel = w.p + ' ' + w.fassung,
      a = document.activeElement;
    let schonGeholt = false;
    try {
      schonGeholt = localStorage.vorgeholt === schluessel; // mehrere Tabs: nur einer wechselt
      localStorage.vorgeholt = schluessel;
    } catch (_) {}
    if (schonGeholt || document.querySelector('textarea, dialog[open], #wagenkarte') || (a && /^(INPUT|SELECT)$/.test(a.tagName))) {
      vornWagen = w.p;
      zugZeichnen();
      App.melden('Neu angemeldet: ' + name + ' – Klick auf den blinkenden Waggon zeigt ihn');
      return;
    }
    App.melden('→ neu angemeldet: ' + name);
    setTimeout(() => (location.href = w.datei), 600);
  }
  /** Neue Waggons (vom Server) zeigen; vorholen (neue Nummer des Zugs): ein neu angemeldeter kommt nach vorn.
   * Stand der Seite am Lade-Icon (zugLaedt, Site-Reload): der frische Zug fährt herein (zugAnkommen). Läuft noch
   * die Fahrt zum Ladepunkt (Waggon-Wechsel), erst nach ihr neu zeichnen – sonst spränge der Zug. */
  function zugSetzen(wagen, vorholen) {
    const neu = vorholen && neuAngemeldet(zugWagen, wagen),
      ankam = zugLaedt,
      fahrt = ladepunktFahrt;
    zugLaedt = false;
    ladepunkt = false;
    clearTimeout(ladeTimer);
    zugWagen = wagen;
    if (fahrt) {
      ladepunktFahrt = null;
      fahrt.finished
        .catch(() => {})
        .then(() => {
          zugZeichnen();
          App.kopfhoeheSetzen?.();
          if (neu) nachVorn(neu);
        });
      return;
    }
    zugZeichnen();
    if (ankam) zugAnkommen(document.querySelector('#zug svg'));
    App.kopfhoeheSetzen?.();
    if (neu) nachVorn(neu);
  }
  App.zugSetzen = zugSetzen;
  // Für die große Ansicht des Abstellgleises (gleisansicht.js)
  App.gleis = {wagen: () => zugWagen, imGleis, gleisFolge, wagenZeichnen, wagenKlick, ankuppeln, karteOeffnen, hoererSetzen, W, H, G};
  /** Füllung des eigenen Waggons nach dem Abhaken (ohne den Zug neu zu laden). */
  App.wagenFuellen = fuellung => {
    const w = zugWagen.find(w => w.p === waggon.projekt);
    if (!w || JSON.stringify(w.fuellung) === JSON.stringify(fuellung)) return;
    w.fuellung = fuellung;
    zugZeichnen();
    knopfAnpassen();
  };
  if (location.hash === '#laden') {
    const z = document.querySelector('.szene');
    if (z) z.classList.add('laedt');
  } // Vorschau: Band läuft dauerhaft
  document
    .querySelectorAll('#bahnhof button[data-l]')
    .forEach(b => b.addEventListener('click', () => App.neuHolen())); // lokal: neue Änderungen
  const fertigKnopf = document.getElementById('fertig');
  const dieserWagen = zugWagen.find(w => w.p === waggon.projekt);
  /** Teil abgehakt → „abgeben“ (nur die abgehakten Dateien), sonst „fertig ✓“. */
  function teilAbgabe() {
    const w = zugWagen.find(w => w.p === waggon.projekt),
      fu = w && w.fuellung;
    return !!(fu && fu.fertig > 0 && fu.fertig < fu.dateien);
  }
  function knopfAnpassen() {
    if (!fertigKnopf || fertigKnopf.classList.contains('erledigt')) return;
    const teil = teilAbgabe();
    fertigKnopf.textContent = teil ? 'abgeben ⇢' : 'fertig ✓';
    if (!fertigKnopf.dataset.titel) fertigKnopf.dataset.titel = fertigKnopf.title;
    fertigKnopf.title = teil
      ? 'Die abgehakten Dateien als Teilstand abgeben (<von>-wip), der Rest bleibt offen'
      : fertigKnopf.dataset.titel;
  }
  /** Letzter Waggon fertig: der volle Zug fährt rechts hinaus, Daumen-Regen, großer Daumen. danach (Zug ist draußen):
   * den neuen Stand zeichnen (die Wagen stehen nach der Abfahrt auf dem Abstellgleis); die leere Lok kommt von links. */
  function abfahrtFeiern(danach) {
    const box = document.getElementById('zug'),
      svg = box && box.querySelector('svg');
    if (svg && bewegt()) {
      abfahrend = true;
      box.style.overflow = 'hidden';
      const w = svg.getBoundingClientRect().width;
      svg.animate([{transform: 'translateX(0)'}, {transform: `translateX(${innerWidth + w}px)`}], {
        duration: 2200,
        easing: 'cubic-bezier(.55,0,.85,.5)',
        fill: 'forwards'
      }).onfinish = () => {
        if (!danach) return; // Vorschau #feier, Teilabgabe: die Seite lädt gleich neu
        abfahrend = false;
        danach();
        box.style.overflow = '';
        const neu = box.querySelector('svg');
        if (neu && bewegt())
          neu.animate([{transform: `translateX(${-innerWidth}px)`}, {transform: 'none'}], {duration: 1600, easing: 'ease-out'});
      };
    } else if (danach) danach();
    if (!bewegt()) return; // ohne Bewegung kein Daumen-Regen
    const o = document.createElement('div');
    o.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:99;overflow:hidden';
    document.body.appendChild(o);
    const W = innerWidth,
      H = innerHeight,
      zf = Math.random;
    for (let i = 0; i < 110; i++) {
      const e = document.createElement('span');
      e.textContent = '👍';
      e.style.cssText =
        `position:absolute;left:0;top:0;font-size:${16 + zf() * 30}px;line-height:1;will-change:transform`;
      o.appendChild(e);
      const seite = i % 4,
        x0 = seite === 1 ? W + 60 : seite === 3 ? -60 : zf() * W,
        y0 = seite === 0 ? -60 : seite === 2 ? H + 60 : zf() * H;
      const x1 = W - x0 + (zf() - 0.5) * W * 0.7,
        y1 = H - y0 + (zf() - 0.5) * H * 0.7;
      e.animate(
        [
          {transform: `translate(${x0}px,${y0}px) rotate(0deg)`},
          {transform: `translate(${x1}px,${y1}px) rotate(${(zf() - 0.5) * 1080}deg)`}
        ],
        {duration: 1000 + zf() * 700, delay: zf() * 1300, fill: 'both'}
      );
    }
    const b = document.createElement('div');
    b.textContent = '👍';
    b.style.cssText = 'position:absolute;left:50%;top:50%;font-size:80vmin;line-height:1;will-change:transform,filter';
    o.appendChild(b);
    const t = (sk, r) => `translate(-50%,-50%) scale(${sk}) rotate(${r}deg)`,
      glanz = (px, a) => `drop-shadow(0 0 ${px}px rgba(255,200,40,${a}))`;
    b.animate(
      [
        {transform: t(0.02, -1440), filter: glanz(0, 0), opacity: 1, easing: 'cubic-bezier(.2,.6,.3,1)'},
        {transform: t(1, 0), filter: glanz(0, 0), opacity: 1, offset: 0.62, easing: 'ease-out'},
        {transform: t(1.14, 0), filter: glanz(60, 0.95), opacity: 1, offset: 0.74, easing: 'ease-in-out'},
        {transform: t(1, 0), filter: glanz(20, 0.4), opacity: 1, offset: 0.86, easing: 'ease-in'},
        {transform: t(1, 0), filter: glanz(0, 0), opacity: 0}
      ],
      {duration: 3400, fill: 'forwards'}
    ).onfinish = () => o.remove();
  }
  if (location.hash === '#feier') setTimeout(abfahrtFeiern, 300); // Vorschau: Seite mit #feier aufrufen
  function weiterZumNaechsten() {
    const n = naechsterWagen();
    if (n) {
      App.melden('→ weiter zu ' + n.p);
      setTimeout(() => (location.href = n.datei), 600);
    } else App.melden('Alles durch – kein offener Waggon mehr 🎉');
  }
  if (fertigKnopf) {
    // „fertig ✓“ gibt es nur bei Waggons, deren Quelle das kann (lokal)
    if (dieserWagen && dieserWagen.status === 'fertig') {
      fertigKnopf.textContent = '✓ fertig';
      fertigKnopf.classList.add('erledigt');
      fertigKnopf.disabled = true;
      weiterZumNaechsten();
    } else if (!waggon.dateien) {
      fertigKnopf.style.display = 'none';
    }
    knopfAnpassen();
    fertigKnopf.addEventListener('click', () => {
      const teil = teilAbgabe();
      fertigKnopf.disabled = true;
      App.melden('wird übernommen …');
      const review = App.review; // offene Gespräche und ungesendete Fragen: erst nachfragen
      if (review) {
        const o = (review.faeden || []).filter(k => k.status === 'wartet' || k.status === 'antwort').length,
          e = review.g_ausstehend || 0;
        if (
          (o || e) &&
          !confirm(
            (o ? o + ' Gespräch(e) noch offen' : '') +
              (o && e ? ', ' : '') +
              (e ? e + (e > 1 ? ' Entwürfe' : ' Entwurf') + ' nicht gesendet' : '') +
              (teil ? ' – trotzdem abgeben?' : ' – trotzdem fertig?')
          )
        ) {
          fertigKnopf.disabled = false;
          App.melden('');
          return;
        }
      }
      if (location.protocol.startsWith('http')) {
        // „fertig“ setzt von per git push . – ein pre-push-Hook des Repos (merge-train selbst: ./testen) kann dauern
        const warten = teil
          ? 0
          : setTimeout(() => {
              fertigKnopf.textContent = '⏳ prüft …';
              App.melden('fertig: git push . – der pre-push-Hook des Repos läuft (merge-train: Tests, bis ~20 s) …');
            }, 1500);
        fetch('/fertig', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({mr: waggon.id, projekt: waggon.projekt, sha: waggon.sha, seite: waggon.seite, k: waggon.k, teil})
        })
          .then(r => r.json())
          .then(d => {
            clearTimeout(warten);
            if (!d.ok) {
              fertigKnopf.disabled = false;
              knopfAnpassen();
              App.melden(d.text);
              return;
            }
            const rest = d.wagen.find(w => w.p === waggon.projekt && w.abgegeben),
              abfahrt = !naechsterWagen(d.wagen);
            if (abfahrt) {
              // erst fährt der volle Zug hinaus, dann erst der neue Stand (sonst stünde der Zug schon leer da)
              const ich = zugWagen.find(w => w.p === waggon.projekt);
              if (ich && !rest) ich.status = 'fertig';
              zugZeichnen();
            } else zugSetzen(d.wagen);
            if (rest) {
              // Teilabgabe: weiter zum nächsten Waggon, sonst fährt der Zug ab und die Seite zeigt den Rest
              fertigKnopf.textContent = '✓ abgegeben';
              fertigKnopf.classList.add('erledigt');
              App.melden(d.text);
              if (!abfahrt) weiterZumNaechsten();
              else {
                abfahrtFeiern();
                setTimeout(() => App.neuHolen(), 3600);
              }
              return;
            }
            fertigKnopf.textContent = '✓ fertig';
            fertigKnopf.classList.add('erledigt');
            if (!abfahrt) weiterZumNaechsten();
            else {
              App.melden('Alles durch – kein offener Waggon mehr 🎉');
              abfahrtFeiern(() => zugSetzen(d.wagen));
            }
          })
          .catch(() => {
            clearTimeout(warten);
            fertigKnopf.disabled = false;
            knopfAnpassen();
            App.melden('merge-train-Server nicht erreichbar – merge-train erneut aufrufen');
          });
        return;
      }
      fertigKnopf.disabled = false;
      App.melden('Seite bitte über merge-train öffnen, dann klappt „fertig“.');
    });
  }
  document.addEventListener('keydown', e => {
    if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || /INPUT|TEXTAREA|BUTTON/.test(e.target.tagName)) return;
    if (e.key === 'n') {
      const n = naechsterWagen();
      if (n) location.href = n.datei;
    } else if (e.key === 'Enter' && fertigKnopf && !fertigKnopf.disabled && fertigKnopf.style.display !== 'none') {
      e.preventDefault();
      fertigKnopf.click();
    }
  });
})();
