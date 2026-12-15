from joint import join,need,D,dump,sha
from mix import law
from collections import Counter,defaultdict
import io,csv,sys,json
from eligibility import recount,collect

def rows_csv(rows):
    f=io.StringIO();csv.writer(f,lineterminator='\n').writerows(rows);return f.getvalue().encode()

def split(rows):
    by={};pairs=defaultdict(list);ranks={}
    for r in rows:
        h=r['sha'];g=r['graph'];rank=(h,r['id']);v=r['main'];key=(g,v)
        if h in by:need((g,v,r['targets'])==(by[h]['graph'],by[h]['main'],by[h]['targets']),'collision')
        else:by[h]=r
        pairs[g].append(v);ranks[key]=min(rank,ranks.get(key,rank))
    basis=sorted(y for x,y in ranks.values());need(len(basis)==len(set(basis))==len(ranks));need(set(ranks)=={(r['graph'],r['main']) for r in rows if r['id']in basis})
    return list(by.values()),pairs,basis

def count(rows):
    c=defaultdict(Counter);counts=Counter();events=Counter();ms=Counter();n=0
    for r in rows:
        main=[];seen=set()
        for i,j,role,v,why,tag in r['targets']:
            need((i,j) not in seen and v in ('verified','unknown') and role in ('output','intermediate'));seen.add((i,j))
            k=('main' if not i else 'helper')+'_'+role;c[k][v]+=1;counts[v]+=1;n+=1
            if k=='main_output':main.append(v)
            if v=='unknown':events[tag]+=1
        need(main==[r['main']],'main / targets mismatch');ms[main[0]]+=1
    return dict(n=len(rows),main=dict(ms),targets=n,roles={k:{v:r[v]for v in ('verified','unknown')}for k,r in c.items()},confirmed=counts['verified'],open_static=counts['unknown'],steps=dict(events),compiler_warned=sum(q['warnings']>0 for q in rows))

def tabulate(rows):
    need(len(rows)==len({r['id'] for r in rows})==108);unique,allpairs,basis=split(rows);_,dedup,_=split(unique)
    groups={k:{r['graph'] for r in rows if r['group']==k}for k in ('A','fold','inline')};need(groups['fold']==groups['inline'] and groups['A'].isdisjoint(groups['fold']),'graphs')
    def calc(d):return law([(x.count('unknown'),x.count('verified'))for x in d.values()])
    return dict(units=dict(source=count(rows),acir=count(unique)),laws=dict(source=calc(allpairs),acir=calc(dedup)),graph_counts={k:len(a)for k,a in groups.items()},classes=len(dedup),mixed=sum(len(set(v))>1 for v in dedup.values()),basis=basis,paired_provenance=recount(collect()))

def generate():
    records=join();r=tabulate(records);reps=set(r['basis']);repkeys={r['graph'] for r in records};codes={k:f'F{i:02}'for i,k in enumerate(sorted(repkeys),1)}
    table=[['id','sha256_acir','class','static_main','representation','selected_pair','normal_form','sha256_source']]
    ledger=[['id','sha256_acir','function','witness','role','old_status','old_reason','proof_family','proof_step']]
    for t in records:
        k=t['id'];g=t['graph'];h=t['sha'];table.append([k,h,codes[g],t['main'],t['group'],int(k in reps),g,t['src']]);
        for i,j,y,v,w,z in t['targets']:ledger.append([k,h,i,j,y,v,w,'018'if t['group']=='A'else '009',z])
    bins=[['n_verified','ways_acir','ways_source']]+[[n,a,b]for n,(a,b) in enumerate(zip(r['laws']['acir']['ways'],r['laws']['source']['ways'],strict=True))]
    return {'units.csv':rows_csv(table),'targets.csv':rows_csv(ledger),'choice.csv':rows_csv(bins),'summary.json':dump(r)}
if __name__=='__main__':
    for k,b in generate().items():
        if sys.argv[1:]==['freeze']:(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k);print(k,len(b),sha(b))
