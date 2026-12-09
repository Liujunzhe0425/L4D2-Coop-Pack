"""Use the App 550 API only in a short-lived process, outside the installation transaction."""
from contextlib import contextmanager
from multiprocessing.connection import Pipe, PipeConnection
import os
from pathlib import Path
import subprocess
import sys
import time


OPERATIONS = frozenset({"subscribed", "set_subscribed", "cloud_names", "cloud_read", "cloud_remove", "cloud_write"})


class Client:
    def __init__(self, pipe):
        self.pipe = pipe
        self.user_id = self.receive(75)

    def receive(self, timeout):
        if not self.pipe.poll(timeout):
            raise TimeoutError("等待 Steam 接口进程响应超时。")
        try:
            success, value = self.pipe.recv()
        except (EOFError, BrokenPipeError) as exc:
            raise RuntimeError("Steam 接口进程意外退出。") from exc
        if not success:
            raise RuntimeError(value)
        return value

    def __getattr__(self, name):
        if name not in OPERATIONS:
            raise AttributeError(name)
        def request(*args):
            self.pipe.send((name, args))
            return self.receive(150)
        return request


def serve(pipe, dll, make_api):
    """One account and API initialization per session. EOF also closes the SDK on parent exit."""
    with pipe:
        try:
            end = time.monotonic() + 65
            while True:
                api = make_api(dll)
                try:
                    api.__enter__()
                    break
                except RuntimeError:
                    if time.monotonic() >= end:
                        raise
                    time.sleep(1)
            try:
                pipe.send((True, api.user_id))
                while True:
                    message = pipe.recv()
                    if message is None:
                        break
                    name, args = message
                    if name not in OPERATIONS:
                        raise ValueError("未知的 Steam 接口操作。")
                    try:
                        value = getattr(api, name)(*args)
                    except (OSError, RuntimeError, ValueError) as exc:
                        pipe.send((False, str(exc)))
                    else:
                        pipe.send((True, value))
            finally:
                api.__exit__(None, None, None)
        except (EOFError, BrokenPipeError):
            return
        except Exception as exc:
            try:
                pipe.send((False, str(exc)))
            except (EOFError, BrokenPipeError):
                pass
            raise


@contextmanager
def session(dll):
    # An explicit handle list keeps the IPC channel separate from Steam's native stdout.
    # Executing the worker file directly also avoids rerunning run.py and hashing the package.
    parent, child = Pipe(duplex=True)
    with parent:
        with child:
            handle = child.fileno()
            start = subprocess.STARTUPINFO()
            start.lpAttributeList = {"handle_list": [handle]}
            os.set_handle_inheritable(handle, True)
            try:
                process = subprocess.Popen(
                    [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                     str(handle), str(dll)], startupinfo=start, close_fds=True,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            finally:
                os.set_handle_inheritable(handle, False)
        try:
            yield Client(parent)
        finally:
            try:
                parent.send(None)
            except (OSError, EOFError):
                pass
            parent.close()
            try:
                code = process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise RuntimeError("Steam 接口子进程未能正常退出，已停止本次操作。")
        if code:
            raise RuntimeError(f"Steam 接口子进程异常退出，退出码 {code}。")


if __name__ == "__main__":
    # The official embedded Python's isolated mode never adds the script directory to sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from steam_workshop import SteamWorkshop

    serve(PipeConnection(int(sys.argv[1])), Path(sys.argv[2]), SteamWorkshop)
