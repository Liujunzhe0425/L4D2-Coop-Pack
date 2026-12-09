"""App 550 Workshop subscriptions and verified VPK downloads via the user's Steam client."""
import ctypes as C
import os
import time
from pathlib import Path


Ptr, Int, UInt, UInt64, Bool = C.c_void_p, C.c_int32, C.c_uint32, C.c_uint64, C.c_bool


class _Callback(C.Structure):
    _fields_ = [("user", Int), ("kind", Int), ("data", Ptr), ("size", Int)]


class _Completed(C.Structure):
    _fields_ = [("handle", UInt64), ("kind", Int), ("size", UInt)]


class _Subscription(C.Structure):
    _fields_ = [("result", Int), ("item", UInt64)]


class _PublishedFile(C.Structure):
    _fields_ = [("result", Int), ("item", UInt64), ("creator", UInt), ("consumer", UInt),
                ("title", C.c_char * 129), ("description", C.c_char * 8000), ("file", UInt64)]


class _Downloaded(C.Structure):
    _fields_ = [("result", Int), ("file", UInt64), ("app", UInt), ("size", Int)]


class SteamWorkshop:
    def __init__(self, steam_api_dll: Path, app_id=550):
        self.dll_path = Path(steam_api_dll).resolve(strict=True)
        if app_id != 550 or self.dll_path.name.lower() != "steam_api.dll":
            raise ValueError("未找到《求生之路 2》的 bin/steam_api.dll，请确认游戏文件完整。")
        self.app_id = app_id
        self.user_id = 0
        self._active = False
        self._env = {}
        self._files = {}

    def _bind(self, name, result, *arguments):
        function = getattr(self._lib, "SteamAPI_" + name)
        function.argtypes = arguments
        function.restype = result
        return function

    def __enter__(self):
        self._lib = C.CDLL(str(self.dll_path))
        bind = self._bind
        self._files.clear()
        for name in ("SteamAppId", "SteamGameId"):
            self._env[name] = os.environ.get(name)
            os.environ[name] = str(self.app_id)
        try:
            if not bind("Init", Bool)():
                raise RuntimeError("未能连接到 Steam 客户端。请先打开 Steam 并登录拥有《求生之路 2》的账号，再重新运行安装器。")
            self._active = True
            self.ugc = bind("SteamUGC_v016", Ptr)()
            self.storage = bind("SteamRemoteStorage_v016", Ptr)()
            user = bind("SteamUser_v021", Ptr)()
            utils = bind("SteamUtils_v010", Ptr)()
            if not all((self.ugc, self.storage, user, utils)):
                raise RuntimeError("游戏 Steam 接口不可用，请重启 Steam 客户端后重试。")
            if bind("ISteamUtils_GetAppID", UInt, Ptr)(utils) != self.app_id:
                raise RuntimeError("Steam 返回的游戏标识与《求生之路 2》不符，请确认游戏正常安装后重试。")
            self.user_id = bind("ISteamUser_GetSteamID", UInt64, Ptr)(user)
            if not self.user_id or not bind("ISteamUser_BLoggedOn", Bool, Ptr)(user):
                raise RuntimeError("Steam 当前处于离线状态。请让 Steam 联机登录后重新运行安装器。")
            self._pipe = bind("GetHSteamPipe", Int)()
            bind("ManualDispatch_Init", None)()
            self._frame = bind("ManualDispatch_RunFrame", None, Int)
            self._next = bind("ManualDispatch_GetNextCallback", Bool, Int, C.POINTER(_Callback))
            self._free = bind("ManualDispatch_FreeLastCallback", None, Int)
            self._result = bind("ManualDispatch_GetAPICallResult", Bool, Int, UInt64, Ptr, Int, Int, C.POINTER(Bool))
            self._count = bind("ISteamUGC_GetNumSubscribedItems", UInt, Ptr)
            self._list = bind("ISteamUGC_GetSubscribedItems", UInt, Ptr, C.POINTER(UInt64), UInt)
            self._state = bind("ISteamUGC_GetItemState", UInt, Ptr, UInt64)
            self._subscribe = bind("ISteamUGC_SubscribeItem", UInt64, Ptr, UInt64)
            self._unsubscribe = bind("ISteamUGC_UnsubscribeItem", UInt64, Ptr, UInt64)
            self._published = bind("ISteamRemoteStorage_GetPublishedFileDetails", UInt64, Ptr, UInt64, UInt)
            self._download = bind("ISteamRemoteStorage_UGCDownload", UInt64, Ptr, UInt64, UInt)
            self._read = bind("ISteamRemoteStorage_UGCRead", Int, Ptr, UInt64, Ptr, Int, UInt, Int)
            self._install_info = bind("ISteamUGC_GetItemInstallInfo", Bool, Ptr, UInt64, C.POINTER(UInt64),
                                      Ptr, UInt, C.POINTER(UInt))
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *ignored):
        try:
            if self._active:
                self._bind("Shutdown", None)()
        finally:
            self._active = False
            for name, previous in self._env.items():
                if previous is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = previous
            self._env.clear()

    def _wait(self, call, expected_kind, deadline):
        if not call:
            raise RuntimeError("Steam 未接受工坊请求，请检查 Steam 网络连接后重试。")
        callback = _Callback()
        while time.monotonic() < deadline:
            self._frame(self._pipe)
            while self._next(self._pipe, C.byref(callback)):
                try:
                    if callback.kind != 703 or callback.size < C.sizeof(_Completed):
                        continue
                    done = _Completed.from_buffer_copy(C.string_at(callback.data, C.sizeof(_Completed)))
                    if done.handle != call:
                        continue
                    if done.kind != expected_kind or not 4 <= done.size <= 65536:
                        raise RuntimeError("Steam 返回了异常的工坊回执，请稍后重试。")
                    buf, failed = C.create_string_buffer(done.size), Bool()
                    ok = self._result(self._pipe, call, buf, done.size, done.kind, C.byref(failed))
                    if not ok or failed.value:
                        raise RuntimeError("Steam 工坊请求失败，请检查 Steam 网络连接后重试。")
                    result_offset = 8 if expected_kind == 3401 else 0
                    result = Int.from_buffer(buf, result_offset).value
                    if result != 1:
                        raise RuntimeError(f"Steam 工坊操作失败（错误码 {result}），请检查 Steam 网络连接后重试。")
                    return buf.raw
                finally:
                    self._free(self._pipe)
            time.sleep(0.06)
        raise TimeoutError("等待 Steam 工坊响应超时，请检查 Steam 网络连接后重新运行安装器。")

    def subscribed(self) -> set[int]:
        for _ in range(5):
            count = self._count(self.ugc)
            if count > 1000000:
                raise RuntimeError("Steam 返回的订阅数量异常，请重启 Steam 后重试。")
            ids = (UInt64 * max(count, 1))()
            got = self._list(self.ugc, ids, len(ids))
            result = set(ids[:got])
            if self._count(self.ugc) == got == len(result):
                return result
        raise RuntimeError("Steam 订阅列表正在同步变动，请等待几秒后重试。")

    def cloud_names(self):
        count = self._bind("ISteamRemoteStorage_GetFileCount", Int, Ptr)(self.storage)
        entry = self._bind("ISteamRemoteStorage_GetFileNameAndSize", C.c_char_p, Ptr, Int, C.POINTER(Int))
        if not 0 <= count <= 100000:
            raise RuntimeError("无法取得 App 550 的 Steam 云文件目录。")
        names = []
        for index in range(count):
            size = Int()
            name = entry(self.storage, index, C.byref(size))
            if not name or size.value < 0:
                raise RuntimeError("Steam 云目录在读取期间发生变动，请重试。")
            names.append(name.decode("utf-8"))
        return names

    def cloud_read(self, name):
        key = name.encode("utf-8")
        size = self._bind("ISteamRemoteStorage_GetFileSize", Int, Ptr, C.c_char_p)(self.storage, key)
        if not 0 <= size <= 256 * 1024 * 1024:
            raise ValueError("无法备份 Steam 云文件：" + name)
        data = C.create_string_buffer(size)
        got = self._bind("ISteamRemoteStorage_FileRead", Int, Ptr, C.c_char_p, Ptr, Int)(self.storage, key, data, size)
        if got != size:
            raise IOError("Steam 云文件备份失败：" + name)
        return data.raw

    def cloud_remove(self, name):
        if not self._bind("ISteamRemoteStorage_FileDelete", Bool, Ptr, C.c_char_p)(self.storage, name.encode("utf-8")):
            raise IOError("Steam 云文件清除失败：" + name)

    def cloud_write(self, name, data):
        if not self._bind("ISteamRemoteStorage_FileWrite", Bool, Ptr, C.c_char_p, Ptr, Int)(
                self.storage, name.encode("utf-8"), data, len(data)):
            raise IOError("Steam 云文件还原失败：" + name)

    def item_state(self, item_id: int) -> int:
        return self._state(self.ugc, int(item_id))

    def titles(self, ids):
        ids = sorted(set(map(int, ids)))
        output = {str(item): None for item in ids}
        create = self._bind("ISteamUGC_CreateQueryUGCDetailsRequest", UInt64, Ptr, C.POINTER(UInt64), UInt)
        send = self._bind("ISteamUGC_SendQueryUGCRequest", UInt64, Ptr, UInt64)
        get = self._bind("ISteamUGC_GetQueryUGCResult", Bool, Ptr, UInt64, UInt, Ptr)
        release = self._bind("ISteamUGC_ReleaseQueryUGCRequest", Bool, Ptr, UInt64)
        for start in range(0, len(ids), 50):
            batch = ids[start:start + 50]
            q = create(self.ugc, (UInt64 * len(batch))(*batch), len(batch))
            if q == (1 << 64) - 1:
                raise RuntimeError("Steam 暂时无法查询工坊订阅标题，请稍后重试。")
            try:
                receipt = self._wait(send(self.ugc, q), 3401, time.monotonic() + 45)
                if int.from_bytes(receipt[:8], "little") != q:
                    raise RuntimeError("Steam 工坊标题回执不匹配，请稍后重试。")
                for index in range(min(len(batch), int.from_bytes(receipt[12:16], "little"))):
                    buf = C.create_string_buffer(65536)
                    if get(self.ugc, q, index, buf):
                        row = buf.raw
                        item = int.from_bytes(row[:8], "little")
                        if item in batch and int.from_bytes(row[8:12], "little") == 1:
                            output[str(item)] = row[24:153].split(b"\0", 1)[0].decode("utf-8", "replace")
            finally:
                release(self.ugc, q)
        return output

    def _details(self, item, deadline):
        if item not in self._files:
            raw = self._wait(self._published(self.storage, item, 0), 1318, deadline)
            details = _PublishedFile.from_buffer_copy(raw)
            if details.item != item or details.consumer != self.app_id:
                raise ValueError(f"工坊项目 {item} 不属于《求生之路 2》。")
            self._files[item] = details
        return self._files[item]

    def set_subscribed(self, item_id: int, enabled: bool, *, timeout=90) -> None:
        item = int(item_id)
        deadline = time.monotonic() + timeout
        if (item in self.subscribed()) == enabled:
            return
        if enabled:
            self._details(item, deadline)
        request = self._subscribe if enabled else self._unsubscribe
        receipt = _Subscription.from_buffer_copy(self._wait(request(self.ugc, item), 1313 if enabled else 1315, deadline))
        if receipt.item != item:
            raise RuntimeError(f"Steam 订阅回执与工坊项目 {item} 不匹配。")
        while time.monotonic() < deadline:
            if (item in self.subscribed()) == enabled:
                return
            self._frame(self._pipe)
            time.sleep(0.2)
        raise TimeoutError(f"Steam 尚未确认工坊项目 {item} 的订阅变更，请检查 Steam 网络连接后重试。")
