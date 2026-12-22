import sqlite3
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_app(app):
    app.teardown_appcontext(close_db)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    with app.app_context():
        connection = get_db()
        schema = Path(__file__).with_name("schema.sql")
        connection.executescript(schema.read_text(encoding="utf-8"))

        # 初始化預設角色帳號 (管理員、教師、學生)，方便三位組員直接登入與測試各自模組
        preset_users = [
            ("admin", "admin1234", "系統管理員", "admin", "approved", "admin@ncnu.edu.tw"),
            ("teacher", "teacher1234", "陳教授", "teacher", "approved", "teacher@ncnu.edu.tw"),
            ("demo", "demo1234", "林同學", "user", "approved", "student@ncnu.edu.tw"),
        ]

        with connection:
            # 確保既有資料庫的 course_preferences 具備 week_pattern 欄位（支援單／雙週排課）
            cp_cols = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(course_preferences)").fetchall()
            }
            if "week_pattern" not in cp_cols:
                connection.execute(
                    "ALTER TABLE course_preferences ADD COLUMN week_pattern TEXT NOT NULL DEFAULT 'all'"
                )

            for username, pwd, name, role, status, email in preset_users:
                existing = connection.execute(
                    "SELECT id FROM users WHERE username = ?", (username,)
                ).fetchone()
                if existing is None:
                    connection.execute(
                        """INSERT INTO users (username, password_hash, name, role, status, email)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (username, generate_password_hash(pwd), name, role, status, email),
                    )
            # 確保既有資料庫的教室 360 全景照片指向本地無 CORS 限制的靜態檔案
            connection.execute(
                """UPDATE rooms
                   SET panorama_url = '/static/images/pano_sample.jpg'
                   WHERE panorama_url IS NULL
                      OR panorama_url = ''
                      OR panorama_url LIKE 'https://pannellum.org/%'"""
            )
            # 同步更新各教室座標至暨大管院官網 (cm.ncnu.edu.tw) 真實平面圖位置
            official_coords = {
                "管B11": (65.5, 35.5), "管B15": (65.5, 73.0),
                "管112": (65.5, 50.5), "管113": (65.5, 58.0), "管115": (65.5, 66.0),
                "管203": (55.8, 50.5), "管204": (51.0, 50.5), "管206": (51.0, 39.5),
                "管207": (55.8, 39.5), "管210": (65.5, 39.5), "管212": (65.5, 50.5),
                "管213": (65.5, 58.5), "管215": (65.5, 70.5), "管217": (65.5, 81.0),
                "管226": (55.0, 89.0), "管228": (48.8, 89.0), "管241": (15.2, 89.0),
                "管255": (6.2, 58.0),  "管260": (6.2, 31.0),  "管268": (20.5, 34.0),
                "管305": (50.2, 50.5), "管312": (65.5, 39.0), "管316": (65.5, 56.0),
                "管320": (65.5, 81.0), "管328": (58.4, 89.0), "管329": (54.2, 89.0),
                "管331": (49.8, 89.0), "管350": (6.2, 81.5),  "管352": (6.2, 68.5),
                "管371": (20.5, 34.0),
                "管405": (53.6, 39.5), "管406": (56.7, 39.5), "管427": (58.4, 89.0),
                "管428": (54.2, 91.8), "管429": (54.2, 86.2), "管431": (48.2, 89.0),
                "管432": (44.0, 89.0), "管443": (13.0, 89.0), "管451": (6.2, 81.5),
                "管457": (6.2, 50.5),
            }
            for code, (fx, fy) in official_coords.items():
                connection.execute(
                    "UPDATE rooms SET floor_plan_x = ?, floor_plan_y = ? WHERE code = ?",
                    (fx, fy, code),
                )
            # 確保既有資料庫早期範例規格同步
            connection.execute(
                """UPDATE rooms SET name = '會議廳', capacity = 270
                   WHERE code = '管268' AND capacity = 120"""
            )
            connection.execute(
                """UPDATE rooms SET name = '一般教室', capacity = 50, room_type = '一般教室'
                   WHERE code = '管115' AND capacity = 45"""
            )
            # 安全清理舊版假測試教室：若仍有舊測試借用或排課指向它們，先轉移至對應真實教室再移除
            legacy_redirect = {
                "A101": "管112",
                "A201": "管203",
                "管116": "管115",
                "管218": "管215",
                "管318": "管312",
                "管418": "管443",
            }
            for old_code, new_code in legacy_redirect.items():
                old_row = connection.execute("SELECT id FROM rooms WHERE code = ?", (old_code,)).fetchone()
                new_row = connection.execute("SELECT id FROM rooms WHERE code = ?", (new_code,)).fetchone()
                if old_row and new_row:
                    connection.execute(
                        "UPDATE bookings SET room_id = ? WHERE room_id = ?",
                        (new_row["id"], old_row["id"]),
                    )
                    connection.execute(
                        "UPDATE course_preferences SET room_id = ? WHERE room_id = ?",
                        (new_row["id"], old_row["id"]),
                    )
                    connection.execute("DELETE FROM rooms WHERE id = ?", (old_row["id"],))
