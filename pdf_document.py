"""Local, cross-platform PDF rendering. No browser process required."""
import html
import os
import sys
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from desktop_i18n import LABELS


def render(chat, target, page_size='A4'):
    import wachat
    from reportlab.lib import pagesizes
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
    if 'BitNBit' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('BitNBit', str(base / 'ui' / 'NotoSans-Regular.ttf')))
    size = getattr(pagesizes, page_size, pagesizes.A4)
    labels = LABELS[chat.language]
    normal = ParagraphStyle('message', fontName='BitNBit', fontSize=9.5, leading=14, textColor=colors.HexColor('#203d34'), splitLongWords=True)
    meta = ParagraphStyle('meta', parent=normal, fontSize=7, leading=10, textColor=colors.HexColor('#64776b'))
    day_style = ParagraphStyle('day', parent=normal, alignment=TA_CENTER, fontSize=9, spaceBefore=12, spaceAfter=8, keepWithNext=True)
    story = [Paragraph(html.escape(chat.title), ParagraphStyle('title', parent=normal, fontSize=18, leading=23)),
             Paragraph('BitNBit · Vincenzo Ciccarelli', meta), Spacer(1, 14)]
    if chat.include_hash:
        from desktop_exports import fingerprint
        story += [Paragraph('SHA-256 · ' + fingerprint(chat), meta), Spacer(1, 10)]
    prev_day = None
    usable = size[0] - 68
    for msg in chat.messages:
        if msg.ts.date() != prev_day:
            story.append(Paragraph(html.escape(wachat.day_label(msg.ts.date(), chat.language)), day_style))
            prev_day = msg.ts.date()
        cell = []
        who = msg.sender or 'System'
        cell.append(Paragraph(html.escape(who) + ' · ' + msg.ts.strftime('%H:%M:%S') + (' · ' + labels['edited'] if msg.edited else ''), meta))
        if msg.media:
            media = msg.media
            if media.path and media.kind in ('image', 'sticker'):
                try:
                    from PIL import Image as PILImage, ImageOps
                    import io
                    with PILImage.open(media.path) as source:
                        im = ImageOps.exif_transpose(source).convert('RGB')
                        stream = io.BytesIO(); im.save(stream, format='JPEG', quality=90);stream.seek(0)
                        ratio = min((usable - 30) / im.width, 290 / im.height, 1)
                        cell.append(Image(stream, width=im.width * ratio, height=im.height * ratio, hAlign='LEFT'))
                except Exception:
                    pass
            cell.append(Paragraph(html.escape(media.name) + ('' if media.path else ' · ' + labels['missing']), meta))
        text = msg.text
        if msg.kind == 'omitted':
            text = labels['omitted']
        elif msg.kind == 'viewonce':
            text = labels['once']
        if text:
            cell.append(Paragraph(html.escape(text).replace('\n', '<br/>'), normal))
        # A one-column table uses splitInRow for messages longer than a page.
        table = Table([[cell]], colWidths=[usable], splitByRow=True, splitInRow=True)
        table.setStyle(TableStyle([
            ('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#e8efdf') if msg.sender == chat.me else colors.HexColor('#f2f4ee')),
            ('BOX',(0,0),(-1,-1),.3,colors.HexColor('#d9e1d3')),
            ('LEFTPADDING',(0,0),(-1,-1),10),('RIGHTPADDING',(0,0),(-1,-1),10),
            ('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),8)]))
        story += [table, Spacer(1, 5)]
    raw = os.path.join(chat.workdir, '_rendered.pdf')
    SimpleDocTemplate(raw, pagesize=size, rightMargin=34, leftMargin=34, topMargin=30, bottomMargin=32,
                      title=chat.title, author='BitNBit · Vincenzo Ciccarelli').build(story)
    return raw
