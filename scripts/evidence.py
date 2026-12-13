"""Offline source ledger, table recalculation and tagged manuscript checks (Python 3.10+).

A pass certifies the declared crosschecks, never factual support or originality.
Only reads listed local files under the specified root, never follows URLs.
"""
import argparse
import csv
from decimal import Decimal, InvalidOperation
from fractions import Fraction as F
from pathlib import Path
import json
import re
import sys
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import split_guard as sg
from split_guard import digest, read_json, read_table, text_field


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key_ok(s):
    return isinstance(s, str) and bool(re.fullmatch('[A-Za-z][A-Za-z0-9._-]{0,60}',s))


def identity(x):
    value = x.strip().casefold()
    u = urlsplit(value)
    if u.hostname in ('doi.org','www.doi.org','dx.doi.org'):
        return unquote(u.path).lstrip('/').casefold()
    return re.sub(r'^doi:\s*','',value)


def number(value):
    require(isinstance(value,str) and len(value)<=90, 'numeric strings required')
    try:
        d = Decimal(value)
    except InvalidOperation as err:
        raise ValueError('invalid numeric cell') from err
    require(d.is_finite() and abs(d.adjusted())<=500, 'non-finite or unbounded cell')
    return F(d)


def selected(table, item):
    where = item['where']
    require(isinstance(where,dict) and all(isinstance(v,str) for v in where.values()),
            'where must contain exact CSV strings')
    require(table and set(where)<=set(table[0]),'table empty or filter column missing')
    rows = [r for r in table if all(r[k]==v for k,v in where.items())]
    require(rows,'no matching row')
    if item['op'] in ('cell','ratio'):
        require(len(rows)==1,'selection is not unique')
    else:
        keys = item['keys']
        require(isinstance(keys,list) and keys and set(keys)<=set(rows[0]),'invalid grouping keys')
        ids = [tuple(r[k].strip() for k in keys) for r in rows]
        require(all(all(key) for key in ids) and len(set(ids))==len(rows),
                'blank or duplicate grouping key')
    return rows


def recalc(table, item):
    """All arithmetic until display rounding is rational. Display uses half-up."""
    op = item['op']
    require(op in ('cell','ratio','count','sum','mean','share'),'unknown computation')
    rows = selected(table,item)
    fraction = None
    if op=='count':
        value = F(len(rows))
    elif op=='ratio':
        num,den = [number(rows[0][item[k]]) for k in ('numerator','denominator')]
        require(num.denominator==den.denominator==1 and 0<=num<=den and den>0,'invalid counts')
        fraction = f'{num}/{den}'
        value = num/den
    else:
        values = [number(r[item['field']]) for r in rows]
        if op=='share':
            require(set(values)<={F(0),F(1)},'share needs binary indicators')
            fraction = f'{sum(values)}/{len(values)}'
        value = sum(values,F(0))/(len(values) if op in ('mean','share') else 1)
    if fraction is not None:
        require(item.get('fraction')==fraction,'count mismatch, computed '+fraction)
    else:
        require('fraction' not in item,'unexpected count fraction')
    report = item['reported']
    require(isinstance(report,str) and re.fullmatch(r'-?(?:0|[1-9][0-9]{0,30})(?:\.[0-9]{1,15})?%?',report),
            'reported must be a decimal string with optional %')
    raw = report.removesuffix('%')
    percent = report.endswith('%')
    if op=='count':
        require(report==str(len(rows)), 'count mismatch')
    if op in ('ratio','share'):
        require(percent,'ratio and share require percent units')
    places = len(raw.partition('.')[2])
    step = 10**places
    scaled = value*step*(100 if percent else 1)
    mag = abs(scaled)
    nearest = (2*mag.numerator+mag.denominator)//(2*mag.denominator)
    nearest = nearest if scaled>=0 else -nearest
    require(number(raw)==F(nearest,step),'value or unit mismatch at requested precision')
    return {'rows':len(rows),'reported':report,'fraction':fraction,
            'exact':str(value) if len(str(value))<=250 else 'long rational'}


def check_line(text, key):
    marker = '['+key+']'
    lines = [(n,s) for n,s in enumerate(text.splitlines(),1) if marker in s]
    require(len(lines)==1 and lines[0][1].count(marker)==1,
            'need exactly one manuscript marker '+marker)
    n,line = lines[0]
    require(line.strip().startswith(marker),'one record per line, marker must lead line '+str(n))
    return n,line


