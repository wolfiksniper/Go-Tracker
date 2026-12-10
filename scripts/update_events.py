"""Opt-in source adapters. Diagnostic candidates only; never publish unverified data."""
import os, json, time
from urllib.parse import urlsplit, urljoin
from pathlib import Path
import requests
from protego import Protego
from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
AGENT='GOTrackerBot'
SOURCES={'WIKI': 'https://monopolygo.wiki/tag/events/rss','DAILY':'https://dailyspinlinks.com/monopoly-go-events-today/','GAMING':'https://gamingroute.com/monopoly-go-events-today/'}

def fetch(url):
    origin='https://'+urlsplit(url).hostname
    session=requests.Session(); session.headers['User-Agent']=AGENT
    def get(u):
        p=urlsplit(u)
        if p.scheme!='https' or p.netloc!=urlsplit(origin).netloc or p.query or p.path.startswith(('/api/','/wp-json/','/account/')): raise ValueError('Unsafe URL')
        time.sleep(4)
        with session.get(u,timeout=15,allow_redirects=False,stream=True) as r:
            if r.is_redirect:return None,urljoin(u,r.headers['Location'])
            r.raise_for_status()
            if r.status_code!=200:raise ValueError('Unexpected HTTP status')
            data=bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data)>5_000_000:raise ValueError('Response too large')
            return bytes(data),None
    robots,target=get(origin+'/robots.txt')
    if target or not robots or b'user-agent' not in robots.lower():raise ValueError('Robots unverified')
    rules=Protego.parse(robots.decode('utf-8-sig'))
    rate=rules.request_rate(AGENT)
    if (rules.crawl_delay(AGENT) or 0)>4 or (rate and rate.requests and rate.seconds/rate.requests>4):raise ValueError('Rate policy')
    for _ in range(6):
        if not rules.can_fetch(url,AGENT):raise ValueError('Robots disallows')
        data,target=get(url)
        if not target:return data
        url=target
    raise ValueError('Redirect limit')

def inspect(key,data):
    if key=='WIKI':
        root=ET.fromstring(data);return {'rss_entries':sum(x.tag.split('}')[-1] in ('item','entry') for x in root.iter())}
    soup=BeautifulSoup(data,'html.parser'); tables=[]
    for t in soup.find_all('table'):
        rows=t.find_all('tr'); item={'rows':len(rows),'headers':[x.get_text(' ',strip=True) for x in rows[0].find_all(['th','td'])] if rows else []}
        if key=='DAILY':
            goals=[]; errors=0; total=0
            for row in rows[1:]:
                cell=row.select_one('.mgo-rw-pts')
                if not cell:continue
                cum=cell.select_one('.mgo-rw-cum'); expected=cum.get_text(' ',strip=True) if cum else None
                if cum:cum.decompose()
                try:
                    goal=int(cell.get_text(' ',strip=True).replace(',',''));total+=goal;goals.append(goal)
                    if expected and int(expected.split()[0].replace(',',''))!=total:errors+=1
                except ValueError:errors+=1
            item.update(parsed=len(goals),cumulative_errors=errors,complete=False)
        tables.append(item)
    return {'tables':tables}

from datetime import datetime, timezone, timedelta
import re, tempfile

