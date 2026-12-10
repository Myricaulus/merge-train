#!/usr/bin/env python3
"""Wie nutzen Agenten merge-train? Liest die lokalen Session-Logs von Claude Code und Copilot CLI.

Erfasst je Toolaufruf, der merge-train betrifft (CLI-Aufruf, Skill-Laden, Schreiben einer *-review-markers.json):
Anlass (auslösende Nutzernachricht), Unterbefehl, Exit-Code, Fehlertext, Eingabe- und Ausgabegröße (Zeichen, ≈ Tokens·4)
und ob er einen gescheiterten Aufruf wiederholt. Ausgabe: Markdown-Bericht nach stdout, Rohdaten mit --jsonl.

  python3 werkzeug/mt_nutzung.py --seit 2026-12-01 > bericht.md
  python3 werkzeug/mt_nutzung.py --sessions 20 --jsonl roh.jsonl
"""
import argparse
import collections
import glob
import json
import os
import re
import shlex
import sys

CLAUDE = os.path.expanduser("~/.claude/projects/*/*.jsonl")
COPILOT = os.path.expanduser("~/.copilot/session-state/*/events.jsonl")

MT_AUFRUF = re.compile(r"(?:^|[;&|(`\n]|\$\()\s*(?:\w+=\S+\s+|env\s+(?:\w+=\S+\s+)*)*(?:\S*/)?merge-train(?=[\s;&|)]|$)([^;&|\n`)]*)")
MARKER = re.compile(r"[\w./-]*-review-markers\.json")
SCHREIB = re.compile(r"(>|\btee\b|\bjq\b.*>|python3?\b|sed\s+-i|\bcat\s*<<|\bmv\b|\bcp\b)")
EXIT = re.compile(r"exit code (\d+)|^Exit code (\d+)", re.M)
SKILLS = ("merge-train", "mr-review")
BEFEHLE = {"agent", "status", "sonstiges", "fertig", "gitlab", "review", "einstellungen"}


def unterbefehl(argstr):
    """' --als "X" agent pruefen f.json --seit' → 'agent pruefen'; '--help' → '--help'."""
    try:
        w = shlex.split(argstr)
    except ValueError:
        w = argstr.split()
    teile, i = [], 0
    while i < len(w):
        a = w[i]
        if a in ("--als", "--mr", "--ort", "--siehe", "--vergleich", "--ziel"):
            i += 2; continue
        a = a.strip("'\"")
        if ">" in a or not a:
            i += 1; continue
        if a.startswith("-"):
            if a in ("--help", "-h"):
                teile.append("--help")
            i += 1; continue
        if not teile and a not in BEFEHLE:
            return "(MR öffnen)" if "!" in a or a.startswith("http") else None
        teile.append(a)
        if len(teile) == 2 or teile[0] != "agent":
            break
        i += 1
    if "--help" in w or "-h" in w:
        teile = [t for t in teile if t != "--help"] + ["--help"]
    return " ".join(teile) or "(ohne)"


def kurz(text, n=160):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def exitcode(ergebnis, fehler):
    m = [a or b for a, b in EXIT.findall(ergebnis or "")]
    if m:
        return int(m[-1])
    return 1 if fehler else 0


def fehlertext(ergebnis):
    zeilen = [z for z in (ergebnis or "").splitlines() if z.strip() and "exit code" not in z.lower()]
    treffer = [z for z in zeilen if re.search(r"merge-train:|Fehler|FEHLT|error|usage:|unrecognized|invalid", z, re.I)]
    return kurz(" | ".join((treffer or zeilen)[:3]), 240)


def einordnen(name, args):
    """Toolaufruf → Liste (art, befehl, eingabe_zeichen) für merge-train-Bezüge, sonst []."""
    name = (name or "").lower()
    if name == "skill":
        s = str(args.get("skill") or args.get("name") or "")
        return [("skill", f"skill {s}", 0)] if s.split(":")[-1] in SKILLS else []
    text = args.get("command") if isinstance(args, dict) else None
    if name in ("bash", "shell", "powershell") and text:
        aus = []
        ohne_heredoc = re.sub(r"<<-?\s*'?(\w+)'?.*?\n\1\b", " ", text, flags=re.S)
        for m in MT_AUFRUF.finditer(ohne_heredoc):
            b = unterbefehl(m.group(1))
            if b:
                aus.append(("cli", b, len(text)))
        if MARKER.search(text) and SCHREIB.search(text) and not aus:
            aus.append(("json", "review-json (bash)", len(text)))
        elif MARKER.search(text) and SCHREIB.search(re.sub(MT_AUFRUF, " ", text)):
            aus.append(("json", "review-json (bash, mit cli)", 0))
        return aus
    pfad = str(args.get("file_path") or args.get("path") or args.get("filePath") or "") if isinstance(args, dict) else ""
    roh = json.dumps(args, ensure_ascii=False) if not isinstance(args, str) else args
    if MARKER.search(pfad) or (name in ("apply_patch", "applypatch", "edit", "write", "create", "str_replace_editor")
                               and MARKER.search(roh)):
        return [("json", f"review-json ({name})", len(roh))]
    return []


