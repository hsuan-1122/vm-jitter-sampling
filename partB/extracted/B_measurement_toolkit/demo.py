"""Reproduce the labeled model examples and figures in a fresh output directory."""
import argparse
from pathlib import Path
from common import save_json
from simulate import generate
from compare import compare
from theory import make_theory
import json

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',required=True,help='Must not already exist')
    out=Path(p.parse_args().out)
    out.mkdir(parents=True,exist_ok=False)
    paths=[]
    for label,sigma in [('model_20us',20),('model_5us',5)]:
        for repeat in range(1,4):
            path=generate(out/f'{label}_r{repeat}',sigma_us=sigma,seed=40+repeat,label=label)
            meta=json.loads((path/'metadata.json').read_text(encoding='utf-8'))
            meta['repeat']=repeat
            save_json(path/'metadata.json',meta)
            paths.append(path)
    compare(paths,out/'comparison')
    make_theory(out/'theory')
    print(f'Model-only results written to {out}')

if __name__=='__main__':main()
