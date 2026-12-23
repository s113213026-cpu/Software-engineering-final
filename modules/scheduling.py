import secrets
from datetime import date, timedelta

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for, abort, jsonify
from auth import admin_required, teacher_required
from db import get_db

bp = Blueprint("scheduling", __name__, url_prefix="/scheduling")

VALID_WEEK_PATTERNS = {"all", "odd", "even"}
WEEK_PATTERN_LABELS = {"all": "每週", "odd": "單週", "even": "雙週"}


def normalize_week_pattern(value):
    val = (value or "all").strip().lower()
    return val if val in VALID_WEEK_PATTERNS else "all"


def patterns_overlap(p1, p2):
    """單週與雙週錯開不上同一週，其餘組合皆可能重疊。"""
    p1 = normalize_week_pattern(p1)
    p2 = normalize_week_pattern(p2)
    return {p1, p2} != {"odd", "even"}


def date_matches_pattern(target_date, pattern):
    """依 ISO 週次奇偶判定該日期是否屬於此課程的上課週。"""
    pattern = normalize_week_pattern(pattern)
    if pattern == "all":
        return True
    iso_week = target_date.isocalendar().week
    return (iso_week % 2 == 1) if pattern == "odd" else (iso_week % 2 == 0)


def get_approved_bookings(db):
    """取得所有已核准的空間借用紀錄（供排課衝突偵測與週日曆整合顯示）。"""
    return db.execute(
        """SELECT b.id, b.room_id, b.booking_date, b.starts_at, b.ends_at,
                  r.code AS room_code, u.name AS applicant_name
           FROM bookings b
           JOIN rooms r ON r.id = b.room_id
           JOIN users u ON u.id = b.user_id
           WHERE b.status = '已核准'
           ORDER BY b.starts_at"""
    ).fetchall()


def extract_time_part(value):
    """從 'YYYY-MM-DD HH:MM' 或 'HH:MM' 取出 'HH:MM'。"""
    if not value:
        return ""
    text = value.strip()
    if " " in text:
        text = text.split(" ", 1)[1]
    elif "T" in text:
        text = text.split("T", 1)[1]
    return text[:5]


@bp.before_request
def verify_scheduling_csrf():
    if request.method == "POST":
        expected = session.get("csrf_token")
        received = (
            request.headers.get("X-CSRF-Token", "")
            if request.is_json
            else request.form.get("csrf_token", "")
        )
        if not expected or not secrets.compare_digest(expected.encode(), received.encode()):
            if request.is_json:
                return jsonify({"success": False, "message": "CSRF 驗證失敗，請重新整理頁面後再試。"}), 400
            abort(400)


def time_to_minutes(time_str):
    """將 '09:30' 或 '09:30:00' 轉為自 00:00 起算的分鐘數 (整數)"""
    if not time_str:
        return None
    try:
        parts = time_str.strip().split(":")
        hours = int(parts[0])
        minutes = int(parts[1])
        return hours * 60 + minutes
    except (ValueError, IndexError):
        return None


def validate_course_schedule(starts_at, ends_at):
    """
    防呆驗證排課時段合法性：
    1. 格式必須能解析為時間
    2. 結束時間必須嚴格晚於開始時間 (禁止倒置、相同、跨日)
    3. 必須在管院合法排課區間內 (08:00 ~ 22:00)
    4. 單堂課長度限制 (30 分鐘 ~ 6 小時)
    回傳: (is_valid, error_message)
    """
    start_m = time_to_minutes(starts_at)
    end_m = time_to_minutes(ends_at)

    if start_m is None or end_m is None:
        return False, "時間格式有誤，請輸入正確的時間（如 09:00）。"

    if end_m <= start_m:
        return False, "結束時間必須晚於開始時間（不得倒置、相同或跨日）。"

    min_allowed = 8 * 60    # 08:00 (480 分鐘)
    max_allowed = 22 * 60   # 22:00 (1320 分鐘)

    if start_m < min_allowed:
        return False, "課程開始時間不得早於每日開放時間 08:00。"

    if end_m > max_allowed:
        return False, "課程結束時間不得晚於每日開放時間 22:00。"

    duration = end_m - start_m
    if duration < 30:
        return False, "單堂課程時長至少需為 30 分鐘。"

    if duration > 360:
        return False, "單堂課程時長不得超過 6 小時。"

    return True, ""


