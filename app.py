"""
Chat WhatsApp → PDF : interfaccia grafica.
Importa le esportazioni di WhatsApp, leggile nel pannello come sul telefono e convertile in PDF.

Avvio:  python app.py   (oppure doppio clic su "Avvia.bat")
"""
from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading

import webview
from webview.dom import DOMEventHandler

import aggiornamenti
import wachat
import desktop_exports
from desktop_i18n import LABELS

HERE = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))
UI_DIR = getattr(sys, "_MEIPASS", HERE)
APP_VERSION = "1.1.0"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Api:
    def __init__(self, root: str, port: int):
        self._root = root
        self._port = port
        self._chats: dict[str, wachat.Chat] = {}
        self._window = None
        self._lock = threading.Lock()
        self.language = "it"

    # ---------------------------------------------------------- utilità
    def _status(self, text: str, busy: bool = True):
        if self._window:
            self._window.evaluate_js(f"setStatus({json.dumps(text)}, {json.dumps(busy)})")

    def _info(self, cid: str) -> dict:
        c = self._chats[cid]
        real = [m for m in c.messages if m.sender]
        media = sum(1 for m in c.messages if m.media and m.media.path)
        return {
            "id": cid, "title": c.title, "source": c.source, "me": c.me, "senders": c.senders,
            "count": len(real), "media": media,
            "first": real[0].ts.strftime("%d/%m/%Y") if real else "",
            "last": real[-1].ts.strftime("%d/%m/%Y") if real else "",
            "preview": (real[-1].text or ("📎 " + real[-1].media.name if real[-1].media else ""))[:80] if real else "",
            "initials": wachat._initials(c.title), "color": wachat._color_for(c.title),
            "url": f"http://127.0.0.1:{self._port}/{cid}/chat.html",
            "pdf": wachat.default_pdf_path(c.source, c.title),
        }

    def _load(self, path: str):
        cid = hashlib.md5(os.path.abspath(path).encode("utf-8")).hexdigest()[:10]
        if cid in self._chats:
            return cid
        work = os.path.join(self._root, cid)
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        self._status(f"Import · {os.path.basename(path)}…")
        chat = wachat.load_chat(path, work)
        chat.language = self.language
        wachat.write_html(chat)
        self._chats[cid] = chat
        return cid

    def _import_paths(self, paths):
        results, errors = [], []
        for p in paths or []:
            try:
                results.append(self._info(self._load(p)))
            except Exception as e:  # noqa: BLE001
                errors.append(f"{os.path.basename(p)}: {e}")
        self._status("", False)
        return {"chats": results, "errors": errors}

    # ---------------------------------------------------------- API per la pagina
    def importa(self):
        paths = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=True,
            file_types=("Chat archives (*.zip;*.txt)", "Tutti i file (*.*)"))
        return self._import_paths(paths)

    def importa_cartella(self):
        paths = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not paths:
            return {"chats": [], "errors": []}
        folder = paths[0]
        # una cartella può essere un'esportazione estratta oppure contenere più esportazioni
        if any(f.lower().endswith(".txt") for f in os.listdir(folder)):
            return self._import_paths([folder])
        cands = [os.path.join(folder, f) for f in os.listdir(folder)
                 if os.path.isfile(os.path.join(folder, f)) and wachat.zipfile.is_zipfile(os.path.join(folder, f))]
        return self._import_paths(cands)

    def importa_percorsi(self, paths):
        return self._import_paths(paths)

    def lista(self):
        return [self._info(cid) for cid in self._chats]

    def imposta_io(self, cid: str, me: str):
        c = self._chats[cid]
        c.me = me
        wachat.write_html(c)
        return self._info(cid)

    def rimuovi(self, cid: str):
        self._chats.pop(cid, None)
        shutil.rmtree(os.path.join(self._root, cid), ignore_errors=True)
        return True

    def converti(self, cid: str, embed: bool = True, chiedi: bool = True):
        c = self._chats[cid]
        target = wachat.default_pdf_path(c.source, c.title)
        if chiedi:
            res = self._window.create_file_dialog(
                webview.FileDialog.SAVE, directory=os.path.dirname(target),
                save_filename=os.path.basename(target), file_types=("PDF (*.pdf)",))
            if not res:
                self._status("", False)
                return {"ok": False, "cancelled": True}
            target = res if isinstance(res, str) else res[0]
            if not target.lower().endswith(".pdf"):
                target += ".pdf"
        with self._lock:
            try:
                wachat.convert(c, target, embed=embed, progress=lambda s: self._status(f"{c.title}: {s}"))
                wachat.write_html(c)  # ripristina l'anteprima
            except Exception as e:  # noqa: BLE001
                self._status("", False)
                return {"ok": False, "error": str(e)}
        self._status("", False)
        return {"ok": True, "pdf": target}

    def converti_tutte(self, embed: bool = True):
        res = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not res:
            return {"ok": False, "cancelled": True}
        folder = res[0]
        done, errors = [], []
        for cid, c in list(self._chats.items()):
            target = os.path.join(folder, os.path.basename(wachat.default_pdf_path(c.source, c.title)))
            try:
                with self._lock:
                    wachat.convert(c, target, embed=embed, progress=lambda s, t=c.title: self._status(f"{t}: {s}"))
                done.append(target)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{c.title}: {e}")
        self._status("", False)
        return {"ok": not errors, "pdfs": done, "errors": errors, "folder": folder}

    def apri(self, path: str):
        if os.path.exists(path):
            if os.name == "nt":
                os.startfile(path)  # noqa: S606
            else:
                import subprocess
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        return True

    def mostra_in_cartella(self, path: str):
        if os.name == "nt" and os.path.exists(path):
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            self.apri(os.path.dirname(path))
        return True

    def translations(self):
        return LABELS

    def set_language(self, language):
        if language not in LABELS:
            raise ValueError("Unsupported language")
        self.language = language
        for chat in self._chats.values():
            chat.language = language
            wachat.write_html(chat)
        return True

    def table(self, cid):
        return desktop_exports.records(self._chats[cid])

    def export_document(self, cid, fmt, embed=True, include_hash=True):
        if fmt not in ("pdf", "md", "csv", "tsv", "json"):
            return {"ok": False, "error": "Unsupported format"}
        chat = self._chats[cid]
        chat.language = self.language
        chat.include_hash = include_hash
        if fmt == "pdf":
            return self.converti(cid, embed, True)
        ext = ".txt" if fmt == "tsv" else "." + fmt
        base = os.path.splitext(wachat.default_pdf_path(chat.source, chat.title))[0] + ext
        result = self._window.create_file_dialog(webview.FileDialog.SAVE,
            directory=os.path.dirname(base), save_filename=os.path.basename(base),
            file_types=(fmt.upper() + " (*" + ext + ")",))
        if not result:
            self._status("", False)
            return {"ok": False, "cancelled": True}
        target = result if isinstance(result, str) else result[0]
        if not target.lower().endswith(ext):
            target += ext
        try:
            with self._lock:
                desktop_exports.export(chat, target, fmt, include_hash)
            self._status("", False)
            return {"ok": True, "pdf": target}
        except Exception as e:
            self._status("", False)
            return {"ok": False, "error": str(e)}

    def browser_ok(self):
        return bool(wachat.find_browser())

    def versione(self):
        return APP_VERSION

    def controlla_aggiornamenti(self):
        """Solo su richiesta: legge l'ultima release pubblica su GitHub."""
        return aggiornamenti.versione_nuova(APP_VERSION)

    def apri_pagina_download(self):
        import webbrowser
        webbrowser.open(aggiornamenti.PAGINA)
        return True


