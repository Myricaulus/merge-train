// Beispiel-Plugin (Vertragstest): Knopf „◇ Knopf“ aus knoepfe_mehr, auch nach einem Tausch (App.knoepfeEinrichten).
// Braucht von App: waggon, melden, knoepfeEinrichten.
(() => {
  function einrichten() {
    const b = document.getElementById('beispiel-knopf');
    if (!b) return;
    b.onclick = () =>
      fetch('/api/beispiel', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({mr: App.waggon.id, k: App.waggon.k, seite: App.waggon.seite, text: 'Knopf gedrückt'})
      })
        .then(r => r.json())
        .then(d => App.melden(d.text || 'Beispiel'));
  }
  App.knoepfeEinrichten.push(einrichten);
  einrichten();
})();