def detect_conflicts(courses, approved_bookings=None):
    """
    精確檢查課程清單中是否有時間衝突：
    1. 同一間教室在同一星期時段重疊 (教室衝突)
    2. 同一位老師在同一星期時段重疊 (教師衝堂)
    3. 同一間教室在該星期時段已有核准的空間借用 (空間已借用衝突)
    
    使用轉成分鐘整數的重疊公式：max(start1, start2) < min(end1, end2)
    邊界案例測試結果：
      - 09:00-10:00 與 10:00-11:00：max(10:00)=10:00, min(10:00)=10:00 -> 10:00 < 10:00 為 False (首尾相接合法，不衝突)
      - 09:00-10:30 與 10:00-11:00：max(10:00) < min(10:30) 為 True (重疊衝突)
      - 09:00-11:00 與 09:30-10:00：max(09:30) < min(10:00) 為 True (包含重疊衝突)
    """
    conflict_ids = set()
    conflict_details = []

    # 預先解析每堂課的時間分鐘數
    parsed = []
    for c in courses:
        s_m = time_to_minutes(c["starts_at"])
        e_m = time_to_minutes(c["ends_at"])
        parsed.append({
            "course": c,
            "start_m": s_m,
            "end_m": e_m
        })

    n = len(parsed)
    for i in range(n):
        for j in range(i + 1, n):
            p1 = parsed[i]
            p2 = parsed[j]
            c1 = p1["course"]
            c2 = p2["course"]

            # 必須是同一個星期幾，且單／雙週有重疊（單週與雙週可錯開不衝堂）
            if c1["day_of_week"] != c2["day_of_week"]:
                continue
            p1_pat = normalize_week_pattern(c1["week_pattern"] if "week_pattern" in c1.keys() else "all")
            p2_pat = normalize_week_pattern(c2["week_pattern"] if "week_pattern" in c2.keys() else "all")
            if not patterns_overlap(p1_pat, p2_pat):
                continue

            if p1["start_m"] is None or p1["end_m"] is None or p2["start_m"] is None or p2["end_m"] is None:
                continue

            # 嚴格區間交疊判定
            if max(p1["start_m"], p2["start_m"]) < min(p1["end_m"], p2["end_m"]):
                # 衝突 1: 同教室衝突 (兩門課都選了同一間實體教室)
                if c1["room_id"] and c2["room_id"] and c1["room_id"] == c2["room_id"]:
                    conflict_ids.add(c1["id"])
                    conflict_ids.add(c2["id"])
                    conflict_details.append({
                        "type": "教室衝突",
                        "desc": f"週{c1['day_of_week']} [{c1['room_code']}] 教室撞期：{c1['course_name']}({WEEK_PATTERN_LABELS[p1_pat]} {c1['starts_at']}-{c1['ends_at']}) 與 {c2['course_name']}({WEEK_PATTERN_LABELS[p2_pat]} {c2['starts_at']}-{c2['ends_at']})"
                    })

                # 衝突 2: 同老師衝堂 (同一位老師分身乏術)
                if c1["user_id"] == c2["user_id"]:
                    conflict_ids.add(c1["id"])
                    conflict_ids.add(c2["id"])
                    conflict_details.append({
                        "type": "教師衝堂",
                        "desc": f"週{c1['day_of_week']} [{c1['teacher_name']}] 老師撞期：{c1['course_name']}({WEEK_PATTERN_LABELS[p1_pat]} {c1['starts_at']}-{c1['ends_at']}) 與 {c2['course_name']}({WEEK_PATTERN_LABELS[p2_pat]} {c2['starts_at']}-{c2['ends_at']})"
                    })

    # 衝突 3: 檢查是否與已核准的空間借用撞期（借用影響排課，並核對單／雙週）
    if approved_bookings:
        for b in approved_bookings:
            try:
                b_date = date.fromisoformat(b["booking_date"])
                b_dow = b_date.isoweekday()
            except (ValueError, TypeError):
                continue
            b_start_str = extract_time_part(b["starts_at"])
            b_end_str = extract_time_part(b["ends_at"])
            b_start_m = time_to_minutes(b_start_str)
            b_end_m = time_to_minutes(b_end_str)
            if b_start_m is None or b_end_m is None:
                continue

            for p in parsed:
                c = p["course"]
                if not c["room_id"] or c["room_id"] != b["room_id"]:
                    continue
                if c["day_of_week"] != b_dow:
                    continue
                c_pat = normalize_week_pattern(c["week_pattern"] if "week_pattern" in c.keys() else "all")
                if not date_matches_pattern(b_date, c_pat):
                    continue
                if p["start_m"] is None or p["end_m"] is None:
                    continue
                if max(p["start_m"], b_start_m) < min(p["end_m"], b_end_m):
                    conflict_ids.add(c["id"])
                    conflict_details.append({
                        "type": "空間已借用衝突",
                        "desc": f"週{c['day_of_week']} [{c['room_code']}] 已有核准借用 ({b['booking_date']} {b_start_str}-{b_end_str}，借用人：{b['applicant_name']})，與課程 {c['course_name']} ({WEEK_PATTERN_LABELS[c_pat]} {c['starts_at']}-{c['ends_at']}) 撞期"
                    })

    return conflict_ids, conflict_details


