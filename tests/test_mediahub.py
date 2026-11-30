import importlib.util
import json
import os
import struct
import threading
import urllib.request
import zlib
from http.server import ThreadingHTTPServer

import boto3
import pytest
from moto import mock_aws

ROOT = os.path.dirname(os.path.dirname(__file__))
os.environ.update(AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x", AWS_DEFAULT_REGION="us-east-1", AWS_REGION="us-east-1")
UP, PR, TBL = "up-bucket", "pr-bucket", "MediaHubTable"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def png(w, h):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


@pytest.fixture
def aws():
    with mock_aws():
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket=UP)
        s3.create_bucket(Bucket=PR)
        db = boto3.client("dynamodb")
        db.create_table(TableName=TBL, BillingMode="PAY_PER_REQUEST",
                        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in ("media_id", "status", "uploaded_at")],
                        KeySchema=[{"AttributeName": "media_id", "KeyType": "HASH"}],
                        GlobalSecondaryIndexes=[{"IndexName": "status-index", "Projection": {"ProjectionType": "ALL"},
                                                 "KeySchema": [{"AttributeName": "status", "KeyType": "HASH"},
                                                               {"AttributeName": "uploaded_at", "KeyType": "RANGE"}]}])
        os.environ.update(TABLE_NAME=TBL, PROCESSED_BUCKET=PR, UPLOAD_BUCKET=UP, REDIS_HOST="")
        yield s3, boto3.resource("dynamodb").Table(TBL)


def sqs_event(key):
    s3rec = {"Records": [{"s3": {"bucket": {"name": UP}, "object": {"key": key.replace("/", "/")}}}]}
    return {"Records": [{"body": json.dumps(s3rec)}]}


def seed(table, mid, name):
    table.put_item(Item={"media_id": mid, "file_name": name, "status": "PENDING", "uploaded_at": "2026-11-29T10:00:00Z", "s3_key": "uploads/%s/%s" % (mid, name)})


def test_processor_image_completed(aws):
    s3, table = aws
    proc = load("proc1", "src/processor/app.py")
    s3.put_object(Bucket=UP, Key="uploads/id1/pic.png", Body=png(30, 20), ContentType="image/png")
    seed(table, "id1", "pic.png")
    proc.handler(sqs_event("uploads/id1/pic.png"), None)
    item = table.get_item(Key={"media_id": "id1"})["Item"]
    assert item["status"] == "COMPLETED"
    assert json.loads(item["details"]) == {"extension": "png", "width": 30, "height": 20}
    report = json.loads(s3.get_object(Bucket=PR, Key="processed/id1.json")["Body"].read())
    assert report["details"]["width"] == 30


def test_processor_text_and_key_decoding(aws):
    s3, table = aws
    proc = load("proc2", "src/processor/app.py")
    s3.put_object(Bucket=UP, Key="uploads/id2/my notes.txt", Body=b"hello world\nsecond line")
    seed(table, "id2", "my notes.txt")
    proc.handler(sqs_event("uploads/id2/my+notes.txt"), None)    # S3 events encode spaces as '+'
    item = table.get_item(Key={"media_id": "id2"})["Item"]
    assert item["status"] == "COMPLETED" and json.loads(item["details"])["words"] == 4


def test_processor_unsupported_marks_failed_and_raises(aws):
    s3, table = aws
    proc = load("proc3", "src/processor/app.py")
    s3.put_object(Bucket=UP, Key="uploads/id3/data.xyz", Body=b"junk")
    seed(table, "id3", "data.xyz")
    with pytest.raises(ValueError):
        proc.handler(sqs_event("uploads/id3/data.xyz"), None)
    item = table.get_item(Key={"media_id": "id3"})["Item"]
    assert item["status"] == "FAILED" and "Unsupported" in item["error"]


def test_processor_ignores_test_event(aws):
    proc = load("proc4", "src/processor/app.py")
    proc.handler({"Records": [{"body": json.dumps({"Event": "s3:TestEvent"})}]}, None)


def test_jpeg_and_gif_headers(aws):
    proc = load("proc5", "src/processor/app.py")
    gif = b"GIF89a" + struct.pack("<HH", 640, 480) + b"\x00" * 10
    assert proc.image_size(gif, "gif") == (640, 480)
    jpg = b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 4) + b"\x00\x00" + b"\xff\xc0" + struct.pack(">H", 11) + b"\x08" + struct.pack(">HH", 100, 200) + b"\x00" * 6
    assert proc.image_size(jpg, "jpg") == (200, 100)
    assert proc.image_size(b"garbage", "png") is None


def test_web_app_end_to_end(aws):
    s3, table = aws
    web = load("webapp", "src/webapp/app.py")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_port
    try:
        assert urllib.request.urlopen(base + "/health").read() == b"ok"
        assert b"MediaHub" in urllib.request.urlopen(base + "/").read()
        req = urllib.request.Request(base + "/api/presign", method="POST", data=json.dumps({"filename": "a b.png", "content_type": "image/png"}).encode())
        pre = json.loads(urllib.request.urlopen(req).read())
        assert "X-Amz-Signature" in pre["url"] and "a_b.png" in pre["url"]
        listing = json.loads(urllib.request.urlopen(base + "/api/media").read())
        assert listing["source"] == "DynamoDB" and listing["items"][0]["status"] == "PENDING"
        assert json.loads(urllib.request.urlopen(base + "/api/media?status=FAILED").read())["items"] == []
        assert json.loads(urllib.request.urlopen(base + "/api/media?status=PENDING").read())["items"][0]["media_id"] == pre["media_id"]
        s3.put_object(Bucket=UP, Key="uploads/%s/a_b.png" % pre["media_id"], Body=b"x")

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        try:
            urllib.request.build_opener(NoRedirect).open(base + "/download/" + pre["media_id"])
        except urllib.error.HTTPError as e:
            assert e.code == 302 and "X-Amz-Signature" in e.headers["Location"]
    finally:
        srv.shutdown()


def test_cache_aside_logic(aws, monkeypatch):
    web = load("webapp2", "src/webapp/app.py")

    class FakeRedis(dict):
        def get(self, k): return dict.get(self, k)
        def setex(self, k, ttl, v): self[k] = v
        def scan_iter(self, pat): return list(self)
        def delete(self, k): self.pop(k, None)
    fake = FakeRedis()
    monkeypatch.setattr(web, "redis_client", lambda: fake)
    seed(aws[1], "c1", "c.txt")
    assert web.list_media()["source"] == "DynamoDB"
    assert web.list_media()["source"] == "ElastiCache (Redis)"
    web.drop_cache()
    assert web.list_media()["source"] == "DynamoDB"
