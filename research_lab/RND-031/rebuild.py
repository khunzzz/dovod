"""Link the display driver against a trusted, pinned Noir checkout. No network."""
import argparse
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from corpus import REV, digest, need


def libraries(messages):
    found={}
    for name in ('arbitrary','noir_ast_fuzzer'):
        paths={Path(f) for m in messages if m.get('reason')=='compiler-artifact'
               and m['target']['name']==name for f in m['filenames'] if f.endswith('.rlib')}
        need(len(paths)==1,'expected one library: '+name)
        found[name]=paths.pop()
    return found


def build(repo,output):
    repo=repo.resolve(strict=True)
    out=output.absolute()
    need(not out.exists() and not out.is_symlink(),'new binary path required')
    need(out.parent.is_dir() and not out.parent.resolve().is_relative_to(repo),'external output directory required')
    pins=json.loads((D/'build.json').read_bytes())
    def git(*args):
        return sp.check_output(['git',*args],cwd=repo,text=True).strip()
    def inspect():
        need(git('rev-parse','HEAD')==REV==pins['revision'],'Noir revision')
        need(not git('status','--porcelain','--untracked-files=no'),'modified checkout')
        need(digest((repo/'Cargo.lock').read_bytes())==pins['lock'],'Cargo.lock')
    inspect()
    info=sp.check_output(['rustc','-Vv'],cwd=repo,text=True).splitlines()
    need('release: '+pins['rustc'] in info and 'host: '+pins['target'] in info,'toolchain')
    env=dict(os.environ,CARGO_BUILD_JOBS='2',CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_DEV_INCREMENTAL='false')
    cmd=['cargo','build','--offline','--locked','-p','noir_ast_fuzzer','--example','sample','--message-format=json']
    data=sp.check_output(cmd,cwd=repo,env=env,timeout=1800)
    messages=[json.loads(line) for line in data.splitlines()]
    libs=libraries(messages)
    native=sorted({link for m in messages for link in m.get('linked_paths',[]) if link.startswith('native=')})
    paths={p.parent for p in libs.values()}
    need(len(paths)==1,'dependency roots')
    args=['rustc','--edition=2024','-D','warnings','-L','dependency='+str(paths.pop())]
    for link in native:
        args+=['-L',link]
    for name,path in libs.items():
        args+=['--extern',name+'='+str(path)]
    with tempfile.TemporaryDirectory(dir=out.parent) as scratch:
        temp=Path(scratch)/'print_ast'
        # Keep the source filename relative, as in the frozen initial build.
        need(sp.check_output(['rustc','-Vv'],cwd=D,text=True).splitlines()==info,'driver toolchain')
        sp.run([*args,'print_ast.rs','-o',temp],cwd=D,env=env,check=True,timeout=180)
        inspect()
        os.link(temp,out)
    actual={p.name:digest(p.read_bytes()) for p in libs.values()}
    print('library hashes match:',actual==pins['libraries'])
    print('binary SHA-256:',digest(out.read_bytes()),'original:',digest(out.read_bytes())==pins['driver'])


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('checkout',type=Path)
    ap.add_argument('new_binary',type=Path)
    args=ap.parse_args()
    build(args.checkout,args.new_binary)
