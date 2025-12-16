import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

DB_PATH = "betbot.sqlite3"

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS picks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        match_name TEXT NOT NULL,
        is_live INTEGER NOT NULL,
        minute INTEGER,
        market TEXT NOT NULL,
        odd REAL NOT NULL,
        prob REAL NOT NULL,
        stake REAL NOT NULL,
        bet365_event_url TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open',  -- open/win/loss/void
        settled_at TEXT
    )
    """)
    conn.commit()
    conn.close()

@dataclass
class Pick:
    id: int
    match_name: str
    is_live: bool
    minute: Optional[int]
    market: str
    odd: float
    prob: float
    stake: float
    bet365_event_url: str
    status: str

def insert_pick(match_name: str, is_live: bool, minute: Optional[int], market: str,
                odd: float, prob: float, stake: float, bet365_event_url: str) -> int:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO picks (created_at, match_name, is_live, minute, market, odd, prob, stake, bet365_event_url)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (datetime.utcnow().isoformat(), match_name, int(is_live), minute, market, odd, prob, stake, bet365_event_url))
    conn.commit()
    pick_id = cur.lastrowid
    conn.close()
    return pick_id

def set_pick_status(pick_id: int, status: str):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        UPDATE picks
        SET status=?, settled_at=?
        WHERE id=?
    """, (status, datetime.utcnow().isoformat(), pick_id))
    conn.commit()
    conn.close()

def fetch_pick(pick_id: int) -> Optional[Pick]:
    conn = get_conn()
    cur = conn.cursor()
    row = cur.execute("""
        SELECT id, match_name, is_live, minute, market, odd, prob, stake, bet365_event_url, status
        FROM picks WHERE id=?
    """, (pick_id,)).fetchone()
    conn.close()
    if not row:
        return None
    return Pick(
        id=row[0], match_name=row[1], is_live=bool(row[2]), minute=row[3],
        market=row[4], odd=float(row[5]), prob=float(row[6]),
        stake=float(row[7]), bet365_event_url=row[8], status=row[9]
    )

def stats():
    conn = get_conn()
    cur = conn.cursor()

    total = cur.execute("SELECT COUNT(*) FROM picks").fetchone()[0]
    settled = cur.execute("SELECT COUNT(*) FROM picks WHERE status IN ('win','loss','void')").fetchone()[0]
    wins = cur.execute("SELECT COUNT(*) FROM picks WHERE status='win'").fetchone()[0]
    losses = cur.execute("SELECT COUNT(*) FROM picks WHERE status='loss'").fetchone()[0]
    voids = cur.execute("SELECT COUNT(*) FROM picks WHERE status='void'").fetchone()[0]

    # lucro simples (stake * (odd-1) em win, -stake em loss, 0 em void)
    profit = cur.execute("""
        SELECT COALESCE(SUM(
            CASE
              WHEN status='win' THEN stake*(odd-1.0)
              WHEN status='loss' THEN -stake
              ELSE 0
            END
        ), 0)
        FROM picks
    """).fetchone()[0]

    staked = cur.execute("""
        SELECT COALESCE(SUM(stake), 0) FROM picks WHERE status IN ('win','loss','void')
    """).fetchone()[0]

    conn.close()

    hit_rate = (wins / (wins + losses)) if (wins + losses) > 0 else 0.0
    roi = (profit / staked) if staked > 0 else 0.0

    return {
        "total": total,
        "settled": settled,
        "wins": wins,
        "losses": losses,
        "voids": voids,
        "hit_rate": hit_rate,
        "profit": profit,
        "staked": staked,
        "roi": roi
    }
