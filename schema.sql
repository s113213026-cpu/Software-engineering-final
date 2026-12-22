-- ========================================================
-- 管院空間與課程系統 - 全域資料庫結構 (schema.sql)
-- 涵蓋三模組共用需求：
-- 1. 共用帳號與權限審核 (users)
-- 2. 管院空間查詢模組 (rooms)
-- 3. 空間/物品預約借用模組 (bookings)
-- 4. 志願排課模組 (course_preferences)
-- ========================================================

-- 1. 使用者資料表 (共用登入、審核與角色控制)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',        -- 'admin': 管理員, 'teacher': 教師, 'user': 學生/一般使用者
    status TEXT NOT NULL DEFAULT 'approved',  -- 'pending': 待審核, 'approved': 已核准, 'rejected': 駁回/停用
    email TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

-- 2. 空間/教室資料表 (管院空間查詢模組核心，並供借用與排課模組關聯)
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,                -- 教室代號，例如：管268、管115、A101
    name TEXT NOT NULL,                       -- 空間名稱，例如：階梯演講廳、個案研討室
    floor TEXT NOT NULL,                      -- 樓層，例如：1 樓、2 樓、3 樓
    capacity INTEGER NOT NULL DEFAULT 40,     -- 容納人數
    room_type TEXT NOT NULL DEFAULT '一般教室',-- 類型：一般教室、階梯教室、電腦教室、研討室、個案教室
    equipment TEXT DEFAULT '',                -- 設備清單 (投影機、麥克風、電腦數等)
    description TEXT DEFAULT '',              -- 詳細說明與借用規範
    image_url TEXT DEFAULT '',                -- 教室主要照片
    panorama_url TEXT DEFAULT '',             -- 360 全景照片路徑或 pannellum 配置
    floor_plan_x REAL DEFAULT 50.0,           -- 管院平面圖標記 X 座標百分比 (0-100)
    floor_plan_y REAL DEFAULT 50.0,           -- 管院平面圖標記 Y 座標百分比 (0-100)
    is_active INTEGER NOT NULL DEFAULT 1      -- 是否開放使用 (1: 開放, 0: 關閉維護)
);

-- 3. 空間與物品預約借用資料表 (空間/物品預約借用模組)
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    room_id INTEGER NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    booking_date TEXT NOT NULL,               -- 借用日期 (YYYY-MM-DD)
    starts_at TEXT NOT NULL,                  -- 開始時段 (YYYY-MM-DD HH:MM)
    ends_at TEXT NOT NULL,                    -- 結束時段 (YYYY-MM-DD HH:MM)
    borrowed_items TEXT DEFAULT '',           -- 借用物品，逗號分隔 (如：鑰匙, 簡報筆, 筆電, 轉接頭)
    reason TEXT DEFAULT '',                   -- 借用目的/事由
    status TEXT NOT NULL DEFAULT '待審核',    -- '待審核', '已核准', '已退件', '已取消'
    review_comment TEXT DEFAULT '',           -- 管理員審核意見
    is_picked_up INTEGER NOT NULL DEFAULT 0,  -- 是否已領用物品/鑰匙 (0: 未領, 1: 已領)
    picked_up_at TEXT DEFAULT NULL,           -- 領用登記時間
    picked_up_by TEXT DEFAULT NULL,           -- 登記借出的管理員
    is_returned INTEGER NOT NULL DEFAULT 0,   -- 是否已歸還 (0: 未還, 1: 已還)
    returned_at TEXT DEFAULT NULL,            -- 歸還確認時間
    returned_by TEXT DEFAULT NULL,            -- 確認歸還的管理員
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

-- 4. 志願排課與課程規劃資料表 (志願排課模組)
CREATE TABLE IF NOT EXISTS course_preferences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, -- 教師帳號
    room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL,         -- 志願/指派教室
    course_name TEXT NOT NULL,                                       -- 課程名稱
    course_code TEXT DEFAULT '',                                     -- 課程代碼
    day_of_week INTEGER NOT NULL DEFAULT 1,                          -- 星期 (1-7)
    week_pattern TEXT NOT NULL DEFAULT 'all',                        -- 'all': 每週, 'odd': 單週, 'even': 雙週
    starts_at TEXT NOT NULL,                                         -- 開始時段 (HH:MM 或 YYYY-MM-DD HH:MM)
    ends_at TEXT NOT NULL,                                           -- 結束時段 (HH:MM 或 YYYY-MM-DD HH:MM)
    status TEXT NOT NULL DEFAULT '待確認',                            -- '待確認', '已確認', '衝堂衝突'
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

