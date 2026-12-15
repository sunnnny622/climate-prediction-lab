from pathlib import Path
from urllib.request import urlopen, Request
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime
from zoneinfo import ZoneInfo
import io,json
p=Path("data/blocking")
p.mkdir(parents=True,exist_ok=True)
now=datetime.now(ZoneInfo("Asia/Seoul"))
base="https://www.cpc.ncep.noaa.gov/products/precip/CWlink/blocking/real_time_nh/"
status={"checked":now.isoformat(),"status":"failed"}
try:
    originals=[]
    for n in range(1,4):
        with urlopen(Request(base+f"forecast_{n}_nh.gif",headers={"User-Agent":"ClimatePredictionLab/1.0"}),timeout=60) as f:
            raw=f.read()
        im=Image.open(io.BytesIO(raw))
        if im.format not in ("GIF","PNG","JPEG","WEBP"): raise ValueError("Unexpected image format: "+str(im.format))
        converted=io.BytesIO()
        im.save(converted,format="GIF",save_all=True)
        originals.append((converted.getvalue(),im.convert("RGB")))
    w=max(im.width for _,im in originals)
    h=max(im.height for _,im in originals)
    canvas=Image.new("RGB",(3*w+40,h+100),"white")
    d=ImageDraw.Draw(canvas)
    font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",18)
    d.text((10,10),"CPC Blocking Forecast | "+now.strftime("%Y-%m-%d %H:%M KST"),font=font,fill="#173047")
    for i,(raw,im) in enumerate(originals):
        canvas.paste(im,(10+i*(w+10),45))
    d.text((10,h+60),"Source: NOAA Climate Prediction Center | Original dates shown in panels",font=font,fill="#173047")
    stamp=now.strftime("%Y%m%d%H%M%S")
    for i,(raw,im) in enumerate(originals):
        (p/f"{stamp}_{i+1}.gif").write_bytes(raw)
    name=f"{stamp}.png"
    canvas.save(p/name)
    status.update(status="ok",image=name,originals=[f"{stamp}_{i+1}.gif" for i in range(3)])
except Exception as e:
    status["error"]=str(e)
finally:
    (p/"status.json").write_text(json.dumps(status,ensure_ascii=False),encoding="utf-8")
raise SystemExit(0 if status["status"]=="ok" else 1)
