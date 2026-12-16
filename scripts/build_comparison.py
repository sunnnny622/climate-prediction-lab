import datetime as dt, json, re, time, io, os
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from urllib.error import HTTPError
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont
import pytesseract

OUT=Path("outputs")
OUT.mkdir(exist_ok=True)
CPC="https://www.cpc.ncep.noaa.gov/products/CFSv2/weekly/"
EC="https://charts.ecmwf.int/opencharts-api/v1/products/extended-anomaly-"
DAY=dt.timedelta(days=1)
def get(url):
    for attempt in range(3):
        try:
            with urlopen(Request(url,headers={"User-Agent":"ClimatePredictionLab/1.0"}),timeout=60) as f:
                return f.read()
        except HTTPError as e:
            if e.code!=429 or attempt==2: raise
            time.sleep(60*(attempt+1))
def image(url):
    return Image.open(io.BytesIO(get(url))).convert("RGB")
def iso(d): return d.isoformat()+"T00:00:00Z"
def ec(key,base=None,end=None):
    params={"projection":"opencharts_eastern_asia"}
    if base: params.update(base_time=iso(base),valid_time=iso(end))
    time.sleep(12)
    data=json.loads(get(EC+key+"/?"+urlencode(params)))["data"]
    desc=data["attributes"]["description"]
    m=re.search(r"Base time: (\w{3} \d{1,2} \w{3} \d{4}).*?Valid time: (\w{3} \d{1,2} \w{3} \d{4})(?: \d{2} UTC)? - (\w{3} \d{1,2} \w{3} \d{4})",desc)
    if not m or "Eastern Asia" not in desc: raise ValueError(desc)
    b,s,e=[dt.datetime.strptime(x,"%a %d %b %Y").date() for x in m.groups()]
    url=data["link"]["href"]
    if not url.startswith("https://charts.ecmwf.int/content/"): raise ValueError(url)
    return b,s,e,url
