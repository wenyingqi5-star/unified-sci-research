"""Check split metadata and optionally fingerprint a protocol. Never reads series files."""
import argparse
import csv
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path
import re
import sys


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(obj):
    d = {}
    for k,v in obj:
        if k in d:
            raise ValueError(f'duplicate key {k}')
        d[k] = v
    return d


def read_json(buf):
    def bad(x):
        raise ValueError(f'invalid JSON number {x}')
    return json.loads(buf.decode('utf-8-sig'), object_pairs_hook=unique, parse_constant=bad)


def read_table(buf):
    reader = csv.DictReader(io.StringIO(buf.decode('utf-8-sig'),newline=''),strict=True)
    fields = reader.fieldnames or []
    if not fields or len(set(fields))!=len(fields) or any(not f.strip() for f in fields):
        raise ValueError('empty or duplicate CSV column')
    result = list(reader)
    if any(None in r or None in r.values() for r in result):
        raise ValueError('malformed CSV record')
    return result


def text_field(value):
    return (isinstance(value,str) and
            value.strip().casefold() not in {'','unknown','null','na','n/a','none','?','tbd','待定','未知','未核实',
                                              'nan','nat','<na>','<nan>','-','--','missing','未确认'})


def review(rows, seen, plan):
    """Return observable conflicts separately from missing evidence and cautions."""
    errors, pending, warnings = [], [], []
    dev, ev = [], []
    mode = plan.get('isolation')
    embargo = plan.get('embargo',0)
    if mode not in ('entity','forward'):
        raise ValueError('isolation must be entity or forward')
    if type(embargo) is not int or embargo<0:
        raise ValueError('embargo must be a nonnegative integer')
    for f in ('version','primary_metric','denominator','weighting','models','edits',
              'comparison','stopping_rule','data_version','grouping'):
        if not text_field(plan.get(f)):
            pending.append('plan_missing:'+f)
    if not rows:
        pending.append('empty_manifest')
    if seen is None:
        pending.append('history_missing')
    if seen==[] and not text_field(plan.get('empty_history_reason')):
        pending.append('empty_history_needs_reason')

    def normalize(x):
        return x.strip().casefold()

    blocked = set()
    ids = set()
    registered = {}
    for origin, records in (('manifest',rows),('history',seen or [])):
        for i,r in enumerate(records,2):
            key = normalize(r.get('id',''))
            role = 'dev' if origin=='history' else normalize(r.get('role',''))
            if not text_field(key) or role not in ('dev','eval','exclude'):
                errors.append(f'invalid_id_or_role:{origin}:{i}')
                continue
            if origin=='manifest':
                if key in ids:
                    errors.append('duplicate_id:'+key)
                ids.add(key)
            if role=='exclude':
                blocked.add(key)
                continue
            entity = normalize(r.get('entity',''))
            source = normalize(r.get('source',''))
            fp = normalize(r.get('sha256',''))
            label = normalize(r.get('labels_sha',''))
            if not text_field(source):
                pending.append('source_unknown:'+key)
            if not text_field(entity):
                pending.append('entity_unknown:'+key)
                entity = ''
            if not fp:
                pending.append('content_hash_missing:'+key)
            for f,h in [('sha256',fp),('labels_sha',label)]:
                if h and not re.fullmatch('[0-9a-f]{64}',h):
                    errors.append('bad_'+f+':'+key)
            begin = end = None
            if mode=='forward' or r.get('start','').strip() or r.get('stop','').strip():
                try:
                    begin,end = int(r['start']),int(r['stop'])
                    if begin>=end:
                        raise ValueError
                except (ValueError,KeyError):
                    errors.append('invalid_time_range:'+key)
                    continue
            item = (key,entity,source,fp,label,begin,end)
            if role=='dev':
                prior = registered.get(key)
                if prior and prior != item:
                    errors.append('history_conflict:'+key)
                registered[key] = item
            (dev if role=='dev' else ev).append(item)
    if not ev:
        pending.append('no_evaluation_objects')
    if not dev:
        pending.append('no_development_objects')
    seen_ids = {v[0] for v in dev}
    hashes = {v[3] for v in dev if v[3]}
    labels = {v[4] for v in dev if v[4]}
    by_entity = defaultdict(list)
    for r in dev:
        if r[1]:
            by_entity[r[1]].append(r)
    eval_hashes, eval_labels = {}, {}
    eval_windows = defaultdict(list)
    for key,entity,src,fp,mask,start,end in ev:
        if key in seen_ids or key in blocked:
            errors.append('seen_id:'+key)
        if fp and fp in hashes:
            errors.append('content_overlap:'+key)
        if fp and fp in eval_hashes:
            errors.append('duplicate_eval_content:'+key)
        if fp:
            eval_hashes[fp] = key
        if mask and (mask in labels or mask in eval_labels):
            warnings.append('shared_label_mask:'+key)
        if mask:
            eval_labels[mask] = key
        matches = by_entity.get(entity,[])
        if mode=='entity' and matches:
            errors.append('entity_overlap:'+key)
        if mode=='forward':
            if not matches:
                pending.append('no_past_for_entity:'+key)
            elif start < max(t[6] for t in matches)+embargo:
                errors.append('time_overlap_or_order:'+key)
        if entity and start is not None:
            eval_windows[entity].append((start,end,key))
    for values in eval_windows.values():
        last_stop = None
        for start,stop,key in sorted(values):
            if last_stop is not None and start < last_stop:
                warnings.append('overlapping_eval_windows:'+key)
            last_stop = max(stop,last_stop) if last_stop is not None else stop
    return {'status':'FAIL' if errors else 'INCOMPLETE' if pending else 'PASS',
            'errors':sorted(set(errors)), 'pending':sorted(set(pending)),
            'warnings':sorted(set(warnings)), 'manifest_rows':len(rows),
            'excluded':len(blocked),'development_unique_ids':len(seen_ids),
            'evaluation_rows':len(ev),'evaluation_entities':len({x[1] for x in ev if x[1]})}


