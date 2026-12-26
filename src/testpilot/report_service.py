from .db import connect

def release_report(connection, release_id: int) -> dict:
    progress=connection.execute('SELECT COUNT(*) total, SUM(CASE WHEN status="completed" THEN 1 ELSE 0 END) completed, SUM(difficulty) points FROM assignments WHERE release_id=?',(release_id,)).fetchone()
    by_tester=connection.execute('SELECT t.tester_id,t.name,COUNT(a.id) assigned,SUM(a.difficulty) points,SUM(CASE WHEN a.status="completed" THEN 1 ELSE 0 END) completed FROM assignments a JOIN testers t ON t.id=a.tester_id WHERE a.release_id=? GROUP BY t.id ORDER BY t.tester_id',(release_id,)).fetchall()
    blocked=connection.execute('SELECT c.caswid,c.summary,t.name,e.comment FROM execution_results e JOIN assignments a ON a.id=e.assignment_id JOIN assignment_cases c ON c.assignment_id=a.id JOIN testers t ON t.id=a.tester_id WHERE a.release_id=? AND e.result="Blocked"',(release_id,)).fetchall()
    bugs=connection.execute('SELECT c.caswid,c.summary,e.bug_id,e.comment FROM execution_results e JOIN assignments a ON a.id=e.assignment_id JOIN assignment_cases c ON c.assignment_id=a.id WHERE a.release_id=? AND e.bug_id IS NOT NULL AND e.bug_id<>""',(release_id,)).fetchall()
    total=progress['total'] or 0; completed=progress['completed'] or 0
    return {'total':total,'completed':completed,'remaining':total-completed,'completion_rate':completed/total if total else 0,'difficulty_points':progress['points'] or 0,'by_tester':[dict(row) for row in by_tester],'blocked':[dict(row) for row in blocked],'bugs':[dict(row) for row in bugs]}

def find_release(connection, version: str, release_name: str):
    return connection.execute('SELECT * FROM releases WHERE version=? AND release_name=?',(version,release_name)).fetchone()