@bp.get("/")
@teacher_required
def index():
    db = get_db()
    is_admin = (g.user["role"] == "admin")
    
    rooms = db.execute("SELECT id, code, name FROM rooms WHERE is_active = 1 ORDER BY code").fetchall()
    teachers = db.execute("SELECT id, name, username FROM users WHERE role IN ('teacher', 'admin')").fetchall()

    # 查詢全院所有課程以計算衝突
    all_courses = db.execute(
        """SELECT c.id, c.user_id, c.room_id, c.course_name, c.course_code, 
                  c.day_of_week, c.week_pattern, c.starts_at, c.ends_at, c.status,
                  r.code AS room_code, r.name AS room_name,
                  u.name AS teacher_name
           FROM course_preferences c
           LEFT JOIN rooms r ON r.id = c.room_id
           LEFT JOIN users u ON u.id = c.user_id
           ORDER BY c.day_of_week, c.starts_at"""
    ).fetchall()

    approved_bookings = get_approved_bookings(db)
    conflict_ids, conflict_details = detect_conflicts(all_courses, approved_bookings)

    # 管理員看全部，老師只看自己的課
    if is_admin:
        display_courses = all_courses
    else:
        display_courses = [c for c in all_courses if c["user_id"] == g.user["id"]]

    return render_template(
        "scheduling.html",
        courses=display_courses,
        conflict_ids=conflict_ids,
        conflict_details=conflict_details,
        rooms=rooms,
        teachers=teachers,
        is_admin=is_admin,
    )


