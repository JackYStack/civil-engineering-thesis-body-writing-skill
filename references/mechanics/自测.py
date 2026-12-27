"""从真实文字场景验证索引、跨学科检索及辨析，不改写库。"""
import sys
sys.dont_write_bytecode=True
from 调用 import load, search, stats, DIRECTIONS

def check():
    book=load()
    def expect(text, targets, scope="", mode="审查", n=3):
        result=search(book,text,mode,scope,n,True)
        found={x["编号"] for k,v in result.items() if isinstance(v,list) and k!="依据" for x in v}
        missing=set(targets.split())-found
        if missing:
            raise ValueError(f"{text} 未召回 {sorted(missing)}，实际命中 {sorted(found)}")
        if not result.get("依据"):
            raise ValueError("缺失可追溯来源 "+text)

    for direction in DIRECTIONS:
        out=search(book,"","生成",direction,30)
        if {r["方向"] for part in out.values() if isinstance(part,list) for r in part if "方向" in r}!={direction}:
            raise ValueError(direction+" 跨方向串入")
        if not out.get("学科") or not out.get("语料"):
            raise ValueError(direction+" 缺主题或中文语境")
    for kind in ("学科","专题"):
        for r in book[kind].values():
            expect(r["主题"], r["编号"], r["方向"], "检索")
    samples=[
        ("自振频率降低证明了结构损伤。","D01 Y01 V27 P15"),
        ("自振频率降低证明了混凝土开裂。","D01 V27 KG08"),
        ("平面应变假设下面外应力为零。","D02 Z03 KA19"),
        ("地下水位下降时土体有效应力降低，排水距离减半会使最终沉降减半。","D12 D13 W24"),
        ("水跃前后的机械能守恒。","D15 V12"),
        ("迭代不收敛时的荷载就是极限荷载。","D06 KC10 P16"),
        ("95%预测区间说明每个构件有95%的概率安全。","D17 T10"),
        ("荷载位移曲线变平证明材料软化。","D07 P11"),
        ("两个截面上剪力流的单位为兆帕。","X10","材料力学","校对"),
        ("shear flow","X10","材料力学","检索"),
        ("土体液化","W28"),("力矩分配法","H05"),("低周疲劳","B03"),
        ("层间位移角","Y07 F06","工程抗震","生成"),
        ("波浪爬高","Q02","波浪与水工结构","校对"),
        ("受弯梁的首裂荷载","KC04 KB02 P10 F03","","生成"),
        ("弯矩影响线","X17 Y21"),("CDP","KC17 KC18"),
        ("阈值误判","T11 KD15 KD19"),("基坑开挖","B01"),
        ("频率变化","V27"),("黏结滑移","KB06 KC13"),
        ("单轴受压应力应变曲线","V29"),
        ("荷载与挠度关系","V30"),
        ("钢筋混凝土梁的开裂弯矩","U25 KB02"),
        ("F08,P20,D15","F08 P20 D15"),
        ("dynamic modulus","H02","道路工程力学","检索"),
        ("预设裂面初始软化面积占比与分母","D31 Z18"),
        ("割线估算与曲线插值的挠度是否超限","D32 V30"),
    ]
    for params in samples:
        expect(*params)
    for code,rule in book["辨析"].items():
        expect(rule["线索甲"][0]+"与"+rule["线索乙"][0], code)
    for r in book["联查"].values():
        expect(r["线索"][0], r["关联"][0])
    for text in ("记录最大开口位置", "挠度计的编号", "核对使用荷载"):
        if any(r["编号"] in {"D31","D32"} for r in search(book,text,"审查").get("辨析",[])):
            raise ValueError("单一概念引入无关推论 "+text)
    if "提示" not in search(book,"紫藤花期"):
        raise ValueError("无关问题被误命中")
    print("检索自测通过",len(DIRECTIONS),"个方向",len(book["学科"])+len(book["专题"]),"个主题",len(samples),"个场景",len(book["辨析"]),"组辨析",len(book["联查"]),"组联查")
if __name__=="__main__":
    check()
