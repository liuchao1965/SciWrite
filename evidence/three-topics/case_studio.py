"""从 SciWrite 根目录启动原版首页，仅记录两道公开样题的结果。"""
import json, sys, re, hashlib
from pathlib import Path
from datetime import datetime
base = Path(__file__).resolve().parent
manifest = json.loads((base/'源码校验.json').read_text(encoding='utf-8'))
assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == h for p,h in manifest.items())
sys.path.insert(0,str(Path.cwd()/'src'))
from main import serve
from repository import Store
class TestStore(Store):
    def save(self, result):
        rid = super().save(result)
        question=result.get('task',{}).get('title','').strip().rstrip('？?。')
        names={'为什么会下雨打雷':'降雨雷声','电灯为什么会发光':'电灯'}
        if question in names and result.get('direct') and result.get('calls') and not result.get('replay'):
            selected={k:v for k,v in result.items() if k in 'task method mode model status log cards quality notes parts outline judgments revision referenceDraft reviewed direct calls seconds at source fetched live factReview'.split()}
            body=json.dumps(selected,ensure_ascii=False,indent=2)
            if not re.search(r'sk-[a-zA-Z0-9]{10,}|Bearer |"password"|"api_key"|"token"',body,re.I):
                file=base/(names[question]+'-'+datetime.now().strftime('%H%M%S')+'.json')
                with file.open('x',encoding='utf8') as handle:handle.write(body)
        return rid
srv=serve(store=TestStore())
(base/'url.txt').write_text('http://'+srv.host+'/',encoding='ascii')
try:srv.serve_forever()
finally:srv.app.close();srv.server_close()
