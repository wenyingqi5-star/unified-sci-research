"""Read registered local files and re-run the evidence checks. Python 3.10+."""
import json
from pathlib import Path
from evidence import audit, digest, key_ok, read_json, require, text_field


def record(obj,required,optional=()):
    require(isinstance(obj,dict),'object expected')
    missing=set(required)-set(obj)
    extra=set(obj)-set(required)-set(optional)
    require(not missing,'missing fields '+', '.join(sorted(missing)))
    require(not extra,'unexpected fields '+', '.join(sorted(extra)))
    return obj


def member(root,entry):
    record(entry,('path','sha256'))
    require(text_field(entry['path']),'missing path')
    path=Path(entry['path'])
    require(not path.is_absolute() and not path.drive and '..' not in path.parts,'relative path required')
    resolved=(root/path).resolve(strict=True)
    require(resolved.is_relative_to(root) and resolved.is_file(),'file outside root or invalid file')
    raw=resolved.read_bytes()
    require(digest(raw)==entry['sha256'],'hash changed '+str(path))
    return raw


def useful(x,name):
    require(text_field(x) and x==x.strip(),name+' must have text and no outer whitespace')
    return x


def collection(arr,tag):
    require(isinstance(arr,list) and arr,'nonempty '+tag+' needed')
    return arr


def checked(root,entry):
    spec=read_json(member(root,entry))
    results=audit(spec,root)
    require(results['status']=='PASS','ledger conflict '+str(results['errors'])[:380])
    return spec,results


def run_cli(describe,func):
    import argparse
    ap=argparse.ArgumentParser(description=describe)
    ap.add_argument('manifest',type=Path)
    ap.add_argument('--root',type=Path)
    args=ap.parse_args()
    try:
        buf=args.manifest.read_bytes()
        root=(args.root or args.manifest.parent).resolve(strict=True)
        result=func(read_json(buf),root)
        result['manifest_sha256']=digest(buf)
    except (ValueError,KeyError,TypeError,OSError,AttributeError,IndexError,OverflowError,RuntimeError) as exc:
        result={'status':'FAIL','errors':[str(exc)]}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(result['status']=='FAIL')
