"""The database: PostgreSQL from a plain folder, for this user only, reached on this machine only."""
import json
import os
import re
import secrets
import shutil
import socket
import struct
import time

from .common import PGSQL, RUN, SAVES, clean_environment, note, read_json, require, write_private
from .process import Child, run

CLUSTER = SAVES / 'database'
SECRET = SAVES / 'secret.json'
DATABASE = 'coh'
OWNER = 'cohadmin'
PLAYER = 'cohgame'
MAJOR = '18'


class SqlError(RuntimeError):
    pass


class Sql:
    """Just enough of PostgreSQL's protocol for plain queries over the private socket."""

    def __init__(self, port, user, database, timeout=60):
        self.link = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.link.settimeout(timeout)
        self.link.connect(str(RUN / f'.s.PGSQL.{port}'))
        self.buffer = b''
        words = b''.join(part.encode() + b'\0' for part in
                         ('user', user, 'database', database, 'client_encoding', 'UTF8')) + b'\0'
        self.link.sendall(struct.pack('!II', len(words) + 8, 196608) + words)
        self.collect()

    def close(self):
        try:
            self.link.sendall(b'X\0\0\0\4')
        except OSError:
            pass
        self.link.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def take(self, count):
        while len(self.buffer) < count:
            block = self.link.recv(65536)
            if not block:
                raise SqlError('the database closed the connection')
            self.buffer += block
        data, self.buffer = self.buffer[:count], self.buffer[count:]
        return data

    def collect(self):
        rows, failure = [], None
        while True:
            kind, length = struct.unpack('!cI', self.take(5))
            body = self.take(length - 4)
            if kind == b'R' and struct.unpack_from('!I', body)[0] != 0:
                raise SqlError('the database asked for a password on its private socket')
            if kind == b'D':
                row, at = [], 2
                for _ in range(struct.unpack_from('!H', body)[0]):
                    width = struct.unpack_from('!i', body, at)[0]
                    at += 4
                    row.append(None if width < 0 else body[at:at + width].decode())
                    at += max(0, width)
                rows.append(tuple(row))
            elif kind == b'E':
                fields = dict((part[:1], part[1:].decode('utf-8', 'replace')) for part in body.split(b'\0') if part)
                failure = fields.get(b'M', 'unknown error') + ' (' + fields.get(b'C', '') + ')'
            elif kind == b'Z':
                if failure:
                    raise SqlError(failure)
                return rows

    def query(self, text):
        raw = text.encode() + b'\0'
        self.link.sendall(b'Q' + struct.pack('!I', len(raw) + 4) + raw)
        return self.collect()


def tool(name):
    return PGSQL / 'bin' / name


def environment():
    # Its own libraries sit beside it; nothing of the system's is needed but the C library.
    return dict(clean_environment(), LC_ALL='C', TZ='UTC')


