import json
import subprocess
import sys
from pathlib import Path
import pytest
from mcp_server import Session


def test_root_boundary_and_local_exports(tmp_path):
    source = tmp_path / 'demo.txt'
    source.write_text('30/05/24, 10:00 - Alice: Example',encoding='utf-8')
    s = Session(tmp_path)
    with pytest.raises(ValueError):
        s.call('import_chat',{'path':'../outside.txt'})
    cid = s.call('import_chat',{'path':'demo.txt'})['chat_id']
    assert s.call('read_messages',{'chat_id':cid,'query':'Example'})['total'] == 1
    s.call('export_chat',{'chat_id':cid,'format':'json','filename':'output.json'})
    assert json.loads((tmp_path/'output.json').read_text(encoding='utf-8'))['messages'][0]['Message'] == 'Example'
    with pytest.raises(ValueError):
        s.call('export_chat',{'chat_id':cid,'format':'json','filename':'output.json'})
    s.work.cleanup()


def test_stdio_protocol(tmp_path):
    server = Path(__file__).parent.parent / 'mcp_server.py'
    requests = [
        {'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26'}},
        {'jsonrpc':'2.0','method':'notifications/initialized'},
        {'jsonrpc':'2.0','id':2,'method':'tools/list'},
    ]
    result = subprocess.run([sys.executable,str(server),'--root',str(tmp_path)],input='\n'.join(json.dumps(r) for r in requests)+'\n',text=True,encoding='utf-8',capture_output=True,check=True)
    rows = [json.loads(l) for l in result.stdout.splitlines()]
    assert len(rows) == 2
    assert rows[0]['result']['serverInfo']['name'] == 'bitnbit-chatexport'
    assert 'ocr_attachment' in [t['name'] for t in rows[1]['result']['tools']]
