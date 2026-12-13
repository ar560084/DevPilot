"""Builds a realistic demo git repository ("shopkart") with history from several
authors and an open pull request branch `feature/discount-codes` that contains
the kinds of defects real PRs ship with."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

AUTHORS = {
    "ananya": ("Ananya Iyer", "ananya@shopkart.dev"),
    "marco": ("Marco Rossi", "marco@shopkart.dev"),
    "jin": ("Jin Park", "jin@shopkart.dev"),
    "new": ("Rahul Verma", "rahul@shopkart.dev"),  # new joiner, opens the PR
}

BASE = {
    "app/__init__.py": "",
    "app/db.py": '''\
import sqlite3


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, user_id INTEGER, total REAL)")
    return conn


def add_order(conn, user_id, total):
    cur = conn.execute("INSERT INTO orders (user_id, total) VALUES (?, ?)", (user_id, total))
    conn.commit()
    return cur.lastrowid
''',
    "app/cart.py": '''\
def cart_total(items):
    return round(sum(i["price"] * i.get("qty", 1) for i in items), 2)
''',
    "app/utils.py": '''\
import json


def to_json(obj):
    return json.dumps(obj, sort_keys=True)
''',
    "tests/__init__.py": "",
    "tests/test_cart.py": '''\
from app.cart import cart_total


def test_cart_total():
    assert cart_total([{"price": 10.0, "qty": 2}, {"price": 5.5}]) == 25.5
''',
    "tests/test_db.py": '''\
from app.db import connect, add_order


def test_add_order():
    conn = connect()
    assert add_order(conn, 1, 20.0) == 1
''',
}

HISTORY = [  # (author, message, {path: content})
    ("ananya", "feat: order persistence", {}),
    ("marco", "fix: round cart totals to 2dp", {}),
    ("jin", "chore: json helper", {}),
    ("marco", "fix: handle missing qty in cart", {}),
    ("ananya", "test: db add_order", {}),
    ("marco", "fix: sqlite connection leak", {}),
]

PR_FILES = {
    "app/db.py": BASE["app/db.py"] + '''

def get_orders_by_user(conn, user_id):
    cur = conn.execute(f"SELECT id, total FROM orders WHERE user_id = {user_id}")
    return cur.fetchall()
''',
    "app/cart.py": '''\
PAYMENT_API_KEY = "sk_live_51HxDemoKey9a8b7c6d5e4f3g2h1"


def cart_total(items):
    return round(sum(i["price"] * i.get("qty", 1) for i in items), 2)


def add_item(item, cart=[]):
    cart.append(item)
    return cart


def parse_discount(value):
    try:
        return float(eval(value))
    except:
        return 0.0


def apply_discount(total, code, user=None):
    if code == None:
        return total
    pct = parse_discount(code)
    if user is not None:
        if user.get("vip"):
            if pct < 20:
                pct = pct + 5
            elif pct < 40:
                pct = pct + 2
        elif user.get("new"):
            if total > 100:
                pct = pct + 3
    if pct > 50:
        pct = 50
    elif pct < 0:
        pct = 0
    return round(total * (1 - pct / 100), 2)
''',
    "app/utils.py": BASE["app/utils.py"] + '''

import subprocess


def export_report(filename):
    return subprocess.run(f"tar czf {filename}.tgz reports/", shell=True)
''',
    "tests/test_discounts.py": '''\
from app.cart import add_item, apply_discount


def test_new_cart_starts_empty():
    a = add_item({"sku": "A1"})
    b = add_item({"sku": "B2"})
    assert len(b) == 1, "second cart leaked items from the first"


def test_apply_discount():
    assert apply_discount(100.0, "10") == 90.0
    assert apply_discount(100.0, None) == 100.0
''',
}


def _git(repo: Path, *args, author: str | None = None):
    env = dict(os.environ)
    if author:
        name, email = AUTHORS[author]
        env.update(GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email,
                   GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=email)
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


def _write(repo: Path, files: dict):
    for p, c in files.items():
        f = repo / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(c)


def build(repo: Path) -> Path:
    if repo.exists():
        shutil.rmtree(repo)
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, BASE)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "initial: shopkart service", author="ananya")
    for i, (author, msg, _) in enumerate(HISTORY):
        target = ["app/db.py", "app/cart.py", "app/utils.py", "app/cart.py", "tests/test_db.py", "app/db.py"][i]
        with open(repo / target, "a") as f:
            f.write(f"\n# {msg}\n")
        _git(repo, "commit", "-qam", msg, author=author)
    _git(repo, "checkout", "-qb", "feature/discount-codes")
    for p, c in PR_FILES.items():
        f = repo / p
        if p in BASE and BASE[p] and c.startswith(BASE[p]):
            f.write_text(f.read_text() + c[len(BASE[p]):])   # PR appends to the current file
        else:
            _write(repo, {p: c})
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "feat: discount codes, order lookup and report export", author="new")
    return repo