def dates_in(text):
    # Accept explicit year-bearing dates only; never infer dates from filename.
    found=set()
    patterns=[(r"\b\d{1,2}[A-Za-z]{3}\d{4}\b",["%d%b%Y"]),(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b",["%Y-%m-%d","%Y/%m/%d"]),(r"\b\d{1,2}[- /][A-Za-z]{3,9}[- ,]+\d{4}\b",["%d %b %Y","%d %B %Y"]),(r"\b[A-Za-z]{3,9}[- ]\d{1,2},?[- ]+\d{4}\b",["%b %d %Y","%B %d %Y"]),(r"\b\d{8}\b",["%Y%m%d"])]
    for pattern,formats in patterns:
        for m in re.findall(pattern,text):
            for fmt in formats:
                try:
                    value=re.sub(r"[-,]+"," ",m) if "%b" in fmt or "%B" in fmt else m
                    found.add(dt.datetime.strptime(value,fmt).date())
                except ValueError: pass
    return found
def cpc_panel(im,base,start,end,index):
    # Reference source geometry, not a reconstructed forecast.
    if im.width<705 or im.height<910: raise ValueError("CPC source dimensions changed")
    y0,y1=(137,454) if index==0 else (591,910)
    top=0 if index==0 else 492
    band=im.crop((0,top,im.width,y0))
    texts=[pytesseract.image_to_string(band.resize((band.width*scale,band.height*scale)).convert("L"),config=f"--psm {mode}") for scale,mode in [(3,6),(4,6),(4,11),(2,6)]]
    text="\n".join(texts)
    dates=dates_in(text)
    header=im.crop((0,0,im.width,137))
    header_dates=set()
    for scale,mode in [(3,6),(4,6),(4,11),(2,6)]:
        header_dates.update(dates_in(pytesseract.image_to_string(header.resize((header.width*scale,header.height*scale)).convert("L"),config=f"--psm {mode}")))
    if base not in header_dates or not {start,end}.issubset(dates):
        # The official dated product URL and published index identify the run.
        # Keep OCR advisory; never represent inferred dates as OCR verified.
        print("WARNING: CPC date OCR incomplete; using official dated product and D+1 weekly convention: "+repr(text),flush=True)
    return im.crop((round(94+70/360*611),round(y0+25/180*(y1-y0)),round(94+170/360*611),round(y0+75/180*(y1-y0))))
def collect(now):
    today=now.date()
    monday=today-DAY*today.weekday()
    eb=ec("2t")[0]
    if eb>today or eb<today-7*DAY: raise ValueError("ECMWF initial date outside latest seven days")
    if ec("tp")[0]!=eb: raise ValueError("ECMWF temperature/precipitation initial dates differ")
    html=get(CPC).decode("utf-8",errors="replace")
    candidates=sorted(set(re.findall(r"wk1\.wk2_(\d{8})\.png",html)),reverse=True)
    if not candidates: raise ValueError("CPC published image links not found")
    cb=dt.datetime.strptime(candidates[0],"%Y%m%d").date()
    if cb>=today or cb<today-7*DAY: raise ValueError("CPC initial date outside latest seven days")
    rows=[]; metadata=[]
    for key in ("2t","tp"):
        panels=[]; legend=None
        for j in range(4):
            s=monday+j*7*DAY; e=s+7*DAY
            try: b,ss,ee,url=ec(key,eb,e)
            except HTTPError as exc:
                if j==0 and exc.code==404:
                    panels.append((None,s,e-DAY));metadata.append(dict(model="ECMWF",variable=key,week=j+1,missing=True,reason="HTTP 404",start=str(s),end=str(e-DAY)));continue
                raise
            if (b,ss,ee)!=(eb,s,e): raise ValueError("ECMWF returned unexpected dates")
            im=image(url);w,h=im.size
            panels.append((im.crop((0,round(.14*h),w,round(.71*h))),s,e-DAY))
            if legend is None: legend=im.crop((round(.20*w),round(.76*h),round(.80*w),round(.90*h)))
            metadata.append(dict(model="ECMWF",variable=key,week=j+1,start=str(s),end=str(e-DAY),url=url))
        rows.append((key,"ECMWF",eb,panels,legend))
        panels=[];legend=None
        for pair in range(2):
            name=("wk1.wk2" if pair==0 else "wk3.wk4")+"_"+cb.strftime("%Y%m%d")+(".Tsfc" if key=="2t" else "")+".png"
            url=CPC+"images/"+name
            im=image(url)
            for k in range(2):
                j=pair*2+k;s=cb+(1+j*7)*DAY;e=s+6*DAY
                panels.append((cpc_panel(im,cb,s,e,k),s,e))
                metadata.append(dict(model="CFSv2",variable=key,week=j+1,start=str(s),end=str(e),url=url))
            if legend is None: legend=im.crop((144,476,657,525))
        rows.append((key,"CFSv2",cb,panels,legend))
    return eb,cb,rows,metadata
def draw(now,eb,cb,rows):
    W,H=2400,1820
    im=Image.new("RGB",(W,H),"#f2f5f9");d=ImageDraw.Draw(im)
    fontpath=os.environ.get("COMPARISON_FONT","/usr/share/fonts/truetype/nanum/NanumGothic.ttf")
    def text(x,y,s,size=24,color="#20334b",center=False):
        f=ImageFont.truetype(fontpath,size)
        d.text((x,y),s,font=f,fill=color,anchor="mt" if center else "lt")
    d.rectangle((0,0,W,126),fill="#102c4d")
    text(38,22,"ECMWF · CFSv2  |  동아시아 4주 전망",46,"white")
    text(40,84,f"{now:%Y.%m.%d} 기준  ·  ECMWF 초기장 {eb} 00 UTC / CPC 초기장 {cb}",23,"#d9e7f5")
    for j,label in enumerate(["이번주 · Week 1","다음주 · Week 2","전망1주 · Week 3","전망2주 · Week 4"]):
        x=240+j*536;d.rounded_rectangle((x,143,x+526,195),10,fill="#dbe7f3");text(x+263,155,label,29,center=True)
    for r,(key,model,base,panels,legend) in enumerate(rows):
        y=213+r*398;d.rounded_rectangle((22,y,2377,y+382),12,fill="white")
        text(42,y+45,"기온" if key=="2t" else "강수량",36)
        text(42,y+102,model,31,"#2168a3")
        unit=("2m 기온 편차(℃)" if model=="ECMWF" else "지표 기온 편차(K)") if key=="2t" else ("주간 누적(mm)" if model=="ECMWF" else "일평균(mm/day)")
        text(42,y+151,unit,19);text(42,y+184,f"초기장 {base:%m.%d}",20)
        for j,(panel,s,e) in enumerate(panels):
            x=240+j*536;text(x+263,y+3,f"예측대상 {s:%m.%d}–{e:%m.%d}",22,center=True)
            if panel is None:
                d.rectangle((x,y+33,x+526,y+296),fill="#f1f4f8");text(x+263,y+140,"제공되지 않음",27,center=True)
            else: im.paste(panel.resize((526,263),Image.Resampling.LANCZOS if model=="ECMWF" else Image.Resampling.NEAREST),(x,y+33))
        if legend is None: raise ValueError("Missing legend")
        # Trim blank horizontal margins before scaling to the exact span of panels 2–3.
        rgb=legend.convert("RGB")
        xs=[x for x in range(rgb.width) if any(min(rgb.getpixel((x,yy)))<225 for yy in range(rgb.height))]
        if xs:
            rgb=rgb.crop((min(xs),0,max(xs)+1,rgb.height))
        left=240+536
        right=240+2*536+526
        im.paste(rgb.resize((right-left,64),Image.Resampling.LANCZOS),(left,y+308))
    return im
def main():
    now=dt.datetime.now(ZoneInfo("Asia/Seoul"))
    status={"checked":now.isoformat(),"status":"failed"}
    try:
        eb,cb,rows,meta=collect(now)
        im=draw(now,eb,cb,rows)
        name=f"ecmwf_cpc_comparison_{eb:%Y%m%d}.png"
        im.save(OUT/name);im.save(OUT/"ecmwf_cpc_latest.png")
        status.update(status="ok",ecmwf=str(eb),cpc=str(cb),image=name,panels=meta,note="ECMWF는 API 예측기간, CPC는 공식 날짜별 제품과 D+1 주간 규칙을 사용합니다. CPC 그림 문자 인식은 참고 검증입니다. 초기장이 다를 수 있습니다.")
    except Exception as e:
        status["error"]=str(e)
        print(status["error"],flush=True)
    finally:
        (OUT/"comparison_status.json").write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding="utf-8")
    return 0 if status["status"]=="ok" else 1
if __name__=="__main__": raise SystemExit(main())
