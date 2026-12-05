"""Bridge a macOS Terminal PTY and its console events to Wine."""

import errno
import fcntl
import os
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import time
import tty


MOUSE = re.compile(rb"\x1b\[<(\d{1,3});\d{1,4};(\d{1,4})([Mm])")
MOUSE_PREFIX = b"\x1b[<"


def split_input(data):
    """Hold the tail of a partial SGR mouse report across terminal reads."""
    escape = data.rfind(b"\x1b")
    if escape < 0:
        return data, b""
    tail = data[escape:]
    if MOUSE_PREFIX.startswith(tail) or (
            len(tail) < 24 and re.fullmatch(rb"\x1b\[<[0-9;]*", tail)):
        return data[:escape], tail
    return data, b""


def send_event(events, event):
    try:
        events.write(event)
        events.flush()
    except BrokenPipeError:
        pass


def relay_input(data, terminal, events):
    if data == b"\x1b":
        send_event(events, b"escape\n")
        return

    def wheel(match):
        code, row = int(match[1]), int(match[2])
        if match[3] == b"M" and (code & 0xC3) in (64, 65):
            direction = 1 if (code & 1) == 0 else -1
            send_event(events, f"{row} {direction}\n".encode("ascii"))
        return b""

    data = MOUSE.sub(wheel, data)
    view = memoryview(data)
    while view:
        view = view[os.write(terminal, view):]


def terminate(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def attach_console(command, directory, env, events_path, stop_path):
    input_fd = sys.stdin.fileno()
    output = sys.stdout.buffer
    original = termios.tcgetattr(input_fd)
    master, slave = pty.openpty()

    def resize_pty(size):
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", size.lines, size.columns, 0, 0))

    def send_size(events, size):
        send_event(events, f"resize {size.columns} {size.lines}\n".encode("ascii"))

    try:
        size = os.get_terminal_size(input_fd)
        resize_pty(size)
        tty.setraw(input_fd)
        output.write(b"\x1b[?1049h\x1b[?1000h\x1b[?1006h")
        output.flush()
        with events_path.open("ab", buffering=0) as events:
            with subprocess.Popen(command, cwd=directory, stdin=slave, stdout=slave, stderr=slave,
                                  env=env, start_new_session=True) as console:
                send_size(events, size)
                pending = b""
                last_input = 0
                try:
                    while True:
                        current_size = os.get_terminal_size(input_fd)
                        if current_size != size:
                            size = current_size
                            resize_pty(size)
                            if console.poll() is None:
                                console.send_signal(signal.SIGWINCH)
                            send_size(events, size)
                        readable, _, _ = select.select([input_fd, master], [], [], 0.05 if pending else 0.06)
                        if master in readable:
                            try:
                                chunk = os.read(master, 65536)
                            except OSError as error:
                                if error.errno != errno.EIO:
                                    raise
                                break
                            if not chunk:
                                break
                            output.write(chunk)
                            output.flush()
                        if input_fd in readable:
                            chunk = os.read(input_fd, 8192)
                            if not chunk:
                                break
                            if b"\x03" in chunk:
                                stop_path.touch()
                                chunk = chunk.replace(b"\x03", b"")
                            last_input = time.monotonic()
                            data, pending = split_input(pending + chunk)
                            relay_input(data, master, events)
                        elif pending and time.monotonic() - last_input >= 0.05:
                            relay_input(pending, master, events)
                            pending = b""
                        if console.poll() is not None and master not in readable:
                            break
                finally:
                    if console.poll() is None:
                        stop_path.touch()
                        try:
                            console.wait(timeout=20)
                        except subprocess.TimeoutExpired:
                            terminate(console)
                return console.returncode
    finally:
        try:
            termios.tcsetattr(input_fd, termios.TCSAFLUSH, original)
            output.write(b"\x1b[?1006l\x1b[?1000l\x1b[?1049l\x1b[?25h\x1b[0m")
            output.flush()
        except (OSError, termios.error):
            pass
        os.close(master)
        os.close(slave)
