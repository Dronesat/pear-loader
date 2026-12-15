import base64
import csv
import json
import netrc
import ssl
import sys
import urllib.error
import urllib.request
from itertools import batched, islice
from pathlib import Path

URL = "https://localhost:9200"
INDEX = "egi_table"
CSV_FILE = "data/egi-accounting.csv"
BATCH_SIZE = 10_000

# Trust our own CA, and reuse the login saved for curl
TLS = ssl.create_default_context(cafile=Path.home() / ".opensearch-ca.pem")
USER, _, PASSWORD = netrc.netrc(Path.home() / ".opensearch.netrc").authenticators("localhost")
AUTH = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()


def request(method, path, body=None):
    """Send one request and return the JSON reply, or None if not found"""
    req = urllib.request.Request(
        URL + path, data=body, method=method,
        headers={"Authorization": AUTH, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, context=TLS, timeout=120) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise SystemExit(f"{method} {path} failed ({e.code}):\n{e.read().decode()}")

# Columns that aren't plain strings; everything else becomes a keyword
TYPES = {
    "time": "date",
    **dict.fromkeys(["cpu_core_count", "disk_used", "job_count", "memory_used",
                     "network_in", "network_out", "vm_count"], "long"),
    **dict.fromkeys(["raw_cpu_eff", "raw_cpu_time", "raw_cpu_work",
                     "raw_wc_time", "raw_wc_work"], "double"),
}

def create_index():
    """Create the index with one typed field per CSV column"""
    with open(CSV_FILE, newline="") as f:
        columns = next(csv.reader(f))
    body = {
        "settings": {"number_of_replicas": 0},  # one node, so nowhere to put a copy
        "mappings": {
            "dynamic": "strict",  # reject unknown fields instead of guessing a type
            "properties": {c: {"type": TYPES.get(c, "keyword")} for c in columns},
        },
    }
    request("PUT", f"/{INDEX}", json.dumps(body).encode())

def read_rows():
    """Yield (row number, document) for every CSV row"""
    with open(CSV_FILE, newline="") as f:
        for number, row in enumerate(csv.DictReader(f), start=1):
            row["time"] = int(row["time"]) // 1_000_000  # nanoseconds -> milliseconds
            # An empty string isn't a valid number, so leave empty cells out
            yield number, {k: v for k, v in row.items() if v != ""}

def bulk_body(rows):
    """Build the _bulk body: an action line, then a document line, per row"""
    lines = []
    for number, doc in rows:
        lines.append(json.dumps({"index": {"_id": str(number)}}))
        lines.append(json.dumps(doc))
    return ("\n".join(lines) + "\n").encode()  # _bulk needs the final newline

def load(limit=None):
    """Load the CSV in batches; limit=None loads every row"""
    done = 0
    for batch in batched(islice(read_rows(), limit), BATCH_SIZE):
        reply = request("POST", f"/{INDEX}/_bulk", bulk_body(batch))
        # _bulk answers 200 even when some rows fail, so check each one
        if reply["errors"]:
            failed = next(i["index"] for i in reply["items"] if "error" in i["index"])
            raise SystemExit(f"Row {failed['_id']} failed: {failed['error']}")
        done += len(batch)
        print(f"Loaded {done:,} rows", end="\r")
    print()
    request("POST", f"/{INDEX}/_refresh")  # make the rows visible to searches

if __name__ == "__main__":
    print("Connected to OpenSearch", request("GET", "/")["version"]["number"])
    
    if request("GET", f"/{INDEX}") is None:
        print(f"Creating index {INDEX}")
        create_index()
    else:
        print(f"Index {INDEX} already exists")

    load(int(sys.argv[1]) if len(sys.argv) > 1 else None)
    print("Documents in index:", request("GET", f"/{INDEX}/_count")["count"])