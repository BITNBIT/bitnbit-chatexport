"""Controllo manuale delle nuove versioni su GitHub.

Parte solo quando l'utente lo chiede (pulsante ⓘ): legge la pagina pubblica delle
release e non invia nessun dato delle chat.
"""
from __future__ import annotations

import json
import re
import urllib.request

REPO = "BITNBIT/bitnbit-chatexport"
PAGINA = f"https://github.com/{REPO}/releases/latest"


def _numeri(testo: str):
    m = re.match(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(testo or ""))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def piu_nuova(candidata: str, attuale: str) -> bool:
    a, b = _numeri(candidata), _numeri(attuale)
    return bool(a and b and a > b)


def versione_nuova(attuale: str, timeout: float = 10) -> dict:
    """{'nuova': '1.2.0' o None, 'url': pagina, 'errore': testo o None}."""
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                     headers={"User-Agent": f"BitNBitChatExport/{attuale}",
                                              "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            tag = json.loads(r.read(500_000).decode("utf-8")).get("tag_name", "")
        v = str(tag).lstrip("vV")
        return {"nuova": v if piu_nuova(v, attuale) else None, "url": PAGINA, "errore": None}
    except Exception as exc:  # rete assente o GitHub non raggiungibile: nessun problema per l'app
        return {"nuova": None, "url": PAGINA, "errore": str(exc)}
