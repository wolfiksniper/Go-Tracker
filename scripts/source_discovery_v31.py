"""Read-only, opt-in discovery. Never updates the production database."""
import os, re, json, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urljoin
import requests
from bs4 import BeautifulSoup
from protego import Protego

AGENT = 'GOTrackerBot'
SOURCES = {
 'WIKI': ('monopolygo.wiki', ['/events/date/{date}', '/events/11182026_MLS_PowerSurge_Control']),
 'SUPER': ('www.supercheats.com', ['/monopoly-go-walkthrough-guide', '/monopoly-go-walkthrough-guide/monopoly-go-power-surge-rewards-and-milestones']),
 'ALUCARE': ('www.alucare.fr', ['/']),
 'DAILY': ('dailyspinlinks.com', ['/monopoly-go-events-today/']),
 'GAMING': ('gamingroute.com', ['/monopoly-go-events-today/']),
}

def safe(url, host):
 p=urlsplit(url)
 return p.scheme=='https' and p.netloc==host and not p.query and not p.fragment and not re.search(r'/(api|wp-json|account|login|admin)(/|$)',p.path,re.I) and '%' not in p.path and '..' not in p.path

class Reader:
 def __init__(self,host):
  self.host=host; self.session=requests.Session(); self.session.headers['User-Agent']=AGENT; self.delay=5; self.last=0; self.rules=None
 def get(self,url,robots=False):
  for _ in range(5):
   if not safe(url,self.host): raise ValueError('URL outside allowed public scope')
   if not robots and (self.rules is None or not self.rules.can_fetch(url,AGENT)): raise ValueError('robots.txt denies URL')
   time.sleep(max(0,self.delay-(time.monotonic()-self.last))); self.last=time.monotonic()
   with self.session.get(url,timeout=(10,20),allow_redirects=False,stream=True) as r:
    if r.is_redirect:
     url=urljoin(url,r.headers['Location']); continue
    r.raise_for_status()
    if r.status_code!=200: raise ValueError(f'HTTP {r.status_code}')
    data=bytearray()
    for chunk in r.iter_content(65536):
     data.extend(chunk)
     if len(data)>4_000_000: raise ValueError('Response too large')
    return bytes(data),url
  raise ValueError('Redirect limit')
 def init(self):
  data,_=self.get('https://'+self.host+'/robots.txt',True)
  if b'user-agent' not in data.lower(): raise ValueError('robots.txt not verified')
  self.rules=Protego.parse(data.decode('utf-8-sig'))
  rate=self.rules.request_rate(AGENT)
  self.delay=max(5,self.rules.crawl_delay(AGENT) or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
  if self.delay>60: raise ValueError('Crawl delay exceeds diagnostic budget')

def integer(s):
 s=s.strip().replace(',','').replace('\u202f','').replace('\xa0','').replace(' ','')
 return int(s) if re.fullmatch(r'\d+',s) else None

def inspect(data,url,host):
 soup=BeautifulSoup(data,'html.parser'); tables=[]; links=[]
 for t in soup.find_all('table')[:30]:
  rows=t.find_all('tr'); cells=[[c.get_text(' ',strip=True) for c in r.find_all(['td','th'],recursive=False)] for r in rows]
  if not cells: continue
  header=cells[0]; stages=[]
  for row in cells[1:]:
   if len(row)>=3 and integer(row[0]) is not None: stages.append((integer(row[0]),integer(row[1])))
  seq=[s[0] for s in stages]; pts=[s[1] for s in stages]; valid=bool(pts) and all(p is not None and p>0 for p in pts)
  tables.append({'headers':header,'body_rows':len(cells)-1,'numbered_rows':len(seq),'contiguous_from_one':bool(seq) and seq==list(range(1,len(seq)+1)),'sum_if_per_stage':sum(pts) if valid else None,'last_if_cumulative':pts[-1] if valid else None,'monotonic_points':valid and all(a<b for a,b in zip(pts,pts[1:])), 'completeness':'unverified'})
 for a in soup.find_all('a',href=True):
  u=urljoin(url,a['href']).split('#')[0]; p=urlsplit(u).path.lower()
  if safe(u,host) and u!=url and (('/events/' in p and '/date/' not in p) or re.search(r'(monopoly|mogo).*(reward|milestone|event|tournoi|récompense)',p)) and u not in links: links.append(u)
 return {'url':url,'title':soup.title.get_text(' ',strip=True)[:180] if soup.title else '', 'tables':tables,'candidate_links':links[:20], 'structured_json_scripts':len(soup.select('script[type="application/ld+json"], script[type="application/json"]')), 'time_elements':len(soup.find_all('time'))}

def main():
 now=datetime.now(timezone.utc); report={'checkedAt':now.isoformat(),'diagnosticOnly':True,'sources':{}}
 for key,(host,paths) in SOURCES.items():
  item={'status':'disabled','pages':[]}; report['sources'][key]=item
  if os.getenv(key+'_DISCOVERY_ALLOWED','').lower()!='true': continue
  try:
   reader=Reader(host); reader.init(); item['status']='checked'; queue=['https://'+host+p.format(date=now.date()) for p in paths]; seen=set()
   while queue and len(seen)<5:
    url=queue.pop(0)
    if url in seen: continue
    seen.add(url)
    try:
     data,final=reader.get(url); result=inspect(data,final,host); item['pages'].append(result)
     queue.extend(u for u in result['candidate_links'][:3] if u not in seen and u not in queue)
    except Exception as e: item['pages'].append({'url':url,'error':str(e)[:300]})
  except Exception as e: item.update(status='blocked',error=str(e)[:300])
 out=Path('discovery-v31'); out.mkdir(exist_ok=True); (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 lines=['# Source Discovery v3.1', '', 'Diagnostic only; no production writes.']
 for key,item in report['sources'].items():
  lines.append(f"- {key}: {item['status']}; {len(item['pages'])} pages; {sum(len(p.get('tables',[])) for p in item['pages'])} tables")
 (out/'summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8'); print('\n'.join(lines))
if __name__=='__main__': main()