def main():
    root = tempfile.mkdtemp(prefix="wachat_app_")
    shutil.copy2(os.path.join(UI_DIR, "ui", "index.html"), os.path.join(root, "index.html"))
    shutil.copy2(os.path.join(UI_DIR, "ui", "icon.png"), os.path.join(root, "icon.png"))
    handler = functools.partial(QuietHandler, directory=root)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    api = Api(root, port)
    window = webview.create_window("BitNBit ChatExport · Vincenzo Ciccarelli", f"http://127.0.0.1:{port}/index.html", js_api=api,
                                   width=1280, height=860, min_size=(900, 600), background_color="#f0f2f5")
    api._window = window

    def on_drop(e):
        files = e.get("dataTransfer", {}).get("files", [])
        paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
        if paths:
            res = api._import_paths(paths)
            window.evaluate_js(f"onImported({json.dumps(res)})")

    def on_loaded():
        window.dom.document.events.dragover += DOMEventHandler(lambda e: None, prevent_default=True)
        window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True)
        start = [a for a in sys.argv[1:] if os.path.exists(a)]
        if start:
            window.evaluate_js(f"onImported({json.dumps(api._import_paths(start))})")

    window.events.loaded += on_loaded
    try:
        webview.start(icon=os.path.join(UI_DIR, "ui", "icon.ico") if os.name == "nt" else None)
    finally:
        server.shutdown()
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