-- ========================================================
-- 初始化預設資料 (國立暨南國際大學管理學院真實教室清單)
-- 參考來源：https://www.ibs.ncnu.edu.tw/index.php/resources/space-classroom
-- ========================================================
INSERT INTO rooms (code, name, floor, capacity, room_type, equipment, description, image_url, panorama_url, floor_plan_x, floor_plan_y) VALUES
    -- B1 樓
    ('管B11', '一般教室', 'B1 樓', 100, '一般教室', '高流明投影機、固定階梯課桌椅、無線麥克風2支、電子講桌', '管理學院地下一樓大型一般教室（袁頌西講堂），適合基礎必修大班課程與系級活動。', '', '/static/images/pano_sample.jpg', 65.5, 35.5),
    ('管B15', '未來教室', 'B1 樓', 40, '研討室', '互動電子白板、分組智慧顯示器、活動式討論桌椅、無線投影系統', '管理學院創新互動未來教室，適合分組腦力激盪、設計思考與工作坊。', '', '/static/images/pano_sample.jpg', 65.5, 73.0),

    -- 1 樓
    ('管112', '一般教室', '1 樓', 50, '一般教室', '單槍投影機、電動布幕、無線麥克風、白板、固定課桌椅', '管理學院一樓一般教學教室，出入便利。', '', '/static/images/pano_sample.jpg', 65.5, 50.5),
    ('管113', '一般教室', '1 樓', 50, '一般教室', '單槍投影機、電動布幕、無線麥克風、白板、固定課桌椅', '管理學院一樓一般教學教室（觀餐系）。', '', '/static/images/pano_sample.jpg', 65.5, 58.0),
    ('管115', '一般教室', '1 樓', 50, '一般教室', '單槍高畫質投影機、電動布幕、無線麥克風、白板、課桌椅', '管理學院一樓一般教學教室，適合中班授課與專題討論。', '', '/static/images/pano_sample.jpg', 65.5, 66.0),

    -- 2 樓
    ('管203', '一般教室', '2 樓', 40, '一般教室', '單槍投影機、白板、擴音設備、一般課桌椅', '管理學院二樓一般教室（資管系），適合 40 人以下班級授課。', '', '/static/images/pano_sample.jpg', 55.8, 50.5),
    ('管204', '一般教室', '2 樓', 40, '一般教室', '單槍投影機、白板、擴音設備、一般課桌椅', '管理學院二樓一般教室（資管系），適合 40 人以下班級授課。', '', '/static/images/pano_sample.jpg', 51.0, 50.5),
    ('管206', '一般教室', '2 樓', 40, '一般教室', '單槍投影機、白板、擴音設備、一般課桌椅', '管理學院二樓一般教室（國企系）。', '', '/static/images/pano_sample.jpg', 51.0, 39.5),
    ('管207', '一般教室', '2 樓', 40, '一般教室', '單槍投影機、白板、擴音設備、一般課桌椅', '管理學院二樓一般教室（國企系）。', '', '/static/images/pano_sample.jpg', 55.8, 39.5),
    ('管210', '一般教室', '2 樓', 40, '一般教室', '單槍投影機、白板、擴音設備、一般課桌椅', '管理學院二樓一般教室（經濟系）。', '', '/static/images/pano_sample.jpg', 65.5, 39.5),
    ('管212', '一般教室', '2 樓', 40, '一般教室', '單槍投影機、白板、無線麥克風、一般課桌椅', '管理學院二樓一般教室（財金系）。', '', '/static/images/pano_sample.jpg', 65.5, 50.5),
    ('管213', '個案教室', '2 樓', 50, '個案教室', '雙投影幕、弧形階梯座位、發言麥克風、多向白板', '哈佛式個案討論教室，適合高互動個案教學與商業競賽演練。', '', '/static/images/pano_sample.jpg', 65.5, 58.5),
    ('管215', '個案階梯教室', '2 樓', 100, '階梯教室', '雙槍投影機、大型階梯式弧形座位、無線麥克風2支、電子講桌', '管理學院大型個案階梯教室，視角開闊，適合大班個案研討與演講。', '', '/static/images/pano_sample.jpg', 65.5, 70.5),
    ('管217', '財金系研討室', '2 樓', 20, '研討室', '單槍投影機、會議長桌、白板', '財金系專屬小型研討與會議空間，適合研究所討論與口試。', '', '/static/images/pano_sample.jpg', 65.5, 81.0),
    ('管226', '個案階梯教室', '2 樓', 80, '階梯教室', '雙槍投影機、階梯式弧形桌椅、鵝頸發言麥克風、電子講桌', '管理學院二樓個案階梯教室，可容納 80 人。', '', '/static/images/pano_sample.jpg', 55.0, 89.0),
    ('管228', '個案階梯教室', '2 樓', 80, '階梯教室', '雙槍投影機、階梯式弧形桌椅、鵝頸發言麥克風、電子講桌', '管理學院二樓個案階梯教室，可容納 80 人。', '', '/static/images/pano_sample.jpg', 48.8, 89.0),
    ('管241', '個案階梯教室', '2 樓', 100, '階梯教室', '雙槍投影機、大型階梯式座位、無線麥克風2支、錄播系統', '管理學院二樓 100 人個案階梯教室，適合跨班合班課程與講座。', '', '/static/images/pano_sample.jpg', 15.2, 89.0),
    ('管255', '會議室', '2 樓', 30, '研討室', '高畫質投影機、會議長桌、環繞音響、無線麥克風', '管理學院二樓 30 人會議室，適合行政會議與學術座談。', '', '/static/images/pano_sample.jpg', 6.2, 58.0),
    ('管260', '會議廳', '2 樓', 120, '階梯教室', '高流明雙投影機、階梯演講廳座位、專業音響與錄音設備', '管理學院二樓 120 人中型會議廳，適合專題演講與研討會。', '', '/static/images/pano_sample.jpg', 6.2, 31.0),
    ('管268', '會議廳', '2 樓', 270, '階梯教室', '雙槍高流明投影機、無線麥克風4支、專業燈光音響、電子講桌、錄播設備', '管理學院最大型 270 人國際會議廳，適合大型學術研討會、論壇及院級演講。', '', '/static/images/pano_sample.jpg', 20.5, 34.0),

    -- 3 樓
    ('管305', '一般教室', '3 樓', 30, '一般教室', '單槍投影機、白板、活動課桌椅', '管理學院三樓 30 人教室（全英語碩士學程研討室）。', '', '/static/images/pano_sample.jpg', 50.2, 50.5),
    ('管312', '一般教室', '3 樓', 40, '一般教室', '單槍投影機、白板、擴音系統、課桌椅', '管理學院三樓 40 人一般教室。', '', '/static/images/pano_sample.jpg', 65.5, 39.0),
    ('管316', '經濟系會議室', '3 樓', 10, '研討室', '液晶顯示器、小型會議桌、白板', '經濟系專屬小型會議室，適合教師會議與小組指導。', '', '/static/images/pano_sample.jpg', 65.5, 56.0),
    ('管320', '經濟系研討室', '3 樓', 15, '研討室', '單槍投影機、會議桌、白板', '經濟系專屬研討空間，適合碩博班專題研討。', '', '/static/images/pano_sample.jpg', 65.5, 81.0),
    ('管328', '觀餐系研討室', '3 樓', 20, '研討室', '單槍投影機、討論桌椅、白板', '觀光休閒與餐旅管理學系專屬空間。', '', '/static/images/pano_sample.jpg', 58.4, 89.0),
    ('管329', '一般教室', '3 樓', 60, '一般教室', '高流明投影機、無線麥克風、電子講桌、固定課桌椅', '管理學院三樓 60 人一般教室（經濟系）。', '', '/static/images/pano_sample.jpg', 54.2, 89.0),
    ('管331', '一般教室', '3 樓', 100, '一般教室', '雙投影幕、無線麥克風2支、電子講桌、大班課桌椅', '管理學院三樓 100 人大型教室（觀餐系）。', '', '/static/images/pano_sample.jpg', 49.8, 89.0),
    ('管350', '國企系研討室', '3 樓', 20, '研討室', '單槍投影機、會議長桌、大型白板', '國際企業學系專屬研討及授課教室，適合研究生討論與論文口試。', '', '/static/images/pano_sample.jpg', 6.2, 81.5),
    ('管352', '默契咖啡', '3 樓', 42, '研討室', '投影設備、咖啡廳風格交流桌椅、無線網路、音響系統', '管理學院三樓特色交流空間「默契咖啡（教授休息室）」，適合師生沙龍、創客交流與非正式座談。', '', '/static/images/pano_sample.jpg', 6.2, 68.5),
    ('管371', '會議廳', '3 樓', 250, '階梯教室', '雙槍高流明投影機、專業音響、無線麥克風4支、大型演講階梯座位', '管理學院三樓 250 人大型會議廳，適合學術研討會與大型專題講座。', '', '/static/images/pano_sample.jpg', 20.5, 34.0),

    -- 4 樓
    ('管405', '國企系碩士生研究室(1)', '4 樓', 15, '研討室', '個人研究座位、無線網路、白板、置物櫃', '國際企業學系碩士班研究生專屬研究室(1)。', '', '/static/images/pano_sample.jpg', 53.6, 39.5),
    ('管406', '國企系碩士生研究室(2)', '4 樓', 15, '研討室', '個人研究座位、無線網路、白板、置物櫃', '國際企業學系碩士班研究生專屬研究室(2)。', '', '/static/images/pano_sample.jpg', 56.7, 39.5),
    ('管427', '會議室', '4 樓', 40, '研討室', '單槍投影機、大型會議桌、無線麥克風、音響設備', '管理學院四樓 40 人教室／會議室，適合系務會議、專題審查與口試。', '', '/static/images/pano_sample.jpg', 58.4, 89.0),
    ('管428', '國企系學會辦公室', '4 樓', 10, '研討室', '辦公桌椅、活動器材儲藏櫃、白板', '國際企業學系學生會專屬辦公室（會辦）。', '', '/static/images/pano_sample.jpg', 54.2, 91.8),
    ('管429', '國企系主任辦公室', '4 樓', 6, '研討室', '會客桌椅、辦公設備', '國際企業學系系主任辦公室。', '', '/static/images/pano_sample.jpg', 54.2, 86.2),
    ('管431', '國企系辦公室', '4 樓', 10, '研討室', '行政櫃台、公用電腦、鑰匙與器材借用管理處', '國際企業學系系辦公室（系辦），辦理課程諮詢、空間與器材借用核對。', '', '/static/images/pano_sample.jpg', 48.2, 89.0),
    ('管432', '國企系會議室', '4 樓', 20, '研討室', '高畫質投影機、會議長桌、視訊會議設備、白板', '國際企業學系專屬 20 人研討／會議室，適合教師會議與論文口試。', '', '/static/images/pano_sample.jpg', 44.0, 89.0),
    ('管443', '一般教室', '4 樓', 50, '一般教室', '單槍投影機、無線麥克風、白板、課桌椅', '管理學院四樓 50 人一般教學教室。', '', '/static/images/pano_sample.jpg', 13.0, 89.0),
    ('管451', '研討室', '4 樓', 20, '研討室', '單槍投影機、討論桌椅、白板', '管理學院四樓 20 人研討室（資管系），適合專題討論與小組會議。', '', '/static/images/pano_sample.jpg', 6.2, 81.5),
    ('管457', '一般教室', '4 樓', 60, '一般教室', '高流明投影機、無線麥克風、電子講桌、固定課桌椅', '管理學院四樓 60 人一般教學教室。', '', '/static/images/pano_sample.jpg', 6.2, 50.5)
ON CONFLICT(code) DO NOTHING;
