import os
import secrets
from pathlib import Path

from flask import Flask, g, render_template, request

import auth
import db
from modules import bookings, scheduling, spaces


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=Path(app.instance_path) / "portal.sqlite3",
        SECRET_KEY=os.environ.get("PORTAL_SECRET_KEY") or secrets.token_hex(32),
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config is not None:
        app.config.update(config)

    db.init_app(app)
    app.register_blueprint(auth.bp)
    app.register_blueprint(spaces.bp)
    app.register_blueprint(bookings.bp)
    app.register_blueprint(scheduling.bp)

    @app.after_request
    def prevent_sensitive_cache(response):
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("403.html"), 403

    @app.get("/")
    def home():
        conn = db.get_db()
        stats = {
            "active_rooms": conn.execute(
                "SELECT COUNT(*) FROM rooms WHERE is_active = 1"
            ).fetchone()[0],
            "pano_rooms": conn.execute(
                "SELECT COUNT(*) FROM rooms WHERE is_active = 1 AND panorama_url IS NOT NULL AND panorama_url != ''"
            ).fetchone()[0],
            "approved_bookings": conn.execute(
                "SELECT COUNT(*) FROM bookings WHERE status = '已核准'"
            ).fetchone()[0],
            "confirmed_courses": conn.execute(
                "SELECT COUNT(*) FROM course_preferences WHERE status = '已確認'"
            ).fetchone()[0],
        }
        admin_alerts = None
        if g.user and g.user["role"] == "admin":
            admin_alerts = {
                "pending_users": conn.execute(
                    "SELECT COUNT(*) FROM users WHERE status = 'pending'"
                ).fetchone()[0],
                "pending_bookings": conn.execute(
                    "SELECT COUNT(*) FROM bookings WHERE status = '待審核'"
                ).fetchone()[0],
                "unreturned_bookings": conn.execute(
                    "SELECT COUNT(*) FROM bookings WHERE status = '已核准' AND is_picked_up = 1 AND is_returned = 0"
                ).fetchone()[0],
            }
        return render_template("home.html", stats=stats, admin_alerts=admin_alerts)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
