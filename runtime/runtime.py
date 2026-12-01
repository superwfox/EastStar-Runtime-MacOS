import contextlib
import csv
import fcntl
import getpass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

from terminal import attach_console


RUNTIME = Path(__file__).resolve().parent
SLIM = RUNTIME.parent / "EastStar-Dedicated-Slim"
SUPPORT = Path.home() / "Library/Caches/EastStar"
INSTALL_ID = hashlib.sha256(os.fsencode(SLIM)).hexdigest()[:10]
STATE = Path(os.environ.get("EASTSTAR_STATE_DIR", str(SUPPORT / INSTALL_ID)))
TOOLS = STATE / "tools" / "0.10.3-2.2.0-29.7.2"
COLIMA_HOME = STATE / "vm"
DOCKER_SOCKET = COLIMA_HOME / "default/docker.sock"
NAME = "eaststar-dedicated"
ASSETS = (
    ("https://github.com/abiosoft/colima/releases/download/v0.10.3/colima-Darwin-arm64",
     "980ad8bf61a4ca370243f4cb41401a61276dcd2c2502bee7b9b86f9250169f34"),
    ("https://github.com/lima-vm/lima/releases/download/v2.2.0/lima-2.2.0-Darwin-arm64.tar.gz",
     "bbdef91774885a0d05f7b048c4eb89ae2bcf3a0c252ae7ca7934e63df76d93c3"),
    ("https://download.docker.com/mac/static/stable/aarch64/docker-29.7.2.tgz",
     "b8683ed19d1f06048a496f9b8429e2c71d0b088d475b7487c054ea3666c02a3c"),
)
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


def run(args, *, capture=False, check=True, env=None, timeout=None):
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.DEVNULL if capture and not check else None,
                            check=False, env=env, timeout=timeout)
    if check and result.returncode:
        raise LaunchError(f"{Path(args[0]).name} {args[1]} 失败（退出码 {result.returncode}）。")
    return result


@contextlib.contextmanager
def launch_lock():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / "launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def download(url, digest, target):
    curl = ["/usr/bin/curl", "-q", "--fail", "--silent", "--show-error", "--location",
            "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "15",
            "--max-time", "240", "--output", str(target)]
    if run([*curl, url], check=False).returncode:
        run([*curl, "--noproxy", "*", url])
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise LaunchError(f"下载校验失败（{url.rsplit('/', 1)[-1]}）。")


def install_tools():
    if (TOOLS / "bin/docker").is_file():
        return
    announce("正在下载并校验 Colima、Lima 和 Docker CLI。")
    TOOLS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TOOLS.parent) as temporary:
        staging = Path(temporary) / "install"
        staging.mkdir()
        archives = [Path(temporary) / name for name in ("colima", "lima.tar.gz", "docker.tgz")]
        for (url, digest), archive in zip(ASSETS, archives):
            download(url, digest, archive)
        run(["/usr/bin/tar", "-xf", str(archives[1]), "-C", str(staging)])
        run(["/usr/bin/tar", "-xf", str(archives[2]), "-C", str(temporary), "docker/docker"])
        colima = staging / "bin/colima"
        archives[0].replace(colima)
        colima.chmod(0o755)
        (Path(temporary) / "docker/docker").replace(staging / "bin/docker")
        staging.replace(TOOLS)


