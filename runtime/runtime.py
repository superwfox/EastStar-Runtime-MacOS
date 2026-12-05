import ctypes
import fcntl
import getpass
import hashlib
from http.client import HTTPException
import json
from lzma import LZMAError
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

from terminal import attach_console


RUNTIME = Path(__file__).resolve().parent
SLIM = RUNTIME.parent / "EastStar-Dedicated-Slim"
INSTALL_ID = hashlib.sha256(os.fsencode(SLIM)).hexdigest()[:10]
STATE = Path.home() / "Library/Caches/EastStar" / ("native-" + INSTALL_ID)
LOCK = STATE / "console.lock"
STOP = STATE / "stop"
EVENTS = STATE / "wheel"
WINE_RELEASE = "wine-11.21-r1"
WINE_URL = ("https://github.com/superwfox/EastStar-Runtime-MacOS/releases/download/"
            f"{WINE_RELEASE}/eaststar-wine-11.21-macos-pruned.tar.xz")
WINE_SHA256 = "bdbe3ed6078f7c5b0868d28ce884d65b05951bfefa2ebbfaf30b2e632c926134"
WINE_APP = RUNTIME / "Wine Devel.app"
WINE_ROOT = WINE_APP / "Contents/Resources/wine"
WINE = WINE_ROOT / "bin/wine"
WINESERVER = WINE_ROOT / "bin/wineserver"
VERSION_FILE = ".eaststar-release"
REQUIRED_FILES = (
    "NorthstarLauncher.exe", "r2ds.exe", "server.dll", "R2Northstar/Northstar.dll",
    "bin/x64_retail/tier0.dll", "bin/x64_retail/launcher.dll",
    "bin/x64_dedi/d3d11.dll", "bin/x64_dedi/GFSDK_SSAO.win64.dll",
    "bin/x64_dedi/GFSDK_TXAA.win64.dll", "r2/GameInfo.txt", "r2/paks/Win64/patch_master.rpak",
    "ns_startup_args_dedi.txt",
)


class LaunchError(Exception):
    pass


def announce(message):
    print(message, flush=True)


def validate_slim():
    if not SLIM.is_dir():
        raise LaunchError("请把 EastStar-Dedicated-Slim 整个文件夹放到 Start.command 旁边。")
    missing = [name for name in REQUIRED_FILES if not (SLIM / name).is_file()]
    missing += [name for name in ("vpk", "R2Northstar/mods") if not (SLIM / name).is_dir()]
    if missing:
        raise LaunchError("Slim 缺少以下文件或目录：" + ", ".join(missing))


def load_tokens(path):
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8-sig") as file:
            records = json.load(file)
            os.fchmod(file.fileno(), stat.S_IRUSR | stat.S_IWUSR)
        if isinstance(records, dict):
            records = [records]
        if not isinstance(records, list):
            raise ValueError
        ids, ports = set(), set()
        for entry in records:
            server_id, key, port_value = entry["id"], entry["key"], entry["port"]
            if not re.fullmatch(r"[0-9a-f]{32}", server_id) or not re.fullmatch(r"[0-9a-f]{64}", key):
                raise ValueError
            if not re.fullmatch(r"[0-9]{1,5}", str(port_value)) or not 1 <= int(port_value) <= 65535:
                raise ValueError
            port = int(port_value)
            if server_id in ids or port in ports:
                raise ValueError
            ids.add(server_id)
            ports.add(port)
            entry["port"] = port
        return records
    except (KeyError, TypeError, ValueError):
        raise LaunchError("token.json 内容无效。请核对开服码格式及重复的 ID 或端口。") from None