def verify_text(doc,key,item,numeric):
    n,line = check_line(doc,key)
    tokens = re.findall(r'\[([^\]\n]+)\]',line)[1:]
    if not numeric:
        require(all(key_ok(x) for x in tokens),'use one citation per bracket at line '+str(n))
        require(item['statement'] in line, 'statement mismatch at line '+str(n))
        refs = set(tokens)
        require(len(refs)==len(tokens),'repeated citation at line '+str(n))
        require(set(item['sources'])==refs, 'citation mismatch at line '+str(n))
    else:
        require(not tokens,'multiple markers at line '+str(n))
        cleaned = re.sub(r'([+\-])\s+(?=\d)',r'\1',line.replace('−','-').replace('－','-'))
        require(cleaned.count('%')+cleaned.count('％')==int(item['reported'].endswith('%')),
                'multiple or mismatched percentage units at line '+str(n))
        val = re.escape(item['reported'])
        regex = r'(?<![0-9.,+/%−-])'+val+r'(?![0-9%％/]|[.,][0-9]|\s+[%％])'
        require(re.search(regex,cleaned),'number or unit missing at line '+str(n))
        if 'fraction' in item:
            num,den = item['fraction'].split('/')
            pattern = r'(?<![0-9.,+-])'+num+r'\s*/\s*'+den+r'(?![0-9%％]|[.,][0-9])'
            require(re.search(pattern,cleaned),'denominator mismatch at line '+str(n))
            require(len(re.findall(r'\d+\s*/\s*\d+',cleaned))==1,'ambiguous fraction at line '+str(n))
        if 'metric' in item['where']:
            label = re.escape(item['where']['metric'])
            if item['where']['metric'] in ('AP','AUROC'):
                require(set(re.findall(r'\b(?:AP|AUROC)\b',line,re.ASCII))=={item['where']['metric']},
                        'ambiguous metric at line '+str(n))
            require(re.search(r'(?<![A-Za-z0-9_])'+label+r'(?![A-Za-z0-9_])',line),
                    'metric missing at line '+str(n))
        if 'anchor' in item:
            require(text_field(item['anchor']) and item['anchor'] in line,
                    'manuscript anchor mismatch at line '+str(n))
    return n


def verify_confirmatory(spec, data, tables, in_use):
    """Check fingerprint and analytic population against the frozen metadata, not raw series."""
    info=spec.get('confirmation')
    require(isinstance(info,dict),'confirmatory results require a locked split and history')
    require(set(info)=={'plan','manifest','history','lock','units'},'invalid confirmation fields')
    keys={k:info[k] for k in ('plan','manifest','history')}
    inputs={k:digest(data[v]) for k,v in keys.items()}
    plan=read_json(data[info['plan']])
    require(isinstance(plan,dict),'bad protocol')
    fingerprint={'format':1,'inputs':inputs,
                 'tool_sha256':digest(Path(sg.__file__).read_bytes())}
    require(read_json(data[info['lock']])==fingerprint,'split fingerprint mismatch')
    rows=read_table(data[info['manifest']])
    history=read_table(data[info['history']])
    r=sg.review(rows,history,plan)
    require(r['status']=='PASS','split not verified')
    ids={row['id'].strip().casefold() for row in rows if row['role'].strip().casefold()=='eval'}
    in_use.update([*keys.values(),info['lock']])
    registered={item['file'] for item in spec.get('checks',[])}
    units=info['units']
    require(isinstance(units,dict) and units,'declare unit IDs in a results table')
    for table,col in units.items():
        require(table in registered,'unit table must contribute a reported check')
        if table not in tables:
            tables[table]=read_table(data[table])
        actual={r[col].strip().casefold() for r in tables[table]}
        require(actual==ids,'result IDs differ from approved evaluation population')
    return r


