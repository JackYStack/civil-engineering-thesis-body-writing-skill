"""按当前回合提醒遗漏。仅对登记的项目生效，不读取对话记录，不保存提问原文。"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import re

from civil_feedback import connect, context, identify, project, project_root

# 提示词只用于召回。模型仍须按语义区分询问、局部取舍和可推广的方法。
FEEDBACK = re.compile(
    r"有误|弄错|画错|写错|算错|不对|错了|不符|不满意|不准确|不合适|不自然|纠正|"
    r"不应该|不应只|应该不是|怎么又|怎么现在|之前.{0,20}对的|还是存在|"
    r"不要再|以后|今后|每次都|永不|统一改|改成|改为|要用|应当|应该|"
    r"\b(?:incorrect|wrong|instead|from now on|please fix)\b", re.I)
TOPIC_HINTS = {
    "figures": "图|点线|曲线|图例|标注|尺寸|箭头|制图|绘制|画法|figure|plot",
    "format": "格式|页码|排版|版心|字体|单栏|双栏|Word|表格|题注",
    "sources": "引用|文献|出处|参考",
    "writing": "表述|写作|段落|正文|语句|翻译|撰写|防御性|改稿|论文|措辞",
    "data": "取数|误差|单位|读数|原始|数据",
    "research": "研究|理论|试验|推导|机理|模型",
}


def respond(payload, home):
    kind = payload.get("hook_event_name")
    if kind not in ("UserPromptSubmit", "Stop") or not (home / "rules.sqlite3").is_file():
        return {}
    if not all(payload.get(k) for k in ("cwd", "session_id", "turn_id")):
        return {}
    root = project_root(Path(payload["cwd"]))
    pid = identify(root)
    uid = sha256((payload["session_id"] + "\0" + payload["turn_id"]).encode()).hexdigest()[:20]
    with closing(connect(home)) as db, db:
        if not project(db, root):
            return {}
        db.execute("BEGIN IMMEDIATE")
        if kind == "Stop":
            if payload.get("stop_hook_active"):
                return {}
            changed = db.execute("UPDATE events SET state='reminded' WHERE project=? AND id=? AND state='open'",
                                 (pid, uid))
            if changed.rowcount:
                return {"decision": "block", "reason":
                        f"检查本轮 {uid} 是否有遗漏的纠正。按 civil-thesis-body-writing 的项目规则处理，"
                        "复验后用 learn --event 登记。只问用法或单次选择用 close --event 说明。只补这一项。"}
            return {}
        prompt = payload.get("prompt", "")
        if re.search(r"盲评|盲测|独立首答|^(?:停止|暂停|别再做了|取消任务|stop\b)", prompt.strip(), re.I):
            return {}
        topics = {k for k, v in TOPIC_HINTS.items() if re.search(v, prompt, re.I)}
        if not topics:
            return {}
        suspected = FEEDBACK.search(prompt)
        if re.search(r"应该(?:怎么|放在哪里|如何|用哪个)|只问用法", prompt):
            suspected = None
        packet = context(db, root, home, next(iter(topics)) if len(topics) == 1 else "all")
        lines = ["civil-thesis-body-writing · 项目规则。按本轮语义核查纠正，仅在适用条件内采用已验证的判断。"]
        if suspected:
            db.execute("INSERT OR IGNORE INTO events(project,id,state) VALUES(?,?,'open')", (pid, uid))
            lines.append(f"本轮疑似纠正 {uid}。按项目规则指南复验后用 learn --event {uid} 更新。"
                         "若仅本次或并非纠正，用 close --event 给出缘由。")
        if packet["pending"]:
            lines.append("有待复核的判断。用 context 查看，不用旧结论。")
        for r in packet["active"]:
            if r["topic"] in topics or r["topic"] == "all":
                basis = "本项目约定" if r["basis"] == "author" else "复验结果"
                lines.append(f'· {basis}　{r["when"]}，{r["rule"]}')
        return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": "\n".join(lines)[:1750]}}