def udp_available(port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        try:
            udp.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def select_token():
    path = SLIM / "token.json"
    records = load_tokens(path)
    for entry in records:
        if udp_available(entry["port"]):
            return entry
    if not sys.stdin.isatty():
        raise LaunchError("没有可用开服码。请在 Terminal 中打开 Start.command 输入开服码。")
    if records:
        announce("已保存开服码的 UDP 端口均不可用。")
    code = getpass.getpass("请输入开服码（ID:端口:Key），回车取消：").strip()
    if not code:
        return None
    match = re.fullmatch(r"([0-9a-f]{32}):([0-9]{1,5}):([0-9a-f]{64})", code)
    if not match or not 1 <= int(match[2]) <= 65535:
        raise LaunchError("开服码格式无效。")
    entry = {"id": match[1], "port": int(match[2]), "key": match[3]}
    if any(entry["id"] == other["id"] or entry["port"] == other["port"] for other in records):
        raise LaunchError("该开服码的 ID 或端口已保存。")
    if not udp_available(entry["port"]):
        raise LaunchError(f"UDP {entry['port']} 当前不可用。")
    with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=SLIM, prefix=".token-", delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump([*records, entry], file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return entry


def windows_path(path):
    return "Z:" + str(path).replace("/", "\\")


def release_stamp(directory):
    try:
        return (directory / VERSION_FILE).read_text(encoding="ascii").strip()
    except (FileNotFoundError, UnicodeError):
        return ""


def download_wine(url, archive, verify):
    checksum = hashlib.sha256()
    try:
        with urlopen(url, timeout=30) as response, archive.open("wb") as output:
            for chunk in iter(lambda: response.read(256 * 1024), b""):
                output.write(chunk)
                checksum.update(chunk)
    except HTTPError as error:
        raise LaunchError(f"下载 Wine 失败（HTTP {error.code}）。请稍后重试。") from None
    except (URLError, OSError, ValueError, HTTPException):
        raise LaunchError("下载 Wine 失败。请检查网络、下载地址和磁盘空间。") from None
    if verify and checksum.hexdigest() != WINE_SHA256:
        raise LaunchError("Wine 下载包的 SHA-256 校验失败。请重试或核对发布资产。")


def validate_wine_archive(archive):
    app_name = WINE_APP.name
    kinds = {}
    links = []
    with tarfile.open(archive, "r:xz") as contents:
        for member in contents:
            path = PurePosixPath(member.name)
            if not path.parts or path.parts[0] != app_name or ".." in path.parts:
                raise LaunchError("Wine 归档包含越界路径。")
            name = str(path).casefold()
            if name in kinds or not (member.isdir() or member.isfile() or member.issym()):
                raise LaunchError("Wine 归档包含重复或不支持的条目。")
            kinds[name] = member.issym()
            if member.issym():
                target = posixpath.normpath(posixpath.join(str(path.parent), member.linkname))
                if not target.startswith(app_name + "/"):
                    raise LaunchError("Wine 归档包含指向包外的软链接。")
                links.append(target.casefold())
    if any(target not in kinds for target in links):
        raise LaunchError("Wine 归档包含悬空软链接。")
    if any(kinds.get(str(parent)) for name in kinds for parent in PurePosixPath(name).parents):
        raise LaunchError("Wine 归档尝试通过软链接写入文件。")


def install_wine(candidate):
    if not os.path.lexists(WINE_APP):
        candidate.rename(WINE_APP)
        return
    # macOS can exchange two non-empty directories in one atomic operation.
    swap = ctypes.CDLL(None, use_errno=True).renamex_np
    swap.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    swap.restype = ctypes.c_int
    if swap(os.fsencode(candidate), os.fsencode(WINE_APP), 0x00000002) != 0:
        raise OSError(ctypes.get_errno(), "无法替换 Wine 运行时", str(WINE_APP))


def ensure_wine():
    url = os.environ.get("EASTSTAR_WINE_URL") or WINE_URL
    verify = url == WINE_URL
    # Mark custom installs separately so a later default launch rechecks official provenance.
    stamp = WINE_RELEASE if verify else f"{WINE_RELEASE} custom {hashlib.sha256(url.encode()).hexdigest()}"
    if not WINE_APP.is_symlink() and os.access(WINE, os.X_OK) and release_stamp(WINE_APP) == stamp:
        return stamp
    if urlsplit(url).scheme not in ("https", "http"):
        raise LaunchError("EASTSTAR_WINE_URL 必须是 HTTP 或 HTTPS 下载地址。")

    announce("正在下载精简 Wine 运行时（约 27 MiB）。" if verify else "正在从自定义地址下载 Wine 运行时。")
    with tempfile.TemporaryDirectory(prefix=".wine-", dir=RUNTIME) as temporary:
        work = Path(temporary)
        archive = work / "wine.tar.xz"
        download_wine(url, archive, verify)
        announce("正在解压 Wine 运行时。")
        try:
            validate_wine_archive(archive)
            subprocess.run(["/usr/bin/tar", "-xf", archive, "-C", work], check=True)
        except (OSError, EOFError, LZMAError, tarfile.TarError, subprocess.SubprocessError) as error:
            raise LaunchError("无法解压 Wine 运行时。请检查下载包和磁盘空间。") from error
        candidate = work / WINE_APP.name
        if not os.access(candidate / WINE.relative_to(WINE_APP), os.X_OK):
            raise LaunchError("Wine 下载包缺少可执行文件。")
        (candidate / VERSION_FILE).write_text(stamp + "\n", encoding="ascii")
        install_wine(candidate)
        (STATE / "prefix" / VERSION_FILE).unlink(missing_ok=True)
    return stamp


def wine_env():
    return dict(os.environ, WINEPREFIX=str(STATE / "prefix"), WINEDEBUG="-all",
                WINEDLLOVERRIDES="mshtml,winemenubuilder.exe,winedbg,winegstreamer=;d3d11,d3dcompiler_46=n,b",
                EASTSTAR_TUI_STATE=windows_path(STATE))


def prepare_console(env, stamp):
    prefix = STATE / "prefix"
    if not (prefix / "system.reg").is_file() or release_stamp(prefix) != stamp:
        if prefix.exists():
            shutil.rmtree(prefix)
        announce("正在初始化专用 Wine 环境。")
        subprocess.run([WINE, "wineboot", "--init"], cwd=SLIM, env=env, check=True, timeout=90)
        (prefix / VERSION_FILE).write_text(stamp + "\n", encoding="ascii")

    source = SLIM / "EastStarDedicatedServerStart.cs"
    if not source.is_file():
        raise LaunchError("Slim 缺少原版 EastStarDedicatedServerStart.cs。")
    required = ('configPath = Path.Combine(directory,',
                'start.Arguments = "-dedicated -multiple -eaststar-tui -port "',
                'GetNumberOfConsoleInputEvents(handle, out available)',
                'SupportsLogColor = GetConsoleMode(outputHandle, out originalOutputMode) &&',
                'Console.Write(text + DefaultLogColor + new string(')
    text = source.read_text(encoding="utf-8-sig")
    if any(text.count(anchor) != 1 for anchor in required):
        raise LaunchError("当前 Slim 的原版控制台源码与启动器不兼容。")
    console = STATE / "WindowsConsole.cs"
    with console.open("wb") as output:
        subprocess.run(["/usr/bin/sed", "-f", RUNTIME / "windows-console.sed"], input=text.encode(),
                       stdout=output, check=True)

    mono = WINE_ROOT / "share/wine/mono/wine-mono-11.3.0/lib/mono/4.5/mcs.exe"
    compiler_output = STATE / "ConsoleLauncher.exe"
    subprocess.run([WINE, windows_path(mono), "-platform:x64", "-codepage:utf8", "-r:System.Security.dll",
                    "-out:" + windows_path(compiler_output), windows_path(RUNTIME / "ConsoleLauncher.cs"),
                    windows_path(console)], cwd=SLIM, env=env, check=True, timeout=45)
    return compiler_output


def start():
    validate_slim()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise LaunchError("请在 Terminal 里打开 Start.command。")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LaunchError("这个专用服已在另一个 Terminal 窗口运行。") from None
        STOP.unlink(missing_ok=True)
        entry = select_token()
        if entry is None:
            return 0
        stamp = ensure_wine()
        env = wine_env()
        try:
            console = prepare_console(env, stamp)
            if STOP.exists():
                return 0
            env.update(EASTSTAR_SERVER_ID=entry["id"], EASTSTAR_SERVER_KEY=entry["key"])
            EVENTS.write_bytes(b"")
            return attach_console([WINE, windows_path(console), str(entry["port"])], SLIM, env, EVENTS, STOP)
        finally:
            subprocess.run([WINESERVER, "-k"], env=wine_env(), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False, timeout=10)
            STOP.unlink(missing_ok=True)


def stop():
    if not LOCK.exists():
        announce("EastStar 尚未启动。")
        return 0
    with LOCK.open("a") as lock:
        deadline = time.monotonic() + 35
        requested = False
        while time.monotonic() < deadline:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                STOP.touch()
                if not requested:
                    announce("正在关闭 EastStar。")
                    requested = True
                time.sleep(0.2)
            else:
                STOP.unlink(missing_ok=True)
                announce("EastStar 已关闭。")
                return 0
        raise LaunchError("关服请求已发出，但控制台尚未退出。")


def main():
    os.umask(0o077)

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGHUP, interrupt)
    try:
        return {"start": start, "stop": stop}[sys.argv[1]]()
    except KeyboardInterrupt:
        return 130
    except (OSError, LaunchError, subprocess.SubprocessError) as error:
        announce(f"EastStar：{error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