def stamp(d): return d.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def date(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('Timezone required')
    return d

def schedule(data, now):
    soup=BeautifulSoup(data,'html.parser')
    # Require explicit publication year in a dated heading, not an inferred current year.
    years=set()
    for h in soup.find_all(['h1','h2']):
        m=re.search(r'(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s*(20\d{2})',h.get_text(' ',strip=True),re.I)
        if m: years.add(int(m[1]))
    if len(years)!=1: raise ValueError('Schedule year ambiguous')
    year=years.pop(); out=[]
    def parse(text, utc_required):
        m=re.fullmatch(r'([A-Z][a-z]{2}) (\d{1,2}), (\d{2}:\d{2})( UTC)?',text)
        if not m or (utc_required and not m[4]): raise ValueError('Ambiguous date')
        options=[datetime.strptime(f'{y} {m[1]} {m[2]} {m[3]}','%Y %b %d %H:%M').replace(tzinfo=timezone.utc) for y in (year-1,year,year+1)]
        return min(options,key=lambda d:abs(d-now))
    for t in soup.find_all('table'):
        rows=t.find_all('tr')
        if not rows: continue
        headers=[c.get_text(' ',strip=True) for c in rows[0].find_all(['th','td'])]
        if headers!=['Event','Type','Started','Ends (UTC)','Ends (ET)']: continue
        for row in rows[1:]:
            c=[x.get_text(' ',strip=True) for x in row.find_all('td')]
            if len(c)!=5: continue
            typ=next((v for k,v in [('main event','main'),('tournament','tournament'),('partner event','partner')] if c[1].lower().startswith(k)),None)
            if not typ: continue
            try: start,end=parse(c[2],True),parse(c[3],False)
            except ValueError: continue
            if not start<end or abs(start-now)>timedelta(days=14) or end-start>timedelta(days=30): continue
            name=re.sub(r' \(tracker name\)$','',c[0]).strip()
            if not name: continue
            out.append(dict(id=json.dumps([typ,name,stamp(start)],ensure_ascii=False,separators=(',',':')),name=name,type=typ,start=stamp(start),end=stamp(end),levels=[],totalLevels=None,complete=False,source=SOURCES['GAMING']))
    if not out: raise ValueError('No verified-format schedule rows')
    return out

def validate(f):
    if not isinstance(f,dict) or not isinstance(f.get('events'),list) or len(f['events'])>1000: raise ValueError('Invalid database')
    ids=set()
    for e in f['events']:
        if not isinstance(e.get('id'),str) or not e['id'] or e['id'] in ids or not isinstance(e.get('name'),str) or not e['name'] or e.get('type') not in ('main','tournament','partner') or date(e['start'])>=date(e['end']): raise ValueError('Invalid event')
        ids.add(e['id']); levels=e['levels']; n=e.get('totalLevels')
        if not isinstance(levels,list) or len(levels)>500 or (n is not None and (type(n)!=int or n<len(levels))) or (e.get('complete') is True and (not levels or n!=len(levels))): raise ValueError('Invalid levels')
        for i,l in enumerate(levels,1):
            if l.get('level')!=i or type(l.get('goal'))!=int or l['goal']<=0 or not isinstance(l.get('reward'),str) or any(l.get(k) is not None and (type(l[k])!=int or l[k]<0) for k in ('dice','tokens')): raise ValueError('Invalid reward')
    return f

def merge(f, candidates):
    events=list(f['events'])
    for e in candidates:
        matches=[i for i,x in enumerate(events) if x['id']==e['id'] or (x['type']==e['type'] and x['name'].casefold()==e['name'].casefold() and date(x['start'])==date(e['start']))]
        if len(matches)>1: continue
        if matches:
            i=matches[0]; old=events[i]; events[i]={**old,'end':e['end'],'scheduleSource':e['source']}
        else: events.append(e)
    return validate({**f,'events':events})

def atomic(path,obj):
    path=Path(path)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as t:
        json.dump(obj,t,ensure_ascii=False,indent=2); t.write('\n'); name=t.name
    os.replace(name,path)

def main():
    now=datetime.now(timezone.utc); result={'checkedAt':stamp(now),'sources':{}}; path=Path('events.json'); f=validate(json.loads(path.read_text(encoding='utf-8'))); next_feed=f
    for key,url in SOURCES.items():
        if os.getenv(key+'_ALLOWED')!='true':result['sources'][key]={'status':'disabled'};continue
        try:
            data=fetch(url)
            if key=='GAMING':
                rows=schedule(data,now); next_feed=merge(next_feed,rows); result['sources'][key]={'status':'schedule','rows':len(rows)}
            else: result['sources'][key]={'status':'candidate_only',**inspect(key,data)}
        except Exception as exc:result['sources'][key]={'status':'error','message':str(exc)[:300]}
    if next_feed!=f:
        next_feed['updatedAt']=stamp(now); atomic(path,next_feed)
    result['databaseUpdated']=next_feed!=f
    atomic('source-status.json',result); print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
