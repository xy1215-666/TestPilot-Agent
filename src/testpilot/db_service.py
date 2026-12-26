from .db import connect
from .models import Resource, TestCase, Tester

def fetch_testers(connection) -> list[Tester]:
    rows=connection.execute('SELECT tester_id,name,fixed_device FROM testers ORDER BY tester_id').fetchall()
    skills = {row["tester_id"]: {} for row in rows}
    for row in connection.execute("SELECT * FROM module_skills"):
        skills[row["tester_id"]][row["module"]] = row["score"]
    schedules = {row["tester_id"]: {} for row in rows}
    for record in connection.execute("SELECT * FROM attendance"):
        schedules[record["tester_id"]][record["work_date"]] = record["available_hours"]
    return [
        Tester(row["tester_id"], row["name"], frozenset({"all"}), row["fixed_device"] or "",
               skills=skills[row["tester_id"]], hours_by_date=schedules[row["tester_id"]])
        for row in rows
    ]

def fetch_resources(connection) -> list[Resource]:
    rows=connection.execute('SELECT resource_id,name,quantity,shared,allocation_mode FROM resources ORDER BY resource_id').fetchall()
    return [Resource(row['resource_id'],row['name'],row['quantity'],bool(row['shared']),row['allocation_mode']) for row in rows]

def resource_capacities(resources: list[Resource]) -> dict[str,int | None]:
    return {resource.resource_id: (resource.quantity if resource.shared and resource.allocation_mode == "parallel" else None)
            for resource in resources}

def fetch_cases(connection, release_id=None) -> list[TestCase]:
    from .snapshots import read_cases
    return read_cases(connection, release_id)


def legacy_cases(connection) -> list[TestCase]:
    rows=connection.execute('SELECT * FROM test_cases ORDER BY id').fetchall(); dependencies={row['id']:[] for row in rows}
    for row in connection.execute('SELECT case_id,dependency_case_id FROM case_dependencies'): dependencies[row['case_id']].append(row['dependency_case_id'])
    id_to_caswid={row['id']:row['caswid'] for row in rows}; result=[]
    for row in rows:
        result.append(TestCase(caswid=row['caswid'],summary=row['summary'],steps=row['steps'] or '',module=row['module'] or '',priority=row['priority'] or '',precondition=row['precondition'] or '',expected_result=row['expected_result'] or '',execution_version=row['execution_version'] or '',execution_date=row['execution_date'] or '',difficulty=row['difficulty'],dependency_ids=tuple(id_to_caswid[item] for item in dependencies[row['id']]),network_type=row['network_type'] or 'wired_server',installation_media=row['installation_media'] or '',flash_required=bool(row['flash_required']),task_type=row['task_type'] or 'functional',target_device=row['target_device'] or ''))
    return result

def save_assignments(connection, result, release_id=None) -> int:
    case_ids={row['caswid']:row['id'] for row in connection.execute('SELECT id,caswid FROM test_cases')}; tester_ids={row['tester_id']:row['id'] for row in connection.execute('SELECT id,tester_id FROM testers')}; saved=0
    for item in result.assignments:
        if item.caswid not in case_ids or item.tester_id not in tester_ids: continue
        connection.execute('INSERT INTO assignments(release_id,case_id,tester_id,execution_device,environment_status,reason,difficulty) VALUES(?,?,?,?,?,?,?)',(release_id,case_ids[item.caswid],tester_ids[item.tester_id],item.execution_device,item.environment_status,item.reason,item.difficulty)); saved+=1
    return saved


def recent_modules(connection, release_id):
    rows = connection.execute("""
        SELECT t.tester_id, c.module, COUNT(DISTINCT a.release_id) AS repeats
        FROM assignments a JOIN testers t ON a.tester_id=t.id
        JOIN assignment_cases c ON c.assignment_id=a.id
        WHERE a.release_id IN (
            SELECT DISTINCT release_id FROM assignments
            WHERE release_id < ? ORDER BY release_id DESC LIMIT 3
        )
        GROUP BY t.tester_id, c.module
    """, (release_id,))
    return {(row["tester_id"], row["module"]): row["repeats"] for row in rows}
