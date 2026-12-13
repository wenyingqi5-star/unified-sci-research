"""Verify response coverage, precise edits and linked evidence. One comment per line."""
import re
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from research_io import checked,member,record,collection,useful,require,key_ok,run_cli
from evidence import verify_text

STATES={'resolved','partial','open','disagree'}


def unique_line(text,snippet,context):
    useful(snippet,context)
    require('\n' not in snippet and '\r' not in snippet,context+': expect one line')
    lines=[i for i,t in enumerate(text.splitlines(),1) if snippet in t]
    require(len(lines)==1 and text.count(snippet)==1,context+': anchor absent or ambiguous')
    return lines[0]


def parse(text,answer=False):
    # Non-heading prose cannot be silently ignored.
    result={}
    for line,row in enumerate(text.splitlines(),1):
        row=row.strip()
        if not row or row.startswith('#'):
            continue
        m=re.fullmatch(r'\[([A-Za-z][\w.-]*)\]\s+(.+)',row,flags=re.ASCII)
        require(m and key_ok(m[1]),'untagged comment or response at line '+str(line))
        key,msg=m[1],m[2].strip()
        require(key not in result and not re.search(r'\[[A-Za-z][\w.-]*\]',msg),'duplicate or combined tag '+key)
        if answer:
            parsed=re.fullmatch(r'\((resolved|partial|open|disagree)\)\s+(.+)',msg)
            require(parsed,key+' needs an explicit disposition')
            result[key]=(parsed[1],useful(parsed[2],key+' reply'),line)
        else:
            result[key]=(useful(msg,key+' comment'),line)
    require(result,'empty review or response')
    return result


def verify(spec,root):
    docnames=('previous','current','review','response')
    record(spec,('version','ledger','items',*docnames))
    require(type(spec['version']) is int and spec['version']==1,'unsupported format')
    ledger,log=checked(root,spec['ledger'])
    numeric={x['id']:x for x in ledger.get('checks',[])}
    claims={x['id']:x for x in ledger.get('claims',[])}
    texts=[member(root,spec[k]).decode('utf-8-sig') for k in docnames]
    previous,current,review,response=texts
    require(all(x.strip() for x in texts),'empty revision artifact')
    responses=parse(response,True)
    comments=parse(review)
    require(set(comments)==set(responses),'missing or additional replies')
    report={}
    for item in collection(spec['items'],'items'):
        record(item,('id','state','evidence','remaining'),('old','new','numbers'))
        key,state=item['id'],item['state']
        require(key_ok(key) and key in comments and key not in report,'duplicate or unknown comment '+str(key))
        require(state in STATES and responses[key][0]==state,key+': response status mismatch')
        remain=item['remaining']
        ids=item['evidence']
        require(isinstance(ids,list) and len(ids)==len(set(ids)),key+': duplicate evidence')
        for ref in ids:
            require(ref in log['crosschecks'] and (ref in numeric or ref in claims),key+': missing evidence '+str(ref))
            if ref in claims and state=='resolved':
                require(claims[ref]['class']!='open',key+': unresolved evidence')
        if state=='resolved':
            require(remain=='' and ids,key+': evidence required, no pending action allowed')
        else:
            useful(remain,key+' remaining action or rationale')
            require(remain in responses[key][1],key+': unresolved issue not stated in response')
        if state in ('resolved','partial'):
            require(ids and 'old' in item and 'new' in item,key+': missing edit or evidence')
        require(('old' in item)==('new' in item),key+': incomplete edit')
        oldline=newline=None
        if 'old' in item:
            old,new=item['old'],item['new']
            oldline=unique_line(previous,old,key+' earlier text')
            newline=unique_line(current,new,key+' revised text')
            require(old!=new and new not in previous,key+': unchanged passage')
            if state=='resolved':
                require(old not in current,key+': previous wording retained')
        numbers=item.get('numbers',{})
        require(isinstance(numbers,dict) and set(numbers)=={i for i in ids if i in numeric},
                key+': supply one revised sentence for each quantitative check')
        locations={}
        for ref,anchor in numbers.items():
            locations[ref]=unique_line(current,anchor,key+' '+ref)
            # The internal ledger may be in a different language. Verify the original
            # anchor verbatim in the ledger and the new language in the revision file.
            test={k:v for k,v in numeric[ref].items() if k!='anchor'}
            verify_text('['+ref+'] '+anchor,ref,test,True)
        report[key]=dict(state=state,comment_line=comments[key][1],response_line=responses[key][2],
                        old_line=oldline,new_line=newline,numeric_lines=locations,evidence=ids)
    require(set(report)==set(comments),'untracked reviewer comment')
    return {'status':'PASS','stage':ledger['stage'],'items':report,
            'pending':[k for k,r in report.items() if r['state'] in ('partial','open')],
            'disagreements':[k for k,r in report.items() if r['state']=='disagree'],
            'warnings':log['warnings'],'scope':'Coverage and registered edits only. Review scientific meaning, tone and adequacy manually.'}


if __name__=='__main__':
    raise SystemExit(run_cli(__doc__,verify))
