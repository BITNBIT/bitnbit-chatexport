"""Portable tabular exports. All rights reserved · BitNBit · Vincenzo Ciccarelli."""
import csv
import hashlib
import io
import json
import os
import shutil
from pathlib import Path
from urllib.parse import quote

COLUMNS = ['ID', 'Date', 'Time', 'Sender', 'Message', 'Attachment', 'Status', 'Edited']


def fingerprint(chat):
    source = Path(chat.source)
    if source.is_file():
        h = hashlib.sha256()
        with source.open('rb') as f:
            for block in iter(lambda: f.read(1024 * 1024), b''):
                h.update(block)
        return h.hexdigest()
    h = hashlib.sha256()
    for f in sorted(source.rglob('*')):
        if f.is_file():
            h.update(f.relative_to(source).as_posix().encode('utf-8'))
            h.update(b'\0')
            h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def records(chat):
    return [dict(zip(COLUMNS, [i + 1, m.ts.strftime('%Y-%m-%d'), m.ts.strftime('%H:%M:%S'),
            m.sender or '', m.text, m.media.name if m.media else '', m.kind, m.edited]))
            for i, m in enumerate(chat.messages)]


def serialize(chat, fmt, include_hash=True, media_prefix='media'):
    rows = records(chat)
    digest = fingerprint(chat) if include_hash else None
    if fmt == 'json':
        return json.dumps({'schema': 'bitnbit.chat.v1', 'title': chat.title,
                           'sha256': digest, 'timezone': 'unspecified in source',
                           'author': 'BitNBit · Vincenzo Ciccarelli', 'messages': rows}, ensure_ascii=False, indent=2)
    if fmt == 'md':
        def cell(s):
            return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('\\', '&#92;').replace('|', '&#124;').replace('\n', '<br>')
        out = ['# ' + chat.title.replace('\n', ' '), '', 'BitNBit · Vincenzo Ciccarelli', '']
        if digest:
            out += ['SHA-256: `' + digest + '`', '']
        out += ['| ' + ' | '.join(COLUMNS) + ' |', '| ' + ' | '.join(['---'] * len(COLUMNS)) + ' |']
        for row in rows:
            cells = [cell(row[k]) for k in COLUMNS]
            if row['Attachment']:
                cells[5] = '[' + cell(row['Attachment']) + '](' + quote(media_prefix + '/' + row['Attachment'], safe='/') + ')'
            out.append('| ' + ' | '.join(cells) + ' |')
        return '\n'.join(out) + '\n'
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, delimiter=',' if fmt == 'csv' else '\t', quoting=csv.QUOTE_ALL)
    writer.writerow(COLUMNS)
    for row in rows:
        cells = []
        for key in COLUMNS:
            s = str(row[key])
            # Prevent spreadsheet formula evaluation; JSON/MD preserve exact content.
            if s.lstrip().startswith(('=', '+', '-', '@')):
                s = "'" + s
            cells.append(s)
        writer.writerow(cells)
    return '\ufeff' + stream.getvalue()


def export(chat, target, fmt, include_hash=True):
    target = Path(target)
    if target.resolve() == Path(chat.source).resolve():
        raise ValueError('Choose an output different from the original chat file')
    target.parent.mkdir(parents=True, exist_ok=True)
    media_folder = target.with_name(target.stem + '_media')
    if media_folder.is_symlink():
        raise ValueError('The destination media folder must not be a symbolic link')
    target.write_text(serialize(chat, fmt, include_hash, media_folder.name), encoding='utf-8', newline='')
    attachments = {m.media.path for m in chat.messages if m.media and m.media.path}
    if attachments:
        media_folder.mkdir(exist_ok=True)
        for source in attachments:
            shutil.copy2(source, media_folder / Path(source).name)
    return str(target)
