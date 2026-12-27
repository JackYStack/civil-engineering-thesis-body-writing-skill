"""土木工程力学知识与语言库。Python 3.9+，只读检索，离线运行。"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TABLES = {
    "学科": ("学科/*.tsv", "编号 方向 主题 术语 原理 条件 搭配 例句 辨别 依据"),
    "专题": ("专题/*.tsv", "编号 方向 主题 关键词 原理 条件 推导 边界 检验 相关词 依据 定位"),
    "语料": ("语境.tsv", "编号 方向 原文短语 用法 拟例 依据"),
    "语用": ("语用.tsv", "编号 任务 提示词 写法 待辨例 示范 审查点 关联"),
    "段落": ("段落.tsv", "编号 方向 任务 关键词 原创段落 使用条件 行文说明 关联"),
    "联查": ("联查.tsv", "编号 线索 关联"),
    "辨析": ("辨析.tsv", "编号 线索甲 线索乙 辨析 核查 关联"),
    "依据": ("来源索引.tsv", "编号 类型"),
}
SPLIT = set("关键词 相关词 搭配 提示词 线索 线索甲 线索乙".split())
GROUPS = {
    "基础力学": "理论力学 材料力学 结构力学 弹性力学 板壳理论 塑性力学 流变力学 接触力学 损伤与断裂力学 疲劳力学",
    "结构与材料": "混凝土结构 预应力混凝土 钢结构 组合结构 复合材料力学 木结构 砌体结构 桥梁结构 道路工程力学 索与空间结构",
    "动力与稳定": "结构稳定 结构动力学 随机振动 工程抗震 风工程 工程振动控制",
    "岩土与地下工程": "土力学 岩石力学 地基与基础 边坡与支挡 地下结构与隧道 渗流与固结 土动力学",
    "流体与水工": "流体力学 管流水力学 明渠水力学 波浪与水工结构",
    "试验与计算": "结构试验 相似理论与模型试验 结构监测与识别 计算力学",
    "设计与概率": "结构设计 结构可靠性 工程统计与不确定性",
}
DIRECTIONS = [s for d in GROUPS.values() for s in d.split()]
ALIASES = {
    "有限元": "计算力学", "有限元法": "计算力学", "计算结构力学": "计算力学",
    "模态分析": "结构动力学", "抗震设计": "工程抗震", "桥梁工程": "桥梁结构",
    "粘结": "黏结", "粘性": "黏性", "粘弹性": "黏弹性", "徐变": "蠕变",
    "阻尼识别": "阻尼比", "剪流": "剪力流", "截面抵抗矩": "截面模量",
    "土体液化": "液化", "断裂力学": "损伤与断裂力学",
    "砼": "混凝土", "固有频率": "自振频率", "应力松驰": "应力松弛",
    "FEM": "计算力学", "FRP": "复合材料力学", "CDP": "混凝土损伤塑性",
    "RC": "混凝土结构", "S-N": "应力寿命曲线", "PSD": "功率谱密度", "CMOD": "裂缝口张开位移",
}
GUIDE = {
    "生成": "先确定对象、模型和可用证据。依照搭配和语用组织段落，只写资料支持的响应、条件与数值。",
    "校对": "先查术语、单位、施受关系和坐标约定，再核实近义词所指的物理量。保留原意与已有符号。",
    "审查": "用理论前提、边界和反例核对主张。分开直接观测、派生量、模型解释及设计判定。触发线索仅供复核。",
    "检索": "按方向、主题、中英文术语、依据或记录编号取用。原文短语与拟例分列。",
}
def require(cond, msg):
    if not cond:
        raise ValueError(msg)

def load():
    book = {}
    seen = set()
    for kind, (pattern, fields) in TABLES.items():
        fields = fields.split()
        records = book[kind] = {}
        for path in sorted(ROOT.glob(pattern)):
            for lineno, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
                if not line.strip():
                    continue
                tag = f"{path.name} 第{lineno}行"
                cells = [s.strip() for s in line.split("\t")]
                require(len(cells)==len(fields) and all(cells), tag+" 列数不符或缺值")
                rec = dict(zip(fields, cells))
                code = rec["编号"]
                require(code not in seen and re.fullmatch("[A-Z]+[0-9]+",code), tag+" 编号重复或非法 "+code)
                seen.add(code)
                for k in rec:
                    if k in SPLIT:
                        rec[k] = rec[k].split("、")
                    elif k in ("依据","关联"):
                        rec[k] = rec[k].split(",")
                    elif k=="术语":
                        pairs = [s.split("~") for s in rec[k].split("、")]
                        require(all(len(p)==2 and all(p) for p in pairs),tag+" 双语术语配对错误")
                        rec[k] = [{"中":a,"英":z} for a,z in pairs]
                records[code] = rec
        require(records, "未找到记录 "+kind)
    # Shared packages contain only reference IDs and categories.
    local = ROOT / ".local" / "来源.tsv"
    if local.exists():
        rows = [line.split("\t") for line in local.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        require(all(len(row) == 5 and all(row) for row in rows), "来源表列数不符或缺值")
        require(len(rows) == len(book["依据"]) and
                {row[0]: row[1] for row in rows} == {k: r["类型"] for k, r in book["依据"].items()},
                "本地来源与索引不一致")
        for code, _, title, url, position in rows:
            require(url.startswith(("https://", "http://")), code+" 缺少来源网址")
            book["依据"][code].update(题名或检索标识=title, 地址=url, 取材位置=position)
    for kind,recs in book.items():
        for code,rec in recs.items():
            if "方向" in rec:
                require(rec["方向"] in DIRECTIONS, code+" 方向未在学科目录登记 "+rec["方向"])
            for ref in rec.get("依据",[]):
                require(ref in book["依据"],code+" 来源缺失 "+ref)
            for ref in rec.get("关联",[]):
                require(any(ref in book[t] for t in ("学科","专题","语用","语料")),code+" 关联缺失 "+ref)
            if kind=="学科":
                require(len(rec["术语"])>=3 and len(rec["搭配"])>=3, code+" 术语或搭配不齐")
    require(set(DIRECTIONS)=={x["方向"] for x in book["学科"].values()},"学科目录与记录不一致")
    for part in ("专题","语料"):
        missing=set(DIRECTIONS)-{r["方向"] for r in book[part].values()}
        require(not missing,part+"缺少 "+",".join(sorted(missing)))
    return book

def stats(book):
    counts = {k:len(v) for k,v in book.items()}
    a = list(book["学科"].values())
    counts.update(方向=len(DIRECTIONS),中英词对=len({(t["中"],t["英"]) for x in a for t in x["术语"]}),
                  动宾搭配=len({s for x in a for s in x["搭配"]}),
                  专题覆盖方向=len({r["方向"] for r in book["专题"].values()}),
                  中文语料覆盖方向=len({r["方向"] for r in book["语料"].values()}),
                  来源地址去重=len({x["地址"] for x in book["依据"].values() if "地址" in x}))
    return counts

def norm(s):
    return re.sub(r"[\s‐‑–—−\-·‘’“”《》]+","",unicodedata.normalize("NFKC",s).casefold())

def expand(text):
    q=norm(text)
    extra=[]
    for alias,target in ALIASES.items():
        hit = re.search(r"(?<![a-z])"+re.escape(alias.lower())+r"(?![a-z])",text.lower()) if alias.isascii() else alias in text
        if hit and norm(target) not in q:
            extra.append(norm(target))
    return q, extra

def score(rec, q, extra):
    if not q:
        return 1
    vectors = []
    for k,w in [("方向",35),("主题",58),("任务",48),("原文短语",58),("术语",52),("关键词",40),
                ("相关词",12),("搭配",30),("提示词",25)]:
        if k not in rec:
            continue
        items=rec[k]
        if k=="术语":
            items=[v for p in items for v in p.values()]
        for item in items if isinstance(items,list) else [items]:
            t=norm(item)
            if len(t)<2:
                continue
            if q==t:
                vectors.append(200+w)
            elif t in q:
                vectors.append(w+3*min(len(t),10))
            elif len(q)>=2 and q in t:
                vectors.append(w*0.7)
            elif any(t==alias or alias in t for alias in extra):
                vectors.append(w*0.55)
    body = norm(" ".join(v for k,v in rec.items() if isinstance(v,str) and k not in ["编号","方向","定位"]))
    if q and len(q)>=2 and any(q in norm(v) for k,v in rec.items() if isinstance(v,str) and k not in ["编号","定位"]):
        vectors.append(16)
    elif len(q)>2:
        grams = {q[i:i+2] for i in range(len(q)-1) if re.fullmatch("[一-龥]{2}",q[i:i+2])}
        hits=sum(g in body for g in grams)
        if len(grams)>=3 and hits>=min(6,max(3,len(grams)*0.80)):
            vectors.append(min(14,2*hits))
    return sum(sorted(vectors,reverse=True)[:6])

def search(book, text, mode="检索", scope="", limit=3, sources=False):
    direction = ALIASES.get(scope,scope)
    eligible = GROUPS.get(direction,direction).split()
    if scope:
        require(set(eligible)<=set(DIRECTIONS),"没有该方向或门类，请用 目录 查询")
    bycode={code:(k,r) for k,part in book.items() for code,r in part.items()}
    out={"用途":GUIDE[mode]}
    codes=re.split(r"[,，、\s]+",text.strip().upper())
    if text and all(re.fullmatch("[A-Z]+[0-9]+",c) for c in codes) and any(c in bycode for c in codes):
        require(all(c in bycode for c in codes),"未知编号 "+",".join(c for c in codes if c not in bycode))
    if text and all(c in bycode for c in codes):
        for c in codes:
            k,r=bycode[c]
            out.setdefault(k,[]).append(r)
    else:
        q,extra=expand(text)
        rules=[]
        if text:
            for r in book["辨析"].values():
                for sentence in re.split("[。！？\n]",text):
                    s=norm(sentence)
                    if all(any(norm(t) in s for t in r[k]) for k in ["线索甲","线索乙"]):
                        if not scope or any(bycode[c][1].get("方向") in eligible for c in r["关联"]):
                            rules.append(r)
                        break
        related={c for r in rules for c in r["关联"]}
        hints={}
        for group in book["联查"].values():
            for term in group["线索"]:
                t=norm(term)
                hit=re.search(r"(?<![a-z])"+re.escape(t)+r"(?![a-z])",q) if t.isascii() else t in q
                if hit:
                    for i,c in enumerate(group["关联"]):
                        hints[c]=max(hints.get(c,0),(135 if t==q else 50)+min(16,len(t))*3-6*i)
        kinds=["学科","专题","语料","语用","段落"]
        if rules:
            out["辨析"]=rules[:limit]
        for kind in kinds:
            ranks=[]
            for c,r in book[kind].items():
                if eligible and "方向" in r and r["方向"] not in eligible:
                    continue
                v=score(r,q,extra) if q or kind!="语用" else 0
                v+=hints.get(c,0)
                if scope and kind=="语用" and not any(bycode[n][1].get("方向") in eligible for n in r["关联"]):
                    continue
                if c in related:
                    v+=100 if mode in ["审查","校对"] else 30
                if v and (not q or v>14 or len(q)>=7 and v>=10):
                    ranks.append((v,c,r))
            ranks.sort(key=lambda it:(-it[0],it[1]))
            if ranks:
                if q:
                    ranks=[t for t in ranks if t[0]>=ranks[0][0]*0.13]
                n=1 if kind=="段落" else (limit if kind in ["学科","专题"] else min(2,limit))
                out[kind]=[r for _,_,r in ranks[:n]]
    if len(out)==1:
        out["提示"]="未命中。可改用具体物理量或分开查询学科与主题。"
    elif set(out)=={"用途","语用"} and not all(code in bycode for code in codes):
        out["提示"]="仅命中写法。可换用明确的力学量或查阅原始资料。"
    if sources:
        linked=[r for part in out.values() if isinstance(part,list) for r in part]
        linked.extend([bycode[c][1] for r in linked for c in r.get("关联",[])])
        ids=dict.fromkeys([r["编号"] for r in out.get("依据",[])]+[x for r in linked for x in r.get("依据",[])])
        if ids:
            out["依据"]=[book["依据"][c] for c in ids]
    if out.get("依据") and "地址" not in out["依据"][0]:
        out["来源说明"]="当前仅有来源编号和类别。正式引用需另查原始资料。"
    return out

def render(out,mode,full):
    view={"生成":"原创段落 术语 搭配 条件 例句 原文短语 用法 拟例 写法 示范 原理 边界",
          "校对":"术语 搭配 条件 辨别 例句 审查点 待辨例 示范 原文短语 用法 拟例 边界 原理",
          "审查":"原理 条件 辨别 推导 边界 检验 审查点 用法"}[mode] if mode!="检索" and not full else None
    for k,part in out.items():
        if not isinstance(part,list):
            print(part)
            continue
        print("\n【"+k+"】")
        for rec in part:
            print(" ".join(rec[f] for f in ("编号","方向","主题","任务","辨析") if f in rec))
            for f,v in rec.items():
                if f in ("编号","方向","主题","任务","辨析","线索甲","线索乙","提示词"):
                    continue
                if view and f not in view.split() and f not in ("核查","关联","依据","原文短语","使用条件","行文说明","地址","类型","题名或检索标识","取材位置"):
                    continue
                if f=="术语":
                    v="、".join(t["中"]+"（"+t["英"]+"）" for t in v)
                if isinstance(v,list):
                    v="、".join(v)
                print("  "+f+"  "+v)

def main():
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("模式",choices=[*GUIDE,"核验","目录","导出"])
    p.add_argument("查询",nargs="?",default="")
    p.add_argument("--方向",default="")
    p.add_argument("--条数",type=int,default=3)
    p.add_argument("--含来源",action="store_true")
    p.add_argument("--完整",action="store_true")
    p.add_argument("--json",action="store_true")
    a=p.parse_args()
    book=load()
    if a.模式=="核验":
        out=stats(book)
    elif a.模式=="目录":
        out={k:{x:[r["编号"]+" "+r["主题"] for r in book["学科"].values() if r["方向"]==x]
                for x in s.split()} for k,s in GROUPS.items()}
    elif a.模式=="导出":
        out={"门类":GROUPS,"统计":stats(book),**book}
    else:
        if not (a.查询.strip() or a.方向) or a.条数<=0:
            p.error("指定非空查询或 --方向 及正的条数")
        out=search(book,a.查询.strip(),a.模式,a.方向,a.条数,a.含来源)
        if not a.json:
            return render(out,a.模式,a.完整 or all(re.fullmatch("[A-Z]+[0-9]+",x) for x in re.split(r"[,，、\s]+",a.查询.strip().upper())))
    print(json.dumps(out,ensure_ascii=False,indent=2 if a.模式!="导出" else None))

if __name__=="__main__":
    try:
        main()
    except ValueError as err:
        sys.exit(str(err))
