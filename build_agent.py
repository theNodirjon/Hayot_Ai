"""
build_agent.py — boshqalar uchun tayyor HayotAgent.exe yasaydi (Python o'rnatish shart bo'lmaydi).

Windows kompyuterda, loyiha papkasida bir marta ishga tushiring:
    pip install pyinstaller pillow
    python build_agent.py            (standart: https://hayot-ai.uz)

Natija: downloads/HayotAgent.exe. Sayt "Qurilmalar" sahifasida shu faylni beradi.
Server manzili o'zgarsa, exe ni qayta yasang.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    server = sys.argv[1] if len(sys.argv) > 1 else "https://hayot-ai.uz"
    if not server.startswith(("http://", "https://")):
        print("Ishlatish: python build_agent.py [https://hayot-ai.uz]")
        return 1
    server = server.strip().rstrip("/")

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("Avval o'rnating:  pip install pyinstaller pillow")
        return 1

    build = ROOT / "build" / "agent"
    shutil.rmtree(build, ignore_errors=True)
    build.mkdir(parents=True)

    code = (ROOT / "agent.py").read_text(encoding="utf-8")
    code, n = re.subn(r'^DEFAULT_SERVER = .*$', f'DEFAULT_SERVER = "{server}"', code, count=1, flags=re.M)
    if n != 1:
        print("agent.py ichida DEFAULT_SERVER qatori topilmadi.")
        return 1
    src = build / "HayotAgent.py"
    src.write_text(code, encoding="utf-8")

    cmd = [sys.executable, "-m", "PyInstaller", "--onefile", "--noconsole", "--clean",
           "--name", "HayotAgent",
           "--icon", str(ROOT / "brain" / "icons" / "HayotAgent.ico"),
           "--distpath", str(ROOT / "downloads"),
           "--workpath", str(build / "work"),
           "--specpath", str(build)]
    try:
        import PIL  # noqa: F401
        cmd += ["--hidden-import", "PIL.ImageGrab"]
    except ImportError:
        print("Eslatma: pillow o'rnatilmagan, skrinshot ishlamaydi (pip install pillow).")
    cmd.append(str(src))

    print("Yasalmoqda, 1-2 daqiqa kuting...")
    r = subprocess.run(cmd)
    if r.returncode != 0:
        print("Xato bo'ldi, yuqoridagi xabarni o'qing.")
        return 1
    print(f"\nTayyor: {ROOT / 'downloads' / 'HayotAgent.exe'}\nServer manzili: {server}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
