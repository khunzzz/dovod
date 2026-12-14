"""Independent finite checks. Run python3 -B reviews/R1_check.py; stdout only."""
import hashlib, json, math, re
from pathlib import Path
from itertools import product, combinations
from collections import Counter
P=Path(__file__).resolve().parents[1]
assert __debug__
files=['01_THEOREM.md','groups/M.md','groups/V.md','02_PRIOR_ART.md','experiments/edges.py','experiments/synthesis.py','experiments/V_check.py','evidence/edges.json','evidence/synthesis.json','evidence/base.sha256','evidence/V_check.txt']
hashes={p:hashlib.sha256((P/p).read_bytes()).hexdigest() for p in files}
assert hashes[files[0]]=='5165e9d42c29be1c0b475d08edcc5abb2f8605a2e3d3dc7fdf5564bda5bb2835'
e=json.loads((P/files[7]).read_text()); s=json.loads((P/files[8]).read_text())
# Direct tables, including GF(4) via logarithms of its nonzero elements.
add=[]; sub=[]; mul=[]; inv=[]; pw=[]; A=range(0)
def field(q):
 global add,sub,mul,inv,pw,A
 A=range(q)
 add=[[i^j if q==4 else (i+j)%q for j in A] for i in A]
 sub=[[i^j if q==4 else (i-j)%q for j in A] for i in A]
 mul=[[(0 if not i*j else 1+(i+j-2)%3) if q==4 else i*j%q for j in A] for i in A]
 inv=[0]+[mul[i].index(1) for i in A[1:]]
 pw=[[1]* (q+2) for i in A]
 for i in A:
  for j in range(1,q+2):pw[i][j]=mul[pw[i][j-1]][i]
def rank(rows):
 # Eliminate from right to left; no shared code with the supplied scripts.
 piv={}
 for v in rows:
  while any(v):
   i=max(i for i,a in enumerate(v) if a)
   if i not in piv:
    piv[i]=[mul[inv[v[i]]][x] for x in v];break
   v=[sub[a][mul[v[i]][b]] for a,b in zip(v,piv[i])]
 return len(piv)
def ev(c,x):
 v=0
 for j,a in enumerate(c):v=add[v][mul[a][pw[x][j]]]
 return v
