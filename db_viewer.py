from flask import Flask, request, render_template_string
import psycopg2
from psycopg2 import sql

PORTS = {"hq": 5430, "khi": 5431, "lhr": 5432, "isb": 5433}
app = Flask(__name__)

PAGE = """
<!doctype html><title>DB Viewer</title>
{% if refresh %}<meta http-equiv="refresh" content="3">{% endif %}
<style>
body{font-family:Segoe UI,Arial;margin:0;background:#f4f6fa;color:#222}
header{background:#3730a3;color:#fff;padding:10px 20px;display:flex;gap:10px;align-items:center}
header a{color:#fff;text-decoration:none;padding:6px 12px;border-radius:6px;background:#4f46e5}
header a.on{background:#fff;color:#3730a3;font-weight:600}
.wrap{display:flex}
aside{width:240px;background:#fff;min-height:100vh;padding:12px;box-sizing:border-box}
aside a{display:flex;justify-content:space-between;padding:7px 10px;color:#222;text-decoration:none;border-radius:6px}
aside a.on,aside a:hover{background:#e0e7ff}
main{flex:1;padding:16px;overflow:auto}
table{border-collapse:collapse;background:#fff;font-size:13px}
th{background:#e0e7ff;position:sticky;top:0}
th,td{border:1px solid #ddd;padding:5px 9px;text-align:left;max-width:320px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
textarea{width:100%;height:70px;font-family:Consolas,monospace}
.err{background:#fee2e2;padding:10px;border-radius:6px}.ok{background:#dcfce7;padding:10px;border-radius:6px}
button{padding:6px 14px}
</style>
<header><b>DLMS DB Viewer</b>
{% for n in nodes %}<a class="{{'on' if n==node}}" href="/?node={{n}}{{'&refresh=1' if refresh}}">{{n.upper()}} :{{ports[n]}}</a>{% endfor %}
<span style="margin-left:auto"><a href="/?node={{node}}&table={{table or ''}}&refresh={{'' if refresh else 1}}">Auto-refresh: {{'ON' if refresh else 'OFF'}}</a></span>
</header>
<div class="wrap">
<aside><b>Tables</b>
{% for t,c in tables %}<a class="{{'on' if t==table}}" href="/?node={{node}}&table={{t}}{{'&refresh=1' if refresh}}"><span>{{t}}</span><span>{{c}}</span></a>{% endfor %}
<hr><a href="/?node={{node}}&q=SELECT * FROM pg_prepared_xacts;">Prepared (2PC) txns</a>
</aside>
<main>
<form method="get"><input type="hidden" name="node" value="{{node}}">
<textarea name="q" placeholder="Write SQL here, e.g. SELECT * FROM audit_log ORDER BY 1 DESC LIMIT 20;">{{q}}</textarea>
<button>Run SQL</button> <small>Runs with autocommit. Be careful with UPDATE/DELETE.</small></form><br>
{% if err %}<div class="err">{{err}}</div>{% endif %}
{% if msg %}<div class="ok">{{msg}}</div>{% endif %}
{% if cols %}<b>{{table or 'Query result'}}</b> ({{rows|length}} rows shown, newest first for tables)<br><br>
<table><tr>{% for c in cols %}<th>{{c}}</th>{% endfor %}</tr>
{% for r in rows %}<tr>{% for v in r %}<td title="{{v}}">{{v}}</td>{% endfor %}</tr>{% endfor %}</table>
{% if table %}<p><a href="/?node={{node}}&table={{table}}&page={{page-1 if page>1 else 1}}">&lt; Prev</a> Page {{page}}
<a href="/?node={{node}}&table={{table}}&page={{page+1}}">Next &gt;</a></p>{% endif %}
{% elif not err and not msg %}<p>Pick a table on the left or run a query.</p>{% endif %}
</main></div>
"""

@app.route("/")
def index():
    node = request.args.get("node", "hq")
    if node not in PORTS:
        node = "hq"
    table = request.args.get("table")
    try:
        page = max(int(request.args.get("page", 1)), 1)
    except ValueError:
        page = 1
    refresh = request.args.get("refresh")
    q = request.args.get("q", "").strip()
    cols, rows, tables, err, msg = [], [], [], None, None
    try:
        conn = psycopg2.connect(host="127.0.0.1", port=PORTS[node], user="postgres",
                                password="postgres", dbname="dlms", connect_timeout=5)
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY 1")
        names = [r[0] for r in cur.fetchall()]
        for n in names:
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(n)))
            tables.append((n, cur.fetchone()[0]))
        if q:
            cur.execute(q)
            if cur.description:
                cols = [d[0] for d in cur.description]
                rows = cur.fetchmany(500)
            else:
                msg = f"OK, {cur.rowcount} row(s) affected"
        elif table in names:
            cur.execute(sql.SQL("SELECT * FROM {} ORDER BY 1 DESC LIMIT 50 OFFSET %s")
                        .format(sql.Identifier(table)), (50 * (page - 1),))
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
        conn.close()
    except Exception as e:
        err = str(e)
    return render_template_string(PAGE, nodes=list(PORTS), ports=PORTS, node=node, table=table,
                                  page=page, refresh=refresh, q=q, cols=cols, rows=rows,
                                  tables=tables, err=err, msg=msg)

if __name__ == "__main__":
    app.run(port=5050, debug=False)
