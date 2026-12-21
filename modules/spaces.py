from pathlib import Path
import secrets

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from auth import admin_required, verify_form_token
from db import get_db

bp = Blueprint("spaces", __name__, url_prefix="/spaces")
bp.before_request(verify_form_token)

WEEKDAY_NAMES = {
    1: "週一", 2: "週二", 3: "週三", 4: "週四", 5: "週五", 6: "週六", 7: "週日"
}
ALLOWED_PANO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


FLOOR_ORDER = {"B2 樓": -2, "B1 樓": -1, "1 樓": 1, "2 樓": 2, "3 樓": 3, "4 樓": 4, "5 樓": 5}
FLOOR_IMAGE_MAP = {
    "B1 樓": "images/floorplans/floor-B1.png",
    "1 樓": "images/floorplans/floor-1F.png",
    "2 樓": "images/floorplans/floor-2F.png",
    "3 樓": "images/floorplans/floor-3F.png",
    "4 樓": "images/floorplans/floor-4F.png",
    "5 樓": "images/floorplans/floor-5F.png",
}


def _sort_floors(floors):
    """依真實建築樓層順序排列 (B1 樓 -> 1 樓 -> 2 樓 -> 3 樓 -> 4 樓)。"""
    return sorted(floors, key=lambda f: (FLOOR_ORDER.get(f, 99), f))


def _parse_coord(raw, default=50.0):
    """將平面圖座標字串安全轉換為 0.0 ~ 100.0 範圍內的浮點數。"""
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return default
    return round(max(0.0, min(100.0, val)), 1)


def _is_valid_pano_url(url):
    """檢查 360 照片路徑是否為安全合法格式。"""
    if not url:
        return True
    return url.startswith("/") or url.startswith("http://") or url.startswith("https://")


def _save_uploaded_panorama(file_storage):
    """儲存管理員上傳的 360 照片至 static/images/uploads/，回傳 (url, error)。"""
    if not file_storage or not file_storage.filename:
        return None, None
    ext = Path(file_storage.filename).suffix.lower()
    if ext not in ALLOWED_PANO_EXTENSIONS:
        return None, "360 全景照片僅支援 JPG、JPEG、PNG 或 WEBP 格式。"
    upload_dir = Path(current_app.static_folder) / "images" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"pano_{secrets.token_hex(8)}{ext}"
    file_storage.save(upload_dir / safe_name)
    return f"/static/images/uploads/{safe_name}", None


