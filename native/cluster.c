/* Uniform spatial hash over small stroke midpoints. Union neighboring occupied
 * cells once, independent of the number of overlapping pen fragments per cell.
 * Emit compact ink and a separate structural/annotation candidate stream. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct { double x0,y0,x1,y1,w; } Segment;
typedef struct { double l,b,r,t; } Box;
typedef struct {
    int x,y,parent,weight,next,count;
    Box bounds;
} Cell;
typedef struct { Box box; int start,count; } Run;

static int root(Cell *c, int i) {
    while (c[i].parent != i) {
        c[i].parent = c[c[i].parent].parent;
        i = c[i].parent;
    }
    return i;
}
static void merge(Cell *c, int i, int j) {
    i=root(c,i);
    j=root(c,j);
    if (i==j) return;
    if (c[i].weight < c[j].weight) {int t=i;i=j;j=t;}
    c[j].parent=i;
    c[i].weight+=c[j].weight;
}
static int slot(int x,int y, int mask) {
    uint32_t h = (uint32_t)x * 0x8da6b343u ^ (uint32_t)y * 0xd8163841u;
    return (int)((h ^ (h>>16)) & (uint32_t)mask);
}
static int lookup(Cell *c, int *hash, int key, int x,int y) {
    for (int k=hash[key]; k; k=c[k].next)
        if (c[k].x==x && c[k].y==y) return k;
    return 0;
}
static void expand(Box *a, Box v) {
    a->l=fmin(a->l,v.l); a->b=fmin(a->b,v.b);
    a->r=fmax(a->r,v.r); a->t=fmax(a->t,v.t);
}
static int diagonal(Segment s) {
    double x=s.x1-s.x0,y=s.y1-s.y0;
    if (fabs(x)<0.03 || fabs(y)<0.03) return 0;
    return 1+(x*y>0 ? 2049:0)+(int)round(2048*fabs(x)/(fabs(x)+fabs(y)));
}
int cluster(const Segment *src, int n, double weight, double *ink,
            Run *runs, Segment *aux, int *counts) {
    if (n <= 0 || n > 1000000) return 0;
    int cap=16;
    while (cap < 2*n) cap*=2;
    int *hash=calloc(cap,sizeof(int)), *cell=calloc(n,sizeof(int));
    Cell *c=calloc(n+1,sizeof(Cell));
    int ok=0;
    if (!hash || !cell || !c) goto done;
    Box walls={1e8,1e8,-1e8,-1e8};
    int angles[4099]={0}, nc=0, na=0, nr=0, ni=0, nh=0;
    for (int i=0;i<n;i++) {
        Segment s=src[i];
        if (!(fabs(s.x0)<1e7 && fabs(s.y0)<1e7 && fabs(s.x1)<1e7 &&
              fabs(s.y1)<1e7 && s.w>=0 && s.w<1e6)) goto done;
        if (s.w<weight) { if (s.w<0.2) angles[diagonal(s)]++; }
        else expand(&walls,(Box){fmin(s.x0,s.x1),fmin(s.y0,s.y1),
                                 fmax(s.x0,s.x1),fmax(s.y0,s.y1)});
    }
    for (int i=0;i<n;i++) {
        Segment s=src[i];
        int angle=s.w<0.2 ? diagonal(s) : 0;
        double dx=fabs(s.x1-s.x0),dy=fabs(s.y1-s.y0);
        /* Repeated thin, oblique lines at a common angle are hatch candidates.
           Keep medium-weight arrowheads and ticks even at the same slope. */
        if (s.w<0.2 && angle && angles[angle]>=80) {nh++;continue;}
        if (s.w>=weight || dx>16 || dy>16) {aux[na++]=s;continue;}
        int x=(int)floor((s.x0+s.x1)/16),y=(int)floor((s.y0+s.y1)/16);
        int key=slot(x,y,cap-1);
        int id=lookup(c,hash,key,x,y);
        Box box={fmin(s.x0,s.x1),fmin(s.y0,s.y1),fmax(s.x0,s.x1),fmax(s.y0,s.y1)};
        if (!id) {
            id=++nc;
            c[id]=(Cell){x,y,id,1,hash[key],0,box};
            hash[key]=id;
        } else expand(&c[id].bounds,box);
        cell[i]=id;

    }
    for (int i=1;i<=nc;i++) {
        Box a=c[i].bounds;
        for (int dx=-3;dx<=3;dx++) for (int dy=-3;dy<=3;dy++) {
            if (dx>0 || (dx==0 && dy>=0)) continue;
            int x=c[i].x+dx,y=c[i].y+dy;
            int j=lookup(c,hash,slot(x,y,cap-1),x,y);
            if (!j) continue;
            Box b=c[j].bounds;
            if (a.l<=b.r+8.5 && b.l<=a.r+8.5 && a.b<=b.t+8.5 && b.b<=a.t+8.5)
                merge(c,i,j);
        }
    }
    for (int i=1;i<=nc;i++) {
        int r=root(c,i);
        c[i].parent=r;
        if (i!=r) expand(&c[r].bounds,c[i].bounds);
    }
    for (int i=0;i<n;i++) if (cell[i]) {
        cell[i]=c[cell[i]].parent; c[cell[i]].count++;
    }
    for (int i=1;i<=nc;i++) if (c[i].count) {
        runs[nr]=(Run){c[i].bounds,ni,0};
        c[i].next=nr++;
        ni+=c[i].count;
    }
    for (int i=0;i<n;i++) if (cell[i]) {
        Run *r=&runs[c[cell[i]].next];
        Segment s=src[i];
        /* Outside the walls a compact multi-stroke run cannot be a door swing.
         * Keep all small clusters there for dimension marks and scale ticks. */
        if ((c[cell[i]].count <= 8 ||
             (s.x0>=walls.l-140 && s.x0<=walls.r+140 && s.y0>=walls.b-140 && s.y0<=walls.t+140))
            && (fabs(s.x0-s.x1)>1.2 || fabs(s.y0-s.y1)>1.2)) aux[na++]=s;
        memcpy(ink+4*(r->start+r->count++),src+i,4*sizeof(double));
    }
    counts[0]=nr; counts[1]=na; counts[2]=nh;
    ok=1;
done:
    free(c);free(cell);free(hash);
    return ok;
}
