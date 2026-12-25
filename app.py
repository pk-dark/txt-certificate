"""Certificate Portal backend: Admin upload with auto-generated IDs & Student ID lookup."""

from __future__ import annotations

import io
import os
import secrets
import sqlite3
import string
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

import qrcode
from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
)
from werkzeug.utils import secure_filename

from supabase_store import SupabaseDB

BASE_DIR = Path(__file__).resolve().parent
# Vercel functions mount the deployment bundle at /var/task as read-only. Its
# writable scratch space is /tmp; use that only in the serverless runtime and
# retain project-local storage for local development.
DATA_DIR = Path("/tmp/certificate-portal") if os.environ.get("VERCEL") else BASE_DIR
DEFAULT_DB_PATH = DATA_DIR / "certificates.db"
DEFAULT_UPLOAD_DIR = DATA_DIR / "uploads"
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
MAX_UPLOAD_BYTES = 16 * 1024 * 1024  # 16 MB
ID_ALPHABET = string.ascii_uppercase + string.digits


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY", "dev-change-this-secret-key"),
        ADMIN_PASSWORD=os.environ.get("ADMIN_PASSWORD", "admin123"),
        DATABASE=str(DEFAULT_DB_PATH),
        UPLOAD_FOLDER=str(DEFAULT_UPLOAD_DIR),
        MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
        TEMPLATES_AUTO_RELOAD=True,
    )
    if test_config:
        app.config.update(test_config)

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    init_db(app)

    @app.teardown_appcontext
    def close_db(_exc: BaseException | None = None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def get_db() -> sqlite3.Connection:
        if os.environ.get("SUPABASE_URL"):
            if "db" not in g:
                g.db = SupabaseDB()
            return g.db
        if "db" not in g:
            conn = sqlite3.connect(app.config["DATABASE"])
            conn.row_factory = sqlite3.Row
            g.db = conn
        return g.db

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("is_admin"):
                return jsonify({"error": "Admin authentication required"}), 401
            return view(*args, **kwargs)

        return wrapped

    def generate_unique_cert_id(db: sqlite3.Connection) -> str:
        year = datetime.now(timezone.utc).year
        for _ in range(20):
            token = "".join(secrets.choice(ID_ALPHABET) for _ in range(6))
            cert_id = f"TXT-{year}-{token}"
            exists = db.execute(
                "SELECT 1 FROM certificates WHERE cert_id = ?", (cert_id,)
            ).fetchone()
            if exists is None:
                return cert_id
        raise RuntimeError("Failed to generate a unique certificate ID")

    def serialize_row(row: sqlite3.Row) -> dict:
        cert_id = row["cert_id"]
        has_file = bool(row["stored_filename"])
        return {
            "cert_id": cert_id,
            "student_name": row["student_name"],
            "course_name": row["course_name"],
            "issue_date": row["issue_date"],
            "original_filename": row["original_filename"],
            "file_ext": row["file_ext"],
            "has_file": has_file,
            "created_at": row["created_at"],
            "verify_path": f"/?id={cert_id}",
            "qr_url": f"/api/admin/certificates/{cert_id}/qr",
            "preview_url": f"/files/{cert_id}" if has_file else None,
            "download_url": f"/files/{cert_id}?download=1" if has_file else None,
        }

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/admin")
    def admin_page():
        return render_template("admin.html")

    @app.get("/api/admin/session")
    def admin_session_status():
        return jsonify({"authenticated": bool(session.get("is_admin"))})

    @app.post("/api/admin/login")
    def admin_login():
        payload = request.get_json(silent=True) or {}
        password = payload.get("password", "")
        if not secrets.compare_digest(str(password), str(app.config["ADMIN_PASSWORD"])):
            return jsonify({"error": "Invalid admin password"}), 401
        session["is_admin"] = True
        return jsonify({"authenticated": True})

    @app.post("/api/admin/logout")
    def admin_logout():
        session.pop("is_admin", None)
        return jsonify({"authenticated": False})

    @app.get("/api/admin/certificates")
    @admin_required
    def list_certificates():
        db = get_db()
        rows = db.execute(
            "SELECT * FROM certificates ORDER BY id DESC"
        ).fetchall()
        return jsonify({"certificates": [serialize_row(r) for r in rows]})

    @app.post("/api/admin/certificates")
    @admin_required
    def create_certificate_record():
        payload = request.get_json(silent=True) or request.form
        student_name = (payload.get("student_name") or "").strip()
        course_name = (payload.get("course_name") or "").strip()
        issue_date = (payload.get("issue_date") or "").strip()

        if not student_name:
            return jsonify({"error": "Student name is required"}), 400

        db = get_db()
        cert_id = generate_unique_cert_id(db)
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db.execute(
            """
            INSERT INTO certificates (
                cert_id, student_name, course_name, issue_date,
                original_filename, stored_filename, file_ext, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cert_id,
                student_name,
                course_name or "General",
                issue_date or now_iso[:10],
                "",
                "",
                "",
                now_iso,
            ),
        )
        db.commit()

        row = db.execute(
            "SELECT * FROM certificates WHERE cert_id = ?", (cert_id,)
        ).fetchone()
        return jsonify({"certificate": serialize_row(row)}), 201

    @app.post("/api/admin/upload")
    @admin_required
    def upload_certificate():
        student_name = (request.form.get("student_name") or "").strip()
        course_name = (request.form.get("course_name") or "").strip()
        issue_date = (request.form.get("issue_date") or "").strip()
        uploaded = request.files.get("certificate_file")

        if not student_name:
            return jsonify({"error": "Student name is required"}), 400
        if uploaded is None or not uploaded.filename:
            return jsonify({"error": "Certificate file is required"}), 400

        safe_original = secure_filename(uploaded.filename)
        ext = Path(safe_original).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            return (
                jsonify(
                    {
                        "error": (
                            "Unsupported file type. Allowed: "
                            + ", ".join(sorted(ALLOWED_EXTENSIONS))
                        )
                    }
                ),
                400,
            )

        db = get_db()
        cert_id = generate_unique_cert_id(db)
        stored_filename = f"{cert_id}{ext}"
        if os.environ.get("SUPABASE_URL"):
            get_db().upload(
                stored_filename,
                uploaded.read(),
                uploaded.mimetype or "application/octet-stream",
            )
        else:
            dest_path = Path(app.config["UPLOAD_FOLDER"]) / stored_filename
            uploaded.save(dest_path)

        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db.execute(
            """
            INSERT INTO certificates (
                cert_id, student_name, course_name, issue_date,
                original_filename, stored_filename, file_ext, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cert_id,
                student_name,
                course_name or "General",
                issue_date or now_iso[:10],
                safe_original,
                stored_filename,
                ext,
                now_iso,
            ),
        )
        db.commit()

        row = db.execute(
            "SELECT * FROM certificates WHERE cert_id = ?", (cert_id,)
        ).fetchone()
        return jsonify({"certificate": serialize_row(row)}), 201

    @app.post("/api/admin/certificates/<cert_id>/file")
    @app.post("/api/admin/certificates/<cert_id>/replace")
    @admin_required
    def replace_certificate_file(cert_id: str):
        normalized_id = cert_id.strip().upper()
        db = get_db()
        row = db.execute(
            "SELECT * FROM certificates WHERE cert_id = ?", (normalized_id,)
        ).fetchone()
        if row is None:
            return jsonify({"error": "Certificate not found"}), 404

        uploaded = request.files.get("certificate_file")
        if uploaded is None or not uploaded.filename:
            return jsonify({"error": "Certificate file is required"}), 400

        safe_original = secure_filename(uploaded.filename)
        ext = Path(safe_original).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            return (
                jsonify(
                    {
                        "error": (
                            "Unsupported file type. Allowed: "
                            + ", ".join(sorted(ALLOWED_EXTENSIONS))
                        )
                    }
                ),
                400,
            )

        new_stored = f"{normalized_id}{ext}"
        if os.environ.get("SUPABASE_URL"):
            db.upload(
                new_stored,
                uploaded.read(),
                uploaded.mimetype or "application/octet-stream",
            )
        else:
            dest_path = Path(app.config["UPLOAD_FOLDER"]) / new_stored
            uploaded.save(dest_path)

        old_stored = row["stored_filename"]
        if old_stored and old_stored != new_stored:
            if os.environ.get("SUPABASE_URL"):
                db.delete_file(old_stored)
            else:
                old_path = Path(app.config["UPLOAD_FOLDER"]) / old_stored
                if old_path.exists():
                    old_path.unlink()

        db.execute(
            """
            UPDATE certificates
            SET original_filename = ?, stored_filename = ?, file_ext = ?
            WHERE cert_id = ?
            """,
            (safe_original, new_stored, ext, normalized_id),
        )
        db.commit()

        updated = db.execute(
            "SELECT * FROM certificates WHERE cert_id = ?", (normalized_id,)
        ).fetchone()
        return jsonify({"certificate": serialize_row(updated)})

    @app.get("/api/admin/certificates/<cert_id>/qr")
    @admin_required
    def certificate_qr(cert_id: str):
        normalized_id = cert_id.strip().upper()
        db = get_db()
        row = db.execute(
            "SELECT 1 FROM certificates WHERE cert_id = ?", (normalized_id,)
        ).fetchone()
        if row is None:
            return jsonify({"error": "Certificate not found"}), 404

        raw_base = (request.args.get("base_url") or "").strip().rstrip("/")
        parsed = urlparse(raw_base)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            base_url = raw_base
        else:
            base_url = request.url_root.rstrip("/")

        verify_url = f"{base_url}/?id={normalized_id}"
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=2,
        )
        qr.add_data(verify_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        as_attachment = request.args.get("download") == "1"
        return send_file(
            buf,
            mimetype="image/png",
            as_attachment=as_attachment,
            download_name=f"{normalized_id}-qr.png",
        )

    @app.delete("/api/admin/certificates/<cert_id>")
    @admin_required
    def delete_certificate(cert_id: str):
        normalized_id = cert_id.strip().upper()
        db = get_db()
        row = db.execute(
            "SELECT * FROM certificates WHERE cert_id = ?", (normalized_id,)
        ).fetchone()
        if row is None:
            return jsonify({"error": "Certificate not found"}), 404

        if os.environ.get("SUPABASE_URL"):
            db.delete_file(row["stored_filename"])
        else:
            file_path = Path(app.config["UPLOAD_FOLDER"]) / row["stored_filename"]
            if file_path.exists():
                file_path.unlink()

        db.execute("DELETE FROM certificates WHERE cert_id = ?", (normalized_id,))
        db.commit()
        return jsonify({"deleted": normalized_id})

    @app.get("/api/certificate/<cert_id>")
    def lookup_certificate(cert_id: str):
        normalized_id = cert_id.strip().upper()
        if not normalized_id:
            return jsonify({"error": "Certificate ID is required"}), 400

        db = get_db()
        row = db.execute(
            "SELECT * FROM certificates WHERE cert_id = ?", (normalized_id,)
        ).fetchone()
        if row is None:
            return jsonify({"error": "Certificate ID not found"}), 404

        return jsonify({"certificate": serialize_row(row)})

    @app.get("/files/<cert_id>")
    def serve_certificate_file(cert_id: str):
        normalized_id = cert_id.strip().upper()
        db = get_db()
        row = db.execute(
            "SELECT * FROM certificates WHERE cert_id = ?", (normalized_id,)
        ).fetchone()
        if row is None or not row["stored_filename"]:
            abort(404)

        if os.environ.get("SUPABASE_URL"):
            url = db.public_file_url(row["stored_filename"])
            if request.args.get("download") == "1":
                url += "?download=1"
            return redirect(url)

        as_attachment = request.args.get("download") == "1"
        return send_from_directory(
            app.config["UPLOAD_FOLDER"],
            row["stored_filename"],
            as_attachment=as_attachment,
            download_name=f"{row['cert_id']}{row['file_ext']}",
        )

    return app


def init_db(app: Flask) -> None:
    """Ensure the SQLite certificates table exists."""
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS certificates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cert_id TEXT NOT NULL UNIQUE,
                student_name TEXT NOT NULL,
                course_name TEXT NOT NULL,
                issue_date TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                file_ext TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


# Vercel imports this module and expects a Flask application named ``app``.
app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
