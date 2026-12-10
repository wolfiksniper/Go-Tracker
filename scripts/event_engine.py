"""Merge explicitly approved HTTPS JSON feeds; no HTML scraping."""
import json, os, urllib.request, urllib.parse, tempfile
from pathlib import Path
from datetime import datetime, timezone

MAX=2_000_000

def date(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('timezone required')
    return d.astimezone(timezone.utc)

def integer(x): return type(x) is int and 0<=x<=9007199254740991

def validate(f):
    if not isinstance(f,dict) or not isinstance(f.get('events'),list) or len(f['events'])>1000: raise ValueError('invalid feed')
    ids=set(); keys=set()
    for e in f['events']:
        if not all(isinstance(e.get(k),str) and e[k].strip() for k in ('id','name')) or e['type'] not in ('main','tournament','partner') or date(e['start'])>=date(e['end']): raise ValueError('invalid event')
        k=key(e)
        if e['id'] in ids or k in keys: raise ValueError('duplicate event')
        ids.add(e['id']); keys.add(k)
        ls=e['levels']; n=e.get('totalLevels')
        if not isinstance(ls,list) or len(ls)>500 or (n is not None and (not integer(n) or not len(ls)<=n<=500)) or (e.get('complete') is True and (not ls or n!=len(ls))): raise ValueError('invalid stage count')
        for i,l in enumerate(ls,1):
            if type(l['level']) is not int or l['level']!=i or not integer(l['goal']) or not l['goal'] or not isinstance(l['reward'],str) or not l['reward'].strip() or any(l.get(k) is not None and not integer(l[k]) for k in ('dice','tokens')): raise ValueError('invalid stage')
    return f

def key(e): return e['type'],e['name'].strip().casefold(),date(e['start'])

def merge(old,new):
    validate(old); validate(new); rows=list(old['events'])
    for e in new['events']:
        matches=[i for i,x in enumerate(rows) if key(x)==key(e) or x['id']==e['id']]
        if not matches: rows.append(e); continue
        if len(matches)!=1: raise ValueError('ambiguous match')
        i=matches[0]; x=rows[i]
        if key(x)!=key(e) or date(x['end'])!=date(e['end']): raise ValueError('schedule conflict')
        a,b=x['levels'],e['levels']; n,m=x.get('totalLevels'),e.get('totalLevels')
        if n is not None and m is not None and n!=m: raise ValueError('stage count conflict')
        if any(l!=r for l,r in zip(a,b)): raise ValueError('reward conflict')
        if x.get('complete') is True or len(b)<len(a): continue
        rows[i]={**x,**e,'id':x['id'],'totalLevels':m if m is not None else n}
    return validate({**old,'events':rows})

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def fetch(url):
    p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.query or p.fragment: raise ValueError('public HTTPS URL without credentials or query required')
    req=urllib.request.Request(url,headers={'User-Agent':'GO-Tracker/3.2','Accept':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as r:
        data=r.read(MAX+1)
    if len(data)>MAX: raise ValueError('feed too large')
    return validate(json.loads(data))

def atomic(path,obj):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as t:
        json.dump(obj,t,ensure_ascii=False,indent=2); t.write('\n'); name=t.name
    os.replace(name,path)

def main():
    path=Path('events.json'); old=validate(json.loads(path.read_text())); current=old
    urls=os.getenv('EVENT_FEED_URLS','').split(); status=[]
    for i,url in enumerate(urls[:10],1):
        try:
            incoming=fetch(url); current=merge(current,incoming); status.append({'feed':i,'status':'ok','events':len(incoming['events'])})
        except Exception as exc: status.append({'feed':i,'status':'error','reason':type(exc).__name__})
    if current!=old:
        current['updatedAt']=datetime.now(timezone.utc).isoformat(); atomic(path,current)
    p=Path('source-status.json'); report=json.loads(p.read_text()) if p.exists() else {}
    report['eventEngine']={'status':'checked' if urls else 'not_configured','feeds':status,'databaseUpdated':current!=old}; atomic(p,report)
    print(json.dumps(report['eventEngine']))
if __name__=='__main__': main()
