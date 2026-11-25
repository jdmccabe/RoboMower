"""Mower-local weekly windows; never reinterpret them in the PC timezone."""
from .validation import integer

DAYS=('monday','tuesday','wednesday','thursday','friday','saturday','sunday')


def normalize_tasks(tasks, area_id=None):
    if not isinstance(tasks,list) or len(tasks)>64:
        raise ValueError('The editor supports at most 64 schedule windows per scope.')
    output=[]
    for task in tasks:
        if not isinstance(task,dict) or set(task)-{'start','duration','workAreaId',*DAYS}:
            raise ValueError('This schedule contains unsupported fields. It was not replaced.')
        integer(task.get('start'),0,1439,'Start minute')
        integer(task.get('duration'),1,1440,'Window duration')
        if any(type(task.get(d)) is not bool for d in DAYS): raise ValueError('Every weekday must be explicitly enabled or disabled.')
        if 'workAreaId' in task and (type(task['workAreaId']) is not int or task['workAreaId'] != area_id):
            raise ValueError('A schedule window belongs to another area.')
        result={k:task[k] for k in ('start','duration',*DAYS)}
        if area_id is not None: result['workAreaId']=area_id
        output.append(result)
    return output