@bp.get("/")
def index():
    """前台免登入空間清單，支援關鍵字搜尋、樓層、類型、容納人數篩選與排序。"""
    db = get_db()

    # 取得篩選參數
    q = request.args.get("q", "").strip()
    selected_floor = request.args.get("floor", "").strip()
    selected_type = request.args.get("type", "").strip()
    min_capacity = request.args.get("capacity", "").strip()
    sort_by = request.args.get("sort", "floor_code").strip()
    view_mode = request.args.get("view", "grid").strip()

    # 動態組合 SQL 查詢條件
    conditions = ["is_active = 1"]
    params = []

    if q:
        conditions.append(
            "(code LIKE ? OR name LIKE ? OR equipment LIKE ? OR description LIKE ?)"
        )
        wildcard = f"%{q}%"
        params.extend([wildcard, wildcard, wildcard, wildcard])

    if selected_floor:
        conditions.append("floor = ?")
        params.append(selected_floor)

    if selected_type:
        conditions.append("room_type = ?")
        params.append(selected_type)

    if min_capacity and min_capacity.isdigit():
        conditions.append("capacity >= ?")
        params.append(int(min_capacity))

    where_clause = " WHERE " + " AND ".join(conditions)

    # 排序規則
    if sort_by == "capacity_desc":
        order_clause = " ORDER BY capacity DESC, code ASC"
    elif sort_by == "capacity_asc":
        order_clause = " ORDER BY capacity ASC, code ASC"
    elif sort_by == "name":
        order_clause = " ORDER BY name ASC"
    else:
        order_clause = " ORDER BY floor ASC, code ASC"

    query = f"""
        SELECT id, code, name, floor, capacity, room_type, equipment, description,
               image_url, panorama_url, floor_plan_x, floor_plan_y
        FROM rooms
        {where_clause}
        {order_clause}
    """
    rooms = db.execute(query, params).fetchall()

    # 查詢所有現有樓層與類型（供篩選列動態選項）
    all_floors = _sort_floors([row["floor"] for row in db.execute("SELECT DISTINCT floor FROM rooms WHERE is_active = 1").fetchall()])
    all_types = [row["room_type"] for row in db.execute("SELECT DISTINCT room_type FROM rooms WHERE is_active = 1 ORDER BY room_type").fetchall()]

    # 若為「平面圖檢視」，準備對應樓層官方平面圖與該樓層教室資料
    highlight_id = request.args.get("highlight", type=int)
    map_floor = selected_floor
    floor_image = FLOOR_IMAGE_MAP.get("2 樓", "images/floorplans/floor-2F.png")
    map_rooms = []

    if view_mode == "map":
        if highlight_id:
            target = db.execute(
                "SELECT floor FROM rooms WHERE id = ? AND is_active = 1", (highlight_id,)
            ).fetchone()
            if target:
                map_floor = target["floor"]
            else:
                highlight_id = None
        if not map_floor and all_floors:
            map_floor = "2 樓" if "2 樓" in all_floors else all_floors[0]
        floor_image = FLOOR_IMAGE_MAP.get(map_floor, "images/floorplans/floor-2F.png")
        map_rooms = db.execute(
            """SELECT id, code, name, floor, capacity, room_type, equipment, description,
                      floor_plan_x, floor_plan_y, panorama_url
               FROM rooms
               WHERE floor = ? AND is_active = 1
               ORDER BY code ASC""",
            (map_floor,),
        ).fetchall()

    return render_template(
        "spaces.html",
        rooms=rooms,
        all_floors=all_floors,
        all_types=all_types,
        q=q,
        selected_floor=selected_floor,
        selected_type=selected_type,
        min_capacity=min_capacity,
        sort_by=sort_by,
        view_mode=view_mode,
        total_count=len(map_rooms) if view_mode == "map" else len(rooms),
        current_floor=map_floor,
        floor_image=floor_image,
        map_rooms=map_rooms,
        highlight_id=highlight_id,
    )


@bp.get("/map")
def floor_map():
    """相容舊連結：統一導向空間查詢頁的「平面圖檢視」模式。"""
    params = {"view": "map"}
    floor = request.args.get("floor", "").strip()
    highlight = request.args.get("highlight", type=int)
    if floor:
        params["floor"] = floor
    if highlight:
        params["highlight"] = highlight
    return redirect(url_for("spaces.index", **params))


# ========================================================
# 管理員專用後台：教室資料 CRUD (增、刪、改、查)
# ========================================================

@bp.route("/admin", methods=["GET"])
@admin_required
def admin_list():
    """管理員專用教室管理清單頁面。"""
    db = get_db()
    q = request.args.get("q", "").strip()
    selected_floor = request.args.get("floor", "").strip()

    conditions = []
    params = []

    if q:
        conditions.append("(code LIKE ? OR name LIKE ? OR equipment LIKE ?)")
        wildcard = f"%{q}%"
        params.extend([wildcard, wildcard, wildcard])

    if selected_floor:
        conditions.append("floor = ?")
        params.append(selected_floor)

    where_clause = (" WHERE " + " AND ".join(conditions)) if conditions else ""

    rooms = db.execute(
        f"""SELECT r.id, r.code, r.name, r.floor, r.capacity, r.room_type, r.equipment,
                   r.panorama_url, r.floor_plan_x, r.floor_plan_y, r.is_active,
                   (SELECT COUNT(*) FROM bookings b WHERE b.room_id = r.id) AS booking_count,
                   (SELECT COUNT(*) FROM course_preferences c WHERE c.room_id = r.id) AS course_count
            FROM rooms r
            {where_clause.replace('floor =', 'r.floor =').replace('code LIKE', 'r.code LIKE').replace('name LIKE', 'r.name LIKE').replace('equipment LIKE', 'r.equipment LIKE')}
            ORDER BY r.floor ASC, r.code ASC""",
        params,
    ).fetchall()

    all_floors = _sort_floors([r["floor"] for r in db.execute("SELECT DISTINCT floor FROM rooms").fetchall()])

    total_rooms = len(rooms)
    active_rooms = sum(1 for r in rooms if r["is_active"] == 1)
    pano_rooms = sum(1 for r in rooms if r["panorama_url"])

    return render_template(
        "space_admin.html",
        rooms=rooms,
        all_floors=all_floors,
        selected_floor=selected_floor,
        q=q,
        total_rooms=total_rooms,
        active_rooms=active_rooms,
        pano_rooms=pano_rooms,
    )


