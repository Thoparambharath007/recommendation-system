"""Merge the systematic corpus with MiroFish-authored queries."""
import argparse, json
from pathlib import Path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--coverage', required=True)
    parser.add_argument('--mirofish', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    coverage = json.loads(Path(args.coverage).read_text(encoding='utf-8'))
    mirofish = json.loads(Path(args.mirofish).read_text(encoding='utf-8'))
    seen, merged, dropped = set(), [], []
    for case in mirofish + coverage:
        key = ' '.join(case['query'].lower().split())
        if key in seen:
            dropped.append({'id': case['id'], 'query': case['query'], 'duplicate_of_category': case['category']})
            continue
        seen.add(key)
        merged.append(case)
    ids = [c['id'] for c in merged]
    if len(ids) != len(set(ids)):
        raise ValueError('duplicate case ids')
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'coverage': len(coverage), 'mirofish': len(mirofish), 'merged': len(merged),
                      'duplicate_queries': dropped}, indent=2, ensure_ascii=False))

if __name__ == '__main__':
    main()
