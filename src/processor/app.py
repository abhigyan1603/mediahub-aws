"""MediaHub processor Lambda.

Trigger: SQS queue (fed by SNS, which is fed by S3 "object created" events).
For every uploaded file it extracts metadata, writes a JSON report to the
processed bucket and marks the DynamoDB record COMPLETED. On any error it marks
the record FAILED and re-raises, so SQS retries and finally moves the message
to the dead-letter queue.
"""
import json
import os
import struct
import urllib.parse
from datetime import datetime, timezone

import boto3

s3 = boto3.client("s3")
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
PROCESSED_BUCKET = os.environ["PROCESSED_BUCKET"]

IMAGE_EXT = {"jpg", "jpeg", "png", "gif"}
SUPPORTED_EXT = IMAGE_EXT | {"pdf", "txt", "csv", "md", "mp4", "mov", "mp3", "wav"}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def image_size(data, ext):
    """Return (width, height) read from the file header, or None."""
    try:
        if ext == "png" and data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if ext == "gif" and data[:3] == b"GIF":
            return struct.unpack("<HH", data[6:10])
        if ext in ("jpg", "jpeg") and data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                length = struct.unpack(">H", data[i + 2:i + 4])[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return (w, h)
                i += 2 + length
    except struct.error:
        pass
    return None


def analyse(bucket, key, ext, size):
    details = {"extension": ext}
    if ext in IMAGE_EXT:
        head = s3.get_object(Bucket=bucket, Key=key, Range="bytes=0-65535")["Body"].read()
        dims = image_size(head, ext)
        if dims:
            details["width"], details["height"] = int(dims[0]), int(dims[1])
    elif ext in ("txt", "csv", "md"):
        text = s3.get_object(Bucket=bucket, Key=key, Range="bytes=0-1048575")["Body"].read().decode("utf-8", "replace")
        details["lines"] = text.count("\n") + 1
        details["words"] = len(text.split())
    elif ext == "pdf" and size <= 5 * 1024 * 1024:
        data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        details["pages_estimate"] = max(data.count(b"/Type /Page") + data.count(b"/Type/Page") - data.count(b"/Type /Pages") - data.count(b"/Type/Pages"), 0)
    return details


def process_object(bucket, key):
    parts = key.split("/", 2)           # uploads/<media_id>/<file name>
    if len(parts) < 3 or parts[0] != "uploads":
        return
    media_id, file_name = parts[1], parts[2]
    try:
        head = s3.head_object(Bucket=bucket, Key=key)
        size = head["ContentLength"]
        ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
        if ext not in SUPPORTED_EXT:
            raise ValueError("Unsupported file type '.%s'" % ext)
        details = analyse(bucket, key, ext, size)
        report = {"media_id": media_id, "file_name": file_name, "size_bytes": size,
                  "content_type": head.get("ContentType", ""), "processed_at": now(), "details": details}
        s3.put_object(Bucket=PROCESSED_BUCKET, Key="processed/%s.json" % media_id,
                      Body=json.dumps(report, indent=2).encode(), ContentType="application/json")
        table.update_item(
            Key={"media_id": media_id},
            UpdateExpression="SET #s = :s, #z = :z, details = :d, processed_at = :t, report_key = :r REMOVE #e",
            ExpressionAttributeNames={"#s": "status", "#e": "error", "#z": "size"},
            ExpressionAttributeValues={":s": "COMPLETED", ":z": size, ":d": json.dumps(details),
                                       ":t": report["processed_at"], ":r": "processed/%s.json" % media_id})
        print("COMPLETED", media_id, details)
    except Exception as e:
        table.update_item(
            Key={"media_id": media_id},
            UpdateExpression="SET #s = :s, #e = :e, processed_at = :t",
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={":s": "FAILED", ":e": str(e)[:300], ":t": now()})
        print("FAILED", media_id, e)
        raise


def handler(event, context):
    for record in event["Records"]:                       # SQS records
        body = json.loads(record["body"])
        if "Message" in body and "Records" not in body:   # SNS envelope (raw delivery off)
            body = json.loads(body["Message"])
        for rec in body.get("Records", []):               # S3 records (absent for s3:TestEvent)
            bucket = rec["s3"]["bucket"]["name"]
            key = urllib.parse.unquote_plus(rec["s3"]["object"]["key"])
            process_object(bucket, key)
    return {"ok": True}