@bp.route("/admin/add", methods=["GET", "POST"])
@admin_required
def admin_add():
    """管理員新增教室。"""
    db = get_db()
    error = None
    form_room = None

    if request.method == "POST":
        code = request.form.get("code", "").strip()
        floor = request.form.get("floor", "").strip()
        capacity = request.form.get("capacity", "").strip()
        room_type = request.form.get("room_type", "一般教室").strip()
        name = request.form.get("name", "").strip() or room_type
        equipment = request.form.get("equipment", "").strip()
        description = request.form.get("description", "").strip()
        panorama_url = request.form.get("panorama_url", "").strip()
        floor_plan_x = request.form.get("floor_plan_x", "50.0").strip()
        floor_plan_y = request.form.get("floor_plan_y", "50.0").strip()
        is_active = 1 if request.form.get("is_active") == "1" else 0

        fx = _parse_coord(floor_plan_x, 50.0)
        fy = _parse_coord(floor_plan_y, 50.0)
        form_room = {
            "code": code,
            "name": name,
            "floor": floor,
            "capacity": capacity,
            "room_type": room_type,
            "equipment": equipment,
            "description": description,
            "panorama_url": panorama_url,
            "floor_plan_x": fx,
            "floor_plan_y": fy,
            "is_active": is_active,
        }

        uploaded_url, upload_err = _save_uploaded_panorama(request.files.get("panorama_file"))
        if uploaded_url:
            panorama_url = uploaded_url
            form_room["panorama_url"] = uploaded_url

        if upload_err:
            error = upload_err
        elif not code or not floor or not capacity or not room_type:
            error = "請填寫所有必填欄位（教室編號、所在樓層、空間類型、容納人數）。"
        elif not capacity.isdigit() or int(capacity) <= 0:
            error = "容納人數必須是大於 0 的正整數。"
        elif not _is_valid_pano_url(panorama_url):
            error = "360 全景照片路徑須以 /、http:// 或 https:// 開頭。"
        else:
            existing = db.execute("SELECT id FROM rooms WHERE code = ?", (code,)).fetchone()
            if existing:
                error = f"教室編號「{code}」已經存在，請使用不同編號。"
            else:
                with db:
                    db.execute(
                        """INSERT INTO rooms (code, name, floor, capacity, room_type,
                                              equipment, description, panorama_url,
                                              floor_plan_x, floor_plan_y, is_active)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (code, name, floor, int(capacity), room_type, equipment, description,
                         panorama_url, fx, fy, is_active),
                    )
                flash(f"教室「{code} {name}」新增成功！", "success")
                return redirect(url_for("spaces.admin_list"))

    return render_template("space_form.html", action="add", room=form_room, error=error)


@bp.route("/admin/edit/<int:room_id>", methods=["GET", "POST"])
@admin_required
def admin_edit(room_id):
    """管理員編輯教室（含更新 360 照片連結與平面圖坐標）。"""
    db = get_db()
    room = db.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room is None:
        abort(404)

    error = None
    form_room = room
    if request.method == "POST":
        code = request.form.get("code", "").strip()
        floor = request.form.get("floor", "").strip()
        capacity = request.form.get("capacity", "").strip()
        room_type = request.form.get("room_type", "一般教室").strip()
        raw_name = request.form.get("name", "").strip()
        if raw_name:
            name = raw_name
        elif room_type != room["room_type"] or room["name"] == room["room_type"]:
            name = room_type
        else:
            name = room["name"]
        equipment = request.form.get("equipment", "").strip()
        description = request.form.get("description", "").strip()
        panorama_url = request.form.get("panorama_url", "").strip()
        floor_plan_x = request.form.get("floor_plan_x", "50.0").strip()
        floor_plan_y = request.form.get("floor_plan_y", "50.0").strip()
        is_active = 1 if request.form.get("is_active") == "1" else 0

        fx = _parse_coord(floor_plan_x, room["floor_plan_x"])
        fy = _parse_coord(floor_plan_y, room["floor_plan_y"])
        form_room = {
            "id": room_id,
            "code": code,
            "name": name,
            "floor": floor,
            "capacity": capacity,
            "room_type": room_type,
            "equipment": equipment,
            "description": description,
            "panorama_url": panorama_url,
            "floor_plan_x": fx,
            "floor_plan_y": fy,
            "is_active": is_active,
        }

        uploaded_url, upload_err = _save_uploaded_panorama(request.files.get("panorama_file"))
        if uploaded_url:
            panorama_url = uploaded_url
            form_room["panorama_url"] = uploaded_url

        if upload_err:
            error = upload_err
        elif not code or not floor or not capacity or not room_type:
            error = "請填寫所有必填欄位（教室編號、所在樓層、空間類型、容納人數）。"
        elif not capacity.isdigit() or int(capacity) <= 0:
            error = "容納人數必須是大於 0 的正整數。"
        elif not _is_valid_pano_url(panorama_url):
            error = "360 全景照片路徑須以 /、http:// 或 https:// 開頭。"
        else:
            existing = db.execute("SELECT id FROM rooms WHERE code = ? AND id != ?", (code, room_id)).fetchone()
            if existing:
                error = f"教室編號「{code}」已被其他教室使用，請換一個編號。"
            else:
                with db:
                    db.execute(
                        """UPDATE rooms
                           SET code = ?, name = ?, floor = ?, capacity = ?, room_type = ?,
                               equipment = ?, description = ?, panorama_url = ?,
                               floor_plan_x = ?, floor_plan_y = ?, is_active = ?
                           WHERE id = ?""",
                        (code, name, floor, int(capacity), room_type, equipment, description,
                         panorama_url, fx, fy, is_active, room_id),
                    )
                flash(f"教室「{code}」資料更新成功！", "success")
                return redirect(url_for("spaces.admin_list"))

    return render_template("space_form.html", action="edit", room=form_room, error=error)


@bp.post("/admin/delete/<int:room_id>")
@admin_required
def admin_delete(room_id):
    """管理員刪除教室。"""
    db = get_db()
    room = db.execute("SELECT code, name FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room:
        with db:
            db.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
        flash(f"教室「{room['code']} {room['name']}」已成功刪除。", "info")
    return redirect(url_for("spaces.admin_list"))


@bp.post("/admin/toggle/<int:room_id>")
@admin_required
def admin_toggle(room_id):
    """快速切換教室開放借用或停用維護狀態。"""
    db = get_db()
    room = db.execute("SELECT code, is_active FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room:
        new_state = 0 if room["is_active"] == 1 else 1
        with db:
            db.execute("UPDATE rooms SET is_active = ? WHERE id = ?", (new_state, room_id))
        state_text = "開放借用" if new_state == 1 else "暫停維護"
        flash(f"教室「{room['code']}」狀態已切換為：{state_text}。", "info")
    return redirect(url_for("spaces.admin_list"))


@bp.get("/<int:room_id>")
def detail(room_id):
    """前台免登入教室詳細資訊頁，含 360 全景照片瀏覽器與硬體設備規格。"""
    db = get_db()
    room = db.execute(
        """SELECT id, code, name, floor, capacity, room_type, equipment, description,
                  image_url, panorama_url, floor_plan_x, floor_plan_y, is_active
           FROM rooms WHERE id = ?""",
        (room_id,),
    ).fetchone()

    if room is None:
        abort(404)

    # 查詢該空間今日起之已核准預約紀錄（過濾過去已結束日期，展現模組整合）
    upcoming_bookings = db.execute(
        """SELECT bookings.booking_date, bookings.starts_at, bookings.ends_at,
                  bookings.borrowed_items, users.name as user_name
           FROM bookings
           JOIN users ON users.id = bookings.user_id
           WHERE bookings.room_id = ?
             AND bookings.status = '已核准'
             AND bookings.booking_date >= date('now', 'localtime')
           ORDER BY bookings.starts_at ASC
           LIMIT 5""",
        (room_id,),
    ).fetchall()

    # 查詢該空間目前已排定的課程時段（與志願排課模組連動）
    scheduled_courses = db.execute(
        """SELECT c.course_name, c.day_of_week, c.starts_at, c.ends_at, c.status,
                  u.name AS teacher_name
           FROM course_preferences c
           JOIN users u ON u.id = c.user_id
           WHERE c.room_id = ?
           ORDER BY c.day_of_week ASC, c.starts_at ASC
           LIMIT 8""",
        (room_id,),
    ).fetchall()

    return render_template(
        "space_detail.html",
        room=room,
        upcoming_bookings=upcoming_bookings,
        scheduled_courses=scheduled_courses,
        weekday_names=WEEKDAY_NAMES,
    )
