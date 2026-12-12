"""Local stdio MCP tools. Run: python mcp_server.py --root /your/chat/folder"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import wachat
import desktop_exports

TOOLS = [
 ('import_chat', 'Import a local ZIP, TXT or extracted folder inside the configured root.', {'path': {'type':'string'}}),
 ('list_chats', 'List chats imported into this MCP session.', {}),
 ('read_messages', 'Read or search messages as structured table records.', {'chat_id':{'type':'string'},'query':{'type':'string'},'offset':{'type':'integer','minimum':0},'limit':{'type':'integer','minimum':1,'maximum':500}}),
 ('export_chat', 'Export a chat to PDF, Markdown, CSV, TSV or JSON inside the configured root.', {'chat_id':{'type':'string'},'format':{'type':'string','enum':['pdf','md','csv','tsv','json']},'filename':{'type':'string'}}),
 ('ocr_attachment', 'OCR an imported image using local Tesseract. Requires Tesseract on PATH.', {'chat_id':{'type':'string'},'attachment':{'type':'string'},'language':{'type':'string'}}),
 ('capabilities', 'Report availability of local OCR and audio transcription dependencies.', {}),
]
REQUIRED = {'import_chat':['path'], 'read_messages':['chat_id'], 'export_chat':['chat_id','format','filename'], 'ocr_attachment':['chat_id','attachment']}


class Session:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        self.work = tempfile.TemporaryDirectory(prefix='bitnbit_mcp_')
        self.chats = {}

    def within_root(self, path):
        target = (self.root / path).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError('Path is outside the configured root')
        return target

    def call(self, name, args):
        if name == 'capabilities':
            return {'ocr':bool(shutil.which('tesseract')), 'transcription':'planned; not available in desktop 1.0', 'network_uploads':False}
        if name == 'import_chat':
            source = self.within_root(args['path'])
            cid = str(len(self.chats) + 1)
            self.chats[cid] = wachat.load_chat(str(source), str(Path(self.work.name) / cid))
            return {'chat_id':cid,'title':self.chats[cid].title,'messages':len(self.chats[cid].messages)}
        if name == 'list_chats':
            return [{'chat_id':cid,'title':c.title,'messages':len(c.messages)} for cid,c in self.chats.items()]
        chat = self.chats[args['chat_id']]
        if name == 'read_messages':
            rows = desktop_exports.records(chat)
            if args.get('query'):
                rows = [r for r in rows if args['query'].casefold() in json.dumps(r,ensure_ascii=False).casefold()]
            offset, limit = max(0,int(args.get('offset',0))), max(1,min(500,int(args.get('limit',100))))
            return {'total':len(rows),'rows':rows[offset:offset+limit]}
        if name == 'export_chat':
            fmt = args['format']
            if fmt not in ['pdf','md','csv','tsv','json']:
                raise ValueError('Unsupported export format')
            target = self.within_root(args['filename'])
            if target == Path(chat.source).resolve() or target.exists():
                raise ValueError('Destination already exists; choose a new filename')
            if fmt == 'pdf':
                target.parent.mkdir(parents=True,exist_ok=True)
                wachat.convert(chat,str(target))
            else:
                desktop_exports.export(chat,str(target),fmt)
            return {'path':str(target)}
        if name == 'ocr_attachment':
            engine = shutil.which('tesseract')
            if not engine:
                raise RuntimeError('Install local Tesseract and add it to PATH to enable OCR')
            media = next((m.media for m in chat.messages if m.media and m.media.name == args['attachment']),None)
            if not media or not media.path or media.kind not in ['image','sticker']:
                raise ValueError('Choose an image attachment imported in this chat')
            result = subprocess.run([engine,media.path,'stdout','-l',args.get('language','eng')],capture_output=True,timeout=60,**wachat._nowindow())
            if result.returncode:
                raise RuntimeError(result.stderr.decode('utf-8',errors='replace')[-1000:])
            return {'attachment':media.name,'text':result.stdout.decode('utf-8',errors='replace')}
        raise ValueError('Unknown tool')


def main():
    parser = argparse.ArgumentParser(description='BitNBit ChatExport MCP · local stdio')
    parser.add_argument('--root',required=True,help='Only read/write within this folder')
    args = parser.parse_args()
    session = Session(args.root)
    sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8')
    for line in sys.stdin:
        request = {}
        try:
            request = json.loads(line)
            if 'id' not in request:
                continue
            method, params = request.get('method'), request.get('params',{})
            if method == 'initialize':
                version = params.get('protocolVersion')
                version = version if version in ['2024-11-05','2025-03-26','2025-06-18'] else '2025-03-26'
                result = {'protocolVersion':version,'capabilities':{'tools':{}},'serverInfo':{'name':'bitnbit-chatexport','version':'1.0.0'}}
            elif method == 'ping':
                result = {}
            elif method == 'tools/list':
                result = {'tools':[{'name':n,'description':d,'inputSchema':{'type':'object','properties':props,'required':REQUIRED.get(n,[]),'additionalProperties':False}} for n,d,props in TOOLS]}
            elif method == 'tools/call':
                try:
                    value = session.call(params['name'],params.get('arguments',{}))
                    result = {'content':[{'type':'text','text':json.dumps(value,ensure_ascii=False)}],'isError':False}
                except Exception as e:
                    result = {'content':[{'type':'text','text':str(e)}],'isError':True}
            else:
                print(json.dumps({'jsonrpc':'2.0','id':request['id'],'error':{'code':-32601,'message':'Method not found'}}),flush=True);continue
            response = {'jsonrpc':'2.0','id':request['id'],'result':result}
        except Exception as e:
            response = {'jsonrpc':'2.0','id':request.get('id'),'error':{'code':-32600,'message':str(e)}}
        print(json.dumps(response,ensure_ascii=False),flush=True)


if __name__ == '__main__':
    main()
