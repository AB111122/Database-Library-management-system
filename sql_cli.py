import sys
import psycopg2

PORTS = {"hq": 5430, "khi": 5431, "lhr": 5432, "isb": 5433}
node = sys.argv[1] if len(sys.argv) > 1 else "hq"

conn = psycopg2.connect(host="127.0.0.1", port=PORTS[node],
                        user="postgres", password="postgres", dbname="dlms")
conn.autocommit = True
print(f"Connected to {node} (port {PORTS[node]}). End statements with ;  Type exit to quit.")

buf = ""
while True:
    line = input(f"{node}> " if not buf else "   -> ")
    if line.strip().lower() in ("exit", "quit", "\\q"):
        break
    buf += " " + line
    if not buf.strip().endswith(";"):
        continue
    try:
        with conn.cursor() as cur:
            cur.execute(buf)
            if cur.description:
                print(" | ".join(c[0] for c in cur.description))
                for row in cur.fetchall():
                    print(" | ".join(str(v) for v in row))
            else:
                print(f"OK, {cur.rowcount} row(s) affected")
    except Exception as e:
        print("ERROR:", e)
    buf = ""
conn.close()