"""Optional explicit local setup of the two pinned Linux x86-64 GPL archives."""
import hashlib,io,json,platform,sys,urllib.request,zipfile
from pathlib import Path
D=Path(__file__).resolve().parent
PINS=json.loads((D/'evidence/runtime.json').read_bytes())
ASSETS=json.loads((D/'sources/release-assets.json').read_bytes())
sha=lambda b:hashlib.sha256(b).hexdigest()

def accepted(out):return all((out/Path(k).relative_to('tools')).is_file() and sha((out/Path(k).relative_to('tools')).read_bytes())==v for k,v in PINS.items())

def extract(name,b,out):
    if name not in ('shared.zip','cvc5.zip') or sha(b)!=PINS['tools/'+name]:raise ValueError('wrong release')
    a=next(r for r in ASSETS if r['digest']=='sha256:'+sha(b));assert len(b)==a['size']
    which='tools/gpl/lib/' if name=='shared.zip' else 'tools/cvc5'
    files={k:v for k,v in PINS.items() if k.startswith(which) and not k.endswith('.zip')}
    out.mkdir(exist_ok=True)
    with (out/name).open('xb') as dst:dst.write(b)
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        for k,v in files.items():
            key=a['name'][:-4]+('/lib/' if name=='shared.zip' else '/bin/')+Path(k).name
            data=z.read(key)
            if sha(data)!=v:raise ValueError(key)
            target=out/Path(k).relative_to('tools');target.parent.mkdir(exist_ok=True,parents=True)
            with target.open('xb') as dst:dst.write(data)
            if name=='cvc5.zip':target.chmod(0o755)

if __name__=='__main__':
    if sys.argv[1:]!=['--download'] or platform.system()!='Linux' or platform.machine()!='x86_64':raise SystemExit('Use prepare6.py --download only on Linux x86-64')
    out=D/'tools';out.mkdir(exist_ok=False)
    for a in ASSETS:
        url=a['browser_download_url']
        if not url.startswith('https://github.com/cvc5/cvc5/releases/download/cvc5-1.3.1/'):raise ValueError('origin')
        with urllib.request.urlopen(url,timeout=150) as response:b=response.read(a['size']+1)
        extract('shared.zip' if 'shared' in a['name'] else 'cvc5.zip',b,out)
    if not accepted(out):raise ValueError('runtime')
    print('Local cvc5 1.3.1 runtime verified')