def audit(spec,root):
    require(isinstance(spec,dict) and spec.get('version')==1,'expected evidence schema 1')
    require(spec.get('stage') in ('synthetic','exploratory','confirmatory'),'stage must be explicit')
    allowed = {'version','stage','files','document','sources','claims','checks','confirmation'}
    require(not set(spec)-allowed,'unknown top-level field')
    root = Path(root).resolve(strict=True)
    problems, warnings, checks = [], [], {}
    data, tables, in_use = {}, {}, set()
    files = spec.get('files',{})
    require(isinstance(files,dict),'files must be a dictionary')
    for name,desc in files.items():
        require(key_ok(name) and isinstance(desc,dict),'bad file record')
        rel = Path(desc['path'])
        require(not rel.is_absolute() and '..' not in rel.parts and not rel.drive,
                'use paths relative to root')
        path = (root/rel).resolve(strict=True)
        require(path.is_relative_to(root) and path.is_file(),'file outside root or invalid type')
        raw = path.read_bytes()
        if digest(raw)!=desc['sha256']:
            problems.append(name+': file hash mismatch')
        else:
            data[name]=raw
    split_status=None
    if spec['stage']=='confirmatory':
        split_status=verify_confirmatory(spec,data,tables,in_use)
        warnings.extend(split_status['warnings'])
    else:
        require('confirmation' not in spec,'only confirmatory stage takes a lock')
    doc = ''
    if 'document' in spec:
        doc = data.get(spec['document'],b'').decode('utf-8-sig')
        require(doc.strip(),'missing or changed document')
        in_use.add(spec['document'])
    for k in ('sources','claims','checks'):
        require(isinstance(spec.get(k,[]),list),k+' must be an array')
    require(spec.get('claims') or spec.get('checks'),'at least one check or claim is required')
    used, seen_doi, seen_title, sources = set(), set(), set(), {}

    def claim_id(r):
        k = r['id']
        require(key_ok(k) and k not in used,'duplicate or invalid ID')
        used.add(k)
        return k

    for r in spec.get('sources',[]):
        require(isinstance(r,dict),'expected a source object')
        try:
            key = claim_id(r)
            for col in ('title','url','version','locator'):
                require(text_field(r[col]),'missing '+col)
            u=urlsplit(r['url'])
            require(u.scheme in ('https','http') and u.hostname, 'invalid source URL')
            require(r['level'] in ('full','excerpt','abstract','metadata'),'unknown evidence level')
            title = re.sub(r'\W+','',r['title'].casefold())
            require(title,'title has no text')
            if title in seen_title:
                warnings.append(key+': repeated title, check version')
            seen_title.add(title)
            inferred = identity(r['url']) if u.hostname in ('doi.org','www.doi.org','dx.doi.org') else ''
            doi = identity(r.get('doi','') or inferred)
            if doi:
                require(re.fullmatch(r'10\.\d{4,9}/\S+',doi),'invalid DOI')
                require(not inferred or inferred==doi,'DOI and link disagree')
                require(doi not in seen_doi,'duplicate DOI '+doi)
                seen_doi.add(doi)
            sources[key]=r
        except (KeyError,ValueError,TypeError,AttributeError) as e:
            problems.append(f"{r.get('id','?')}: {e}")
    for r in spec.get('claims',[]):
        require(isinstance(r,dict),'expected a claim object')
        try:
            k = claim_id(r)
            for field in ('statement','overlap','delta','falsifier'):
                require(text_field(r[field]),'missing '+field)
            kind = r['class']
            require(kind in ('inherited','derived','candidate','open','contradicted'),
                    'classification must preserve uncertainty')
            cites = r['sources']
            require(isinstance(cites,list) and cites and len(set(cites))==len(cites),
                    'empty or duplicate citation')
            for s in cites:
                require(s in sources,'unresolved reference '+str(s))
                if sources[s]['level'] in ('abstract','metadata'):
                    require(kind=='open','weak evidence must remain open')
            if kind=='open':
                warnings.append(k+': unresolved claim')
            if re.search(r'首次|首创|唯一解|全球首个|\b(?:first ever|first to|the first)\b',r['statement'],re.I):
                raise ValueError('priority assertion requires manual review')
            checks[k]={'class':kind,'cites':cites}
            if doc:
                checks[k]['line']=verify_text(doc,k,r,False)
        except (KeyError,ValueError,TypeError,AttributeError) as e:
            problems.append(f"{r.get('id','?')}: {e}")
    for r in spec.get('checks',[]):
        require(isinstance(r,dict),'expected a check object')
        try:
            k = claim_id(r)
            name = r['file']
            in_use.add(name)
            require(name in data,'unknown or changed source table')
            if name not in tables:
                tables[name]=read_table(data[name])
            checks[k]=recalc(tables[name],r)
            if doc:
                checks[k]['line']=verify_text(doc,k,r,True)
        except (ValueError,KeyError,TypeError,csv.Error) as e:
            problems.append(f"{r.get('id','?')}: {e}")
    if doc:
        for n,line in enumerate(doc.splitlines(),1):
            match = re.match(r'^\s*\[([A-Za-z][A-Za-z0-9._-]{0,60})\]',line)
            if match and match[1] not in checks:
                problems.append('unregistered manuscript tag at line '+str(n))
    for name in sorted(set(files)-in_use):
        warnings.append(name+': unused input')
    if not doc:
        warnings.append('manuscript not supplied')
    return {'status':'FAIL' if problems else 'PASS','stage':spec['stage'],'errors':problems,
            'warnings':warnings,'crosschecks':checks,'manuscript_checked':bool(doc),
            'split_checked':split_status is not None,
            'manual_review':['source meaning','novelty','untagged prose','design appropriateness']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('ledger',type=Path)
    p.add_argument('--root',type=Path)
    args = p.parse_args()
    try:
        raw=args.ledger.read_bytes()
        result=audit(read_json(raw),args.root or args.ledger.parent)
        result['ledger_sha256']=digest(raw)
    except (KeyError,TypeError,ValueError,OSError,csv.Error) as e:
        result={'status':'FAIL','errors':[str(e)]}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(result['status']!='PASS')


if __name__=='__main__':
    sys.exit(main())
