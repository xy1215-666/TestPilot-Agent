from .snapshots import freeze

def get_or_create_release(connection, version: str, release_name: str, execution_date: str = '') -> int:
    row=connection.execute('SELECT id FROM releases WHERE version=? AND release_name=?',(version,release_name)).fetchone()
    if row: return row['id']
    cursor=connection.execute('INSERT INTO releases(version,release_name,execution_date) VALUES(?,?,?)',(version,release_name,execution_date))
    freeze(connection, cursor.lastrowid, version, release_name)
    return cursor.lastrowid

def release_assignment_count(connection, release_id: int) -> int:
    return connection.execute('SELECT COUNT(*) FROM assignments WHERE release_id=?',(release_id,)).fetchone()[0]


def release_day(connection, release_id: int) -> str:
    row = connection.execute("SELECT execution_date FROM releases WHERE id=?", (release_id,)).fetchone()
    return row["execution_date"] or "all"