def lock_action(paths,create=None,verify=None):
    data = {k:p.read_bytes() for k,p in paths.items() if p is not None}
    plan = read_json(data['plan'])
    if not isinstance(plan,dict):
        raise ValueError('plan must be an object')
    if 'history' in data:
        history = read_table(data['history'])
        header = next(csv.reader(io.StringIO(data['history'].decode('utf-8-sig'))), [])
        if 'id' not in header:
            raise ValueError('history requires id')
    else:
        history = None
    result = review(read_table(data['manifest']),history,plan)
    obj = {'format':1,'inputs':{k:digest(v) for k,v in data.items()},
           'tool_sha256':digest(Path(__file__).read_bytes())}
    result['fingerprint'] = obj
    if verify:
        if read_json(verify.read_bytes())!=obj:
            result['status'] = 'FAIL'
            result['errors'].append('fingerprint_changed')
        else:
            result['lock_matches'] = True
    if create:
        if result['status']!='PASS':
            result['lock_created'] = False
        else:
            with create.open('x',encoding='utf8',newline='\n') as w:
                w.write(json.dumps(obj,sort_keys=True,indent=2)+'\n')
            result['lock_created'] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--history',type=Path)
    g = parser.add_mutually_exclusive_group()
    g.add_argument('--write-lock',type=Path)
    g.add_argument('--check-lock',type=Path)
    a = parser.parse_args()
    try:
        result = lock_action({'manifest':a.manifest,'plan':a.plan,'history':a.history},
                             a.write_lock,a.check_lock)
    except (ValueError,OSError,csv.Error) as e:
        parser.error(str(e))
    print(json.dumps(result,indent=2,ensure_ascii=False))
    return {'PASS':0,'FAIL':1,'INCOMPLETE':2}[result['status']]


if __name__=='__main__':
    sys.exit(main())
