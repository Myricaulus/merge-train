// Die herdr-Ansicht (/herdr, /herdr/<adresse>): links die Spalte der offenen Terminals, rechts der Diff des
// gewählten (Arbeitsverzeichnis gegen HEAD). Der Wechsel lädt die Seite nie neu: api/diff liefert die Teile des
// neuen Waggons und werden an ihrer Stelle getauscht (wie web/tausch.js beim neuen Stand). Alle 3 s fragt
// api/herdr/wagen, ob sich etwas bewegt hat: ändert sich die fassung des aktiven Wagens, holt die Seite seinen
// neuen Stand nach; kommt ein Terminal dazu oder fährt eines ab, zeichnet die Liste neu.
// „t“ (oder der Knopf ⇤ im Kopf) klappt die linke Spalte ein – der Diff bekommt den Platz.
// Braucht von App: el, waggon, melden, neuHolen, dateien, dateienNeu, dateiEinrichten, hakenLaden,
// kopfhoeheSetzen, reviewLaden, zugHolen.
(() => {
  const pfad = location.pathname;
  if (pfad !== "/herdr" && !pfad.startsWith("/herdr/")) return;
  const {el, waggon} = App;
  const PRAEFIX = "herdr:".length;
  let aktiv = waggon.id.startsWith("herdr:") ? waggon.id.slice(PRAEFIX) : "";
  let fassungen = {}; // adresse -> fassung des letzten Listenhols
  let letzterZug = [];
  let listeLaeuft = null, wechselLaeuft = false;
  let misser = 0; // fehlgeschlagene Polls in Folge: merge-train hat sich selbst beendet (Leerlauf) – einmal hinweisen

  function ausHtml(h) {
    const t = document.createElement("template");
    t.innerHTML = h || "";
    return t.content;
  }

  // ---- die linke Spalte
  function spalteBauen() {
    document.body.classList.add("herdr-ansicht");
    const spalte = el("aside", {id: "herdr-spalte"});
    spalte.append(el("h2", {}, "Terminals"), el("div", {id: "herdr-liste"}));
    const rahmen = document.querySelector(".rahmen");
    rahmen.insertBefore(spalte, rahmen.firstElementChild);
    document.getElementById("herdr-spalte-knopf")?.addEventListener("click", fokusUmschalten);
    if (localStorage.herdrFokus === "1") document.body.classList.add("herdr-fokus");
  }

  function zeichne(wagen) {
    const listeEl = document.getElementById("herdr-liste");
    listeEl.replaceChildren();
    for (const w of wagen) {
      const adresse = (w.p || "").startsWith("herdr:") ? w.p.slice(PRAEFIX) : "";
      if (!adresse) continue;
      const teile = String(w.name || "").split(" · ");
      const knopf = el("button", {
        class: "terminal" + (adresse === aktiv ? " aktiv" : "") + (w.status === "leer" ? " leer" : ""),
        title: String(w.titel || "").split("\n").join(" · "),
      });
      knopf.onclick = () => wechsle(adresse);
      knopf.append(el("span", {class: "adresse"}, (w.marke ? w.marke + " " : "") + teile[0].replace("🖥 ", "")));
      knopf.append(el("span", {class: "zeile2"}, [teile[1], w.zeile2].filter(Boolean).join(" · ")));
      listeEl.appendChild(knopf);
    }
  }

  function listeHolen() {
    if (listeLaeuft) return;
    listeLaeuft = fetch("/api/herdr/wagen")
      .then(r => r.json())
      .then(d => {
        if (!d.ok) return;
        misser = 0;
        const neu = {};
        for (const w of d.wagen) neu[String(w.p || "").replace("herdr:", "")] = w.fassung;
        const bewegt = aktiv && fassungen[aktiv] && fassungen[aktiv] !== neu[aktiv];
        fassungen = neu;
        letzterZug = d.wagen;
        zeichne(d.wagen);
        if (bewegt) App.neuHolen?.("der Stand hat sich geändert"); // Tausch, kein Neuladen
      })
      .catch(() => {
        // der Server ist weg (er beendet sich nach einer Stunde ohne Anfrage): nach drei Malen (~9 s) einmal
        // hinweisen – der ⟳-Knopf im Panel holt die Adresse neu und startet merge-train
        if (++misser === 3) App.melden("merge-train antwortet nicht – im Panel mit ⟳ aktualisieren");
      })
      .finally(() => { listeLaeuft = null; });
  }

  // ---- der Wechsel: die Teile des neuen Waggons an ihrer Stelle tauschen, die Seite bleibt geladen
  async function holeTeile(kennung, alle) {
    const r = await fetch("/api/diff?mr=" + encodeURIComponent(kennung) + "&k=" + encodeURIComponent(waggon.k)
      + (alle ? "&alle=1" : ""));
    return r.json();
  }

  async function wechsle(adresse) {
    if (!adresse || adresse === aktiv || wechselLaeuft) return;
    wechselLaeuft = true;
    try {
      // ohne alle=1 fehlt vielleicht eine Datei (mehr als ERSTE_DATEIEN im Seiten-Stand): dann einmal mit alle=1 nachholen
      for (const alle of [false, true]) {
        const d = await holeTeile("herdr:" + adresse, alle);
        if (!d.ok) { App.melden(d.text || "Dieses Terminal lässt sich nicht öffnen"); return; }
        if (d.gleich) return;
        if ((d.mr.version || "") !== (waggon.version || "")) { location.reload(); return; }  // neuer Serverstand: wie tausch.js
        aktiv = adresse;
        history.replaceState(null, "", "/herdr#" + adresse);
        if (tausche(d)) return;
      }
    } catch (_) {
      App.melden("merge-train-Server nicht erreichbar");
    } finally {
      wechselLaeuft = false;
    }
  }

  function tausche(r) {
    const main = document.querySelector("main");
    const vorhanden = new Map(App.dateien.map(d => [d.dataset.schluessel, d]));
    const einrichten = [];
    main.replaceChildren();
    if (r.leer) main.appendChild(ausHtml(r.leer).firstElementChild);
    for (const f of r.dateien) {
      let d = vorhanden.get(f.schluessel);
      if (!d && f.html) d = ausHtml(f.html).firstElementChild;
      if (!d) return false;  // ohne alle=1 nicht vollständig: der Aufrufer holt nach
      if (!d.isConnected) einrichten.push(d);
      main.appendChild(d);
    }
    document.getElementById("titel").replaceChildren(ausHtml(r.titel));
    const commits = document.getElementById("commits");
    commits.replaceChildren(commits.querySelector("summary"), ausHtml(r.commits));
    document.getElementById("frachtbrief").replaceChildren(ausHtml(r.frachtbrief || ""));
    document.getElementById("nachcommits").replaceChildren(ausHtml(r.nach_commits || ""));
    const liste = document.getElementById("liste");
    const zaehler = liste.querySelector("h2");
    if (zaehler) zaehler.textContent = `Dateien (${r.dateien.length})`;  // das h2 behält der Tausch; hier steht die neue Zahl dran
    liste.replaceChildren(zaehler, ausHtml(r.liste));
    Object.assign(waggon, r.mr);
    if ((waggon.id || "").startsWith("herdr:")) aktiv = waggon.id.slice(PRAEFIX);
    zeichne(letzterZug);
    App.dateienNeu();
    einrichten.forEach(App.dateiEinrichten);
    App.hakenLaden(einrichten);
    App.kopfhoeheSetzen();
    App.reviewLaden();
    App.zugHolen?.();
    return true;
  }

  function fokusUmschalten() {
    const an = document.body.classList.toggle("herdr-fokus");
    localStorage.herdrFokus = an ? "1" : "0";
  }
  document.addEventListener("keydown", e => {
    if (e.key !== "t" || e.metaKey || e.ctrlKey || e.altKey) return;
    const tag = (document.activeElement || {}).tagName;
    if (tag === "INPUT" || tag === "TEXTAREA") return;
    fokusUmschalten();
  });

  spalteBauen();
  const hash = decodeURIComponent(location.hash.slice(1));
  if (hash && hash !== aktiv) wechsle(hash);
  listeHolen();
  setInterval(listeHolen, 3000);
})();