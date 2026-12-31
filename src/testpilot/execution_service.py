from .db import connect

def record_execution(connection, release_id: int, caswid: str, execution_date: str, result: str, comment: str = '', bug_id: str = '', completed: bool = True) -> int:
    assignment=connection.execute('SELECT a.id FROM assignments a JOIN assignment_cases c ON c.assignment_id=a.id WHERE a.release_id=? AND c.caswid=?',(release_id,caswid)).fetchone()
    if not assignment: raise ValueError(f'找不到版本中的分配任务: {caswid}')
    if result.strip().casefold() == "blocked":
        result = "Blocked"
        completed = False
    connection.execute('INSERT INTO execution_results(assignment_id,execution_date,result,comment,bug_id,completed) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING',(assignment['id'],execution_date,result,comment,bug_id,int(completed)))
    connection.execute('UPDATE assignments SET status=? WHERE id=?',('completed' if completed else 'in_progress',assignment['id']))
    return assignment['id']

def release_progress(connection, release_id: int) -> dict:
    total=connection.execute('SELECT COUNT(*) FROM assignments WHERE release_id=?',(release_id,)).fetchone()[0]
    completed=connection.execute('SELECT COUNT(DISTINCT a.id) FROM assignments a JOIN execution_results e ON e.assignment_id=a.id WHERE a.release_id=? AND e.completed=1',(release_id,)).fetchone()[0]
    bugs=connection.execute('SELECT COUNT(*) FROM execution_results e JOIN assignments a ON a.id=e.assignment_id WHERE a.release_id=? AND e.bug_id IS NOT NULL AND e.bug_id<>""',(release_id,)).fetchone()[0]
    return {'total':total,'completed':completed,'remaining':total-completed,'completion_rate':(completed/total if total else 0.0),'bug_count':bugs}
