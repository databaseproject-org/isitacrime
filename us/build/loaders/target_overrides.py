"""Load reviewed changes to the links between penalty targets and CFR sections."""


from copy import deepcopy


def apply_target_overrides(targets, changes):
    result=deepcopy(targets)
    by_id={r['target_id']:r for r in result}
    assert len(by_id)==len(result),'duplicate existing target ids'
    for change in changes:
        tid=change['target_id']
        if change['operation']=='add':
            if tid in by_id:
                raise ValueError(f'new target already exists: {tid}')
            row=deepcopy(change['row'])
            if row['target_id']!=tid:raise ValueError('target id differs in added row')
            result.append(row);by_id[tid]=row
            continue
        if tid not in by_id:raise ValueError(f'expected target missing: {tid}')
        row=by_id[tid]
        for key,value in change['before'].items():
            if row.get(key)!=value:
                raise ValueError(f'{tid}: {key} changed: expected {value!r}, got {row.get(key)!r}')
        if change['operation']=='remove':
            result.remove(row);del by_id[tid]
        elif change['operation']=='set':
            row.update(deepcopy(change['after']))
        else:raise ValueError('unknown operation')
    return result
