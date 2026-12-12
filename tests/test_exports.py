import csv
import io
import json
import zipfile
from pathlib import Path
import pytest
import wachat
import desktop_exports as exports


@pytest.fixture
def chat(tmp_path):
    source = tmp_path / 'Chat WhatsApp con Demo.txt'
    source.write_text('30/05/24, 10:00 - Alice: Hello | bonjour <b>test</b>\nSecond line\n30/05/24, 10:01 - Bob: =1+1\n30/05/24, 10:02 - Alice: missing.pdf (file allegato)\n', encoding='utf-8')
    return wachat.load_chat(str(source), str(tmp_path / 'work'))


def test_tabular_roundtrip_and_markdown_escape(chat):
    rows = json.loads(exports.serialize(chat, 'json'))['messages']
    assert rows[0]['Message'] == 'Hello | bonjour <b>test</b>\nSecond line'
    md = exports.serialize(chat, 'md')
    assert '&#124;' in md and '&lt;b&gt;' in md and '<br>' in md
    csv_rows = list(csv.reader(io.StringIO(exports.serialize(chat, 'csv').lstrip('\ufeff'))))
    assert csv_rows[1][4] == rows[0]['Message']
    assert csv_rows[2][4] == "'=1+1"
    assert len(exports.fingerprint(chat)) == 64


def test_export_copies_referenced_media_only(chat, tmp_path):
    attachment = Path(chat.media_dir) / 'note.pdf'
    attachment.write_bytes(b'example')
    chat.messages[-1].media.path = str(attachment)
    chat.messages[-1].media.name = 'note.pdf'
    target = tmp_path / 'out' / 'result.md'
    exports.export(chat, target, 'md')
    assert (target.parent / 'result_media' / 'note.pdf').read_bytes() == b'example'
    assert 'result_media/note.pdf' in target.read_text(encoding='utf-8')


@pytest.mark.parametrize('bad_names', [['../secret.txt'], ['folder/a.txt', 'other/a.txt'], ['C:/a.txt']])
def test_reject_unsafe_zip(tmp_path, bad_names):
    source = tmp_path / 'bad.zip'
    with zipfile.ZipFile(source, 'w') as z:
        z.writestr('chat.txt', '30/05/24, 10:00 - Alice: Hello')
        for name in bad_names:
            z.writestr(name, 'secret')
    with pytest.raises(ValueError):
        wachat.load_chat(str(source), str(tmp_path / 'work'))


@pytest.mark.parametrize('language,day', [('it','giovedì'), ('en','Thursday'), ('fr','jeudi')])
def test_document_languages(chat, language, day):
    chat.language = language
    output = wachat.render_html(chat)
    assert day in output and f"lang='{language}'" in output
    assert '&lt;b&gt;test&lt;/b&gt;' in output


def test_pdf_bookmarks_metadata_and_embedded_file(chat, tmp_path):
    from pypdf import PdfReader
    from reportlab.pdfgen.canvas import Canvas
    from pdf_backend import postprocess
    raw = tmp_path / 'raw.pdf'
    c = Canvas(str(raw)); c.drawString(40, 750, 'giovedì 30 maggio 2024'); c.save()
    attachment = Path(chat.media_dir) / 'note.pdf'; attachment.write_bytes(b'test attachment')
    chat.messages[-1].media.path = str(attachment); chat.messages[-1].media.name = 'note.pdf'
    out = tmp_path / 'final.pdf'
    postprocess(chat, str(raw), str(out), embed=True)
    pdf = PdfReader(out)
    assert pdf.attachments['note.pdf'][0] == b'test attachment'
    assert 'Vincenzo Ciccarelli' in pdf.metadata.author
    assert pdf.outline
    assert 'pagina 1 di 1' in pdf.pages[0].extract_text()


def test_full_pdf_export(chat, tmp_path):
    from pypdf import PdfReader
    target = tmp_path / 'browser.pdf'
    wachat.convert(chat, str(target), embed=False)
    pdf = PdfReader(target)
    assert len(pdf.pages) >= 1
    assert 'Hello' in ''.join(p.extract_text() for p in pdf.pages)
