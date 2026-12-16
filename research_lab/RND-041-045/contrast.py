"""Exploratory contrast found after RND-044; separate from the planned series."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from extension import profile,direct
for c,want in [(0,[0,4,5,6,7,8,9]),(1,[0,4,6,7,8,9,10])]:
    g=[(t**4+c*t*t)%7 for t in range(7)]
    a,b=profile(7,g),direct(7,g)
    if a!=b or a!=want:raise ValueError((g,a,b))
    print('c=',c,'degrees=',a,'dim at d=5:',sum(x<=5 for x in a))
