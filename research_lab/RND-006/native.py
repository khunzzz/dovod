"""Pinned 1.3.1 C API for generated polynomial systems only, Linux x86_64."""
from pathlib import Path
import ctypes as C
from time import perf_counter_ns as now
from functools import lru_cache
LIB=Path(__file__).resolve().parent/'tools/gpl/lib/libcvc5.so.1'
PIN='9741683847da88a3d883e04767fa935899562198c3f7a180ac25b96ffcad3c46'
Ptr=C.c_void_p;Str=C.c_char_p;U=C.c_uint32
# Values printed by compiling against this release's cvc5_kind.h.
EQ,ADD,MUL=2,116,118

@lru_cache(maxsize=1)
def api():
    lib=C.CDLL(str(LIB))
    for name,result,args in [
        ('term_manager_new',Ptr,[]),('term_manager_delete',None,[Ptr]),('new',Ptr,[Ptr]),('delete',None,[Ptr]),
        ('set_option',None,[Ptr,Str,Str]),('set_logic',None,[Ptr,Str]),('get_version',Str,[Ptr]),
        ('mk_ff_sort',Ptr,[Ptr,Str,U]),('mk_ff_elem',Ptr,[Ptr,Str,Ptr,U]),('mk_const',Ptr,[Ptr,Ptr,Str]),
        ('mk_term',Ptr,[Ptr,C.c_int,C.c_size_t,C.POINTER(Ptr)]),('assert_formula',None,[Ptr,Ptr]),
        ('check_sat',Ptr,[Ptr]),('result_to_string',Str,[Ptr]),('get_value',Ptr,[Ptr,Ptr]),('term_get_ff_value',Str,[Ptr]),
        ('get_statistics',Ptr,[Ptr]),('stats_to_string',Str,[Ptr])]:
        f=getattr(lib,'cvc5_'+name);f.argtypes=args;f.restype=result;setattr(lib,name,f)
    return lib

def solve(t,engine='gb',limit_ms=2000,diagnostic=False):
    if engine not in ('gb','split') or limit_ms<1:raise ValueError('configuration')
    p,n=t['p'],t['n'];before=now();lib=api();tm=lib.term_manager_new();s=lib.new(tm)
    try:
        lib.set_logic(s,b'QF_FF')
        for k,v in [('ff-solver',engine),('produce-models','true'),('tlimit-per',str(limit_ms)),('incremental','false')]:
            lib.set_option(s,k.encode(),v.encode())
        start=now();sort=lib.mk_ff_sort(tm,str(p).encode(),10)
        vs=[lib.mk_const(tm,sort,f'x{i}'.encode()) for i in range(n)]
        def op(kind,args):
            if len(args)==1:return args[0]
            if not args:raise ValueError('empty operation')
            return lib.mk_term(tm,kind,len(args),(Ptr*len(args))(*args))
        @lru_cache(None)
        def number(x):return lib.mk_ff_elem(tm,str(x).encode(),sort,10)
        for eq in t['eq']:
            terms=[]
            for c,*ix in eq:
                xs=[vs[i] for i in ix]
                if c%p!=1 or not xs:xs.insert(0,number(c%p))
                terms.append(op(MUL,xs))
            lib.assert_formula(s,op(EQ,[op(ADD,terms),number(0)]))
        built=now();res=lib.check_sat(s);checked=now();status=lib.result_to_string(res).decode()
        model=[int(lib.term_get_ff_value(lib.get_value(s,v)))%p for v in vs] if status=='sat' else None
        got=now();r=dict(status=status,model=model,check_start=built,setup_ns=start-before,build_ns=built-start,check_ns=checked-built,read_ns=got-checked)
        if diagnostic:
            r.update(version=lib.get_version(s).decode(),stats=lib.stats_to_string(lib.get_statistics(s)).decode())
    finally:
        lib.delete(s);lib.term_manager_delete(tm)
    r['release_ns']=now()-got
    return r
