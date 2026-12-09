"""Find an installed Windows copy of App 550 and edit only its configured launch options."""
from dataclasses import dataclass
from pathlib import Path
import os
import re
import stat
import time
import uuid
import winreg

TOKEN = re.compile(r'\s+|//[^\r\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+')
RETRY_DELAYS = (0.04, 0.08, 0.16, 0.32, 0.64, 1.0, None)
ACCESS_WINERRORS = (5, 32, 33)


@dataclass
class Entry:
    key: str
    value: object
    start: int
    end: int
    close: int


def unquote(token):
    if token.startswith('"'):
        return re.sub(r'\\(["\\])', r'\1', token[1:-1])
    return token


def quote(value):
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def parse(text):
    tokens = iter(t for t in TOKEN.finditer(text.lstrip('\ufeff')) if not t[0].isspace() and not t[0].startswith('//'))
    def entries(nested=False):
        seq = []
        for key in tokens:
            if key[0] == '}':
                if not nested:
                    raise ValueError('Invalid VDF end')
                return seq, key.start()
            value = next(tokens, None)
            if value is None or value[0] == '}':
                raise ValueError('Invalid VDF value')
            if value[0] == '{':
                children, close = entries(True)
                seq.append(Entry(unquote(key[0]), children, value.start(), close + 1, close))
            else:
                seq.append(Entry(unquote(key[0]), unquote(value[0]), value.start(), value.end(), -1))
        if nested:
            raise ValueError('Incomplete VDF')
        return seq, -1
    return entries()[0]


def at(entries, *path):
    result = None
    for name in path:
        matches = [x for x in entries if x.key.casefold() == name.casefold()]
        if len(matches) != 1:
            raise ValueError('Expected one Steam setting: ' + '/'.join(path))
        result = matches[0]
        entries = result.value
    return result


def read_vdf(path):
    return parse(path.read_text('utf-8-sig'))


def steam_root():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
        root = Path(winreg.QueryValueEx(key, 'SteamPath')[0]).resolve()
    if not (root / 'steam.exe').is_file():
        raise ValueError('当前用户未安装 Steam。')
    return root


def find_game(root, explicit=None):
    folders = at(read_vdf(root/'steamapps/libraryfolders.vdf'), 'libraryfolders').value
    libraries = [root]
    for entry in folders:
        if entry.key.isdecimal():
            libraries.append(Path(at(entry.value,'path').value if isinstance(entry.value,list) else entry.value))
    games = []
    for library in libraries:
        manifest = library/'steamapps/appmanifest_550.acf'
        if not manifest.is_file():
            continue
        state = at(read_vdf(manifest),'AppState').value
        folder = at(state,'installdir').value
        if at(state,'appid').value != '550' or Path(folder).name != folder:
            raise ValueError('Steam App 550 清单无效。')
        game = (manifest.parent/'common'/folder/'left4dead2').resolve()
        if game.is_dir() and scoped(game, library.resolve()/'steamapps'/'common') == game:
            games.append(game)
    games = sorted(set(games))
    if explicit:
        game=Path(explicit).resolve()
        if game not in games:
            raise ValueError('选择的路径未通过 Steam App 550 库清单校验。')
        return game
    if len(games) != 1:
        raise ValueError('Steam 库中发现的有效安装数为 '+str(len(games))+'，请选择已安装的 App 550。')
    return games[0]


def scoped(path, parent):
    # Windows can virtualize LocalAppData for a packaged caller. Compare both
    # lexical paths before resolving, then compare both physical paths.
    physical_parent = parent.resolve(strict=True)
    if not path.is_relative_to(parent) or not path.resolve().is_relative_to(physical_parent):
        raise ValueError('路径超出游戏或备份目录。')
    for part in (path, *path.parents):
        if part == parent:
            break
        if part.exists() and part.stat(follow_symlinks=False).st_file_attributes & 0x400:
            raise ValueError('请先移走安装范围内的符号链接或目录联接。')
    return path


def _access_error(action, path, exc):
    return PermissionError(
        f'无法{action}文件或目录（拒绝访问或被其他程序占用）：{path}（原始错误：{exc}）。'
        '请先关闭游戏、Steam 及杀毒软件拦截，或检查目录写入权限后重试。'
    )


def clear_readonly(path):
    path = Path(path)
    try:
        meta = path.lstat()
    except FileNotFoundError:
        return
    if meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('安装路径中存在符号链接或目录联接，请先处理后再试：' + str(path))
    if meta.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
        try:
            os.chmod(path, stat.S_IWRITE)
        except OSError:
            pass


def remove_file(path, *, missing_ok=False):
    path = Path(path)
    for delay in RETRY_DELAYS:
        try:
            clear_readonly(path)
            path.unlink(missing_ok=missing_ok)
            return
        except FileNotFoundError:
            if missing_ok:
                return
            raise
        except OSError as exc:
            if getattr(exc, 'winerror', None) not in ACCESS_WINERRORS:
                raise
            if delay is None:
                raise _access_error('删除', path, exc) from exc
            time.sleep(delay)


