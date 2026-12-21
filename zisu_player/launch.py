"""더블클릭 실행용: 필요한 부품을 확인하고 화면을 띄운다."""
import importlib.util
import subprocess
import sys
from pathlib import Path


def main():
    if importlib.util.find_spec("PySide6") is None:
        print("처음 한 번만 필요한 화면 부품을 설치합니다. 몇 분 걸릴 수 있어요.")
        if subprocess.call([sys.executable, "-m", "pip", "install", "PySide6-Essentials"]):
            print("설치하지 못했어요. 인터넷 연결을 확인하고 다시 실행해 주세요.")
            return 1
    windowless = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(windowless if windowless.exists() else sys.executable), "-m", "zisu_player"],
                     cwd=Path(__file__).resolve().parent.parent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
