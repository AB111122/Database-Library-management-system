"""Flask web application and REST API for the Distributed Library Management System."""

import atexit
import os
from functools import wraps

import psycopg2
from flask import Flask, jsonify, render_template, request

from db import ALL_NODES, check_node_health, close_all_pools, query_all
from services import books as books_svc
from services import borrow as borrow_svc
from services import dba as dba_svc
from services import members as members_svc
from services import reports as reports_svc

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

atexit.register(close_all_pools)


def api_handler(fn):
    """Uniform error handling wrapper for JSON API routes."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except LookupError as exc:
            return jsonify({"error": str(exc)}), 404
        except borrow_svc.ConflictError as exc:
            return jsonify({"error": str(exc)}), 409
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 409
        except psycopg2.Error as exc:
            msg = (exc.pgerror or str(exc)).strip().splitlines()[0]
            return jsonify({"error": f"Database error: {msg}"}), 500
        except Exception as exc:
            return jsonify({"error": f"Internal server error: {exc}"}), 500
    return wrapper


# ============================================================================
# HTML Page Routes
# ============================================================================

@app.route("/")
def page_dashboard():
    return render_template("dashboard.html", active_page="dashboard")


@app.route("/books")
def page_books():
    return render_template("books.html", active_page="books")


@app.route("/members")
def page_members():
    return render_template("members.html", active_page="members")


@app.route("/borrow")
def page_borrow():
    return render_template("borrow.html", active_page="borrow")


@app.route("/reports")
def page_reports():
    return render_template("reports.html", active_page="reports")


@app.route("/dba")
def page_dba():
    return render_template("dba.html", active_page="dba")


# ============================================================================
# Health & Dashboard Endpoints
# ============================================================================

@app.route("/api/nodes/health", methods=["GET"])
@api_handler
def api_nodes_health():
    nodes = [check_node_health(n) for n in ALL_NODES]
    all_online = all(n["status"] == "online" for n in nodes)
    return jsonify({"all_online": all_online, "nodes": nodes})


@app.route("/api/dashboard", methods=["GET"])
@api_handler
def api_dashboard():
    return jsonify(reports_svc.get_dashboard_summary())


@app.route("/api/branches", methods=["GET"])
@api_handler
def api_branches():
    rows = query_all("hq_db", "SELECT branch_id, branch_name, city, address, phone FROM branches ORDER BY branch_id")
    return jsonify({"branches": rows})


# ============================================================================
# Books & Copies Endpoints
# ============================================================================

@app.route("/api/books", methods=["GET"])
@api_handler
def api_list_books():
    search = request.args.get("search")
    category = request.args.get("category")
    books = books_svc.list_catalog(search=search, category=category)
    return jsonify({"books": books, "count": len(books)})


@app.route("/api/books/categories", methods=["GET"])
@api_handler
def api_book_categories():
    return jsonify({"categories": books_svc.list_categories()})


@app.route("/api/books", methods=["POST"])
@api_handler
def api_create_book():
    payload = request.get_json(silent=True) or {}
    created = books_svc.create_book(payload)
    return jsonify(created), 201


@app.route("/api/books/<path:isbn>/replication-check", methods=["GET"])
@api_handler
def api_book_replication_check(isbn):
    return jsonify({"isbn": isbn, "nodes": books_svc.check_book_on_all_nodes(isbn)})


@app.route("/api/books/<path:isbn>", methods=["GET"])
@api_handler
def api_get_book(isbn):
    book = books_svc.get_book(isbn)
    if not book:
        raise LookupError(f"Book '{isbn}' not found.")
    return jsonify(book)


@app.route("/api/books/<path:isbn>", methods=["PUT"])
@api_handler
def api_update_book(isbn):
    payload = request.get_json(silent=True) or {}
    updated = books_svc.update_book(isbn, payload)
    return jsonify(updated)


@app.route("/api/books/<path:isbn>", methods=["DELETE"])
@api_handler
def api_delete_book(isbn):
    result = books_svc.delete_book(isbn)
    return jsonify(result)


@app.route("/api/copies", methods=["GET"])
@api_handler
def api_list_copies():
    branch_id = request.args.get("branch_id", type=int)
    isbn = request.args.get("isbn")
    status = request.args.get("status")
    copies = books_svc.list_copies(branch_id=branch_id, isbn=isbn, status=status)
    return jsonify({"copies": copies, "count": len(copies)})


@app.route("/api/copies", methods=["POST"])
@api_handler
def api_add_copy():
    payload = request.get_json(silent=True) or {}
    created = books_svc.add_copy(payload)
    return jsonify(created), 201


@app.route("/api/books/search-across-branches", methods=["GET"])
@api_handler
def api_search_across_branches():
    query_str = request.args.get("q", "")
    isbn = request.args.get("isbn")
    from_branch_id = request.args.get("from_branch_id", default=1, type=int)
    result = books_svc.cross_branch_search(query_str=query_str, isbn=isbn, from_branch_id=from_branch_id)
    return jsonify(result)


# ============================================================================
# Members Endpoints (Vertical + Horizontal Fragmentation)
# ============================================================================

@app.route("/api/members", methods=["GET"])
@api_handler
def api_list_members():
    branch_id = request.args.get("branch_id", type=int)
    search = request.args.get("search")
    members = members_svc.list_members(branch_id=branch_id, search=search)
    return jsonify({"members": members, "count": len(members)})


@app.route("/api/members", methods=["POST"])
@api_handler
def api_register_member():
    payload = request.get_json(silent=True) or {}
    result = members_svc.register_member(payload)
    return jsonify(result), 201


@app.route("/api/members/<int:member_id>", methods=["GET"])
@api_handler
def api_get_member(member_id):
    member = members_svc.get_member(member_id)
    if not member:
        raise LookupError(f"Member {member_id} not found.")
    return jsonify(member)


@app.route("/api/members/<int:member_id>", methods=["PUT"])
@api_handler
def api_update_member(member_id):
    payload = request.get_json(silent=True) or {}
    updated = members_svc.update_member(member_id, payload)
    return jsonify(updated)


# ============================================================================
# Borrow, Return, Renew Endpoints (Local + 2PC)
# ============================================================================

@app.route("/api/borrowings", methods=["GET"])
@api_handler
def api_list_borrowings():
    status = request.args.get("status")
    branch_id = request.args.get("branch_id", type=int)
    cross_only = request.args.get("cross_branch", "").lower() in ("1", "true", "yes")
    rows = borrow_svc.list_borrowings(status=status, branch_id=branch_id, cross_branch_only=cross_only)
    return jsonify({"borrowings": rows, "count": len(rows)})


@app.route("/api/borrow", methods=["POST"])
@api_handler
def api_borrow():
    payload = request.get_json(silent=True) or {}
    member_id = payload.get("member_id")
    copy_id = payload.get("copy_id")
    loan_days = payload.get("loan_days", 14)
    sim_fail = payload.get("simulate_failure")
    if member_id is None or copy_id is None:
        raise ValueError("member_id and copy_id are required.")
    result = borrow_svc.borrow_book(member_id=member_id, copy_id=copy_id, loan_days=loan_days, simulate_failure=sim_fail)
    if not result.get("success"):
        return jsonify(result), 422
    return jsonify(result), 201


@app.route("/api/return", methods=["POST"])
@api_handler
def api_return():
    payload = request.get_json(silent=True) or {}
    borrow_id = payload.get("borrow_id")
    sim_fail = payload.get("simulate_failure")
    if borrow_id is None:
        raise ValueError("borrow_id is required.")
    result = borrow_svc.return_book(borrow_id=borrow_id, simulate_failure=sim_fail)
    if not result.get("success"):
        return jsonify(result), 422
    return jsonify(result)


@app.route("/api/renew", methods=["POST"])
@api_handler
def api_renew():
    payload = request.get_json(silent=True) or {}
    borrow_id = payload.get("borrow_id")
    extra_days = payload.get("extra_days", 7)
    if borrow_id is None:
        raise ValueError("borrow_id is required.")
    result = borrow_svc.renew_borrowing(borrow_id=borrow_id, extra_days=extra_days)
    return jsonify(result)


# ============================================================================
# Centralized Reports Endpoints
# ============================================================================

@app.route("/api/reports", methods=["GET"])
@api_handler
def api_list_reports():
    return jsonify({"reports": reports_svc.list_report_definitions()})


@app.route("/api/reports/<report_key>", methods=["GET"])
@api_handler
def api_run_report(report_key):
    return jsonify(reports_svc.run_report(report_key))


# ============================================================================
# DBA Console Endpoints
# ============================================================================

@app.route("/api/dba/fragments", methods=["GET"])
@api_handler
def api_dba_fragments():
    return jsonify(dba_svc.get_fragments_overview())


@app.route("/api/dba/replication", methods=["GET"])
@api_handler
def api_dba_replication():
    return jsonify(dba_svc.get_replication_status())


@app.route("/api/dba/consistency", methods=["GET"])
@api_handler
def api_dba_consistency():
    return jsonify(dba_svc.run_consistency_checks())


@app.route("/api/dba/explain", methods=["GET"])
@api_handler
def api_dba_explain():
    report_key = request.args.get("report", "branch_inventory")
    return jsonify(reports_svc.explain_report(report_key))


@app.route("/api/dba/prepared-xacts", methods=["GET"])
@api_handler
def api_dba_prepared_xacts():
    xacts = dba_svc.get_prepared_xacts()
    return jsonify({"prepared_xacts": xacts, "count": len(xacts), "simulate_failure": borrow_svc.get_simulate_failure()})


@app.route("/api/dba/prepared-xacts/resolve", methods=["POST"])
@api_handler
def api_dba_resolve_prepared():
    payload = request.get_json(silent=True) or {}
    result = dba_svc.resolve_prepared_xact(
        node_name=payload.get("node"),
        gid=payload.get("gid"),
        action=payload.get("action"),
    )
    return jsonify(result)


@app.route("/api/dba/simulate-failure", methods=["GET"])
@api_handler
def api_dba_get_simulate_failure():
    return jsonify({"simulate_failure": borrow_svc.get_simulate_failure()})


@app.route("/api/dba/simulate-failure", methods=["POST"])
@api_handler
def api_dba_set_simulate_failure():
    payload = request.get_json(silent=True) or {}
    if "enabled" not in payload:
        raise ValueError("'enabled' boolean field is required.")
    state = borrow_svc.set_simulate_failure(bool(payload["enabled"]))
    return jsonify({"simulate_failure": state})


@app.route("/api/dba/queries", methods=["GET"])
@api_handler
def api_dba_list_queries():
    return jsonify({"presets": dba_svc.list_distributed_query_presets()})


@app.route("/api/dba/queries/<preset_key>", methods=["GET"])
@api_handler
def api_dba_run_query(preset_key):
    return jsonify(dba_svc.run_distributed_query_preset(preset_key))


if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("FLASK_PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    print(f"Starting Distributed Library Management System on http://localhost:{port}")
    app.run(host=host, port=port, debug=debug, threaded=True)
