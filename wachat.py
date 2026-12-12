"""
wachat - converte le esportazioni delle chat WhatsApp in PDF con l'aspetto di WhatsApp.

Uso da riga di comando:
    python wachat.py "Chat WhatsApp con Mario.zip" [altri file...] [--io "Nome"] [--no-embed]

Accetta: lo .zip esportato da WhatsApp (anche senza estensione), la cartella estratta
oppure il solo file .txt (gli allegati vengono cercati accanto al .txt).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from urllib.parse import quote

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = None

from desktop_i18n import LABELS, MONTHS, DAYS

__version__ = "1.0.0"

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]

IMG_EXT = {"jpg", "jpeg", "png", "gif", "webp", "bmp", "heic", "heif"}
AUD_EXT = {"opus", "ogg", "m4a", "mp3", "aac", "amr", "wav"}
VID_EXT = {"mp4", "3gp", "mov", "mkv", "webm", "avi"}

# ---------------------------------------------------------------- parsing

_DATE = r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4}),?\s+(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?\s*([AaPp]\.?\s?[Mm]\.?)?"
RX_ANDROID = re.compile(r"^" + _DATE + r"\s+[-–]\s+(.*)$")
RX_IOS = re.compile(r"^\[" + _DATE + r"\]\s+(.*)$")

RX_ATTACH = [
    re.compile(r"^(?P<f>[^\n<>]+?\.\w{1,5})\s+\((?:file allegato|file attached|archivo adjunto|fichier joint|Datei angehängt|arquivo anexado)\)\s*(?P<cap>.*)$", re.S),
    re.compile(r"^<(?:allegato|attached|adjunto|joint|angehängt|anexado):\s*(?P<f>[^>]+)>\s*(?P<cap>.*)$", re.S),
]
OMITTED = {"<media omessi>", "<media omitted>", "<multimedia omitido>", "<médias omis>",
           "<medien ausgeschlossen>", "immagine omessa", "image omitted", "video omesso",
           "video omitted", "audio omesso", "audio omitted", "sticker omesso", "sticker omitted",
           "documento omesso", "document omitted", "gif omessa", "gif omitted"}
DELETED_ME = {"hai eliminato questo messaggio.", "you deleted this message.", "you deleted this message",
              "eliminaste este mensaje.", "vous avez supprimé ce message."}
DELETED_OTHER = {"questo messaggio è stato eliminato.", "questo messaggio è stato eliminato",
                 "this message was deleted.", "this message was deleted", "se eliminó este mensaje.",
                 "ce message a été supprimé."}
RX_EDITED = re.compile(r"\s*<(?:Questo messaggio è stato modificato|This message was edited|"
                       r"Se editó este mensaje\.?|Ce message a été modifié|Diese Nachricht wurde bearbeitet)>\s*$", re.I)
INVISIBLE = dict.fromkeys(map(ord, "\u200e\u200f\ufeff\u202a\u202c"), None)


@dataclass
class Media:
    name: str
    kind: str                  # image | sticker | audio | voice | video | document
    path: str | None           # percorso assoluto, None se il file non c'è
    size: int = 0
    width: int = 0
    height: int = 0
    duration: float | None = None
    wave: list = field(default_factory=list)
    thumb: str | None = None   # nome file della miniatura (in media/)
    pages: int | None = None


@dataclass
class Message:
    ts: dt.datetime
    sender: str | None         # None = messaggio di sistema
    text: str = ""
    kind: str = "text"         # text | system | media | omitted | deleted | viewonce
    media: Media | None = None
    edited: bool = False


@dataclass
class Chat:
    title: str
    source: str
    workdir: str
    messages: list
    senders: list
    me: str | None
    exporter_deleted: str | None = None
    language: str = "it"
    include_hash: bool = False

    @property
    def is_group(self) -> bool:
        return len(self.senders) > 2

    @property
    def media_dir(self) -> str:
        return os.path.join(self.workdir, "media")


def _clean_title(name: str) -> str:
    name = os.path.splitext(os.path.basename(name))[0] if name.lower().endswith((".zip", ".txt")) else os.path.basename(name)
    for pre in ("Chat WhatsApp con ", "WhatsApp Chat with ", "WhatsApp Chat - ", "Chat de WhatsApp con ",
                "Discussion WhatsApp avec ", "WhatsApp-Chat mit ", "Conversa do WhatsApp com "):
        if name.startswith(pre):
            return name[len(pre):].strip()
    return name.strip(" _") or "Chat"


def _safe_name(name: str) -> str:
    name = os.path.basename(name.replace("\\", "/"))
    return re.sub(r'[<>:"|?*\x00-\x1f]', "_", name) or "file"


def prepare_source(path: str, workdir: str) -> tuple[str, str]:
    """Porta testo e allegati in workdir/media. Ritorna (percorso txt, titolo)."""
    media = os.path.join(workdir, "media")
    os.makedirs(media, exist_ok=True)
    title = None
    if os.path.isdir(path):
        files = [os.path.join(path, f) for f in os.listdir(path)]
        txts = [f for f in files if f.lower().endswith(".txt")]
        if not txts:
            raise ValueError("Nella cartella non c'è nessun file .txt di WhatsApp.")
        txt = max(txts, key=lambda f: ("whatsapp" in f.lower() or "_chat" in f.lower(), os.path.getsize(f)))
        for f in files:
            if os.path.isfile(f) and not os.path.islink(f):
                shutil.copy2(f, os.path.join(media, _safe_name(f)))
        title = os.path.basename(path)
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            txts = [n for n in names if n.lower().endswith(".txt")]
            if not txts:
                raise ValueError("Lo zip non contiene il file .txt della chat.")
            txt_name = max(txts, key=lambda n: ("whatsapp" in n.lower() or "_chat" in n.lower(), z.getinfo(n).file_size))
            if len(names) > 10000 or sum(z.getinfo(n).file_size for n in names) > 1024**3:
                raise ValueError("ZIP exceeds the limit: 10,000 files / 1 GiB uncompressed.")
            seen = set()
            for n in names:
                parts = n.replace("\\", "/").split("/")
                safe = _safe_name(n).casefold()
                if ".." in parts or n.startswith(("/", "\\")) or ":" in n or safe in seen:
                    raise ValueError("Unsafe or duplicate ZIP filename: " + n)
                seen.add(safe)
            for n in names:
                with z.open(n) as src, open(os.path.join(media, _safe_name(n)), "wb") as dst:
                    shutil.copyfileobj(src, dst)
            txt = os.path.join(media, _safe_name(txt_name))
            title = os.path.basename(path) if "_chat" in txt_name.lower() else txt_name
    elif path.lower().endswith(".txt"):
        folder = os.path.dirname(os.path.abspath(path))
        txt = os.path.join(media, _safe_name(path))
        shutil.copy2(path, txt)
        with open(txt, encoding="utf-8-sig", errors="replace") as fh:
            content = fh.read()
        for m in re.finditer(r"([\w\-. ]+\.\w{2,5})\s+\(file|<\w+:\s*([^>]+)>", content):
            fn = (m.group(1) or m.group(2) or "").strip().translate(INVISIBLE)
            src = os.path.join(folder, _safe_name(fn))
            if fn and os.path.isfile(src) and not os.path.islink(src):
                shutil.copy2(src, os.path.join(media, _safe_name(fn)))
        title = path
    else:
        raise ValueError("Formato non riconosciuto: serve lo .zip esportato da WhatsApp, la cartella o il .txt.")
    return txt, _clean_title(title)


def _to_dt(g, dayfirst: bool) -> dt.datetime:
    a, b, y, hh, mm, ss, ampm = g
    d, m = (int(a), int(b)) if dayfirst else (int(b), int(a))
    y = int(y)
    if y < 100:
        y += 2000
    hh = int(hh)
    if ampm:
        p = ampm.lower().replace(".", "").replace(" ", "")
        if p == "pm" and hh < 12:
            hh += 12
        if p == "am" and hh == 12:
            hh = 0
    return dt.datetime(y, m, d, hh, int(mm), int(ss or 0))


def parse_text(content: str):
    content = content.replace("\r\n", "\n").replace("\r", "\n").replace("\u202f", " ").replace("\xa0", " ")
    raw = []  # [groups, rest, [continuations]]
    for line in content.split("\n"):
        clean = line.translate(INVISIBLE)
        m = RX_ANDROID.match(clean) or RX_IOS.match(clean)
        if m:
            raw.append([m.groups()[:7], m.group(8), []])
        elif raw:
            raw[-1][2].append(line.translate(INVISIBLE))
    if not raw:
        raise ValueError("Non ho riconosciuto il formato della chat (nessuna riga con data e ora).")
    firsts = [int(r[0][0]) for r in raw]
    seconds = [int(r[0][1]) for r in raw]
    dayfirst = not (max(seconds) > 12 and max(firsts) <= 12)
    out = []
    for g, rest, cont in raw:
        try:
            ts = _to_dt(g, dayfirst)
        except ValueError:
            ts = _to_dt(g, not dayfirst)
        sender, body = None, rest
        if ": " in rest:
            s, b = rest.split(": ", 1)
            if 0 < len(s) <= 80:
                sender, body = s.strip(), b
        elif rest.endswith(":"):
            sender, body = rest[:-1].strip(), ""
        body = "\n".join([body] + cont).rstrip()
        out.append((ts, sender, body))
    return out


# ---------------------------------------------------------------- media analysis

def _ogg_info(path: str):
    with open(path, "rb") as fh:
        data = fh.read()
    pos, packets, cur, last_gran = 0, [], 0, 0
    while True:
        i = data.find(b"OggS", pos)
        if i < 0 or i + 27 > len(data):
            break
        gran = struct.unpack_from("<q", data, i + 6)[0]
        nseg = data[i + 26]
        segs = data[i + 27:i + 27 + nseg]
        if gran > 0:
            last_gran = gran
        for s in segs:
            cur += s
            if s < 255:
                packets.append(cur)
                cur = 0
        pos = i + 27 + nseg + sum(segs)
    preskip = 0
    h = data.find(b"OpusHead")
    if h >= 0 and h + 12 <= len(data):
        preskip = struct.unpack_from("<H", data, h + 10)[0]
        rate = 48000
    else:
        v = data.find(b"\x01vorbis")
        rate = struct.unpack_from("<I", data, v + 12)[0] if v >= 0 else 48000
    dur = max(0.0, (last_gran - preskip) / rate) if last_gran else None
    return dur, packets[2:]


def _mp4_duration(path: str):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        i = data.find(b"mvhd")
        if i < 0:
            return None
        if data[i + 4] == 1:
            scale = struct.unpack_from(">I", data, i + 24)[0]
            dur = struct.unpack_from(">Q", data, i + 28)[0]
        else:
            scale = struct.unpack_from(">I", data, i + 16)[0]
            dur = struct.unpack_from(">I", data, i + 20)[0]
        return dur / scale if scale else None
    except Exception:
        return None


def _which(name: str):
    p = shutil.which(name)
    if p:
        return p
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin", name + (".exe" if os.name == "nt" else ""))
    return here if os.path.isfile(here) else None


def _ffprobe_duration(path: str):
    exe = _which("ffprobe")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=30, **_nowindow())
        return float(r.stdout.strip())
    except Exception:
        return None


def _nowindow():
    if os.name == "nt":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def _wave_from(values, bars=36):
    if not values:
        return []
    n = len(values)
    chunks = [values[int(k * n / bars):max(int((k + 1) * n / bars), int(k * n / bars) + 1)] for k in range(bars)]
    means = [sum(c) / len(c) for c in chunks if c]
    lo, hi = min(means), max(means)
    span = (hi - lo) or 1
    return [round(18 + 82 * (v - lo) / span) for v in means]


def _wave_fallback(path: str, bars=36):
    h = hashlib.sha256(os.path.basename(path).encode()).digest()
    return [20 + (h[i % len(h)] * 7 + i * 13) % 75 for i in range(bars)]


def analyze_media(name: str, media_dir: str) -> Media:
    path = os.path.join(media_dir, _safe_name(name))
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    upper = name.upper()
    if ext in IMG_EXT:
        kind = "sticker" if upper.startswith("STK-") or (ext == "webp" and "STK" in upper) else "image"
    elif ext in AUD_EXT:
        kind = "voice" if upper.startswith("PTT-") or ext == "opus" else "audio"
    elif ext in VID_EXT:
        kind = "video"
    else:
        kind = "document"
    if not os.path.isfile(path):
        return Media(name=name, kind=kind, path=None)
    md = Media(name=name, kind=kind, path=path, size=os.path.getsize(path))
    try:
        if kind in ("image", "sticker") and Image is not None:
            if ext in ("heic", "heif"):
                try:
                    import pillow_heif
                    pillow_heif.register_heif_opener()
                    jpg = os.path.splitext(path)[0] + "_conv.jpg"
                    with Image.open(path) as im:
                        ImageOps.exif_transpose(im).convert("RGB").save(jpg, quality=92)
                    md.thumb = os.path.basename(jpg)
                    path = jpg
                except Exception:
                    pass
            with Image.open(path) as im:
                w, h = im.size
                try:
                    if im.getexif().get(274, 1) in (5, 6, 7, 8):
                        w, h = h, w
                except Exception:
                    pass
            md.width, md.height = w, h
        elif kind in ("voice", "audio"):
            if ext in ("opus", "ogg"):
                md.duration, packets = _ogg_info(path)
                md.wave = _wave_from(packets)
            if md.duration is None:
                md.duration = _ffprobe_duration(path)
            if not md.wave:
                md.wave = _wave_fallback(path)
        elif kind == "video":
            md.duration = _mp4_duration(path) if ext in ("mp4", "mov", "3gp") else None
            if md.duration is None:
                md.duration = _ffprobe_duration(path)
            ff = _which("ffmpeg")
            if ff:
                thumb = os.path.join(media_dir, "_thumb_" + os.path.splitext(_safe_name(name))[0] + ".jpg")
                t = min(1.0, (md.duration or 2) / 3)
                subprocess.run([ff, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                                "-vf", "scale='min(720,iw)':-2", thumb], capture_output=True, timeout=60, **_nowindow())
                if os.path.isfile(thumb):
                    md.thumb = os.path.basename(thumb)
                    if Image is not None:
                        with Image.open(thumb) as im:
                            md.width, md.height = im.size
        elif kind == "document" and ext == "pdf":
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(path)
            try:
                md.pages = len(doc)
                if len(doc):
                    page = doc[0]
                    bitmap = page.render(scale=1)
                    thumb = os.path.join(media_dir, "_thumb_" + os.path.splitext(_safe_name(name))[0] + ".png")
                    bitmap.to_pil().save(thumb)
                    md.thumb = os.path.basename(thumb)
                    md.width, md.height = bitmap.width, bitmap.height
                    bitmap.close()
                    page.close()
            finally:
                doc.close()
    except Exception:
        pass
    return md


# ---------------------------------------------------------------- load

def load_chat(path: str, workdir: str | None = None, me: str | None = None) -> Chat:
    workdir = workdir or tempfile.mkdtemp(prefix="wachat_")
    txt, title = prepare_source(path, workdir)
    with open(txt, encoding="utf-8-sig", errors="replace") as fh:
        rows = parse_text(fh.read())
    media_dir = os.path.join(workdir, "media")
    messages, senders, deleted_by = [], [], None
    for ts, sender, body in rows:
        if sender is None:
            messages.append(Message(ts, None, body, "system"))
            continue
        if sender not in senders:
            senders.append(sender)
        msg = Message(ts, sender)
        if RX_EDITED.search(body):
            msg.edited = True
            body = RX_EDITED.sub("", body)
        low = body.strip().lower()
        att = None
        for rx in RX_ATTACH:
            att = rx.match(body.strip())
            if att:
                break
        if att:
            msg.kind = "media"
            msg.media = analyze_media(att.group("f").strip(), media_dir)
            msg.text = att.group("cap").strip()
        elif low in OMITTED:
            msg.kind = "omitted"
        elif low in DELETED_ME:
            msg.kind = "deleted"
            msg.text = "Hai eliminato questo messaggio"
            deleted_by = sender
        elif low in DELETED_OTHER:
            msg.kind = "deleted"
            msg.text = "Questo messaggio è stato eliminato"
        elif low == "null":
            msg.kind = "viewonce"
        else:
            msg.text = body
        messages.append(msg)
    if me is None or me not in senders:
        me = guess_me(senders, title, deleted_by)
    return Chat(title=title, source=os.path.abspath(path), workdir=workdir, messages=messages,
                senders=senders, me=me, exporter_deleted=deleted_by)


def guess_me(senders, title, deleted_by):
    if deleted_by:
        return deleted_by
    others = [s for s in senders if s != title]
    if len(senders) <= 2 and title in senders and others:
        return others[0]
    if len(senders) == 2:
        return senders[1]
    return senders[0] if senders else None


# ---------------------------------------------------------------- html

TAIL_IN = ("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 13'>"
           "<path fill='%23ffffff' d='M1.533 3.568 8 12.193V1H2.812C1.042 1 .474 2.156 1.533 3.568z'/></svg>")
TAIL_OUT = ("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 13'>"
            "<path fill='%23d9fdd3' d='M5.188 1H0v11.193l6.467-8.625C7.526 2.156 6.958 1 5.188 1z'/></svg>")
TICKS = ("<svg class='ticks' viewBox='0 0 16 11' width='16' height='11'><path fill='currentColor' d='M11.071.653a.457.457 0 0 0-.304-.102."
         "493.493 0 0 0-.381.178l-6.19 7.636-2.405-2.272a.463.463 0 0 0-.336-.146.47.47 0 0 0-.343.146l-.311.31a.445.445 0 0 0-.14.337"
         "c0 .136.047.25.14.343l2.996 2.996a.724.724 0 0 0 .501.203.697.697 0 0 0 .546-.266l6.646-8.417a.497.497 0 0 0 .108-.299.441.441 "
         "0 0 0-.19-.374l-.337-.273zm-2.12 7.807-.313-.294 6.636-8.208a.497.497 0 0 1 .38-.178.457.457 0 0 1 .305.102l.336.273c.122.1.19"
         ".23.19.374a.497.497 0 0 1-.108.299l-6.646 8.417a.697.697 0 0 1-.546.266.724.724 0 0 1-.501-.203l-.465-.465.732-.383z'/></svg>")
PLAY = "<svg viewBox='0 0 24 24' width='34' height='34'><path fill='currentColor' d='M8 5.14v14l11-7-11-7z'/></svg>"
PAUSE = "<svg viewBox='0 0 24 24' width='34' height='34'><path fill='currentColor' d='M6 19h4V5H6v14zm8-14v14h4V5h-4z'/></svg>"
MIC = ("<svg viewBox='0 0 24 24' width='18' height='18'><path fill='currentColor' d='M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6"
       "c0 1.66 1.34 3 3 3zm5.3-3c0 3-2.54 5.1-5.3 5.1S6.7 14 6.7 11H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c3.28-.48 6-3.3 6-6.72h-1.7z'/></svg>")
BAN = ("<svg viewBox='0 0 24 24' width='16' height='16'><path fill='currentColor' d='M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2c1.85 0 "
       "3.55.63 4.9 1.69L5.69 16.9A7.95 7.95 0 0 1 4 12c0-4.42 3.58-8 8-8zm0 16c-1.85 0-3.55-.63-4.9-1.69L18.31 7.1A7.95 7.95 0 0 1 20 12"
       "c0 4.42-3.58 8-8 8z'/></svg>")
CLIP = ("<svg viewBox='0 0 24 24' width='16' height='16'><path fill='currentColor' d='M16.5 6v11.5a4 4 0 0 1-8 0V5a2.5 2.5 0 0 1 5 0v10.5"
        "a1 1 0 0 1-2 0V6H10v9.5a2.5 2.5 0 0 0 5 0V5a4 4 0 0 0-8 0v12.5a5.5 5.5 0 0 0 11 0V6h-1.5z'/></svg>")
CAM = ("<svg viewBox='0 0 24 24' width='16' height='16'><path fill='currentColor' d='M17 10.5V7a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v10a1 1 0 0 0 1 "
       "1h12a1 1 0 0 0 1-1v-3.5l4 4v-11l-4 4z'/></svg>")

SENDER_COLORS = ["#06cf9c", "#e542a3", "#7f66ff", "#fc9775", "#53bdeb", "#ffbc38", "#02a698", "#d3396d",
                 "#a5b337", "#5e47de", "#fa6533", "#1f7aec"]

CSS = r"""
@page { size: __PAGE__; margin: 0; }
:root { --bg:#efeae2; --out:#d9fdd3; --in:#ffffff; --text:#111b21; --meta:#667781; --link:#027eb5; --hdr:#f0f2f5; }
* { box-sizing: border-box; }
html, body { margin:0; padding:0; background:var(--bg); -webkit-print-color-adjust:exact; print-color-adjust:exact; }
body { font-family:"Segoe UI","Helvetica Neue",Helvetica,Arial,"Segoe UI Emoji","Apple Color Emoji","Noto Color Emoji",sans-serif;
       font-size:14.2px; line-height:19px; color:var(--text); }
@media screen { body { background:var(--bg) __WALL__; } }
.topbar { position:fixed; top:0; left:0; right:0; height:59px; background:var(--hdr); display:flex; align-items:center;
          gap:13px; padding:0 18px; border-bottom:1px solid #d1d7db; z-index:10; }
.topbar .back { color:#54656f; font-size:22px; }
.avatar { width:40px; height:40px; border-radius:50%; flex:none; display:flex; align-items:center; justify-content:center;
          color:#fff; font-weight:600; font-size:16px; }
.tname { font-size:16px; font-weight:600; line-height:21px; }
.tsub { font-size:12.5px; color:var(--meta); line-height:17px; }
table.layout { width:100%; border-collapse:collapse; border-spacing:0; }
table.layout > * > tr > td { padding:0; }
.hspace { height:74px; } .fspace { height:34px; }
.chat { max-width:780px; margin:0 auto; padding:0 34px; }
.day { text-align:center; margin:14px 0 10px; break-after:avoid; page-break-after:avoid; }
.day span { display:inline-block; background:#fff; color:#54656f; font-size:12.5px; padding:5px 12px 6px; border-radius:7.5px;
            box-shadow:0 1px .5px rgba(11,20,26,.13); }
.sys { text-align:center; margin:8px auto; max-width:85%; break-inside:avoid; }
.sys span { display:inline-block; background:#ffeecd; color:#54656f; font-size:12.5px; line-height:17px; padding:5px 12px 6px;
            border-radius:7.5px; box-shadow:0 1px .5px rgba(11,20,26,.13); }
.row { display:flex; margin:2px 0; break-inside:avoid; page-break-inside:avoid; }
.row.out { justify-content:flex-end; }
.row.first { margin-top:9px; }
.bubble { position:relative; max-width:72%; min-width:64px; padding:6px 7px 7px 9px; border-radius:7.5px; background:var(--in);
          box-shadow:0 1px .5px rgba(11,20,26,.13); overflow-wrap:anywhere; }
.out .bubble { background:var(--out); }
.first.in .bubble { border-top-left-radius:0; }
.first.out .bubble { border-top-right-radius:0; }
.first.in .bubble::before, .first.out .bubble::before { content:""; position:absolute; top:0; width:8px; height:13px; }
.first.in .bubble::before { left:-8px; background:url("__TAILIN__") no-repeat; }
.first.out .bubble::before { right:-8px; background:url("__TAILOUT__") no-repeat; }
.sender { font-size:12.8px; font-weight:600; line-height:20px; margin-top:-2px; }
.text { white-space:pre-wrap; }
.text a { color:var(--link); text-decoration:none; }
.text code { font-family:Consolas,"Courier New",monospace; font-size:13px; }
.jumbo { font-size:40px; line-height:48px; }
.meta { float:right; position:relative; top:6px; margin:-4px 0 -3px 12px; font-size:11px; line-height:15px; color:var(--meta);
        white-space:nowrap; display:inline-flex; align-items:center; gap:3px; }
.meta .ticks { color:#53bdeb; margin-left:2px; }
.meta.block { float:none; display:flex; justify-content:flex-end; top:0; margin:2px 0 -3px; }
.media-wrap { position:relative; margin:-3px -4px -4px -6px; }
.bubble.hasmedia { padding:3px 3px 3px 3px; }
.bubble.hasmedia .sender { padding:2px 6px 0; }
.bubble.hasmedia .cap { padding:5px 4px 2px 6px; }
.photo { display:block; border-radius:6px; background:#cfd4d6; object-fit:cover; cursor:zoom-in; }
.overmeta { position:absolute; right:6px; bottom:5px; color:#fff; font-size:11px; display:inline-flex; gap:3px; align-items:center;
            text-shadow:0 1px 1px rgba(0,0,0,.5); background:linear-gradient(to top, rgba(0,0,0,.35), rgba(0,0,0,0)); padding:6px 4px 1px 14px;
            border-radius:0 0 6px 0; }
.overmeta .ticks { color:#fff; }
.sticker { background:none !important; box-shadow:none !important; padding:0 !important; }
.sticker img { width:150px; height:auto; display:block; }
.sticker .meta { float:none; display:flex; justify-content:flex-end; background:rgba(255,255,255,.8); border-radius:6px; padding:1px 5px; top:0; margin:2px 0 0 auto; width:max-content; }
.voice { display:flex; align-items:center; gap:8px; width:310px; max-width:100%; padding:2px 2px 0 0; }
.voice .play { color:#54656f; width:34px; flex:none; cursor:pointer; display:flex; }
.voice .play .pa { display:none; }
.voice.playing .play .pl { display:none; } .voice.playing .play .pa { display:flex; }
.voice .wv { flex:1; position:relative; }
.voice .bars { display:flex; align-items:center; gap:2px; height:30px; cursor:pointer; }
.voice .bars i { display:block; width:3px; border-radius:2px; background:#aebac1; }
.out .voice .bars i { background:#95b39a; }
.voice .bars i.on { background:#34b7f1 !important; }
.voice .vfoot { display:flex; justify-content:space-between; font-size:11px; color:var(--meta); line-height:14px; margin-top:2px; }
.voice .vav { width:46px; height:46px; border-radius:50%; flex:none; position:relative; display:flex; align-items:center;
              justify-content:center; color:#fff; font-weight:600; font-size:17px; }
.voice .vav .mic { position:absolute; bottom:-3px; left:-5px; color:#53bdeb; display:flex; }
.out .voice .vav .mic { left:auto; right:-5px; }
.fname { font-size:10.5px; color:#8696a0; margin-top:3px; display:flex; align-items:center; gap:3px; white-space:nowrap; }
.video .vplay { position:absolute; left:50%; top:50%; width:56px; height:56px; margin:-28px 0 0 -28px; border-radius:50%;
                background:rgba(11,20,26,.45); color:#fff; display:flex; align-items:center; justify-content:center; cursor:pointer; }
.video .vdur { position:absolute; left:8px; bottom:6px; color:#fff; font-size:11px; display:flex; gap:4px; align-items:center;
               text-shadow:0 1px 1px rgba(0,0,0,.6); }
.novid { width:300px; height:170px; background:#1f2c33; border-radius:6px; }
.doc { width:320px; max-width:100%; }
.doc .prev { display:block; width:100%; height:130px; object-fit:cover; object-position:top; border-radius:6px 6px 0 0; }
.doc .box { display:flex; gap:10px; align-items:center; background:rgba(0,0,0,.04); border-radius:6px; padding:10px; }
.doc .prev + .box { border-radius:0 0 6px 6px; }
.doc .ico { width:30px; height:38px; border-radius:3px; flex:none; background:#e2e6e8; color:#fff; font-size:9px; font-weight:700;
            display:flex; align-items:flex-end; justify-content:center; padding-bottom:4px; }
.doc .ico.pdf { background:#e53935; } .doc .ico.doc_ { background:#1e88e5; } .doc .ico.xls { background:#43a047; }
.doc .dn { font-size:14px; line-height:19px; overflow-wrap:anywhere; }
.doc .ds { font-size:12px; color:var(--meta); }
.doc a { color:inherit; text-decoration:none; }
.note { color:var(--meta); font-style:italic; display:inline-flex; gap:5px; align-items:center; }
.lightbox { display:none; position:fixed; inset:0; background:rgba(11,20,26,.92); z-index:50; align-items:center; justify-content:center; }
.lightbox.on { display:flex; }
.lightbox img, .lightbox video { max-width:94vw; max-height:92vh; box-shadow:0 2px 20px rgba(0,0,0,.5); }
.lightbox .x { position:absolute; top:12px; right:22px; color:#fff; font-size:32px; cursor:pointer; }
@media print { .lightbox, audio { display:none !important; } .photo { cursor:default; } }
@media screen { .embedded .topbar { display:none; } .embedded .hspace { height:12px; } }
"""

WALL = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120'><g fill='none' "
        "stroke='%23d7cfc4' stroke-width='1.1' opacity='.4'><circle cx='20' cy='22' r='7'/><path d='M70 15l8 8-8 8-8-8z'/>"
        "<path d='M95 70c6 0 10 4 10 10s-4 10-10 10'/><rect x='18' y='75' width='14' height='10' rx='2'/>"
        "<path d='M55 95l10 0M60 90l0 10'/><path d='M40 50q5-8 10 0t10 0'/></g></svg>\")")

JS = r"""
(function(){
  if (window.top !== window.self) document.documentElement.classList.add('embedded');
  var lb=document.getElementById('lb'), lbc=document.getElementById('lbc');
  function close(){ lb.classList.remove('on'); lbc.innerHTML=''; }
  if(lb){ lb.addEventListener('click', function(e){ if(e.target===lb||e.target.classList.contains('x')) close(); });
          document.addEventListener('keydown', function(e){ if(e.key==='Escape') close(); }); }
  document.querySelectorAll('img.photo[data-full]').forEach(function(im){
    im.addEventListener('click', function(){ lbc.innerHTML='<img src="'+im.dataset.full+'">'; lb.classList.add('on'); });
  });
  document.querySelectorAll('[data-video]').forEach(function(el){
    el.addEventListener('click', function(){ lbc.innerHTML='<video controls autoplay src="'+el.dataset.video+'"></video>'; lb.classList.add('on'); });
  });
  var current=null;
  function fmt(s){ s=Math.max(0,Math.floor(s)); return Math.floor(s/60)+':'+('0'+(s%60)).slice(-2); }
  document.querySelectorAll('.voice[data-src]').forEach(function(v){
    var a=null, bars=v.querySelectorAll('.bars i'), dur=v.querySelector('.dur'), total=dur?dur.textContent:'';
    function upd(){ var p=a&&a.duration?a.currentTime/a.duration:0; var k=Math.round(p*bars.length);
      bars.forEach(function(b,i){ b.classList.toggle('on', i<k); }); if(dur) dur.textContent = a&&a.currentTime>0? fmt(a.currentTime): total; }
    function ensure(){ if(!a){ a=new Audio(v.dataset.src); a.addEventListener('timeupdate',upd);
      a.addEventListener('ended',function(){ v.classList.remove('playing'); a.currentTime=0; upd(); }); } }
    v.querySelector('.play').addEventListener('click', function(){
      ensure(); if(current && current!==a){ current.pause(); document.querySelectorAll('.voice.playing').forEach(function(x){x.classList.remove('playing');}); }
      if(a.paused){ a.play(); v.classList.add('playing'); current=a; } else { a.pause(); v.classList.remove('playing'); } });
    v.querySelector('.bars').addEventListener('click', function(e){ ensure(); var r=this.getBoundingClientRect();
      var go=function(){ a.currentTime=(e.clientX-r.left)/r.width*a.duration; upd(); };
      if(a.readyState>0) go(); else a.addEventListener('loadedmetadata', go, {once:true}); });
  });
})();
"""


def _color_for(name: str) -> str:
    return SENDER_COLORS[int(hashlib.md5(name.encode("utf-8")).hexdigest(), 16) % len(SENDER_COLORS)]


def _initials(name: str) -> str:
    words = [w for w in re.split(r"[\s~._\-]+", name) if w and w[0].isalnum()]
    if not words:
        return "?"
    return (words[0][0] + (words[1][0] if len(words) > 1 else "")).upper()


def _hsize(n: int) -> str:
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


def _mmss(sec) -> str:
    if sec is None:
        return "–:––"
    sec = int(round(sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def day_label(d: dt.date, language="it") -> str:
    return f"{DAYS[language][d.weekday()]} {d.day} {MONTHS[language][d.month - 1]} {d.year}"


RX_URL = re.compile(r"(https?://[^\s<]+[^\s<.,;:!?)\]'\"]|www\.[^\s<]+[^\s<.,;:!?)\]'\"])")
RX_EMOJI_ONLY = re.compile(r"^[\s\u200d\ufe0f\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2190-\u21FF\u2300-\u23FF\u3030\u303D\u3297\u3299\u00A9\u00AE\u203C\u2049\u2122\u2139\U000E0020-\U000E007F]+$")


def format_text(text: str) -> str:
    """Escape HTML + formattazione WhatsApp (*grassetto*, _corsivo_, ~barrato~, ```mono```) + link."""
    parts, last = [], 0
    for m in RX_URL.finditer(text):
        parts.append(("t", text[last:m.start()]))
        parts.append(("u", m.group(0)))
        last = m.end()
    parts.append(("t", text[last:]))
    out = []
    for kind, s in parts:
        if kind == "u":
            href = s if s.startswith("http") else "http://" + s
            out.append(f'<a href="{html.escape(href)}">{html.escape(s)}</a>')
            continue
        s = html.escape(s, quote=False)
        s = re.sub(r"```(.+?)```", r"<code>\1</code>", s, flags=re.S)
        s = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"<b>\1</b>", s)
        s = re.sub(r"(?<![\w_])_(?!\s)([^_\n]+?)(?<!\s)_(?![\w_])", r"<i>\1</i>", s)
        s = re.sub(r"(?<![\w~])~(?!\s)([^~\n]+?)(?<!\s)~(?![\w~])", r"<s>\1</s>", s)
        out.append(s)
    return "".join(out)


def _fit(w, h, maxw, maxh):
    if not w or not h:
        return maxw, int(maxw * 0.75)
    k = min(maxw / w, maxh / h, 1.0 if w > 240 else maxw / w)
    return max(int(w * k), 120), max(int(h * k), 60)


def _src(name: str) -> str:
    return "media/" + quote(name)


def render_html(chat: Chat, page: str = "A4") -> str:
    E = html.escape
    labels = LABELS[chat.language]
    me = chat.me
    msgs = chat.messages
    real = [m for m in msgs if m.sender]
    first_ts = (real or msgs)[0].ts if msgs else None
    last_ts = (real or msgs)[-1].ts if msgs else None
    other = [s for s in chat.senders if s != me]
    head_name = chat.title
    sub = f"{len(real)} {labels['messages']}"
    if first_ts:
        sub += f" · {labels['from']} {first_ts:%d/%m/%Y} {labels['to']} {last_ts:%d/%m/%Y}"
    if chat.is_group:
        sub = ", ".join(chat.senders[:6]) + (" e altri" if len(chat.senders) > 6 else "") + " · " + sub
    av_col = _color_for(head_name)
    css = (CSS.replace("__PAGE__", "A4" if page == "A4" else page).replace("__TAILIN__", TAIL_IN)
           .replace("__TAILOUT__", TAIL_OUT).replace("__WALL__", WALL))
    b = [f"<!DOCTYPE html><html lang='{chat.language}'><head><meta charset='utf-8'><title>{E(chat.title)}</title>"
         f"<meta name='viewport' content='width=device-width, initial-scale=1'><style>{css}</style></head><body>",
         f"<div class='topbar'><span class='back'>&#8592;</span><div class='avatar' style='background:{av_col}'>{E(_initials(head_name))}</div>"
         f"<div><div class='tname'>{E(head_name)}</div><div class='tsub'>{E(sub)}</div></div></div>",
         "<table class='layout'><thead><tr><td><div class='hspace'></div></td></tr></thead>"
         "<tfoot><tr><td><div class='fspace'></div></td></tr></tfoot><tbody><tr><td><div class='chat'>"]
    if chat.include_hash:
        from desktop_exports import fingerprint
        b.append(f"<div class='sys'><span>SHA-256 · {fingerprint(chat)}</span></div>")
    prev_day, prev_sender = None, object()
    for m in msgs:
        d = m.ts.date()
        if d != prev_day:
            b.append(f"<div class='day' data-day='{d.isoformat()}'><span>{E(day_label(d, chat.language))}</span></div>")
            prev_day, prev_sender = d, object()
        if m.sender is None:
            txt = m.text.replace("*Scopri di più*", "").replace("Tap to learn more.", "").strip()
            b.append(f"<div class='sys'><span>{format_text(txt)}</span></div>")
            prev_sender = object()
            continue
        out = m.sender == me
        first = m.sender != prev_sender
        prev_sender = m.sender
        cls = ("out" if out else "in") + (" first" if first else "")
        ticks = TICKS if out else ""
        edited = f"<span>{labels['edited']}</span>" if m.edited else ""
        meta_inner = f"{edited}<span>{m.ts:%H:%M}</span>{ticks}"
        meta = f"<span class='meta'>{meta_inner}</span>"
        sender_html = ""
        if chat.is_group and not out and first:
            sender_html = f"<div class='sender' style='color:{_color_for(m.sender)}'>{E(m.sender)}</div>"
        bubble_cls, body = "bubble", ""
        if m.kind == "text":
            t = m.text
            if RX_EMOJI_ONLY.match(t) and len(t.strip()) <= 12:
                body = f"<div class='text jumbo'>{E(t.strip())}{meta}</div>"
            else:
                body = f"<div class='text'>{format_text(t)}{meta}</div>"
        elif m.kind == "deleted":
            body = f"<div class='text'><span class='note'>{BAN}{E(m.text)}</span>{meta}</div>"
        elif m.kind == "omitted":
            body = f"<div class='text'><span class='note'>{CLIP}{labels['omitted']}</span>{meta}</div>"
        elif m.kind == "viewonce":
            body = f"<div class='text'><span class='note'>{CAM}{labels['once']}</span>{meta}</div>"
        elif m.kind == "media":
            bubble_cls, body = _render_media(m, out, meta, meta_inner, sender_html)
            sender_html = "" if bubble_cls.startswith("bubble sticker") else sender_html
        b.append(f"<div class='row {cls}'><div class='{bubble_cls}'>{sender_html}{body}</div></div>")
    b.append("</div></td></tr></tbody></table>")
    b.append("<div class='lightbox' id='lb'><span class='x'>&times;</span><div id='lbc'></div></div>")
    b.append(f"<script>{JS}</script></body></html>")
    return "".join(b)


def _render_media(m: Message, out: bool, meta: str, meta_inner: str, sender_html: str):
    E = html.escape
    md = m.media
    cap = f"<div class='text cap'>{format_text(m.text)}{meta}</div>" if m.text else ""
    fn_line = f"<div class='fname'>{CLIP}<span>{E(md.name)}</span></div>"
    if md.path is None:
        body = (f"<div class='text'><span class='note'>{CLIP}{E(md.name)} (file non presente nell'esportazione)</span>"
                f"{'' if m.text else meta}</div>{cap}")
        return "bubble", body
    if md.kind == "sticker":
        src = _src(md.thumb or md.name)
        return "bubble sticker", f"<img src='{src}'><span class='meta'>{meta_inner}</span>"
    if md.kind == "image":
        src = _src(md.thumb or md.name)
        w, h = _fit(md.width, md.height, 330, 440)
        over = "" if m.text else f"<span class='overmeta'>{meta_inner}</span>"
        return ("bubble hasmedia",
                f"<div class='media-wrap'><img class='photo' src='{src}' data-full='{src}' style='width:{w}px;height:{h}px'>"
                f"{over}</div>{cap}")
    if md.kind in ("voice", "audio"):
        bars = "".join(f"<i style='height:{max(3, round(v * 0.28))}px'></i>" for v in md.wave)
        av = _color_for(m.sender or "")
        avatar = (f"<div class='vav' style='background:{av}'>{E(_initials(m.sender or ''))}"
                  f"<span class='mic'>{MIC}</span></div>") if md.kind == "voice" else \
                 (f"<div class='vav' style='background:#ff9800'>&#9835;</div>")
        player = (f"<div class='play'><span class='pl'>{PLAY}</span><span class='pa'>{PAUSE}</span></div>"
                  f"<div class='wv'><div class='bars'>{bars}</div>"
                  f"<div class='vfoot'><span class='dur'>{_mmss(md.duration)}</span><span class='meta' style='float:none;top:0;margin:0'>{meta_inner}</span></div></div>")
        inner = (avatar + player) if not out else (player + avatar)
        return "bubble", f"<div class='voice' data-src='{_src(md.name)}'>{inner}</div>{fn_line}{cap.replace(meta, '') if cap else ''}"
    if md.kind == "video":
        if md.thumb:
            w, h = _fit(md.width, md.height, 330, 400)
            pic = f"<img class='photo' src='{_src(md.thumb)}' style='width:{w}px;height:{h}px;cursor:pointer'>"
        else:
            pic = "<div class='novid'></div>"
        over = "" if m.text else f"<span class='overmeta'>{meta_inner}</span>"
        return ("bubble hasmedia",
                f"<div class='media-wrap video' data-video='{_src(md.name)}'>{pic}<div class='vplay'>{PLAY}</div>"
                f"<div class='vdur'>{CAM}{_mmss(md.duration)}</div>{over}</div>"
                f"<div style='padding:0 4px'>{fn_line}</div>{cap}")
    # documento
    ext = md.name.rsplit(".", 1)[-1].lower() if "." in md.name else "file"
    icls = {"pdf": "pdf", "doc": "doc_", "docx": "doc_", "xls": "xls", "xlsx": "xls", "csv": "xls"}.get(ext, "")
    info = []
    if md.pages:
        info.append(f"{md.pages} pagin{'a' if md.pages == 1 else 'e'}")
    info += [ext.upper(), _hsize(md.size)]
    prev = f"<img class='prev' src='{_src(md.thumb)}'>" if md.thumb else ""
    tail = cap if cap else f"<div class='meta block'>{meta_inner}</div>"
    body = (f"<div class='doc'><a href='{_src(md.name)}' target='_blank'>{prev}<div class='box'><div class='ico {icls}'>{E(ext.upper()[:4])}</div>"
            f"<div><div class='dn'>{E(md.name)}</div><div class='ds'>{' · '.join(info)}</div></div></div></a></div>{tail}")
    return "bubble", body


def write_html(chat: Chat, page: str = "A4") -> str:
    path = os.path.join(chat.workdir, "chat.html")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_html(chat, page))
    return path


# ---------------------------------------------------------------- pdf

def find_browser():
    env = os.environ.get("WACHAT_BROWSER")
    cands = [env] if env else []
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                     os.environ.get("LOCALAPPDATA", "")):
            cands += [os.path.join(base, r"Microsoft\Edge\Application\msedge.exe"),
                      os.path.join(base, r"Google\Chrome\Application\chrome.exe")]
    elif sys.platform == "darwin":
        cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                  "/Applications/Chromium.app/Contents/MacOS/Chromium"]
    for n in ("msedge", "chrome", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        p = shutil.which(n)
        if p:
            cands.append(p)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def html_to_pdf(html_path: str, pdf_path: str, timeout: int = 600):
    browser = find_browser()
    if not browser:
        raise RuntimeError("Serve Microsoft Edge o Google Chrome installato per creare il PDF.")
    profile = tempfile.mkdtemp(prefix="wachat_prof_")
    tmp_pdf = os.path.join(os.path.dirname(html_path), "_out.pdf")
    if os.path.exists(tmp_pdf):
        os.remove(tmp_pdf)
    url = "file:///" + quote(os.path.abspath(html_path).replace("\\", "/").lstrip("/"), safe="/:")
    args = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", f"--user-data-dir={profile}", "--no-pdf-header-footer", "--print-to-pdf-no-header",
            "--run-all-compositor-stages-before-draw", "--virtual-time-budget=30000", "--allow-file-access-from-files",
            f"--print-to-pdf={tmp_pdf}", url]
    try:
        subprocess.run(args, capture_output=True, timeout=timeout, **_nowindow())
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if not os.path.isfile(tmp_pdf) or os.path.getsize(tmp_pdf) == 0:
        raise RuntimeError("Il browser non ha generato il PDF.")
    return tmp_pdf


def postprocess_pdf(chat: Chat, raw_pdf: str, pdf_path: str, embed: bool = True, progress=None):
    from pdf_backend import postprocess
    return postprocess(chat, raw_pdf, pdf_path, embed, progress)


def convert(chat: Chat, pdf_path: str, embed: bool = True, page: str = "A4", progress=None) -> str:
    if os.path.realpath(pdf_path) == os.path.realpath(chat.source):
        raise ValueError('Choose an output different from the original chat file')
    progress = progress or (lambda s: None)
    progress("Preparo la pagina…")
    from pdf_document import render
    progress("PDF…")
    raw = render(chat, pdf_path, page)
    progress("Rifinisco il PDF (segnalibri, numeri di pagina, allegati)…")
    postprocess_pdf(chat, raw, pdf_path, embed=embed, progress=progress)
    progress("Fatto")
    return pdf_path


def default_pdf_path(src: str, title: str) -> str:
    folder = os.path.dirname(os.path.abspath(src)) if not os.path.isdir(src) else os.path.dirname(os.path.abspath(src.rstrip("\\/")))
    return os.path.join(folder, _safe_name(f"Chat WhatsApp con {title}") + ".pdf")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Converte le esportazioni delle chat WhatsApp in PDF con l'aspetto di WhatsApp.")
    ap.add_argument("files", nargs="+", help=".zip esportato da WhatsApp, cartella o file .txt")
    ap.add_argument("--io", help="il tuo nome come appare nella chat (i tuoi messaggi vanno a destra, in verde)")
    ap.add_argument("-o", "--output", help="file PDF di destinazione (solo con un file in ingresso)")
    ap.add_argument("--no-embed", action="store_true", help="non incorporare vocali/video/documenti nel PDF")
    ap.add_argument("--html", action="store_true", help="salva anche la pagina HTML accanto al PDF")
    ap.add_argument("--format", choices=["pdf", "md", "csv", "tsv", "json"], default="pdf")
    ap.add_argument("--language", choices=["it", "en", "fr"], default="it")
    ap.add_argument("--sha256", action="store_true", help="Include source SHA-256")
    args = ap.parse_args(argv)
    if args.output and len(args.files) != 1:
        ap.error("--output requires exactly one input")
    for f in args.files:
        work = tempfile.mkdtemp(prefix="wachat_")
        try:
            chat = load_chat(f, work, me=args.io)
            chat.language = args.language
            chat.include_hash = args.sha256
            out = args.output if args.output and len(args.files) == 1 else default_pdf_path(f, chat.title)
            print(f"{os.path.basename(f)}: {len(chat.messages)} messaggi, io = {chat.me}")
            if args.format == "pdf":
                convert(chat, out, embed=not args.no_embed, progress=lambda s: print("  " + s))
            else:
                from desktop_exports import export
                if not args.output:
                    out = os.path.splitext(out)[0] + (".txt" if args.format == "tsv" else "." + args.format)
                export(chat, out, args.format, args.sha256)
            if args.html:
                shutil.copy2(os.path.join(work, "chat.html"), os.path.splitext(out)[0] + ".html")
            print(f"  -> {out}")
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
