"""按项目保留规则，复核纠正并把有效判断交给下一次任务。"""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from correction_checks import verify
from research_io import digest, local, text, valid_id

HOME = Path(__file__).resolve().parents[1] / "project-rules" / ".local"
FUNCTIONS = {"figures": "科研绘图", "writing": "正文写作与修改", "format": "稿件排版",
             "data": "取数与核算", "sources": "文献与引证", "research": "研究与验证"}
TOPICS = (*FUNCTIONS, "all")
ERRORS = (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError, OverflowError)
SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, root TEXT);
CREATE TABLE IF NOT EXISTS versions(
  n INTEGER PRIMARY KEY, target TEXT, name TEXT, owner TEXT,
  state TEXT, item TEXT, checks TEXT, hashes TEXT, note TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS revisions ON versions(target, name, n);
CREATE VIEW IF NOT EXISTS latest AS SELECT * FROM versions WHERE n IN
  (SELECT max(n) FROM versions GROUP BY target, name);
CREATE TABLE IF NOT EXISTS events(
  project TEXT, id TEXT, state TEXT, note TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(project,id));
"""


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def identify(path):
    return sha256(os.path.normcase(str(path.resolve())).encode()).hexdigest()[:20]


def project_root(cwd):
    here = cwd.resolve(strict=True)
    for path in (here, *here.parents):
        if (path / ".git").exists():
            return path
    for path in (here, *here.parents):
        if (path / "AGENTS.md").is_file():
            return path
    return here


def connect(home):
    if home.is_symlink() or home.resolve() != home.absolute():
        raise ValueError("请使用独立的本地规则目录")
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(home / "rules.sqlite3", timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def publish(path, body):
    raw = body.encode("utf-8")
    if path.is_file() and path.read_bytes() == raw:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(raw)
    tmp = Path(stream.name)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def register(db, root, choices=()):
    """只接受按功能指定的作者取舍，不解析或镜像项目文件。"""
    pid = identify(root)
    # Explicit column names also clear the obsolete file list on legacy databases.
    db.execute("INSERT OR REPLACE INTO projects(id,root) VALUES(?,?)", (pid, str(root)))
    seen = set()
    for choice in choices:
        if not isinstance(choice, dict) or set(choice) != {"key", "topic", "when", "rule"}:
            raise ValueError("项目约定逐条填写 key、topic、when、rule")
        key = valid_id(choice["key"])
        if key in seen or choice["topic"] not in FUNCTIONS:
            raise ValueError("每条约定需明确对应一项技能功能，编号不可重复")
        seen.add(key)
        for k in ("when", "rule"):
            field(choice[k], 240)
        if db.execute("SELECT 1 FROM versions WHERE target=? AND name=? AND state NOT IN ('preference','retired')",
                      (pid, key)).fetchone():
            raise ValueError("不能用作者约定替代已登记的纠正，请沿用 learn 复验")
        store(db, pid, pid, "preference", dict(choice, scope="project"))


def project(db, root):
    return db.execute("SELECT * FROM projects WHERE id=?", (identify(root),)).fetchone()


def store(db, target, owner, state, item, results=None, hashes=None, note=""):
    args = (target, item["key"], owner, state, encode(item), encode(results or {}),
            encode(hashes or {}), note)
    last = db.execute("SELECT * FROM latest WHERE target=? AND name=?", args[:2]).fetchone()
    if last and tuple(last)[1:-1] == args:
        return last["n"]
    return db.execute("""INSERT INTO versions(target,name,owner,state,item,checks,hashes,note)
                         VALUES(?,?,?,?,?,?,?,?)""", args).lastrowid


def field(s, limit):
    if len(text(s)) > limit or any(ord(c) < 32 for c in s):
        raise ValueError("纠正需要简短、单行、可复核的描述")
    return s.strip()


def validate_item(item):
    valid_id(item["key"])
    if item.get("scope") not in ("project", "global") or item.get("topic") not in TOPICS:
        raise ValueError("需明确适用范围与任务类型")
    for name in ("when", "rule", "cause"):
        field(item[name], 360)
    if item["scope"] == "global":
        for name in ("key", "when", "rule"):
            if re.search(r"[\\/]|(?:https?|file):|@|[A-Za-z]:|[\x60<>]", item[name], re.I):
                raise ValueError("通用判断只留去标识的适用条件和做法")


def learn(db, root, item):
    validate_item(item)
    pid = identify(root)
    if not project(db, root):
        register(db, root)
    target = "*" if item["scope"] == "global" else pid
    try:
        checks, hashes = verify(root, item)
        state, note = "active", ""
    except ERRORS as exc:
        state, checks, hashes, note = "pending", {}, {}, str(exc)
    # A failed revision must not silently reinstate the rule the author challenged.
    number = store(db, target, pid, state, item, checks, hashes, note)
    return {"version": number, "key": item["key"], "status": state,
            "checks": checks, "reason": note}


def withdraw(db, root, version, note, restore=False):
    pid = identify(root)
    row = db.execute("SELECT * FROM versions WHERE n=? AND owner=?", (version, pid)).fetchone()
    if not row:
        raise ValueError("未找到本项目来源的版本")
    item = json.loads(row["item"])
    current = db.execute("SELECT * FROM latest WHERE target=? AND name=?",
                         (row["target"], row["name"])).fetchone()
    if current["owner"] != pid:
        raise ValueError("此方法已在另一项目修订，请先核对最新依据")
    if restore:
        if row["state"] == "preference":
            register(db, root, [{k: item[k] for k in ("key", "topic", "when", "rule")}])
            n = db.execute("SELECT n FROM latest WHERE target=? AND name=?", (pid, item["key"])).fetchone()["n"]
            return {"version": n, "status": "preference"}
        if row["state"] != "active":
            raise ValueError("只能选用曾经验证通过的版本")
        # A previously measured result cannot be rebound to a different source.
        try:
            for name, expected in json.loads(row["hashes"]).items():
                if digest(local(root, name)) != expected:
                    raise ValueError("恢复依据已变，请从现有原件重新提取观察量")
        except ERRORS as exc:
            note = str(exc)
            n = store(db, row["target"], pid, "pending", item, note=note)
            return {"version": n, "status": "pending", "reason": note}
        return learn(db, root, item)
    if version != current["n"]:
        raise ValueError("已有新版本，先核对本次撤回的对象")
    n = store(db, row["target"], pid, "retired", item, note=field(note, 240))
    return {"version": n, "status": "retired"}


def current(db, root):
    """只在原件仍与上次实测一致时复用。其他课题不会收到证据路径和原错。"""
    pid = identify(root)
    rows = db.execute("""SELECT v.*,p.root FROM latest v JOIN projects p ON p.id=v.owner
                         WHERE target IN ('*',?) ORDER BY n""", (pid,)).fetchall()
    data, pending, cache = {}, {}, {}
    for row in rows:
        item = json.loads(row["item"])
        if row["state"] == "preference" and row["target"] == pid:
            data[pid, item["key"]] = dict(item, version=row["n"], basis="author")
        elif row["state"] == "active":
            origin = Path(row["root"])
            try:
                for name, expected in json.loads(row["hashes"]).items():
                    file = local(origin, name)
                    if file not in cache:
                        cache[file] = digest(file)
                    if cache[file] != expected:
                        raise ValueError("核查原件有变化")
            except ERRORS:
                store(db, row["target"], row["owner"], "stale", item, note="原件改变或缺失，重新核查")
                if row["owner"] == pid:
                    pending[row["name"]] = item["topic"]
                continue
            data[row["target"], item["key"]] = {
                "version": row["n"], "basis": "verified", **{key: item[key] for key in ("scope", "key", "topic", "when", "rule")}
            }
        elif row["owner"] == pid and row["state"] in ("stale", "pending"):
            pending[item["key"]] = item["topic"]
    return list(data.values()), pending


def render(db, root, home, snapshot=None):
    """阅读页只从已分项的作者约定和有效复验结果生成。"""
    rules, pending = snapshot if snapshot is not None else current(db, root)
    common = [r for r in rules if r["scope"] == "global"]
    global_page = ["# 已验证的通用方法", ""]
    global_page.extend(f'- {r["when"]}，{r["rule"]}　（记录 {r["version"]}）' for r in common)
    publish(home / "通用方法.md", "\n".join([*global_page, ""]))
    p = project(db, root)
    if not p:
        return {}
    page = [f"# {root.name} · 科研写作技能的项目约定", ""]
    local_rules = [r for r in rules if r["scope"] == "project"]
    for topic, heading in [*FUNCTIONS.items(), ("all", "跨功能复验")]:
        selected = [r for r in local_rules if r["topic"] == topic]
        if not selected:
            continue
        page.extend(["## " + heading, ""])
        for rule in selected:
            label = "作者约定" if rule["basis"] == "author" else "项目复验"
            page.append(f'- {rule["when"]}，{rule["rule"]}　（{label} {rule["version"]}）')
        page.append("")
    dest = home / p["id"] / "项目规则.md"
    publish(dest, "\n".join(page))
    return {"snapshot": str(dest), "pending": list(pending)}


def context(db, root, home, topic):
    rows, pending = current(db, root)
    profile = render(db, root, home, (rows, pending))
    def relevant(name):
        return topic == "all" or name in ("all", topic)
    needs = [key for key, name in pending.items() if relevant(name)]
    # If a local revision challenges a common rule of the same name, do not
    # fall through to the broader one while that revision is under review.
    local_keys = {r["name"] for r in db.execute(
        "SELECT name FROM latest WHERE target=? AND state != 'retired'", (identify(root),))}
    active = [r for r in rows if relevant(r["topic"]) and
              (r["scope"] == "project" or r["key"] not in local_keys)]
    return {**profile, "active": active, "pending": needs}


def event(db, root, uid, state, note):
    if uid is None:
        return
    updated = db.execute("""UPDATE events SET state=?,note=? WHERE project=? AND id=? AND
                            (state IN ('open','reminded') OR
                             (state='pending' AND ? IN ('verified','active','pending','retired')))""",
                         (state, field(note, 240), identify(root), valid_id(uid), state))
    if not updated.rowcount:
        previous = db.execute("SELECT state,note FROM events WHERE project=? AND id=?",
                              (identify(root), uid)).fetchone()
        if not previous or tuple(previous) != (state, note):
            raise ValueError("未找到当前项目内待处理的纠正，或该轮已处理")


def command(args, home=HOME):
    root = project_root(args.root)
    cmd = args.command
    if cmd == "hook":
        from feedback_hooks import respond
        return respond(json.load(sys.stdin), home)
    if cmd == "context" and not (home / "rules.sqlite3").exists():
        return {"active": [], "pending": []}
    with closing(connect(home)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if cmd == "context":
            return context(db, root, home, args.topic)
        if cmd == "register":
            choices = []
            if args.choices:
                if args.choices == "-":
                    choices = json.load(sys.stdin)
                else:
                    path = local(root, args.choices)
                    if path.suffix.lower() != ".json":
                        raise ValueError("只登记按技能功能整理的 JSON 条目，不导入项目文档")
                    choices = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(choices, list):
                    raise ValueError("请用数组逐条列出功能约定")
            register(db, root, choices)
            return render(db, root, home)
        if cmd == "history":
            return [dict(v) for v in db.execute(
                "SELECT n,name,state,created,note,checks FROM versions WHERE owner=? ORDER BY n",
                (identify(root),))]
        if cmd == "inbox":
            return [dict(v) for v in db.execute(
                "SELECT id,state,created,note FROM events WHERE project=? AND state IN ('open','reminded','pending')",
                (identify(root),))]
        if cmd == "close":
            event(db, root, args.event, args.kind, args.reason)
            return {"status": args.kind}
        if cmd == "learn":
            values = json.load(sys.stdin) if args.file == "-" else json.loads(
                local(root, args.file).read_text(encoding="utf-8-sig"))
            items = values if isinstance(values, list) else [values]
            if not items or len({(i["scope"], i["key"]) for i in items}) != len(items):
                raise ValueError("请逐条登记同轮纠正，每个规则只给一个修订版本")
            out = [learn(db, root, item) for item in items]
            outcome = "pending" if any(i["status"] == "pending" for i in out) else "verified"
            event(db, root, args.event, outcome, "v" + ",".join(str(r["version"]) for r in out))
        else:
            out = [withdraw(db, root, args.version, getattr(args, "reason", ""), cmd == "restore")]
            event(db, root, args.event, out[0]["status"], "v" + str(out[0]["version"]))
        render(db, root, home)
        return out


def cli(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", default=Path.cwd(), type=Path)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("register").add_argument("choices", nargs="?", help="功能约定 JSON 数组或 -，省略仅登记项目")
    sub.add_parser("context").add_argument("--topic", choices=TOPICS, default="all")
    for verb in ("hook", "inbox", "history"):
        sub.add_parser(verb)
    for verb in ("close", "learn", "retire", "restore"):
        q = sub.add_parser(verb)
        q.add_argument("--event", required=verb == "close")
        if verb == "close":
            q.add_argument("kind", choices=("once", "not-correction"))
        elif verb == "learn":
            q.add_argument("file", help="项目内的核查说明 JSON，或 - 从标准输入读取")
        else:
            q.add_argument("version", type=int)
        if verb in ("retire", "close"):
            q.add_argument("reason")
    return p.parse_args(argv)


if __name__ == "__main__":
    args = cli()
    try:
        result = command(args)
        print(encode(result))
        if args.command in ("learn", "restore") and any(i["status"] == "pending" for i in result):
            sys.exit(1)
    except ERRORS + (sqlite3.Error,) as exc:
        if args.command == "hook":
            print("{}")
        print(f"纠正核查未完成，{exc}", file=sys.stderr)
        sys.exit(1)
