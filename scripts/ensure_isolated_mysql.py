"""Ensures the isolated MySQL 8.0 server on 127.0.0.1:3307 is running and seeded."""

from __future__ import annotations

import shutil
import socket
import subprocess
import time
from pathlib import Path

ISO_ROOT = Path(__file__).resolve().parent.parent
BACKUP_DUMP = Path("/home/yamin/Documents/agent/ayah/.uaci_backups/baseline_20261226/ayah_studio_full_dump.sql")
SNAPSHOT_DIR = Path("/home/yamin/Documents/agent/ayah/.uaci_isolated_runtime/data/mysql_snapshots")
MDIR = Path("/tmp/ayah_uaci_mysql")
MDATA = MDIR / "datadir"
MTMP = MDIR / "tmpdir"
MSOCK = MDIR / "mysqld.sock"
MPID = MDIR / "mysqld.pid"
MLOG = MDIR / "mysqld.err"
MPORT = 3307


def is_port_open(port: int = MPORT) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def ensure_isolated_mysql(db_username: str = "ayah", db_password: str = "") -> bool:
    if is_port_open(MPORT):
        return True

    MDIR.mkdir(parents=True, exist_ok=True)
    MTMP.mkdir(parents=True, exist_ok=True)
    fresh_init = not (MDATA / "ibdata1").exists()
    if fresh_init:
        if MDATA.exists():
            shutil.rmtree(MDATA)
        MDATA.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "/usr/sbin/mysqld",
                "--no-defaults",
                "--initialize-insecure",
                f"--datadir={MDATA}",
                f"--tmpdir={MTMP}",
                "--explicit_defaults_for_timestamp=ON",
            ],
            check=True,
            capture_output=True,
        )

    subprocess.Popen(
        [
            "/usr/sbin/mysqld",
            "--no-defaults",
            f"--datadir={MDATA}",
            f"--tmpdir={MTMP}",
            f"--socket={MSOCK}",
            f"--pid-file={MPID}",
            f"--log-error={MLOG}",
            "--bind-address=127.0.0.1",
            f"--port={MPORT}",
            "--mysqlx=0",
            "--secure-file-priv=",
            "--innodb-buffer-pool-size=64M",
            "--innodb-log-file-size=32M",
            "--performance-schema=OFF",
            "--max-connections=40",
            "--character-set-server=utf8mb4",
            "--collation-server=utf8mb4_unicode_ci",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        if is_port_open(MPORT):
            break
        time.sleep(0.4)
    else:
        raise RuntimeError(f"Isolated MySQL failed to listen on port {MPORT}")

    if fresh_init and db_password:
        pw = db_password.replace("'", "''")
        sql = (
            "CREATE DATABASE IF NOT EXISTS `ayah_studio_uaci` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n"
            f"CREATE USER IF NOT EXISTS '{db_username}'@'127.0.0.1' IDENTIFIED BY '{pw}';\n"
            f"GRANT ALL PRIVILEGES ON `ayah_studio_uaci`.* TO '{db_username}'@'127.0.0.1';\n"
            "FLUSH PRIVILEGES;\n"
        )
        subprocess.run(
            ["/usr/bin/mysql", "--protocol=SOCKET", f"--socket={MSOCK}", "-u", "root"],
            input=sql.encode(),
            check=True,
            capture_output=True,
        )
        snaps = sorted(SNAPSHOT_DIR.glob("ayah_studio_uaci_*.sql")) if SNAPSHOT_DIR.exists() else []
        seed_sql = snaps[-1] if snaps else (BACKUP_DUMP if BACKUP_DUMP.exists() else None)
        if seed_sql:
            with open(seed_sql, "rb") as sf:
                subprocess.run(
                    ["/usr/bin/mysql", "--protocol=SOCKET", f"--socket={MSOCK}", "-u", "root", "ayah_studio_uaci"],
                    stdin=sf,
                    check=True,
                    capture_output=True,
                )
    return True


if __name__ == "__main__":
    from ayah.config import get_settings

    s = get_settings()
    ensure_isolated_mysql(s.DB_USERNAME, s.DB_PASSWORD)
    print(f"Isolated MySQL ready on 127.0.0.1:{MPORT}")