@bp.post("/add")
@teacher_required
def add_course():
    db = get_db()
    course_name = request.form.get("course_name", "").strip()
    room_id = request.form.get("room_id") or None
    try:
        day_of_week = int(request.form.get("day_of_week", 1))
    except ValueError:
        day_of_week = 1
    week_pattern = normalize_week_pattern(request.form.get("week_pattern", "all"))
    starts_at = request.form.get("starts_at", "").strip()
    ends_at = request.form.get("ends_at", "").strip()

    if not course_name or not starts_at or not ends_at:
        flash("請完整填寫課程名稱與時段！", "error")
        return redirect(url_for("scheduling.index"))

    # 防呆驗證
    is_valid, err_msg = validate_course_schedule(starts_at, ends_at)
    if not is_valid:
        flash(f"排課失敗：{err_msg}", "error")
        return redirect(url_for("scheduling.index"))

    target_user_id = request.form.get("teacher_id") if g.user["role"] == "admin" else g.user["id"]
    if not target_user_id:
        target_user_id = g.user["id"]

    with db:
        db.execute(
            """INSERT INTO course_preferences (user_id, room_id, course_name, day_of_week, week_pattern, starts_at, ends_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (target_user_id, room_id, course_name, day_of_week, week_pattern, starts_at, ends_at),
        )

    flash("課程志願登記成功！", "success")
    return redirect(url_for("scheduling.index"))


@bp.post("/edit/<int:course_id>")
@teacher_required
def edit_course(course_id):
    db = get_db()
    course = db.execute("SELECT user_id FROM course_preferences WHERE id = ?", (course_id,)).fetchone()
    if not course:
        abort(404)

    # 權限檢查：只有管理員，或本人老師可以修改
    if g.user["role"] != "admin" and course["user_id"] != g.user["id"]:
        abort(403)

    course_name = request.form.get("course_name", "").strip()
    room_id = request.form.get("room_id") or None
    try:
        day_of_week = int(request.form.get("day_of_week", 1))
    except ValueError:
        day_of_week = 1
    week_pattern = normalize_week_pattern(request.form.get("week_pattern", "all"))
    starts_at = request.form.get("starts_at", "").strip()
    ends_at = request.form.get("ends_at", "").strip()

    if not course_name or not starts_at or not ends_at:
        flash("請完整填寫課程名稱與時段！", "error")
        return redirect(url_for("scheduling.index"))

    # 防呆驗證
    is_valid, err_msg = validate_course_schedule(starts_at, ends_at)
    if not is_valid:
        flash(f"修改失敗：{err_msg}", "error")
        return redirect(url_for("scheduling.index"))

    if g.user["role"] == "admin":
        target_user_id = request.form.get("teacher_id") or course["user_id"]
    else:
        target_user_id = course["user_id"]

    with db:
        db.execute(
            """UPDATE course_preferences 
               SET course_name = ?, room_id = ?, day_of_week = ?, week_pattern = ?, starts_at = ?, ends_at = ?, user_id = ?
               WHERE id = ?""",
            (course_name, room_id, day_of_week, week_pattern, starts_at, ends_at, target_user_id, course_id),
        )

    flash("課程資料已成功更新！", "success")
    return redirect(url_for("scheduling.index"))


@bp.post("/delete/<int:course_id>")
@teacher_required
def delete_course(course_id):
    db = get_db()
    course = db.execute("SELECT user_id FROM course_preferences WHERE id = ?", (course_id,)).fetchone()
    if not course:
        abort(404)

    if g.user["role"] != "admin" and course["user_id"] != g.user["id"]:
        abort(403)

    with db:
        db.execute("DELETE FROM course_preferences WHERE id = ?", (course_id,))

    flash("課程已成功刪除。", "success")
    return redirect(url_for("scheduling.index"))


@bp.post("/status/<int:course_id>")
@admin_required
def toggle_status(course_id):
    """管理員確認排課或退回待確認（已確認排課將同步鎖定空間借用模組時段）。"""
    db = get_db()
    course = db.execute(
        "SELECT id, status, room_id FROM course_preferences WHERE id = ?", (course_id,)
    ).fetchone()
    if not course:
        abort(404)

    if course["status"] == "已確認":
        with db:
            db.execute(
                "UPDATE course_preferences SET status = '待確認' WHERE id = ?", (course_id,)
            )
        flash("已將該課程改回「待確認」狀態。", "success")
        return redirect(url_for("scheduling.index"))

    # 確認排課前檢查是否仍有衝堂或空間已借用衝突
    all_courses = db.execute(
        """SELECT c.id, c.user_id, c.room_id, c.course_name,
                  c.day_of_week, c.week_pattern, c.starts_at, c.ends_at,
                  r.code AS room_code, u.name AS teacher_name
           FROM course_preferences c
           LEFT JOIN rooms r ON r.id = c.room_id
           LEFT JOIN users u ON u.id = c.user_id"""
    ).fetchall()
    approved_bookings = get_approved_bookings(db)
    conflict_ids, _ = detect_conflicts(all_courses, approved_bookings)
    if course_id in conflict_ids:
        flash("無法確認排課：該課程目前有教室、教師衝堂，或與已核准空間借用撞期，請先調整。", "error")
        return redirect(url_for("scheduling.index"))

    with db:
        db.execute(
            "UPDATE course_preferences SET status = '已確認' WHERE id = ?", (course_id,)
        )
    if course["room_id"]:
        flash("已確認排課！空間預約借用系統將同步鎖定該教室的排課時段。", "success")
    else:
        flash("已確認排課！（此課程尚未指定教室，若需鎖定借用時段請先編輯指派教室）", "success")
    return redirect(url_for("scheduling.index"))


# 取得日曆事件 API (供 FullCalendar 載入排課事件與已核准空間借用，支援單／雙週動態展開)
@bp.get("/api/events")
@teacher_required
def api_events():
    db = get_db()
    all_courses = db.execute(
        """SELECT c.id, c.user_id, c.room_id, c.course_name, c.status,
                  c.day_of_week, c.week_pattern, c.starts_at, c.ends_at,
                  r.code AS room_code, u.name AS teacher_name
           FROM course_preferences c
           LEFT JOIN rooms r ON r.id = c.room_id
           LEFT JOIN users u ON u.id = c.user_id"""
    ).fetchall()

    approved_bookings = get_approved_bookings(db)
    conflict_ids, _ = detect_conflicts(all_courses, approved_bookings)

    # 解析 FullCalendar 傳入的日期區間 (?start=...&end=...)，若無則預設顯示本週
    start_param = (request.args.get("start") or "")[:10]
    end_param = (request.args.get("end") or "")[:10]
    try:
        range_start = date.fromisoformat(start_param)
        range_end = date.fromisoformat(end_param)
        if range_end <= range_start or (range_end - range_start).days > 62:
            raise ValueError
    except ValueError:
        today = date.today()
        range_start = today - timedelta(days=today.weekday())
        range_end = range_start + timedelta(days=7)

    visible_days = []
    cursor = range_start
    while cursor < range_end:
        visible_days.append(cursor)
        cursor += timedelta(days=1)

    events = []
    for c in all_courses:
        is_conflict = c["id"] in conflict_ids
        is_confirmed = c["status"] == "已確認"
        pat = normalize_week_pattern(c["week_pattern"])
        if is_conflict:
            bg, border = "#dc3545", "#b02a37"
        elif is_confirmed:
            bg, border = "#198754", "#146c43"
        else:
            bg, border = "#1d5c7a", "#144359"

        tags = []
        if is_confirmed and not is_conflict:
            tags.append("已確認")
        if pat != "all":
            tags.append(WEEK_PATTERN_LABELS[pat])
        prefix = f"[{'・'.join(tags)}] " if tags else ""

        for day in visible_days:
            if day.isoweekday() == c["day_of_week"] and date_matches_pattern(day, pat):
                events.append({
                    "id": str(c["id"]),
                    "title": f"{prefix}{c['course_name']} ({c['teacher_name']} - {c['room_code'] or '未排教室'})",
                    "start": f"{day.isoformat()}T{c['starts_at']}:00",
                    "end": f"{day.isoformat()}T{c['ends_at']}:00",
                    "backgroundColor": bg,
                    "borderColor": border,
                    "textColor": "#ffffff",
                })

    # 同步顯示已核准的空間借用（橘黃色，不可拖曳），方便管理員排課避開
    for b in approved_bookings:
        b_start_str = extract_time_part(b["starts_at"])
        b_end_str = extract_time_part(b["ends_at"])
        if b["booking_date"] and b_start_str and b_end_str:
            events.append({
                "id": f"booking-{b['id']}",
                "title": f"[已核准借用] {b['room_code']} ({b['applicant_name']})",
                "start": f"{b['booking_date']}T{b_start_str}:00",
                "end": f"{b['booking_date']}T{b_end_str}:00",
                "editable": False,
                "backgroundColor": "#f59f00",
                "borderColor": "#e67700",
                "textColor": "#212529",
            })

    return jsonify(events)


# 管理員滑鼠 Drag & Drop 拖曳調課更新 API
@bp.post("/api/update_time")
@teacher_required
def api_update_time():
    if g.user["role"] != "admin":
        return jsonify({"success": False, "message": "僅管理員具備拖曳排課權限"}), 403

    data = request.get_json(silent=True) or {}
    course_id = data.get("course_id")
    day_of_week = data.get("day_of_week")
    starts_at = data.get("starts_at")
    ends_at = data.get("ends_at")

    if not course_id or not day_of_week or not starts_at or not ends_at:
        return jsonify({"success": False, "message": "參數不完整"}), 400

    # 拖曳調課時同樣進行嚴格防呆驗證
    is_valid, err_msg = validate_course_schedule(starts_at, ends_at)
    if not is_valid:
        return jsonify({"success": False, "message": err_msg}), 400

    db = get_db()
    with db:
        db.execute(
            """UPDATE course_preferences 
               SET day_of_week = ?, starts_at = ?, ends_at = ?
               WHERE id = ?""",
            (day_of_week, starts_at, ends_at, course_id),
        )

    # 拖曳更新後立即重算衝堂與空間已借用衝突，回傳即時警示
    all_courses = db.execute(
        """SELECT c.id, c.user_id, c.room_id, c.course_name,
                  c.day_of_week, c.week_pattern, c.starts_at, c.ends_at,
                  r.code AS room_code, u.name AS teacher_name
           FROM course_preferences c
           LEFT JOIN rooms r ON r.id = c.room_id
           LEFT JOIN users u ON u.id = c.user_id"""
    ).fetchall()
    approved_bookings = get_approved_bookings(db)
    conflict_ids, _ = detect_conflicts(all_courses, approved_bookings)
    warning = ""
    try:
        if int(course_id) in conflict_ids:
            warning = "⚠️ 注意：調整後的時段與其他課程或已核准的空間借用產生衝突，已列入上方衝突清單！"
    except (ValueError, TypeError):
        pass

    return jsonify({"success": True, "warning": warning})