def indices(x):return [j for j in range(x.bit_length()) if x>>j&1]
def bits(E,L):return sum(1<<E.index(tuple(edge)) for edge in L)
# Truth masks of ALL formal coefficient vectors (constant ignored); compare
# weighted rank separately by linearity in f on monomials, not monic ratios.
seen=set(); totals=Counter(); gaps=[];unrestricted=[];extra=[];ex=[]; witnesses=[]
for row in e['rows']:
 q,k,d=[row[t] for t in ('q','k','d')]; field(q); seen.add((q,k,d))
 E=list(combinations(A,2)); N=len(E); G=1<<N; h=min(k,q-2); m=min(q-1,h+d)
 D=math.comb(m+1,2)-math.comb(m-h,2)
 def filt(T):return sum(1<<i for i,(u,v) in enumerate(E) if not(T>>u&1 or T>>v&1))
 F={T:filt(T) for T in range(1<<q) if T.bit_count()<=k}
 raw=set()
 for c in product(A,repeat=d):
  y=[ev((0,)+c,x) for x in A];raw.add(sum(1<<i for i,(u,v) in enumerate(E) if y[u]!=y[v]))
 masks={a&b for a in raw for b in F.values()};W=[]
 for T in F:
  g=[1]*q
  for t in indices(T):g=[mul[g[x]][sub[x][t]] for x in A]
  for j in range(1,d+1):W.append([mul[mul[g[u]][g[v]]][sub[pw[v][j]][pw[u][j]]] for u,v in E])
 assert rank(W)==D==row['numerical_rank']==row['D']
 # Construct b via index pairs, check that both numerical spaces coincide.
 B=[[sub[mul[pw[u][i]][pw[v][j]]][mul[pw[u][j]][pw[v][i]]] for u,v in E] for i,j in combinations(range(m+1),2) if i<=h]
 assert rank(W+B)==rank(B)==D
 # Independent DP for smallest subgraph with the SAME complete answer vector.
 cover=[sum(1<<j for j,t in enumerate(sorted(masks)) if t>>i&1) for i in range(N)]
 sig=[0]*G;best={}; need=[]; ranks=[]; extra_pairs=[]; strict=[]; trans=0
 for H in range(G):
  if H:sig[H]=sig[H&(H-1)]|cover[(H&-H).bit_length()-1]
  best[sig[H]]=min(best.get(sig[H],N),H.bit_count())
  need.append(min((need[H^(1<<i)] for i in indices(H) if sig[H^(1<<i)]==sig[H]),default=H.bit_count()))
  ranks.append(rank([[v[i] for v in B] for i in indices(H)]))
 for H in range(G):
  if ranks[H]==H.bit_count()>need[H]:strict.append(H)
  for i in indices(G-1-H):
   trans+=1; J=H|(1<<i);rise=ranks[J]>ranks[H]; can=sig[J]!=sig[H]
   assert not can or rise
   if rise and not can:extra_pairs.append((H,i))
 mb=max(need);assert mb==row['max_boolean']; J=bits(E,row['boolean_example']);assert need[J]==J.bit_count()==mb
 a=row['rank_greedy_extra'];b=row['rank_vs_minimal_boolean'];assert bool(extra_pairs)==bool(a) and bool(strict)==bool(b)
 if a:assert (bits(E,a[0]),E.index(tuple(a[1]))) in extra_pairs;extra.append([q,k,d]);witnesses.append([q,k,d,a])
 if b:assert bits(E,b) in strict
 if max(best.values())<mb:unrestricted.append([q,k,d,max(best.values()),mb])
 if mb<D:gaps.append([q,k,d,mb,D,len(best)])
 # Also check covering each actual first hit along the specified order.
 order=[i for i,(u,v) in enumerate(E) if v<=h]+[i for i,(u,v) in enumerate(E) if u<=h<v<=m]
 H=0
 for i in order:assert sig[H]!=sig[H|(1<<i)];H|=1<<i
 assert H.bit_count()==D
 mon=len(F)*(1+(q**d-1)//(q-1));assert (mon,len(masks),G,trans)==tuple(row[t] for t in ('monic_queries','masks','graphs','prefix_transitions'))
 totals.update(graph_instances=G,transitions=trans,monic=mon,mask_instances=len(masks),extra_transitions=len(extra_pairs))
 if (q,k,d) in [(4,1,2),(5,1,2),(5,1,3),(5,2,2)]:ex.append([q,k,d,mb,D,len(best),math.ceil(math.log2(len(best)))])
assert seen=={(q,k,d) for q in (2,3,4,5) for k in range(q) for d in range(1,q+1)}
assert (len(seen),totals['transitions'],totals['monic'])==(len(e['rows']),e['sum_transitions'],e['sum_queries']) and len(seen)==e['cases']
# M: enumerate partitions via successively adjoining the last point to a block.
def parts(n):
 if not n:yield ();return
 for R in parts(n-1):
  yield R+((n-1,),)
  for j in range(len(R)):yield R[:j]+(R[j]+(n-1,),)+R[j+1:]
part={};sharp=[]
for q in (2,3,4,5,7):
 field(q);cnt=Counter()
 for R in parts(q):
  r=q-len(R);first=None;gen=None
  for d in A:
   def delta(x,y):return [sub[pw[x][j]][pw[y][j]] for j in range(d+1)]
   rows=[delta(x,y) for C in R for x,y in zip(C,C[1:])];z=rank(rows);dim=d+1-z
   assert dim>=max(1,d+1-r)
   if first is None and dim>1:first=d
   if gen is None and all(rank(rows+[delta(U[0],V[0])])>z for U,V in combinations(R,2)):gen=d
  assert gen is not None and gen<=min(q-1,2*r+1) and (len(R)==1 or (first is not None and first<=r+1));cnt[str(gen)]+=1
 part[q]=sum(cnt.values());assert {'q':q,'partitions':part[q],'least_generating_degree':dict(cnt)} in s['partitions']
 for d in range(1,q):
  if (q-1)%d:continue
  blocks=[tuple(x for x in A if pw[x][d]==y) for y in A[1:] if any(pw[x][d]==y for x in A)]
  for k in range((q-1)//d):
   L=blocks[:k+1]; C={T[0] for T in L}; edges=list(combinations(sorted(C),2))+[(T[0],x) for T in L for x in T[1:]+(0,)]
   for i,(u,v) in enumerate(edges):
    S=C-{u,v} | ({0} if v in C else set());assert len(S)==k
    rr=[[sub[pw[a][j]][pw[b][j]] for j in range(1,d+1)] for a,b in edges if not ({a,b}&S)]
    vv=[sub[pw[u][j]][pw[v][j]] for j in range(1,d+1)];rr.remove(vv);assert rank(rr+[vv])>rank(rr)
   sharp.append([q,d,k,len(edges)])
assert sharp==s['sharp'] and len(s['partitions'])==len(part)
field(5);scalar=[]
for d in range(4):
 T=[tuple(ev(c,x) for x in A[1:]) for c in product(A,repeat=d+1) if ev(c,1)==ev(c,4)];scalar.append([len(T),len(set(zip(*T)))])
assert scalar==s['scalar'];joint=[]
for t in s['joint']:
 d=t['d'];assert set(map(tuple,t['exps']))=={(i,j) for i in range(d+1) for j in range(d+1-i)}
 L=list(product(A,repeat=2)); labels=[(x-y)**2%5 for x,y in L]; M=[[pow(x,i,5)*pow(y,j,5)%5 for i,j in t['exps']] for x,y in L]; D=[[(a-b)%5 for a,b in zip(v,M[labels.index(c)])] for c,v in zip(labels,M)]
 im=[tuple(sum(a*b for a,b in zip(v,g))%5 for g in t['generators']) for v in M];assert all(im[i]==im[labels.index(c)] for i,c in enumerate(labels))
 assert rank(im)==rank(M)-rank(D)==t['dim']==len(t['generators']);R=[rank(M),rank(D),len(set(im))];assert R==[t[x] for x in ('rank_E','rank_D','separated')];joint.append(R)
assert [x['d'] for x in s['joint']]==list(range(5))
# Independent V recount via local cell types, without iterating over all contexts.
# Each bit of a four-bit word represents (q,b); collapse to (count,Qmask).
local={(min(2,w.bit_count()),int(bool(w&3))+2*int(bool(w&12))) for w in range(16)}
mid=set();full=set();last=set();R=[set(i for i in range(4) if a>>(i//2)&1 and b>>(i%2)&1) for a,b in product(range(4),repeat=2)]
def pat(L):return tuple(tuple(i for i,x in enumerate(L) if x==y) if y.bit_count()==1 else () for y in L)
for cells in product(local,repeat=4):
 counts,Q=zip(*cells);full.add((counts,pat(Q)));mid.add((counts,tuple(len({j for i in rect for j in indices(Q[i])})<=1 for rect in R)))
 last.add((tuple(min(2,sum(counts[i:i+2])) for i in (0,2)),pat([int(bool(Q[i]))+2*int(bool(Q[i+1])) for i in (0,2)]),pat([Q[i]+4*Q[i+1] for i in (0,2)])))
V=[3**12,2**8,2**16,2**24,len(last),len(last),2**5,2**16*len(R),len(mid),len(mid),len(full)]
assert V==list(map(int,re.findall(r'\d+', (P/files[10]).read_text())))
# Two counterexamples to reading a numerical truncation as semantic equivalence.
field(4);assert all(len(set(ev(c,x) for x in (1,2,3)))!=1 or not any(c[1:]) for c in product(A,repeat=3));assert [pw[x][3] for x in A]==[0,1,1,1]
assert sum(t[1]>1 and t[2]>0 for t in sharp)==4
out=dict(sha256=hashes,edge_cases=len(seen),totals=dict(totals),gaps_q_k_d_bool_D_signatures=gaps,alternative_graph_gaps=unrestricted,examples_with_bits=ex,first_extra=witnesses[0],extra_cases=extra,partitions=part,scalar=scalar,joint=joint,sharp_cases=len(sharp),nontrivial_sharp=[t for t in sharp if t[1]>1 and t[2]>0],project_expected=[[q,2**(q*q),2**(q*q)*(q+1)*q**3] for q in (2,3)],V_key_counts=[len(last),len(mid),len(full)],V_distinct_rectangles=len(set(map(frozenset,R))))
assert out['project_expected']==[[x['q'],x['relations'],x['comparisons']] for x in s['project']]
print(json.dumps(out,indent=2,sort_keys=True))