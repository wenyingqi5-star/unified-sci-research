"""Exact small-sample audit of one time-series boundary with fixed model scores.

Scores increase with anomaly likelihood. Each metric compares A minus B.
Time subscripts are zero based. Input contains the evaluation portion only.
"""
import argparse
import csv
import hashlib
import io
import json
from fractions import Fraction as F
from itertools import groupby
from pathlib import Path


def runs(y):
    start = None
    for i, value in enumerate((*y, 0)):
        if value and start is None:
            start = i
        if not value and start is not None:
            yield start, i
            start = None


def moves(y, radius, relative=None, include_edges=False, min_length=2):
    """One endpoint on one original run. Leave a gap between neighboring events."""
    n = len(y)
    events = list(runs(y))
    for j, (lo, hi) in enumerate(events):
        if hi-lo < min_length or (not include_edges and (lo == 0 or hi == n)):
            continue
        cap = radius if relative is None else min(radius, int(relative*(hi-lo)))
        left = events[j-1][1]+1 if j else 0
        right = events[j+1][0]-1 if j+1 < len(events) else n
        for side, old, lower, upper in [('start', lo, left, hi-1),
                                         ('end', hi, lo+1, right)]:
            for direction in (-1, 1):
                limit = min(cap, old-lower if direction < 0 else upper-old)
                for step in range(1, limit+1):
                    delta = direction*step
                    a, b = sorted([old, old+delta])
                    z = list(y)
                    z[a:b] = [1-x for x in y[a:b]]
                    if 0 < sum(z) < n:
                        yield (j+1, side, old, delta), z


def grouping(scores):
    order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    return [tuple(g) for _, g in groupby(order, key=scores.__getitem__)]


def metrics(groups, labels):
    """Score ties are atomic for AP and worth one half for AUROC."""
    pos = sum(labels)
    neg = len(labels)-pos
    if not pos or not neg:
        raise ValueError('both classes required')
    seen = hit = twice = 0
    ap = F(0)
    for g in groups:
        v = sum(labels[i] for i in g)
        twice += (2*hit+v)*(len(g)-v)
        seen += len(g)
        hit += v
        ap += F(v*hit, seen)
    return {'AUROC': F(twice, 2*pos*neg), 'AP': ap/pos}


def simulate(y, scores_a, scores_b, radius=3, relative=None, include_edges=False,
             min_length=2, eps=F(1,10**12), margin=F(1,100), trace=False):
    eps, margin = F(str(eps)), F(str(margin))
    if relative is not None:
        relative = F(str(relative))
    if not (len(y) == len(scores_a) == len(scores_b)) or set(y) != {0,1}:
        raise ValueError('matching lengths and both binary classes required')
    if (type(radius) is not int or type(min_length) is not int or radius < 1 or
            min_length < 1 or not 0 <= eps < 1 or not 0 <= margin <= 1 or
            (relative is not None and relative < 0)):
        raise ValueError('invalid radius, minimum length, tolerance, margin or relative bound')
    names = ('AUROC','AP')
    ga, gb = [grouping([F(str(q)) for q in s]) for s in (scores_a,scores_b)]

    def evaluate(z):
        a, b = metrics(ga,z), metrics(gb,z)
        return {m:(a[m], b[m], a[m]-b[m]) for m in names}

    def sign(v):
        return int(v > eps)-int(v < -eps)

    def readable(rec):
        a,b,d = rec
        return dict(a=str(a),b=str(b),gap=str(d),winner={-1:'B',0:'tie',1:'A'}[sign(d)])

    def witness(key,rec):
        event,side,old,delta = key
        return dict(event=event,side=side,old=old,delta=delta,new=old+delta,
                    distance=abs(delta),**readable(rec))

    initial = evaluate(y)
    summary = {m:dict(baseline=readable(initial[m]),reversals=0,new_ties=0,
                      unties=0,both_margin=0,minimum=None,first_margin=None,
                      first_tie=None,first_untie=None,recovery=None) for m in names}
    flipped = {}
    entries = []
    total = 0
    for key,z in moves(y,radius,relative,include_edges,min_length):
        total += 1
        rec = evaluate(z)
        if trace:
            entries.append(dict(event=key[0],side=key[1],old=key[2],delta=key[3],
                                values={m:readable(rec[m]) for m in names}))
        for m in names:
            row = summary[m]
            gap0, gap = initial[m][2], rec[m][2]
            s0, s = sign(gap0), sign(gap)
            ray = (m, key[0], key[1], key[3]>0)

            def note(k):
                if row[k] is None or abs(key[3]) < row[k]['distance']:
                    row[k] = witness(key,rec[m])

            if s*s0 < 0:
                row['reversals'] += 1
                note('minimum')
                if min(abs(gap0),abs(gap)) >= margin:
                    row['both_margin'] += 1
                    note('first_margin')
                if ray not in flipped:
                    flipped[ray] = witness(key,rec[m])
            elif s0 and not s:
                row['new_ties'] += 1
                note('first_tie')
            elif s and not s0:
                row['unties'] += 1
                note('first_untie')
            elif s0 and s == s0 and ray in flipped and row['recovery'] is None:
                row['recovery'] = [flipped[ray],witness(key,rec[m])]
    for row in summary.values():
        row['status'] = ('no_legal_move' if total == 0 else
                         'original_tie' if row['baseline']['winner']=='tie' else
                         'reversal' if row['minimum'] else 'none_within_budget')
        row['uniform_fraction'] = str(F(row['reversals'],total)) if total else None
    out = dict(n=len(y),positive=sum(y),moves=total,metrics=summary,
               policy=dict(radius=radius,relative=str(relative) if relative is not None else None,
                           include_edges=include_edges,min_length=min_length,
                           tolerance=str(eps),margin=str(margin),indices='zero-based half-open'))
    if trace:
        out['trace'] = entries
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv',type=Path)
    p.add_argument('--scores',nargs=2,default=['A','B'])
    p.add_argument('--radius',type=int,default=3)
    p.add_argument('--relative',type=F)
    p.add_argument('--min-length',type=int,default=2)
    p.add_argument('--include-edges',action='store_true')
    p.add_argument('--tolerance',type=F,default=F(1,10**12))
    p.add_argument('--margin',type=F,default=F(1,100))
    p.add_argument('--trace',action='store_true')
    opt = p.parse_args()
    try:
        data = opt.csv.read_bytes()
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True)
        headers = reader.fieldnames or []
        columns = ['Label', *opt.scores]
        if (len(set(columns))!=3 or len(headers)!=len(set(headers)) or
                not set(columns).issubset(headers)):
            raise ValueError('need distinct columns Label and two score names')
        rows = list(reader)
        if any(None in r or None in r.values() for r in rows):
            raise ValueError('malformed CSV row')
        labels = [int(r['Label']) for r in rows]
        result = simulate(labels,*[[F(r[k]) for r in rows] for k in opt.scores],
                          radius=opt.radius,relative=opt.relative,include_edges=opt.include_edges,
                          min_length=opt.min_length,eps=opt.tolerance,margin=opt.margin,trace=opt.trace)
        result.update(scores=opt.scores,input_sha256=hashlib.sha256(data).hexdigest(),
                      script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    except (csv.Error, OSError, ValueError, ZeroDivisionError) as e:
        p.error(str(e))
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))


if __name__ == '__main__':
    main()