def claude_sessions():
    for pfad in glob.glob(CLAUDE):
        sid = os.path.basename(pfad)[:-6]
        ereignisse, offen, anlass, cwd, modell, start = [], {}, "", "", "", None
        try:
            zeilen = open(pfad, encoding="utf-8")
        except OSError:
            continue
        for zeile in zeilen:
            try:
                e = json.loads(zeile)
            except ValueError:
                continue
            if e.get("isSidechain"):
                continue
            ts = e.get("timestamp")
            start = start or ts
            cwd = e.get("cwd") or cwd
            msg = e.get("message") or {}
            inhalt = msg.get("content")
            if e.get("type") == "user":
                if isinstance(inhalt, str) and not inhalt.startswith(("<", "Base directory")):
                    anlass = inhalt
                elif isinstance(inhalt, list):
                    texte = [c.get("text", "") for c in inhalt if c.get("type") == "text" and not c.get("text", "").startswith("Base directory")
                             and not c.get("text", "").startswith("<")]
                    if texte:
                        anlass = texte[0]
                    for c in inhalt:
                        if c.get("type") == "tool_result" and c.get("tool_use_id") in offen:
                            r = c.get("content")
                            if isinstance(r, list):
                                r = "\n".join(x.get("text", "") for x in r if isinstance(x, dict))
                            offen.pop(c["tool_use_id"]).update(ergebnis=str(r or ""), fehler=bool(c.get("is_error")))
            elif e.get("type") == "assistant" and isinstance(inhalt, list):
                modell = msg.get("model") or modell
                for c in inhalt:
                    if c.get("type") == "tool_use":
                        ev = dict(id=c["id"], name=c.get("name"), args=c.get("input") or {}, ts=ts, anlass=anlass,
                                  ergebnis="", fehler=False)
                        offen[c["id"]] = ev
                        ereignisse.append(ev)
        yield dict(agent="claude", id=sid, start=start, cwd=cwd, modell=modell, aufrufe=ereignisse)


def copilot_sessions():
    for pfad in glob.glob(COPILOT):
        sid = os.path.basename(os.path.dirname(pfad))
        ereignisse, offen, anlass, cwd, modell, start = [], {}, "", "", "", None
        try:
            zeilen = open(pfad, encoding="utf-8")
        except OSError:
            continue
        for zeile in zeilen:
            try:
                e = json.loads(zeile)
            except ValueError:
                continue
            t, d = e.get("type"), e.get("data") or {}
            if t == "session.start":
                start = d.get("startTime"); modell = d.get("selectedModel") or ""
                cwd = (d.get("context") or {}).get("cwd") or ""
            elif t == "session.model_change":
                modell = d.get("newModel") or modell
            elif t == "user.message":
                anlass = d.get("content") or anlass
            elif t == "tool.execution_start":
                ev = dict(id=d.get("toolCallId"), name=d.get("toolName"), args=d.get("arguments") or {},
                          ts=e.get("timestamp"), anlass=anlass, ergebnis="", fehler=False)
                offen[ev["id"]] = ev
                ereignisse.append(ev)
            elif t == "tool.execution_complete" and d.get("toolCallId") in offen:
                r = d.get("result") or {}
                r = r.get("content") if isinstance(r, dict) else r
                offen.pop(d["toolCallId"]).update(ergebnis=str(r or ""), fehler=d.get("success") is False)
        yield dict(agent="copilot", id=sid, start=start, cwd=cwd, modell=modell, aufrufe=ereignisse)


def auswerten(session):
    """Session → Liste der merge-train-Aufrufe (ein Eintrag je CLI-Kommando, Skill oder JSON-Schreiben)."""
    aus = []
    for ev in session["aufrufe"]:
        teile = einordnen(ev["name"], ev["args"])
        if not teile:
            continue
        code = exitcode(ev["ergebnis"], ev["fehler"])
        for n, (art, befehl, ein) in enumerate(teile):
            aus.append(dict(agent=session["agent"], session=session["id"], modell=session["modell"],
                            cwd=session["cwd"], ts=ev["ts"], anlass=kurz(ev["anlass"], 200), tool=ev["name"],
                            art=art, befehl=befehl, toolaufruf=ev["id"], erster=n == 0,
                            ein=ein if n == 0 else 0, aus=len(ev["ergebnis"]) if n == 0 else 0,
                            exit=code, fehler=fehlertext(ev["ergebnis"]) if code else ""))
    letzte = {}
    for a in aus:  # Wiederholung: derselbe Befehl nach einem gescheiterten, ohne erfolgreichen dazwischen
        a["wiederholt"] = letzte.get(a["befehl"]) not in (None, 0)
        letzte[a["befehl"]] = a["exit"]
    return aus


