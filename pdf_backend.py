"""PDF attachments, bookmarks, metadata and page numbering without PyMuPDF."""
import io
import os
import tempfile
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth
from desktop_i18n import LABELS, MONTHS


def postprocess(chat, raw_pdf, target, embed=True, progress=None):
    import wachat
    labels = LABELS.get(getattr(chat, 'language', 'it'), LABELS['it'])
    language = getattr(chat, 'language', 'it')
    reader = PdfReader(raw_pdf)
    writer = PdfWriter()
    texts = []
    for index, page in enumerate(reader.pages):
        texts.append(' '.join((page.extract_text() or '').split()))
        page = writer.add_page(page)
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        footer = f'BitNBit · Vincenzo Ciccarelli | {chat.title} | {labels["page"]} {index+1} {labels["of"]} {len(reader.pages)}'
        footer = footer.encode('cp1252', 'replace').decode('cp1252')
        size = min(7.5, (width - 30) / max(stringWidth(footer, 'Helvetica', 1), 1))
        stream = io.BytesIO()
        canvas = Canvas(stream, pagesize=(width, height))
        canvas.setFont('Helvetica', size)
        canvas.setFillColorRGB(.35, .43, .40)
        canvas.drawCentredString(width / 2, 11, footer)
        canvas.save()
        page.merge_page(PdfReader(io.BytesIO(stream.getvalue())).pages[0])
    seen = set()
    if embed:
        attachments = [m.media for m in chat.messages if m.media and m.media.path and m.media.kind in ('voice','audio','video','document')]
        for i, md in enumerate(attachments):
            if md.name in seen:
                continue
            seen.add(md.name)
            if progress:
                progress(f'{i+1}/{len(attachments)} · {md.name}')
            with open(md.path, 'rb') as f:
                writer.add_attachment(md.name, f.read())
    parent, last_month, start, days = None, None, 0, set()
    for m in chat.messages:
        day = m.ts.date()
        if day in days:
            continue
        days.add(day)
        label = wachat.day_label(day, language)
        for pno in range(start, len(texts)):
            if ' '.join(label.split()) in texts[pno]:
                month = day.year, day.month
                if month != last_month:
                    parent = writer.add_outline_item(title=f'{MONTHS[language][day.month-1]} {day.year}', page_number=pno)
                    last_month = month
                writer.add_outline_item(title=label, page_number=pno, parent=parent)
                start = pno
                break
    writer.add_metadata({'/Title':chat.title, '/Author':'BitNBit · Vincenzo Ciccarelli', '/Creator':'BitNBit ChatExport 1.0.0', '/Subject':'Chat archive'})
    # Preserve exact Unicode text even when the display font lacks an emoji glyph.
    from desktop_exports import serialize
    writer.add_attachment('chat-data.json', serialize(chat, 'json', chat.include_hash).encode('utf-8'))
    folder = os.path.dirname(os.path.abspath(target))
    os.makedirs(folder, exist_ok=True)
    fd, temp = tempfile.mkstemp(suffix='.pdf', dir=folder)
    try:
        with os.fdopen(fd, 'wb') as f:
            writer.write(f)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    os.remove(raw_pdf)
