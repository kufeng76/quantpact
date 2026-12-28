"""Private files, locking and credential handling for the local workspace."""

import json
import os
import stat
import sys
from contextlib import contextmanager
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

from .providers.pro import ProviderError

BASKET = (
    "600000.SH",
    "600036.SH",
    "600276.SH",
    "600309.SH",
    "600519.SH",
    "600900.SH",
    "601318.SH",
    "601398.SH",
    "601888.SH",
    "603259.SH",
    "000001.SZ",
    "000333.SZ",
    "000651.SZ",
    "000858.SZ",
    "002230.SZ",
    "002415.SZ",
    "002594.SZ",
    "300059.SZ",
    "300750.SZ",
    "300760.SZ",
)
HOME = Path.home() / ".local/share/quantpact/tushare"
TOKEN = Path.home() / ".config/quantpact/tushare.token"


def _validated_token(token):
    if not token or len(token) > 1024 or not token.isascii() or not token.isprintable() or " " in token:
        raise ProviderError("Tushare 凭据格式无效")
    return token


def configure_token(path=TOKEN):
    if not sys.stdin.isatty():
        raise ProviderError("请在本机交互式终端运行，禁止通过管道传入令牌")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        raise ProviderError("令牌文件已存在，未覆盖")
    token = _validated_token(getpass("Tushare Pro Token（输入隐藏） ").strip())
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
        stream.write(token)


def read_token(path=None):
    token = os.environ.get("TUSHARE_TOKEN") if path is None else None
    if not token:
        path = path or TOKEN
        try:
            info = path.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
                or info.st_size > 1024
            ):
                raise ProviderError("请使用当前账户独有、权限为 600 的凭据文件")
            token = path.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            raise ProviderError("缺少 Tushare Pro 凭据，请配置 TUSHARE_TOKEN 或本机令牌文件") from None
    return _validated_token(token)


def private_bytes(path: Path) -> bytes:
    if path.parent.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("批次路径无效")
    with open(
        path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
    ) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise ValueError("批次权限无效")
        return stream.read()


@contextmanager
def atomic_output(path: Path, *, mode="wb", prefix=None):
    """Replace a private file only after the complete write and close succeed."""
    stream = NamedTemporaryFile(mode=mode, dir=path.parent, prefix=prefix, delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            yield stream
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def create_immutable(path: Path, payload: bytes, *, prefix: str):
    """Publish a synced file using a hard link so an existing version always wins."""
    with NamedTemporaryFile(dir=path.parent, prefix=prefix) as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
        path.hardlink_to(stream.name)


def _write_json(path: Path, value: dict):
    with atomic_output(path, mode="w", prefix=f".qp-write-{os.getpid()}-") as stream:
        json.dump(value, stream, indent=2)


class LockBusy(ProviderError):
    """The caller has not acquired the write lock or changed any files."""


@contextmanager
def refresh_lock(home: Path):
    """The kernel releases the lock even if the writer dies."""
    import fcntl

    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if home.is_symlink() or home.stat().st_mode & 0o077:
        raise ProviderError("数据目录需仅当前账户可访问")
    path = home / ".refresh.lock"
    if path.is_symlink():
        raise ProviderError("刷新锁文件异常")
    with open(
        path, "a", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    ) as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ProviderError("刷新锁文件异常")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LockBusy("该目录正在刷新，请稍后重试") from None
        yield
