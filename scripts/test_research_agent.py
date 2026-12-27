"""Research Agent 跨进程复验。在临时目录构造材料，不访问课题归档。"""
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import research_agent as agent


def rule(key, source, low, high):
    return dict(指标=key, 预测={"支座沉降": low, "局部变形": high}, 单位="mm", 窗口=[0,10],
                等级="合成", 资料=source)


class Study(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = dict(任务="梁1", 原问="位移更符合哪种解释", 目标="区分解释",
                         对象="梁甲", 工况="加载一", 判据=[
                            rule("跨中","mid.json",[1,4],[2,5]),
                            rule("支座","base.json",[2,3],[0,0.1])])
        self.pair = dict(任务="组2", 原问="哪列先达限", 目标="首达顺序", 编号="L", 原预测="B",
                         资料="pair.json", 成果={
                          "正文":{"引用":["B首达"], "文件":"结果.md","短引":["读数"]},
                          "摘要":{"引用":["首达差"]}, "图注":{"引用":["记录顺序"]},
                          "表":{"引用":["A首达"], "文件":"表.csv"}})
        self.write("pair.json", [dict(id="L", context="合成，两点同步", axis="时间/s",
                                    unit="μm",limit=2,frames=[[0,0,0],[1,2,1],[2,3,4]])])
        (self.root / "表.csv").write_text("A,1", encoding="utf-8")
        (self.root / "结果.md").write_text("读数 2", encoding="utf-8")
        self.write("plan.json", self.pair)
        self.observation(0,[2.1,2.6])

    def write(self,path,value):
        (self.root/path).write_text(json.dumps(value,ensure_ascii=False),encoding="utf-8")

    def observation(self,n,bounds,case="加载一"):
        r = self.plan["判据"][n]
        self.write(r["资料"],dict(对象="梁甲",工况=case,指标=r["指标"],单位="mm",窗口=[0,10],
                                  等级="合成",来源="合成通道"+str(n),区间=bounds))

    def call(self,*args,ok=True):
        proc = subprocess.run([sys.executable,"-B","-X","utf8",agent.__file__,
                               "--project", self.root,*args],cwd=self.root,
                              capture_output=True,encoding="utf-8")
        self.assertEqual(proc.returncode==0,ok,proc.stderr or proc.stdout[:250])
        if ok:
            return json.loads(proc.stdout)
        return proc.stderr

    def change(self,name,ok=True,**kwargs):
        self.write("change.json",kwargs)
        return self.call("resume",name,"--change","change.json",ok=ok)

    def test_supplement_revisit_and_joint_failure(self):
        self.write("beam.json",self.plan)
        early=self.call("run","beam.json")
        self.assertFalse(early["研究目标达到"])
        self.assertEqual(len(early["判断"]),2)
        self.assertIn("支座",early["取证经过"][0]["任务"])
        self.observation(1,[0,0.09],"加载二")
        other=self.call("resume","梁1")
        self.assertEqual(len(other["判断"]),2)
        self.assertIn("工况",str(other["待补证"]))
        self.observation(1,[0,0.09])
        late=self.call("resume","梁1")
        self.assertEqual(late["判断"],["局部变形"])
        self.assertTrue(late["研究目标达到"])
        self.observation(0,[0,0.2])
        refuted=self.call("resume","梁1")
        self.assertFalse(refuted["判断"])
        self.assertIn("共同前提",str(refuted["待补证"]))
        folder=self.root/".research-agent/cases/梁1"
        self.assertEqual(agent.latest(folder)["轮次"],4)
        self.assertEqual(len(json.loads((folder/"00000001.json").read_bytes())["核读"]["判断"]),2)

    def test_ambiguous_reading_triggers_another_existing_source(self):
        # 预测区间虽分离，第一项读数的不确定度仍可覆盖两种解释。
        mid=self.plan["判据"][0]
        mid.update(预测={"支座沉降":[1,2.2],"局部变形":[2.5,3]},代价=0)
        self.observation(1,[0.02,0.07])
        self.write("beam.json",self.plan)
        result=self.call("run","beam.json")
        first,second=result["取证经过"]
        self.assertEqual(first["任务"],"核查跨中")
        self.assertEqual(first["核后"],["支座沉降","局部变形"])
        self.assertEqual(second["任务"],"核查支座")
        self.assertEqual(second["核后"],["局部变形"])
        self.assertTrue(result["研究目标达到"])
        self.call("method","--method","interval@1","stop","--part","知识","--case","梁1","--reason","假设失效")
        again=self.call("resume","梁1")
        self.assertEqual(set(again["可核读数"]),{"跨中","支座"})
        self.assertFalse(again["研究目标达到"])

    def test_external_interval_and_omissions(self):
        self.plan["应查成果"]={"结论":["相容解释"]}
        self.write("beam.json",self.plan)
        first=self.call("run","beam.json")
        self.assertIn("结论",first["成果待复核"])
        self.observation(1,[2,2.2])
        (self.root/"out.md").write_text("检查合成读数",encoding="utf-8")
        second=self.change("梁1",成果={"结论":dict(引用=["相容解释"], 文件="out.md")},更新=["结论"])
        self.assertEqual(second["判断"],["支座沉降"])
        self.assertFalse(second["成果待复核"])
        self.call("method","--method","interval@1","stop","--part","工具","--reason","核查标距")
        self.assertFalse(self.call("resume","梁1")["研究目标达到"])

    def test_withdraw_across_sessions_and_recover(self):
        first=self.call("run","plan.json")
        self.assertEqual(first["记录预测复核"],"反驳")
        self.assertEqual(first["判断"],"A")
        self.assertEqual(len(first["取证经过"]),4)
        self.change("组2",撤回=["B首达"])
        cut=self.call("resume","组2")
        self.assertEqual(cut["登记值可沿用"],{"表":["A首达"]})
        self.assertNotIn("首达差",cut["可核读数"])
        self.assertFalse(cut["研究目标达到"])
        self.change("组2",恢复={"B首达":{"原件":"表.csv","依据":"错来源"}},ok=False)
        recovered=self.change("组2",恢复={"B首达":{"原件":"pair.json","依据":"按帧逐列核对"}})
        self.assertEqual(len(recovered["登记值可沿用"]),4)
        self.assertEqual(recovered["轮次"],4)
        (self.root/"结果.md").write_text("删除短引",encoding="utf-8")
        self.assertIn("短引",self.call("resume","组2")["成果待复核"]["正文"])

    def test_stop_and_inherit(self):
        self.call("run","plan.json")
        stopped=self.call("method","stop","--part","工具","--reason","新证据质疑时序","--case","组2")
        self.assertEqual(stopped["问题出处"]["原判"],"A")
        self.pair["任务"]="新任务"
        self.write("new.json",self.pair)
        for packet in (self.call("resume","组2"),self.call("run","new.json")):
            self.assertFalse(packet["研究目标达到"])
            self.assertEqual(set(packet["可核读数"]),{"A末值","B末值"})
            self.assertIn("停用",str(packet["待补证"]))
        self.call("run","new.json",ok=False)

    def test_changed_claims_require_revised_products(self):
        self.call("run","plan.json")
        evidence=json.loads((self.root/"pair.json").read_bytes())
        evidence[0]["frames"]=[[0,0,0],[1,1,2],[2,4,3]]
        self.write("pair.json",evidence)
        packet=self.call("resume","组2")
        self.assertEqual(packet["判断"],"B")
        self.assertFalse(packet["登记值可沿用"])
        self.change("组2",更新=["正文"],ok=False)
        (self.root/"结果.md").write_text("读数 1",encoding="utf-8")
        update=self.change("组2",更新=["正文"])
        self.assertEqual(update["登记值可沿用"],{"正文":["B首达"]})
        self.assertIn("摘要",update["成果待复核"])

    def test_same_source_across_tasks(self):
        self.call("run","plan.json")
        self.pair["任务"]="另稿"
        self.write("other.json",self.pair)
        self.call("run","other.json")
        self.change("组2",撤回=["B首达"])
        other=self.call("resume","另稿")
        self.assertEqual(other["同源撤回"],{"B首达":["组2"]})
        self.assertEqual(other["登记值可沿用"],{"表":["A首达"]})
        self.assertTrue(all("首达差" in row["失效主张"] for row in self.call("audit")))
        self.change("组2",恢复={"B首达":{"原件":"pair.json","依据":"重读原件"}})
        again=self.call("resume","另稿")
        self.assertTrue(again["研究目标达到"])
        self.assertEqual(again["轮次"],3)

    def test_scope_and_author_decision(self):
        self.pair["目标"]="实物起裂"
        self.write("plan.json",self.pair)
        first=self.call("run","plan.json")
        self.assertFalse(first["研究目标达到"])
        self.assertIn("实物",first["判断"])
        packet=self.change("组2",决定={"B首达":"暂缓"})
        self.assertIn("研究者",packet["成果待复核"]["图注"])
        self.assertNotIn("表",packet["成果待复核"])
        self.change("组2",原问="偷换问题",ok=False)
        self.call("resume","../其他",ok=False)


if __name__ == "__main__":
    unittest.main()