def vm_environment():
    env = os.environ.copy()
    env.update(COLIMA_HOME=str(COLIMA_HOME), LIMA_HOME=str(COLIMA_HOME / "_lima"),
               DOCKER_CONFIG=str(STATE / "docker"),
               PATH=f"{TOOLS / 'bin'}{os.pathsep}{env['PATH']}")
    for key in ("DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "LIMA_INSTANCE"):
        env.pop(key, None)
    return env


def colima(*args, **kwargs):
    return run([str(TOOLS / "bin/colima"), *args], env=vm_environment(), **kwargs)


def docker(*args, credentials=None, **kwargs):
    env = vm_environment()
    if credentials:
        env.update(EASTSTAR_SERVER_ID=credentials["id"], EASTSTAR_SERVER_KEY=credentials["key"])
    return run([str(TOOLS / "bin/docker"), "--host", f"unix://{DOCKER_SOCKET}", *args], env=env, **kwargs)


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


def csv_fields(*fields):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerow(fields)
    return out.getvalue().rstrip("\n")


def ensure_vm():
    if DOCKER_SOCKET.is_socket() and docker("info", capture=True, check=False).returncode == 0:
        return
    if run(["/usr/bin/arch", "-x86_64", "/usr/bin/true"], check=False).returncode:
        announce("正在安装 Rosetta 2。")
        run(["/usr/sbin/softwareupdate", "--install-rosetta"])
    # Colima falls back to ~/.colima if COLIMA_HOME does not yet exist.
    COLIMA_HOME.mkdir(mode=0o700, exist_ok=True)
    (STATE / "docker").mkdir(mode=0o700, exist_ok=True)
    announce("正在启动 EastStar 专用虚拟机。首次启动需要下载 Linux 基础镜像。")
    colima("start", "--arch", "aarch64", "--vm-type", "vz", "--vz-rosetta",
           "--port-forwarder", "grpc", "--mount-type", "virtiofs", "--mount", csv_fields(f"{SLIM}:w"),
           "--cpu", "4", "--memory", "4", "--disk", "20", "--runtime", "docker",
           "--ssh-config=false", "--activate=false", timeout=900)


def ensure_guest_dns():
    # Some Colima base images ship a resolver symlink without systemd-resolved.
    colima("ssh", "--", "sh", "-c", """
        if ! test -s /etc/resolv.conf; then
            resolver=$(ip -4 route show default | awk '/^default via / {print $3; exit}')
            test -n "$resolver" || exit 1
            printf 'nameserver %s\\n' "$resolver" | sudo tee /run/eaststar-resolv.conf >/dev/null
            sudo ln -sfn /run/eaststar-resolv.conf /etc/resolv.conf
        fi
    """)


def ensure_image():
    fingerprint = hashlib.sha256()
    for name in ("Dockerfile", "entrypoint.sh", "tui.sh", "ConsoleLauncher.cs"):
        fingerprint.update((RUNTIME / name).read_bytes())
    image = f"eaststar-runtime-macos:{fingerprint.hexdigest()[:12]}"
    if docker("image", "inspect", image, capture=True, check=False).returncode:
        announce("正在构建 EastStar 的 Wine 运行镜像。")
        build_env = vm_environment()
        build_env["DOCKER_BUILDKIT"] = "0"  # The pinned Docker CLI is distributed without buildx.
        run([str(TOOLS / "bin/docker"), "--host", f"unix://{DOCKER_SOCKET}", "build",
             "--platform", "linux/amd64", "--network", "host", "--tag", image, str(RUNTIME)],
            env=build_env, timeout=900)
    return image


def container_state():
    result = docker("inspect", "--format", "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}",
                    NAME, capture=True, check=False)
    return result.stdout.split() if result.returncode == 0 else []


def follow_logs(*options):
    cli = [str(TOOLS / "bin/docker"), "--host", f"unix://{DOCKER_SOCKET}", "logs", *options, NAME]
    with subprocess.Popen(cli, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=vm_environment()) as process:
        try:
            for line in process.stdout:
                if not line.startswith(b"\x1eEASTSTAR-TUI\t"):
                    sys.stdout.buffer.write(line)
                    sys.stdout.buffer.flush()
        except KeyboardInterrupt:
            process.terminate()
            announce("已退出日志。双击 Stop.command 可关服。")


def start():
    validate_slim()
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    with launch_lock():
        if len(os.fsencode(COLIMA_HOME / "_lima/_networks/user-v2/user-v2_qemu.sock")) >= 104:
            raise LaunchError("EastStar 的运行时目录过长，macOS 无法建立 VM 套接字。")
        if DOCKER_SOCKET.is_socket() and container_state()[:1] == ["running"]:
            has_console = docker("inspect", "--format", "{{.Config.Tty}}", NAME,
                                 capture=True).stdout.strip() == "true"
            if not has_console:
                announce("EastStar 已在后台运行。双击 Stop.command 关服后，可用 Start.command 打开互动控制台。")
        else:
            entry = select_token()
            if not entry:
                return
            has_console = interactive
            console_options = []
            if has_console:
                if not (SLIM / "EastStarDedicatedServerStart.cs").is_file():
                    raise LaunchError("Slim 缺少原版 EastStarDedicatedServerStart.cs，请重新生成开服包。")
                console_options = [
                    "--interactive", "--tty", "--env", "EASTSTAR_CONSOLE=tui",
                    "--mount", "type=volume,source=eaststar-console,target=/wine-state",
                ]
            install_tools()
            ensure_vm()
            ensure_guest_dns()
            image = ensure_image()
            if container_state():
                docker("rm", NAME, capture=True)
            port = str(entry["port"])
            guest_owner = colima("ssh", "--", "stat", "-c", "%u:%g", str(SLIM), capture=True).stdout.strip()
            if not re.fullmatch(r"[1-9][0-9]*:[0-9]+", guest_owner):
                raise LaunchError("无法确定虚拟机中的 Slim 目录权限。")
            bind = csv_fields("type=bind", f"source={SLIM}", "target=/game")
            docker("run", "--detach", "--init", "--platform", "linux/amd64", "--name", NAME,
                   "--user", guest_owner, "--publish", f"{port}:{port}/udp", "--mount", bind,
                   "--env", "EASTSTAR_SERVER_ID", "--env", "EASTSTAR_SERVER_KEY", "--env", f"EASTSTAR_PORT={port}",
                   "--log-opt", "max-size=10m", "--log-opt", "max-file=3", *console_options, image, port,
                   credentials=entry, capture=True)
            announce(f"EastStar 正在启动，等待游戏监听 UDP {port}。")
    if has_console:
        if interactive:
            with (STATE / "console.lock").open("a") as console_lock:
                try:
                    fcntl.flock(console_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise LaunchError("这个专用服已在另一个 Terminal 窗口打开。") from None
                cli = [str(TOOLS / "bin/docker"), "--host", f"unix://{DOCKER_SOCKET}"]
                status = attach_console(
                    [*cli, "attach", "--sig-proxy=false", NAME],
                    [*cli, "exec", "--interactive", NAME, "sh", "-c",
                     'until test -f /tmp/eaststar/wheel; do sleep 1; done; exec cat >> /tmp/eaststar/wheel'],
                    vm_environment(),
                )
                if status:
                    raise LaunchError(f"互动控制台退出（{status}）。可用 Stop.command 清理运行环境。")
        else:
            announce("EastStar 的互动控制台已在运行。用 Terminal 打开 Start.command 可重新连接。")
        return
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        state = container_state()
        if state == ["running", "healthy"]:
            announce("EastStar 游戏进程已监听。按 Ctrl+C 退出日志，双击 Stop.command 关服。")
            follow_logs("--follow", "--tail", "100")
            return
        if state[:1] != ["running"] or state[-1] == "unhealthy":
            break
        time.sleep(2)
    follow_logs("--tail", "100")
    raise LaunchError("EastStar 未能监听开服码指定的 UDP 端口。请查看上方启动日志。")


def stop():
    if not COLIMA_HOME.is_dir():
        announce("EastStar 尚未启动。")
        return
    with launch_lock():
        status = container_state() if DOCKER_SOCKET.is_socket() else []
        if status[:1] == ["running"]:
            announce("正在关闭 EastStar。")
            interactive = docker("inspect", "--format", "{{.Config.Tty}}", NAME,
                                 capture=True).stdout.strip() == "true"
            if interactive:
                request = docker("exec", NAME, "sh", "-c",
                                 "mkdir -p /tmp/eaststar && touch /tmp/eaststar/stop",
                                 capture=True, check=False)
                if request.returncode == 0:
                    try:
                        docker("wait", NAME, capture=True, timeout=25)
                    except subprocess.TimeoutExpired:
                        pass
            if container_state()[:1] == ["running"]:
                docker("stop", "--time", "25", NAME, capture=True)
        if status:
            docker("rm", NAME, capture=True)
        if colima("status", capture=True, check=False).returncode == 0:
            colima("stop", timeout=90)
    announce("EastStar 已关闭。")


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        {"start": start, "stop": stop}[sys.argv[1]]()
    except KeyboardInterrupt:
        announce("操作已中断。已启动的服务器可用 Stop.command 关闭。")
        return 130
    except (OSError, LaunchError, subprocess.TimeoutExpired) as error:
        announce(f"EastStar：{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
