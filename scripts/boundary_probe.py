"""Finite single-boundary stress test. Python 3.10+, standard library only."""
import argparse
import csv
import hashlib
import io
import itertools
import json
from decimal import Decimal
from pathlib import Path


def prepare(x, warmup):
    prefix = [0]
    for v in x:
        prefix.append(prefix[-1] + v)
    scores = {}
    for w in (0, 1, 6, 12, 24, 48):
        name = f'past{w}' if w else 'reference'
        scores[name] = [abs(x[i] * (w or warmup) -
                            (prefix[i] - prefix[i-w] if w else prefix[warmup]))
                        for i in range(warmup, len(x))]
    out = {}
    for name, values in scores.items():
        order = sorted(range(len(values)), key=values.__getitem__, reverse=True)
        out[name] = [tuple(g) for _, g in itertools.groupby(order, values.__getitem__)]
    return out


def metrics(groups, y):
    # Traverse tied thresholds together. Concordant pairs get full credit.
    p = tp = seen = twice = 0
    weighted = 0.0
    for group in groups:
        p = sum(y[i] for i in group)
        twice += (2*tp + p) * (len(group)-p)
        tp += p
        seen += len(group)
        if p:
            weighted += p * tp / seen
    if tp == 0 or tp == seen:
        raise ValueError('Need both labels')
    return {'AUROC': twice / (2*tp*(seen-tp)), 'AP': weighted/tp}


def variants(y, radius, offset):
    edges = [i for i in range(len(y)+1)
             if (y[i-1] if i else 0) != (y[i] if i < len(y) else 0)]
    for distance in range(1, radius+1):
        for j, old in enumerate(edges):
            low = edges[j-1]+1 if j else 0
            high = edges[j+1]-1 if j+1 < len(edges) else len(y)
            for shift in (-distance, distance):
                new = old + shift
                if not low <= new <= high:
                    continue
                test = y.copy()
                a, b = sorted((old, new))
                test[a:b] = [1-v for v in test[a:b]]
                if 0 < sum(test) < len(test):
                    yield {'event': j//2+1, 'edge': 'end' if j%2 else 'start',
                           'old': old+offset, 'delta': shift}, test


def sign(v):
    return int(v > 1e-12) - int(v < -1e-12)


def probe(x, labels, warmup, radius):
    if not (48 <= warmup < len(x) and len(labels) == len(x) and radius >= 1):
        raise ValueError('Require matching lengths, warmup >= 48 and positive radius')
    if set(labels) != {0, 1}:
        raise ValueError('Expected binary labels')
    y = labels[warmup:]
    groups = prepare(x, warmup)
    def evaluate(ys):
        return {k: metrics(g, ys) for k, g in groups.items()}
    baseline = evaluate(y)
    pairs = list(itertools.combinations(groups, 2))
    witnesses = {m: {'reversal': {}, 'tie': {}, 'untie': {}} for m in ['AUROC','AP']}
    count = 0
    for change, test in variants(y, min(radius, len(y)), warmup):
        count += 1
        after = evaluate(test)
        for m in witnesses:
            for a, b in pairs:
                old = sign(baseline[a][m]-baseline[b][m])
                new = sign(after[a][m]-after[b][m])
                if old == new:
                    continue
                kind = 'reversal' if old*new < 0 else ('tie' if not new else 'untie')
                witnesses[m][kind].setdefault(a+' vs '+b,
                    dict(change, scores={a: after[a], b: after[b]}))
    return dict(n=len(x), warmup=warmup, radius=radius, positive=sum(y),
                variants=count, pairs=len(pairs), baseline=baseline, witnesses=witnesses)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--warmup', type=int, required=True)
    parser.add_argument('--radius', type=int, default=3)
    parser.add_argument('--scale', type=int, default=1000)
    args = parser.parse_args()
    if args.scale <= 0:
        parser.error('scale must be positive')
    raw = args.csv.read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''),strict=True)
    names = reader.fieldnames or []
    if (not {'Data','Label'} <= set(names) or len(names)!=len(set(names))
            or any(not key.strip() for key in names)):
        parser.error('expected distinct, nonempty column names including Data and Label')
    rows = list(reader)
    if not rows or any(None in r or None in r.values() for r in rows):
        parser.error('empty or malformed CSV record')
    if any(not Decimal(r['Data']).is_finite() for r in rows):
        parser.error('Data values must be finite')
    result = probe([round(Decimal(r['Data'])*args.scale) for r in rows],
                   [int(r['Label']) for r in rows], args.warmup, args.radius)
    result.update(sha256=hashlib.sha256(raw).hexdigest(), scale=args.scale)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
