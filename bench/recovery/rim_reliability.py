import sys; sys.path.insert(0,'bench/recovery'); sys.path.insert(0,'.')
from replay import *
from sim.ground import Ground
print("signed miss of rim points, metres beyond the true front rim, for a crater ahead; and share of all points by range that lie within 1.5 m of any true rim")
for name in RUNS:
    fr,pts,M,T,_=cached(name)
    C=Ground.load("dev-s89_134e-w0000"+name[8]+"-c"+name.split("-c")[1].split("-")[0]).craters
    acc={k:[] for k in ((3,5),(5,7),(7,9),(9,11),(11,14),(14,18))}
    rb={k:[0,0] for k in ((0,6),(6,8),(8,9),(9,10),(10,11),(11,12),(12,14),(14,17),(17,20))}
    for f,p in zip(fr,pts):
        if not len(p): continue
        c=f[1:3]; X=C[np.hypot(*(C[:,:2]-c).T)<40]
        if not len(X): continue
        q=p[np.random.default_rng(0).choice(len(p),min(len(p),150),replace=False)]
        rho=np.hypot(q[:,0],q[:,1]); d,_=arc_distance(world(q,f[F['h']])+c,front_arcs(X,f[F['h']]))
        for k in rb:
            s=(rho>=k[0])&(rho<k[1]); rb[k][0]+=s.sum(); rb[k][1]+=(d[s]<1.5).sum()
        v=X[:,:2]-c; D=np.hypot(*v.T); r=X[:,2]/2; b=(np.arctan2(v[:,1],v[:,0])-f[F['h']]+np.pi)%(2*np.pi)-np.pi
        for j in np.flatnonzero((D>r+3)&(np.abs(b)<np.radians(10))&(D-r<18)):
            pb=np.arctan2(p[:,1],p[:,0]); s=np.abs(pb-b[j])<np.radians(3)
            if s.sum()<5: miss=np.nan
            else: miss=np.median(np.hypot(p[s,0],p[s,1]))-(D[j]-r[j])
            for k in acc:
                if k[0]<=D[j]-r[j]<k[1]: acc[k].append(miss)
    print(name[7:15],{f"{a}-{b}":f"n{len(v)} none {np.mean(np.isnan(v)):.0%} within2m {np.mean(np.abs(v)<2):.0%} med {np.nanmedian(v):+.1f}" for (a,b),v in acc.items()})
    print("     share on a true rim",{f"{a}-{b}":f"{y/max(x,1):.0%} of {x/len(fr):.0f}/img" for (a,b),(x,y) in rb.items()})
