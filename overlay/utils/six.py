# IPTV-API 3.1.0 overlay, modified 2026-12-27. See LICENSE.
import ipaddress,socket,collections,concurrent.futures,asyncio
from urllib.parse import urlsplit
from utils import discover as d,live_quality as q
def six(h):
 try:return any(q.public(x[4][0]) for x in socket.getaddrinfo(h,None,socket.AF_INET6))
 except:return False
def edu(h):return h.endswith(('.edu.cn','.byr.cn','.cernet.edu.cn')) or h.startswith(('2001:da8:','2001:250:'))
def collect():
 rows=collections.defaultdict(dict)
 with concurrent.futures.ThreadPoolExecutor(5) as pool:
  for group in pool.map(d.read,d.feeds('extra-v6.txt')):
   for n,vs in group.items():
    for v in vs:
     h=urlsplit(v).hostname
     if d.focus(n) or edu(h):rows[n].setdefault(h,v)
  hosts={h for g in rows.values() for h in g}
  ok={h for h,good in zip(hosts,pool.map(six,hosts)) if good}
 names={d.norm(n):n for n in reversed(d.Path('config/user_demo.txt').read_text().splitlines()) if n and ',' not in n}
 selected={}
 for n,group in rows.items():
  if n not in names:continue
  for h,u in sorted(group.items(),key=lambda x:not edu(x[0])):
   if h in ok:selected[u]=names[n]
 print('IPv6 candidates',len(selected),flush=True)
 return selected
async def trial(items):
 import aiohttp
 async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(family=socket.AF_INET6,resolver=q.PublicResolver(),limit_per_host=2),cookie_jar=aiohttp.DummyCookieJar()) as s:
  sem=asyncio.Semaphore(3)
  async def one(u):
   async with sem:
    try:
     async with asyncio.timeout(5):
      base,pl,mark=await q.manifest(s,u,{})
      if len(pl.segments)<2 or pl.is_endlist:return
      _,(size,total)=await q.read(s,q.urljoin(base,pl.segments[-2].uri),{},True)
      return u
    except Exception:return
  return [v for v in await asyncio.gather(*(one(u) for u in items)) if v]

def refresh6():
 if not d.feeds('extra-v6.txt'):return
 dest=d.Path('config/local/candidate-ipv6.txt')
 if dest.exists() and d.time.time()-dest.stat().st_mtime<10800:return
 rows=collect()
 if len(rows)<10:return
 seen=set();out=[]
 for u,n in sorted(rows.items(),key=lambda x:(not edu(urlsplit(x[0]).hostname),not d.focus(d.norm(x[1])))):
  if (n,u) not in seen:
   out.append(n+','+u);seen.add((n,u))
  if len(out)>=240:break
 if dest.exists() and len(out)<len(dest.read_text().splitlines())*.5:return
 dest.parent.mkdir(exist_ok=True)
 tmp=dest.with_suffix('.tmp')
 tmp.write_text('\n'.join(out)+'\n');tmp.chmod(0o600);tmp.replace(dest)
 print('IPv6 candidates',len(out),flush=True)
