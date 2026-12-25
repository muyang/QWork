"""Launch only the signed-in owner's bound, interactive Claude Code via macOS Terminal.

No web PTY, SSH password, OAuth exchange, prompt or terminal output crosses QWork.
"""
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

if __package__:
    from .common import Problem
    from .studio import models
else:
    from common import Problem
    from studio import models

# Use the remote account's interactive login PATH (including nvm) and the
# standard native install location. Never interpolate browser or profile data.
_RUN = '''if command -v claude >/dev/null 2>&1; then exec claude; fi
if test -x "$HOME/.local/bin/claude"; then exec "$HOME/.local/bin/claude"; fi
echo "未找到 Claude Code。请在远端安装或检查登录环境的 PATH。" >&2
exit 127'''
_REMOTE = 'exec "$SHELL" -ilc ' + shlex.quote(_RUN)
_lock = threading.Lock()
_last_open = 0.0


def command():
    if not models.describe("claude")["configured"]:
        raise Problem(400, "请先绑定有效的 SSH 主机和用户名")
    return ["/usr/bin/ssh", "-tt", *models.ssh_options(), _REMOTE]


def launch():
    if sys.platform != "darwin":
        raise Problem(400, "此入口仅支持在运行 QWork 的 Mac 上打开终端")
    argv = command()
    global _last_open
    with _lock:
        if time.monotonic() - _last_open < 3:
            raise Problem(429, "正在打开终端，请稍候")
        _last_open = time.monotonic()
    # Use Launch Services, without Apple Events permissions. A private, single-use
    # launcher is removed before connecting. Its only input is validated SSH argv.
    script = "#!/bin/sh\n/bin/rm -f -- \"$0\"\nexec " + shlex.join(argv) + "\n"
    with tempfile.NamedTemporaryFile(prefix="QWork-Claude-",suffix=".command",delete=False) as fp:
        path = Path(fp.name)
        fp.write(script.encode("utf-8"))
    try:
        path.chmod(0o700)
        subprocess.run(["/usr/bin/open", "-a", "Terminal", str(path)], check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=8)
    except (OSError, subprocess.SubprocessError):
        path.unlink(missing_ok=True)
        raise Problem(503, "无法打开终端，请在本机检查 Terminal.app 和桌面登录状态")
    # Clean up even if Terminal was opened but the user declined execution.
    timer = threading.Timer(90, lambda: path.unlink(missing_ok=True))
    timer.daemon = True
    timer.start()
    return {"opened": True}
