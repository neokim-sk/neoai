"""SQLite 저장소 + 라이트너(Leitner) 간격 반복."""
import sqlite3
from datetime import datetime, timedelta

# box 번호별 다음 복습까지 간격(일)
INTERVALS = [0, 1, 2, 4, 7, 15, 30]

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY,
    english TEXT NOT NULL UNIQUE,
    korean TEXT NOT NULL,
    key_expression TEXT DEFAULT '',
    note TEXT DEFAULT '',
    source TEXT DEFAULT '',
    box INTEGER DEFAULT 0,
    due TEXT NOT NULL,
    reviews INTEGER DEFAULT 0,
    correct INTEGER DEFAULT 0,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    card_id INTEGER NOT NULL,
    answer TEXT,
    score INTEGER,
    at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def add_card(self, english, korean, key_expression="", note="", source="") -> bool:
        try:
            self.conn.execute(
                "INSERT INTO cards (english, korean, key_expression, note, source, due, created)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (english, korean, key_expression, note, source, _now(), _now()),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:  # 이미 있는 문장
            return False

    def exists(self, english: str) -> bool:
        return self.conn.execute("SELECT 1 FROM cards WHERE english=?", (english,)).fetchone() is not None

    def next_due(self):
        return self.conn.execute(
            "SELECT * FROM cards WHERE due <= ? ORDER BY box, due LIMIT 1", (_now(),)
        ).fetchone()

    def get(self, card_id: int):
        return self.conn.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()

    def record(self, card_id: int, answer: str, score: int):
        card = self.get(card_id)
        box = card["box"]
        if score >= 85:
            box = min(box + 1, len(INTERVALS) - 1)
        elif score < 60:
            box = 0
        # 0번 박스(틀림)는 10분 뒤 다시
        delta = timedelta(days=INTERVALS[box]) if box else timedelta(minutes=10)
        self.conn.execute(
            "UPDATE cards SET box=?, due=?, reviews=reviews+1, correct=correct+? WHERE id=?",
            (box, (datetime.now() + delta).isoformat(timespec="seconds"), int(score >= 85), card_id),
        )
        self.conn.execute(
            "INSERT INTO reviews (card_id, answer, score, at) VALUES (?, ?, ?, ?)",
            (card_id, answer, score, _now()),
        )
        self.conn.commit()
        return box

    def postpone(self, card_id: int):
        self.conn.execute(
            "UPDATE cards SET due=? WHERE id=?",
            ((datetime.now() + timedelta(hours=1)).isoformat(timespec="seconds"), card_id),
        )
        self.conn.commit()

    def stats(self) -> dict:
        q = lambda sql, *a: self.conn.execute(sql, a).fetchone()[0]
        today = datetime.now().date().isoformat()
        return {
            "total": q("SELECT COUNT(*) FROM cards"),
            "due": q("SELECT COUNT(*) FROM cards WHERE due <= ?", _now()),
            "mastered": q("SELECT COUNT(*) FROM cards WHERE box >= 5"),
            "today": q("SELECT COUNT(*) FROM reviews WHERE at >= ?", today),
            "today_ok": q("SELECT COUNT(*) FROM reviews WHERE at >= ? AND score >= 85", today),
        }
