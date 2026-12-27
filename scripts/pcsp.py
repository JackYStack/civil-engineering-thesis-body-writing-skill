"""夹心墙板科研计算。传入 --project 根目录后才读取项目归档。"""
import argparse
from pathlib import Path
import runpy
import sys

TOOLS = {
    "evidence": "双通道首达、核稿与正文依据",
    "research": "竞争解释、约束、共同区、实物判据与补证",
    "inclined": "镜像斜杆对照与干预界限",
    "curve": "新曲线的首达插值与已观测最高荷载",
    "protocol": "观测方案、可见性和资源冲突",
    "ledger": "迟到证据与成果引用",
    "opening": "归档入口及保护层历程",
    "claims": "第五章挠度取法和单项判定",
    "check": "第五章候选预算与查验",
    "handoff": "接手续查与历史回执",
    "transfer": "封存材料与复用依据",
    "capability": "反例、覆盖损失和方法限缩",
    "proof": "归档图幅校样",
    "reproduce": "项目回放及原有证据位置核对",
    "check_writing": "核对计算与正文、英文和图注的引用",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog="\n".join(f"{k:15} {v}" for k, v in TOOLS.items()))
    parser.add_argument("--project", type=Path, help="已有课题根目录，放在子命令之前")
    parser.add_argument("--methods", type=Path, help="项目方法记录，默认读取 .research-agent/methods.json")
    parser.add_argument("command", choices=TOOLS)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    a = parser.parse_args()
    folder = Path(__file__).resolve().parent / "pcsp_research"
    sys.path.insert(0, str(folder))
    import pcsp_paths
    pcsp_paths.methods = a.methods
    if a.project:
        root = a.project.resolve()
        if not (root / "03_研究记录").is_dir():
            parser.error("未找到指定项目的 03_研究记录，请核对 --project 根目录")
        pcsp_paths.project = root
    entry = folder / (("response" if a.command == "curve" else a.command) + ".py")
    sys.argv = [str(entry), *a.args]
    try:
        runpy.run_path(str(entry), run_name="__main__")
    except (OSError, ImportError, KeyError, ValueError, TypeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
