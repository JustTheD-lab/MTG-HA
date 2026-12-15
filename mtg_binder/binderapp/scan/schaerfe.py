"""Warnung bei unscharfen Scan-Fotos (Wunsch des Nutzers, 15.12.2026). Reines Python, läuft im Add-on und in der exe.

Die Schärfe misst die PC-Erkennung (`verarbeiten/schaerfe.py`): Varianz des Laplace auf der normierten Karte (488 × 680,
Graustufen). Grenze und Fenster stammen aus der Messung am Live-Bulk-Scan (Tagessicherung 14.12.2026, 3.981 Karten,
`work/lernen-bildqualitaet/`): Unter 60 waren 55 % der Karten unsicher, darüber 2 bis 6 %. Die Regel „2 der letzten 3
Fotos unter 60“ hätte in keinem anderen Durchgang angeschlagen, in Durchgang 18 ab der zweiten Karte. Beide Werte
sind fest und ändern sich nie von selbst.
"""
from __future__ import annotations

GRENZE = 60.0      # darunter gilt ein Foto als unscharf
FENSTER = 3        # die letzten so vielen Fotos mit Schärfewert …
MINDEST = 2        # … von denen so viele unscharf sein müssen


def wert(text) -> float | None:
    """Schärfe aus dem Ergebnis der Erkennung (Text) oder der Datenbank; ungültig → None."""
    try:
        w = float(text)
    except (TypeError, ValueError):
        return None
    return w if 0.0 <= w < 1e7 else None


def ist_unscharf(w) -> bool:
    w = wert(w)
    return w is not None and w < GRENZE


def warnen(werte) -> bool:
    """`werte`: Schärfe der Fotos eines Durchgangs, älteste zuerst (None = nicht gemessen, zählt nicht)."""
    letzte = [w for w in (wert(x) for x in werte) if w is not None][-FENSTER:]
    return sum(w < GRENZE for w in letzte) >= MINDEST


def grund(w) -> str:
    """Grund an der Karte, damit die Prüfansicht zeigt, warum sie gefragt wird."""
    return f"Foto unscharf (Schärfe {wert(w):.0f})"