def bericht(sessions, aufrufe):
    w = sys.stdout.write
    toolaufrufe = {a["toolaufruf"] for a in aufrufe}
    w(f"# merge-train-Nutzung durch Agenten\n\n{len(sessions)} Sessions, {len(toolaufrufe)} Toolaufrufe, "
      f"{len(aufrufe)} merge-train-Bezüge. Zeichen ≈ Tokens·4; „ein“ = was der Agent schreibt, „aus“ = was er liest.\n\n")

    w("## Je Befehl\n\n| Befehl | n | Toolaufruf Exit≠0 | wiederholt | Ø ein | Ø aus | Σ aus |\n|---|--:|--:|--:|--:|--:|--:|\n")
    je = collections.defaultdict(list)
    for a in aufrufe:
        je[a["befehl"]].append(a)
    for b, l in sorted(je.items(), key=lambda x: -len(x[1])):
        ein = [a["ein"] for a in l if a["ein"]]; aus_ = [a["aus"] for a in l if a["aus"]]
        w(f"| `{b}` | {len(l)} | {sum(a['exit'] != 0 for a in l)} | {sum(a['wiederholt'] for a in l)} | "
          f"{sum(ein) // max(len(ein), 1)} | {sum(aus_) // max(len(aus_), 1)} | {sum(aus_)} |\n")

    w("\n## Je Session\n\n| Start | Agent / Modell | Session | Ordner | Toolaufrufe | Exit≠0 | Σ ein | Σ aus |\n"
      "|---|---|---|---|--:|--:|--:|--:|\n")
    for s in sessions:
        l = [a for a in aufrufe if a["session"] == s["id"]]
        w(f"| {str(s['start'])[:16]} | {s['agent']} / {s['modell']} | `{s['id'][:8]}` | {os.path.basename(s['cwd'] or '')} | "
          f"{len({a['toolaufruf'] for a in l})} | {sum(a['exit'] != 0 for a in l if a['erster'])} | "
          f"{sum(a['ein'] for a in l)} | {sum(a['aus'] for a in l)} |\n")

    w("\n## Fehler (häufigste)\n\n")
    fehler = collections.Counter((a["befehl"], a["exit"], re.sub(r"\d+|/\S+", "…", a["fehler"])[:160])
                                 for a in aufrufe if a["exit"] and a["erster"])
    for (b, c, f), n in fehler.most_common(25):
        w(f"- {n}× `{b}` → Exit {c}: {f}\n")

    w("\n## Verlauf nach Anlass\n")
    for s in sessions:
        l = [a for a in aufrufe if a["session"] == s["id"]]
        if not l:
            continue
        w(f"\n### {str(s['start'])[:16]} · {s['agent']} / {s['modell']} · `{s['id'][:8]}` · {os.path.basename(s['cwd'] or '')}\n")
        anlass = None
        for a in l:
            if a["anlass"] != anlass:
                anlass = a["anlass"]
                w(f"\n**Anlass:** {anlass}\n\n")
            zeichen = (" ↻" if a["wiederholt"] else "") + (f" **Exit {a['exit']}**: {a['fehler']}" if a["exit"] else "")
            w(f"- `{a['befehl']}` ({a['tool']}, ein {a['ein']}, aus {a['aus']}){zeichen}\n")


def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--seit", help="nur Sessions ab diesem Datum (YYYY-MM-DD)")
    ap.add_argument("--bis", help="nur Sessions bis zu diesem Datum (YYYY-MM-DD, einschließlich)")
    ap.add_argument("--sessions", type=int, help="nur die N neuesten Sessions mit merge-train-Bezug")
    ap.add_argument("--agent", choices=("claude", "copilot"))
    ap.add_argument("--ohne", action="append", default=[], help="Session-ID(-Präfix) auslassen")
    ap.add_argument("--jsonl", help="Rohdaten je Aufruf in diese Datei")
    o = ap.parse_args()

    quellen = [q for a, q in (("claude", claude_sessions), ("copilot", copilot_sessions)) if o.agent in (None, a)]
    sessions, aufrufe = [], []
    for q in quellen:
        for s in q():
            tag = str(s["start"] or "")[:10]
            if (o.seit and tag < o.seit) or (o.bis and tag > o.bis) or any(str(s["id"]).startswith(x) for x in o.ohne):
                continue
            l = auswerten(s)
            if l:
                sessions.append(s); aufrufe.append(l)
    paare = sorted(zip(sessions, aufrufe), key=lambda p: str(p[0]["start"]), reverse=True)
    if o.sessions:
        paare = paare[:o.sessions]
    sessions = [p[0] for p in paare]
    aufrufe = [a for p in paare for a in p[1]]
    if o.jsonl:
        with open(o.jsonl, "w", encoding="utf-8") as f:
            for a in aufrufe:
                f.write(json.dumps(a, ensure_ascii=False) + "\n")
    bericht(sessions, aufrufe)


if __name__ == "__main__":
    main()