def remove_dir(path, *, missing_ok=False):
    path = Path(path)
    for delay in RETRY_DELAYS:
        try:
            clear_readonly(path)
            path.rmdir()
            return
        except FileNotFoundError:
            if missing_ok:
                return
            raise
        except OSError as exc:
            if getattr(exc, 'winerror', None) not in ACCESS_WINERRORS:
                raise
            if delay is None:
                raise _access_error('移除目录', path, exc) from exc
            time.sleep(delay)


def remove_tree(path, *, missing_ok=False):
    path = Path(path)
    if not os.path.lexists(path):
        if missing_ok:
            return
        raise FileNotFoundError(str(path))
    meta = path.lstat()
    if meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('安装路径中存在符号链接或目录联接，请先处理后再试：' + str(path))
    if not stat.S_ISDIR(meta.st_mode):
        remove_file(path, missing_ok=missing_ok)
        return
    dirs = []
    files = []
    stack = [path]
    while stack:
        current = stack.pop()
        dirs.append(current)
        for item in current.iterdir():
            item_meta = item.lstat()
            if item_meta.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('安装路径中存在符号链接或目录联接，请先处理后再试：' + str(item))
            if stat.S_ISDIR(item_meta.st_mode):
                stack.append(item)
            else:
                files.append(item)
    for file_path in files:
        remove_file(file_path, missing_ok=missing_ok)
    for dir_path in reversed(dirs):
        remove_dir(dir_path, missing_ok=missing_ok)


def replace_ready(source, target, guard=None):
    # Windows readers (including PowerShell Get-Content) can briefly deny FILE_SHARE_DELETE,
    # and os.replace raises WinError 5 if an existing target has FILE_ATTRIBUTE_READONLY.
    # Retry only transient sharing/access failures. Keep the verified source intact while waiting.
    for delay in RETRY_DELAYS:
        try:
            if guard is not None:
                guard()
            clear_readonly(source)
            clear_readonly(target)
            os.replace(source, target)
            return
        except OSError as exc:
            if getattr(exc, 'winerror', None) not in ACCESS_WINERRORS:
                raise
            if delay is None:
                raise _access_error('替换', target, exc) from exc
            time.sleep(delay)


def create_temp(parent, prefix='.coop-tmp-', suffix=''):
    # Avoid CPython tempfile's TMP_MAX retry loop when NTFS ACLs deny write on Windows.
    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, 'O_BINARY', 0)
    for _ in range(16):
        candidate = parent / f'{prefix}{uuid.uuid4().hex}{suffix}'
        try:
            fd = os.open(candidate, flags, 0o600)
            return candidate, fd
        except FileExistsError:
            continue
    raise FileExistsError('无法创建临时文件：' + str(parent))


def atomic(path, data, guard=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    name, fd = create_temp(path.parent)
    try:
        with os.fdopen(fd, 'wb') as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        replace_ready(name,path,guard)
    finally:
        remove_file(name, missing_ok=True)


def options(path, replace=None, remove=False):
    raw=path.read_bytes()
    text=raw.decode('utf-8-sig')
    root=parse(text)
    apps=at(root,'UserLocalConfigStore','Software','Valve','Steam','apps')
    found=[e for e in apps.value if e.key=='550']
    if len(found)>1:
        raise ValueError('Duplicate App 550 setting.')
    nodes=[e for e in found[0].value if e.key.lower()=='launchoptions'] if found else []
    if len(nodes)>1:
        raise ValueError('Duplicate App 550 launch options.')
    before=nodes[0].value if nodes else None
    if replace is None and not remove:
        return before
    if remove and not nodes:
        return before
    newline='\r\n' if '\r\n' in text else '\n'
    if nodes and remove:
        node=nodes[0]
        key=re.search(r'"LaunchOptions"\s*$',text[:node.start],re.I)
        if not key: raise ValueError('Cannot identify LaunchOptions key.')
        result=text[:key.start()]+text[node.end:]
    elif nodes:
        result=text[:nodes[0].start]+quote(replace)+text[nodes[0].end:]
    elif found:
        pos=found[0].close
        result=text[:pos]+newline+'\t\t\t\t\t\t"LaunchOptions"\t\t'+quote(replace)+newline+text[pos:]
    else:
        pos=apps.close
        result=text[:pos]+newline+'\t\t\t\t"550" { "LaunchOptions" '+quote(replace)+' }'+newline+text[pos:]
    def check_original():
        if path.read_bytes()!=raw:
            raise RuntimeError('Steam 配置已改变，请重试。')
    atomic(path,(b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b'')+result.encode('utf-8'),check_original)
    if options(path)!=(None if remove else replace):
        raise ValueError('App 550 launch settings did not persist.')
    return before
