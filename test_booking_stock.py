"""Run with .venv/Scripts/python.exe -m unittest test_booking_stock."""
import tempfile
import unittest
from pathlib import Path

from app import create_app
from db import get_db


class StockTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = create_app({"TESTING": True, "DATABASE": Path(temp.name) / "test.sqlite3"})
        self.client = app.test_client()
        with app.app_context():
            self.rooms = [row[0] for row in get_db().execute("SELECT id FROM rooms WHERE is_active=1 LIMIT 4")]
        self.client.get("/login")
        with self.client.session_transaction() as session:
            self.token = session["csrf_token"]
        self.client.post("/login", data=dict(username="admin", password="admin1234", csrf_token=self.token))
        self.assertEqual(self.client.get("/bookings/new").status_code, 200)
        with self.client.session_transaction() as session:
            self.token = session["csrf_token"]

    def apply(self, room, start="10:00", end="12:00", **items):
        data = dict(room_id=self.rooms[room], date="2030-04-01", start=start, end=end, csrf_token=self.token)
        return self.client.post("/bookings/new", data={**data, **items})

    def action(self, bid, action):
        return self.client.post(f"/bookings/admin/{bid}", data=dict(action=action, csrf_token=self.token),
                                follow_redirects=True).text

    def test_inventory(self):
        self.assertEqual(self.apply(0, qty_筆電=4).status_code, 400)
        self.assertEqual(self.apply(0, qty_筆電=3, qty_簡報筆=5, qty_轉接頭=5).status_code, 302)
        self.assertIn("鑰匙 × 1", self.client.get("/bookings/").text)
        for name in ("筆電", "簡報筆", "轉接頭"):
            self.assertEqual(self.apply(1, **{"qty_"+name:1}).status_code, 409)
        self.assertEqual(self.apply(1, start="12:00", end="13:00", qty_筆電=3).status_code, 302)
        self.assertIn("已核准借用申請", self.action(1, "approve"))
        self.assertIn("已登記領用", self.action(1, "pickup"))
        self.action(2, "approve")
        self.assertIn("現有數量不足", self.action(2, "pickup"))
        self.assertIn("已確認歸還", self.action(1, "return"))
        self.assertIn("已登記領用", self.action(2, "pickup"))
        self.assertEqual(self.apply(2, qty_筆電=3).status_code, 302)
        self.action(3, "reject")
        self.assertEqual(self.apply(3, qty_筆電=3).status_code, 302)

    def test_peak_and_keys(self):
        self.apply(0, end="11:00", qty_筆電=2)
        self.apply(1, start="11:00", qty_筆電=2)
        stock = self.client.get("/bookings/stock?date=2030-04-01&start=10:00&end=12:00")
        self.assertEqual(stock.json["筆電"], 1)
        self.assertEqual(self.apply(2).status_code, 302)
        self.assertEqual(self.apply(2, start="12:00", end="13:00").status_code, 302)
        self.action(3, "approve")
        self.action(4, "approve")
        self.action(3, "pickup")
        self.assertIn("鑰匙尚未歸還", self.action(4, "pickup"))
