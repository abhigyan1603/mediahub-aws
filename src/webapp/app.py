"""MediaHub web server (runs on every EC2 instance behind the load balancer)."""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config

REGION = os.environ["AWS_REGION"]
BUCKET = os.environ["UPLOAD_BUCKET"]
TABLE = boto3.resource("dynamodb", region_name=REGION).Table(os.environ["TABLE_NAME"])
S3 = boto3.client("s3", region_name=REGION, config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
REDIS_HOST = os.environ.get("REDIS_HOST", "")
CACHE_TTL = int(os.environ.get("CACHE_TTL", "30"))
_redis = None


def redis_client():
    global _redis
    if not REDIS_HOST:
        return None
    if _redis is None:
        try:
            import redis
            _redis = redis.Redis(host=REDIS_HOST, port=6379, socket_connect_timeout=1, socket_timeout=1)
        except Exception:
            return None
    return _redis


def imds(path):
    try:
        tok = urllib.request.urlopen(urllib.request.Request(
            "http://169.254.169.254/latest/api/token", method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"}), timeout=1).read().decode()
        return urllib.request.urlopen(urllib.request.Request(
            "http://169.254.169.254/latest/meta-data/" + path, headers={"X-aws-ec2-metadata-token": tok}), timeout=1).read().decode()
    except Exception:
        return "local"


INSTANCE = imds("instance-id")
ZONE = imds("placement/availability-zone")


def clean(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    return o


def list_media(status=""):
    """Cache-aside read: Redis first, DynamoDB on a miss."""
    t0, ck, r = time.time(), "media:list:" + status, redis_client()
    if r is not None:
        try:
            hit = r.get(ck)
            if hit:
                return {"items": json.loads(hit), "source": "ElastiCache (Redis)", "ms": round((time.time() - t0) * 1000, 1)}
        except Exception:
            pass
    if status:
        items = TABLE.query(IndexName="status-index", KeyConditionExpression=Key("status").eq(status), ScanIndexForward=False, Limit=100)["Items"]
    else:
        items = sorted(TABLE.scan(Limit=200)["Items"], key=lambda i: i.get("uploaded_at", ""), reverse=True)[:100]
    items = clean(items)
    if r is not None:
        try:
            r.setex(ck, CACHE_TTL, json.dumps(items))
        except Exception:
            pass
    return {"items": items, "source": "DynamoDB", "ms": round((time.time() - t0) * 1000, 1)}


def drop_cache():
    r = redis_client()
    if r is not None:
        try:
            for k in r.scan_iter("media:list:*"):
                r.delete(k)
        except Exception:
            pass


def burn(seconds):
    code = "import time;e=time.time()+%d\nwhile time.time()<e: pass" % seconds
    for _ in range(2):
        subprocess.Popen([sys.executable, "-c", code])


PAGE = """<!doctype html><html><head><meta charset=utf-8><title>MediaHub</title>
<meta name=viewport content="width=device-width,initial-scale=1"><style>
body{font:15px system-ui,sans-serif;margin:0;background:#f4f6f9;color:#1b2733}
header{background:#1f3a5f;color:#fff;padding:14px 22px;display:flex;justify-content:space-between;flex-wrap:wrap}
main{max-width:980px;margin:18px auto;padding:0 14px}.card{background:#fff;border-radius:8px;padding:16px;margin-bottom:16px;box-shadow:0 1px 3px #0002}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid #e3e8ee;font-size:13px}
.s{padding:2px 8px;border-radius:10px;font-size:12px;color:#fff}.PENDING{background:#d98e04}.COMPLETED{background:#1b8a4b}.FAILED{background:#c0392b}
button{background:#1f3a5f;color:#fff;border:0;padding:8px 14px;border-radius:5px;cursor:pointer}select{padding:6px}small{color:#5a6b7b}</style></head><body>
<header><b>MediaHub</b><span id=srv>loading...</span></header><main>
<div class=card><h3 style=margin-top:0>Upload a file</h3><input type=file id=f> <button onclick=up()>Upload</button> <small id=msg></small>
<br><small>Supported: jpg png gif pdf txt csv md mp4 mov mp3 wav. Any other type is rejected by the processor and shown as FAILED.</small></div>
<div class=card><div style="display:flex;justify-content:space-between;align-items:center"><h3 style=margin:0>Dashboard</h3>
<span>Filter <select id=flt onchange=load()><option value="">All</option><option>PENDING</option><option>COMPLETED</option><option>FAILED</option></select>
<button onclick=load()>Refresh</button></span></div><small id=src></small>
<table><thead><tr><th>File</th><th>Status</th><th>Size</th><th>Details</th><th>Uploaded (UTC)</th><th></th></tr></thead><tbody id=rows></tbody></table></div></main>
<script>
async function load(){const s=document.getElementById('flt').value;const r=await (await fetch('/api/media?status='+s)).json();
document.getElementById('srv').textContent='Served by '+r.instance+' ('+r.zone+')';
document.getElementById('src').textContent='Data source: '+r.source+' - '+r.ms+' ms';
document.getElementById('rows').innerHTML=r.items.map(i=>'<tr><td>'+esc(i.file_name)+'</td><td><span class="s '+i.status+'">'+i.status+'</span>'+(i.error?'<br><small>'+esc(i.error)+'</small>':'')+'</td><td>'+(i.size||'')+'</td><td><small>'+esc(i.details||'')+'</small></td><td>'+esc(i.uploaded_at||'')+'</td><td><a href="/download/'+i.media_id+'">download</a></td></tr>').join('')}
function esc(x){return String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
async function up(){const f=document.getElementById('f').files[0],m=document.getElementById('msg');if(!f){m.textContent='Choose a file first';return}
m.textContent='Requesting upload URL...';const ct=f.type||'application/octet-stream';
const p=await (await fetch('/api/presign',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:f.name,content_type:ct})})).json();
m.textContent='Uploading directly to S3...';const r=await fetch(p.url,{method:'PUT',headers:{'Content-Type':ct},body:f});
m.textContent=r.ok?'Uploaded. Processing in the background - refresh in a few seconds.':'Upload failed ('+r.status+')';load()}
load();setInterval(load,15000)
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json", extra=None):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/health":
                return self.send(200, "ok", "text/plain")
            if u.path == "/":
                return self.send(200, PAGE, "text/html; charset=utf-8")
            if u.path == "/api/media":
                res = list_media(q.get("status", [""])[0])
                res.update(instance=INSTANCE, zone=ZONE)
                return self.send(200, json.dumps(res))
            if u.path == "/stress":
                secs = max(1, min(int(q.get("s", ["60"])[0]), 300))
                burn(secs)
                return self.send(200, json.dumps({"stress_seconds": secs, "instance": INSTANCE}))
            m = re.match(r"^/download/([0-9a-f-]{36})$", u.path)
            if m:
                item = TABLE.get_item(Key={"media_id": m.group(1)}).get("Item")
                if not item:
                    return self.send(404, "not found", "text/plain")
                url = S3.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": item["s3_key"]}, ExpiresIn=300)
                return self.send(302, "", "text/plain", {"Location": url})
            return self.send(404, "not found", "text/plain")
        except Exception as e:
            return self.send(500, json.dumps({"error": str(e)}))

    def do_POST(self):
        try:
            if urlparse(self.path).path != "/api/presign":
                return self.send(404, "not found", "text/plain")
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            name = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(body.get("filename", "file")))[:120] or "file"
            ctype = body.get("content_type") or "application/octet-stream"
            media_id = str(uuid.uuid4())
            key = "uploads/%s/%s" % (media_id, name)
            TABLE.put_item(Item={"media_id": media_id, "file_name": name, "content_type": ctype, "s3_key": key,
                                 "status": "PENDING", "uploaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
            url = S3.generate_presigned_url("put_object", Params={"Bucket": BUCKET, "Key": key, "ContentType": ctype}, ExpiresIn=900)
            drop_cache()
            return self.send(200, json.dumps({"media_id": media_id, "url": url}))
        except Exception as e:
            return self.send(500, json.dumps({"error": str(e)}))

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "80"))), Handler).serve_forever()
