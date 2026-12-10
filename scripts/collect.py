import json, re, urllib.request, urllib.parse, datetime as dt
from pathlib import Path
API='https://charts.ecmwf.int/opencharts-api/v1/products/extended-anomaly-'
UTC=dt.timezone.utc
def request(key, **params):
    params['projection']='opencharts_eastern_asia'
    if key=='uv': params['layer_name']='mofc_850_uv_anomaly'
    url=API+key+'/?'+urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'ClimatePredictionLab/1.0','Accept':'application/json'}),timeout=40) as f:
        d=json.load(f)['data']
    desc=d['attributes']['description']
    m=re.search(r'Base time: (\w{3} \d{1,2} \w{3} \d{4}).*?Valid time: (\w{3} \d{1,2} \w{3} \d{4}) - (\w{3} \d{1,2} \w{3} \d{4})',desc)
    if not m or 'Eastern Asia' not in desc: raise ValueError(desc)
    b,s,e=[dt.datetime.strptime(x,'%a %d %b %Y').date() for x in m.groups()]
    image=d['link']['href']
    if not image.startswith('https://charts.ecmwf.int/content/'): raise ValueError('Unexpected image URL')
    return b,s,e,image
def iso(d): return d.isoformat()+'T00:00:00Z'
out={'updated':dt.datetime.now(UTC).isoformat(),'items':{},'base':None}
try:
    base,_,_,_=request('2t')
    out['base']=base.isoformat()
    monday=base-dt.timedelta(days=base.weekday())
    for key in ['2t','tp','z500','mslp','uv']:
        out['items'][key]=[]
        for w in range(6):
            start=monday+dt.timedelta(weeks=w)
            end=start+dt.timedelta(days=7)
            try:
                b,s,e,url=request(key,base_time=iso(base),valid_time=iso(end))
                if (b,s,e)!=(base,start,end): raise ValueError('Returned period differs: '+str((b,s,e)))
                out['items'][key].append({'url':url,'period':s.strftime('%Y.%m.%d')+' ~ '+e.strftime('%m.%d')})
                print(key,w,b,s,e,'OK',flush=True)
            except Exception as exc:
                out['items'][key].append({'error':str(exc)})
                print(key,w,'FAILED',exc,flush=True)
except Exception as exc:
    out['message']='최신 초기장 확인 실패: '+str(exc)
    print(out['message'])
count=sum(bool(a.get('url')) for rows in out['items'].values() for a in rows)
out['message']=out.get('message',f'자료 수집 {count}/30 · 주차 기준: 초기장 포함 월요일부터 (응답 기간 검증)')
Path('data').mkdir(exist_ok=True)
Path('data/latest.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