def password():
    value = read_json(SECRET, {}).get('database')
    if value is None:
        require(not CLUSTER.exists(), f'The saved heroes in {CLUSTER} have no key ({SECRET} is missing).')
        value = secrets.token_hex(24)
        write_private(SECRET, json.dumps({'format': 1, 'database': value}) + '\n')
    require(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{48}', value), f'{SECRET} is damaged.')
    return value


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


class Database:
    def __init__(self, logs):
        self.logs = logs
        self.port = None
        self.server = None

    def create(self):
        """A new, empty cluster, made beside its place and moved in when whole."""
        password()
        if CLUSTER.exists():
            version = (CLUSTER / 'PG_VERSION')
            require(version.is_file() and version.read_text().strip() == MAJOR,
                    f'The saved heroes in {CLUSTER} belong to another PostgreSQL version.')
            return False
        SAVES.mkdir(parents=True, exist_ok=True)
        os.chmod(SAVES, 0o700)
        pending = SAVES / 'database.new'
        shutil.rmtree(pending, ignore_errors=True)
        run([tool('initdb'), '-D', pending, '-U', OWNER, '--auth-local=trust', '--auth-host=scram-sha-256',
             '--encoding=UTF8', '--locale=C', '-c', 'shared_memory_type=mmap',
             '-c', 'dynamic_shared_memory_type=mmap'], env=environment(), timeout=180, log=self.logs / 'database.txt')
        pending.rename(CLUSTER)
        return True

    def start(self):
        self.clear_leftover()
        self.port = free_port()
        self.server = Child('database', [tool('postgres'), '-D', CLUSTER,
            '-c', 'listen_addresses=127.0.0.1', '-c', f'port={self.port}',
            '-c', f'unix_socket_directories={RUN}', '-c', 'unix_socket_permissions=0700',
            '-c', 'max_connections=80', '-c', 'shared_buffers=64MB', '-c', 'shared_memory_type=mmap',
            '-c', 'dynamic_shared_memory_type=mmap', '-c', 'fsync=on', '-c', 'synchronous_commit=on',
            '-c', 'full_page_writes=on', '-c', 'logging_collector=off'],
            env=environment(), cwd=SAVES, log=self.logs / 'database.txt')
        deadline = time.monotonic() + 90  # after a crash it first replays its journal
        while True:
            require(self.server.alive(), 'The database did not start: ' + self.server.text()[-600:])
            try:
                with self.admin('postgres') as sql:
                    sql.query('SELECT 1')
                return
            except (OSError, SqlError) as error:
                require(time.monotonic() < deadline, f'The database did not answer: {error}')
                time.sleep(0.1)

    def clear_leftover(self):
        """A database left running by a session that was killed is asked to stop first."""
        record = CLUSTER / 'postmaster.pid'
        if not record.exists():
            return
        code, _ = run([tool('pg_ctl'), '-D', CLUSTER, 'status'], env=environment(), check=False, timeout=20)
        if code == 0:
            note('a database from an earlier session is still running; stopping it')
            run([tool('pg_ctl'), '-D', CLUSTER, '-m', 'fast', '-w', '-t', '60', 'stop'],
                env=environment(), timeout=70, log=self.logs / 'database.txt')

    def admin(self, database=DATABASE):
        return Sql(self.port, OWNER, database)

    def player(self):
        return Sql(self.port, PLAYER, DATABASE)

    def prepare(self, compatibility):
        """The game's own database and a role with no rights outside it. Safe to repeat."""
        key = password()
        with self.admin('postgres') as sql:
            if not sql.query(f"SELECT 1 FROM pg_roles WHERE rolname='{PLAYER}'"):
                sql.query(f'CREATE ROLE {PLAYER} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION')
            sql.query(f"ALTER ROLE {PLAYER} PASSWORD '{key}'")
            if not sql.query(f"SELECT 1 FROM pg_database WHERE datname='{DATABASE}'"):
                sql.query(f'CREATE DATABASE {DATABASE} OWNER {PLAYER}')
            sql.query(f'REVOKE ALL ON DATABASE {DATABASE} FROM PUBLIC')
            sql.query(f'ALTER DATABASE {DATABASE} SET search_path=dbo,pg_catalog')
        with self.admin() as sql:
            sql.query('REVOKE CREATE ON SCHEMA public FROM PUBLIC')
        with self.player() as sql:
            sql.query(compatibility)
            version = sql.query('SELECT max(version) FROM coh_meta.schema_version')
        require(version == [('2',)], 'The database setup is not the expected version.')

    def connection(self, driver):
        """What the 32-bit game server passes to its database driver."""
        return (f'Driver={{{driver}}};Servername=127.0.0.1;Port={self.port};Database={DATABASE};'
                f'Username={PLAYER};Password={password()};SSLmode=disable;ByteaAsLongVarBinary=0;'
                'UseServerSidePrepare=0;')

    def columns(self):
        with self.admin() as sql:
            return int(sql.query("SELECT count(*) FROM information_schema.columns WHERE table_schema='dbo'")[0][0])

    def heroes(self):
        with self.admin() as sql:
            if not sql.query("SELECT 1 FROM information_schema.tables WHERE table_schema='dbo' AND table_name='ents'"):
                return []
            return [(int(number), name, int(level or 0) + 1) for number, name, level in
                    sql.query('SELECT containerid, name, level FROM dbo.ents ORDER BY containerid')]

    def has_class(self, name):
        """Whether a saved hero is of this archetype. The game writes the names it saves in small letters."""
        with self.admin() as sql:
            return bool(sql.query('SELECT 1 FROM dbo.ents JOIN dbo.attributes ON attributes.id=ents.class '
                                  f"WHERE lower(attributes.name)='{name.lower()}' LIMIT 1"))

    def stop(self):
        if self.server is None:
            return True
        code, text = run([tool('pg_ctl'), '-D', CLUSTER, '-m', 'fast', '-w', '-t', '60', 'stop'],
                         env=environment(), timeout=70, check=False, log=self.logs / 'database.txt')
        self.server.stop(patience=10)
        clean = code == 0 and 'database system is shut down' in self.server.text()
        self.server = None
        if not clean:
            note('the database did not confirm a clean stop: ' + text[-300:])
        return clean
