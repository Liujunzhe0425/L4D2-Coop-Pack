"""Start both deployment routes with the same documented transaction."""
from pathlib import Path
import hashlib
import subprocess
import sys

tools = Path(__file__).resolve().parent
root = tools.parent
sys.path.insert(0, str(tools))
for line in (root / "SHA256SUMS.txt").read_text("utf-8").splitlines():
    expected, name = line.split("  ", 1)
    file = (root / name).resolve()
    if not file.is_relative_to(root) or hashlib.sha256(file.read_bytes()).hexdigest() != expected:
        sys.exit("配置包文件校验失败（可能损坏或未解压到空目录）：" + name)
if "--check-package" in sys.argv[1:]:
    print("发布件文件校验通过。")
    sys.exit(0)

from transaction import main

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"{exc}\n提示：解决上述问题后，重新选择相同菜单项重试。")
