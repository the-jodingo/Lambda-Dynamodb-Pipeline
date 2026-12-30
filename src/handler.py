"""Reads an orders CSV from S3, saves the valid rows to DynamoDB and sets bad rows aside."""
import csv
import io
import json
import os
from decimal import Decimal
from urllib.parse import unquote_plus

import boto3

FIELDS = ["order_id", "customer", "product", "quantity", "unit_price"]
LIMIT = 1_000_000

s3 = boto3.client("s3")
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def parse_row(row):
    """Turn one CSV row into a DynamoDB item, or raise ValueError saying what is wrong."""
    if None in row:
        raise ValueError("too many columns")
    row = {name: (row[name] or "").strip() for name in FIELDS}
    for name in FIELDS:
        if not row[name]:
            raise ValueError(f"{name} is empty")
        if len(row[name]) > 200:
            raise ValueError(f"{name} is too long")
    try:
        quantity = int(row["quantity"])
        price = Decimal(row["unit_price"])
        in_range = 0 < quantity <= LIMIT and 0 < price <= LIMIT
    except (ValueError, ArithmeticError):
        raise ValueError("quantity and unit_price must be numbers") from None
    if not in_range:
        raise ValueError(f"quantity and unit_price must be above 0 and at most {LIMIT}")
    if price != round(price, 2):
        raise ValueError("unit_price can have at most 2 decimal places")
    price = round(price, 2)
    return {**row, "quantity": quantity, "unit_price": price, "total": quantity * price}


def process_file(bucket, key):
    # shortcut: loads the whole file into memory, stream it if files grow past about 50 MB
    text = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = [name for name in FIELDS if name not in (reader.fieldnames or [])]
    if missing:
        # Fails the whole file: Lambda retries twice, then sends the event to the SQS queue
        raise ValueError(f"{key} is missing columns: {', '.join(missing)}")

    saved, rejected = 0, []
    # The same order_id overwrites itself, so a retry never creates duplicates
    with table.batch_writer(overwrite_by_pkeys=["order_id"]) as batch:
        for row in reader:
            try:
                item = parse_row(row)
            except ValueError as error:
                rejected.append({**{name: row[name] for name in FIELDS}, "error": str(error)})
                continue
            batch.put_item(Item={**item, "source_file": key})
            saved += 1

    if rejected:
        out = io.StringIO(newline="")
        writer = csv.DictWriter(out, [*FIELDS, "error"])
        writer.writeheader()
        writer.writerows(rejected)
        s3.put_object(
            Bucket=bucket,
            Key="rejected/" + key.removeprefix("incoming/"),
            Body=out.getvalue().encode(),
            ContentType="text/csv",
        )
    return {"file": key, "saved": saved, "rejected": len(rejected)}


def lambda_handler(event, context):
    results = [
        process_file(r["s3"]["bucket"]["name"], unquote_plus(r["s3"]["object"]["key"]))
        for r in event.get("Records", [])
    ]
    print(json.dumps(results))
    return results
