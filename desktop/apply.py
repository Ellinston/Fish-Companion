"""Apply Fish Companion to a clean, pinned upstream checkout. Never touches a live profile."""
import argparse
from pathlib import Path
import shutil
import subprocess

PIN = "5d56d291bab02f1400098b1765a34f3568a91739"
HERE = Path(__file__).resolve().parent
FILES = (
    "pet/chat/fish_dictation.py",
    "pet/chat/fish_voice_chat.py",
    "pet/fish_mic.py",
    "pet/fish_speech.py",
    "pet/fish_tone.py",
    "pet/tts/fish_cloud.py",
    "tests/test_fish_mic.py",
    "tests/test_fish_voice.py",
    "tests/test_fish_tone.py",
    "tests/test_fish_voice_chat.py",
)


def apply(root: Path):
    root = root.resolve(strict=True)

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=root, encoding="utf-8", errors="replace"
        ).strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise SystemExit("请选择桌宠源码仓库根目录。")
    if git("rev-parse", "HEAD") != PIN:
        raise SystemExit("仅支持 dsh-pet-indesktop v4.3.4，请核对源码版本。")
    if git("status", "--porcelain"):
        raise SystemExit("请使用干净的工作副本，已有改动会保留。")
    for name in FILES:
        dst = root / name
        if dst.exists() or dst.is_symlink() or dst.resolve() != dst:
            raise SystemExit(f"目标路径已存在或已重定向，停止写入 {name}")
        if not (HERE / "extension" / name).is_file():
            raise SystemExit(f"缺少扩展文件 {name}")

    patch = str(HERE / "integration.patch")
    git("apply", "--check", "--whitespace=error", patch)
    git("apply", "--whitespace=error", patch)
    for name in FILES:
        with (HERE / "extension" / name).open("rb") as src, (root / name).open("xb") as dst:
            shutil.copyfileobj(src, dst)
    git("diff", "--check")
    print("已接入桌宠源码。运行 python -m pytest -q tests/test_fish_voice.py tests/test_fish_voice_chat.py tests/test_fish_mic.py tests/test_fish_tone.py 进行离线验证。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="dsh-pet-indesktop v4.3.4 源码目录")
    apply(parser.parse_args().checkout)
