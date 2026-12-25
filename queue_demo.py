"""复用试养脚本的评阅队列，输入全部来自随附的虚构任务。"""
import json
from pathlib import Path

root = Path(__file__).resolve().parent / "examples"
state = {"candidates": {p.stem: {} for p in sorted((root / "待测").glob("*.json"))}}
queue = {"待看": [], "待测": [], "待评阅": [], "已评阅": [], "暂停": []}
for key, candidate in state["candidates"].items():
    review = root / ("评阅-" + key + ".md")
    task = root / "待测" / (key + ".json")
    if review.is_file():
        queue["已评阅"].append({"source":key,"record":review.name})
        candidate["result"] = "已评阅，见 " + review.name
    elif task.is_file():
        import hashlib
        journal = root / ("对照-" + hashlib.sha256(task.read_bytes()).hexdigest()[:16] + ".json")
        trial = json.loads(journal.read_text(encoding="utf8")) if journal.exists() else {}
        phase = "暂停" if trial.get("paused") else "待评阅" if len(trial.get("answers", []))==4 else "待测"
        queue[phase].append({"source":key,"record":journal.name if trial else task.name})
    elif (root / (key + ".jpg")).is_file():
        queue["待看"].append({"source":key,"frames":key+".jpg"})

for label, items in queue.items():
    for item in items:
        print(item["source"], label)
