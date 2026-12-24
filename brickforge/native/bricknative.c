/* BrickForge's fast bits (Linux: libbricknative.bin is prebuilt; Windows doesn't need them - it has its own repair).
   gcc -O3 -shared -fPIC bricknative.c -o libbricknative.bin -lm

   1. solid(): what's inside a leaky mesh. LDraw shapes are open where one bit is buried in another, so a ray can miss a
      wall. Rays along x, y and z each say inside/outside; a ray that enters more often than it leaves went through a hole
      and doesn't get a vote.
   2. orient(): which way up does a part print without supports?
   Voxelises a (possibly leaky) mesh, then walks the layers in each of the 6 straight-up orientations.
   A bit of a layer is held up if it is over the layer below or within 2 cells of it (steeper than ~27 degrees),
   or it is a bridge (plastic both sides in a straight line, short enough), or a ledge no deeper than LEDGE. */
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
typedef unsigned char u8;
static void scan(const float*T,int nt,const double*lo,double h,const int*n,int ax,short*w,u8*fr){
  int a=ax,b=(ax+1)%3,c=(ax+2)%3; /* rays along a over grid b,c */
  int nb=n[b],nc=n[c],na=n[a];
  for(int t=0;t<nt;t++){const float*p=T+9*t;
    double B[3],C[3],A[3];for(int i=0;i<3;i++){B[i]=(p[3*i+b]-lo[b])/h;C[i]=(p[3*i+c]-lo[c])/h;A[i]=(p[3*i+a]-lo[a])/h;}
    double d=(B[1]-B[0])*(C[2]-C[0])-(B[2]-B[0])*(C[1]-C[0]);if(fabs(d)<1e-12)continue;
    double b0=fmin(B[0],fmin(B[1],B[2])),b1=fmax(B[0],fmax(B[1],B[2])),c0=fmin(C[0],fmin(C[1],C[2])),c1=fmax(C[0],fmax(C[1],C[2]));
    int i0=(int)ceil(b0-.5),i1=(int)floor(b1-.5),j0=(int)ceil(c0-.5),j1=(int)floor(c1-.5);
    if(i0<0)i0=0;if(j0<0)j0=0;if(i1>=nb)i1=nb-1;if(j1>=nc)j1=nc-1;
    for(int i=i0;i<=i1;i++)for(int j=j0;j<=j1;j++){double x=i+.5+1.3e-4-B[0],y=j+.5+2.7e-4-C[0];
      double u=(x*(C[2]-C[0])-(B[2]-B[0])*y)/d,v=((B[1]-B[0])*y-x*(C[1]-C[0]))/d;
      if(u<0||v<0||u+v>1)continue;
      double z=A[0]+u*(A[1]-A[0])+v*(A[2]-A[0]);int k=(int)ceil(z-.5);if(k<0)k=0;if(k>=na)continue;
      size_t idx[3];idx[a]=k;idx[b]=i;idx[c]=j;size_t q=(idx[0]*n[1]+idx[1])*n[2]+idx[2];w[q]+=d>0?-1:1;
      if(fr){double f=(z-(k-.5))*250;fr[q]=f<0?1:f>250?251:(u8)(1.5+f);}}}
}
static size_t st(const int*n,int a){return a==0?(size_t)n[1]*n[2]:a==1?n[2]:1;}
/* out: 1 inside. fr (may be NULL): 3 grids; where the surface crosses between this cell and the one before it along
   x, y, z, as 1 + 250 * fraction (0 = no surface there) */
int solid(const float*T,int nt,const double*lo,double h,const int*n,u8*out,u8*fr){
  size_t N=(size_t)n[0]*n[1]*n[2];short*w=malloc(N*2);u8*all=calloc(N,1);if(!w||!all)return 1;memset(out,0,N); /* out: good votes in | good votes out<<4 */
  if(fr)memset(fr,0,3*N);
  for(int a=0;a<3;a++){memset(w,0,N*2);scan(T,nt,lo,h,n,a,w,fr?fr+a*N:NULL);
    int b=(a+1)%3,c=(a+2)%3;size_t sa=st(n,a),sb=st(n,b),sc=st(n,c);
    for(int i=0;i<n[b];i++)for(int j=0;j<n[c];j++){size_t p0=i*sb+j*sc,p=p0;int t=0,s=0;for(int k=0;k<n[a];k++,p+=sa)t+=w[p];
      p=p0;for(int k=0;k<n[a];k++,p+=sa){s+=w[p];int in=s!=0;if(!t)out[p]+=in?1:16;else{in=(s>0)+(t-s<0);all[p]+=in;all[p]+=16;}}}}
  for(size_t i=0;i<N;i++){int in=out[i]&15,no=out[i]>>4,half=all[i]&15,rays=all[i]>>4;
    if(in!=no)out[i]=in>no;else out[i]=half>rays;}   /* no clear answer: ask the leaky rays, from both ends */
  free(w);free(all);return 0;}
/* res: 0 bad area (cells), 1 island cells, 2 bed cells, 3 worst reach (cells), 4 height layers, 5 bridge cells, 6 lowest bad layer, 7 bed box min side */
/* k0: layer to start on (-1 = first with plastic); skip: layers shaved off the bottom; ledge2/area2: a deeper ledge is
   fine if it is small; pillar: a bit starting in mid-air this close to the bed just gets filled down to it.
   A ledge gets
   filled down too at half that height. mark: the layer each filled column stops under. res 8 = area to be filled down, 9 = biggest bit starting in mid-air,
   10 = highest layer with something bad */
int orient(const u8*V,const int*n,int up,int sign,int k0,int skip,int ledge,int ledge2,int area2,int pillar,int bridge,double*res,u8*mark){
  int b=(up+1)%3,c=(up+2)%3,nb=n[b],nc=n[c],nz=n[up];size_t su=st(n,up),sb=st(n,b),sc=st(n,c);size_t P=(size_t)nb*nc;
  u8*L=malloc(P),*Q=calloc(P,1),*S=malloc(P),*G=malloc(P);int*D=malloc(P*4),*stk=malloc(P*4),*run=malloc(P*4);
  for(int i=0;i<11;i++)res[i]=0;res[6]=-1;int started=0,hgt=0;
  for(int kk=0;kk<nz;kk++){int k=sign>0?kk:nz-1-kk;long cnt=0;
    for(int i=0;i<nb;i++)for(int j=0;j<nc;j++){u8 v=V[k*su+i*sb+j*sc];L[(size_t)i*nc+j]=v;cnt+=v;}
    if(!started){if(k0>=0&&kk<k0)continue;if(cnt<(k0>=0?1:4)){if(k0>=0)break;continue;}if(skip-->0)continue;started=1;int x0=nb,x1=-1,y0=nc,y1=-1;
      for(int i=0;i<nb;i++)for(int j=0;j<nc;j++)if(L[(size_t)i*nc+j]){res[2]++;if(i<x0)x0=i;if(i>x1)x1=i;if(j<y0)y0=j;if(j>y1)y1=j;}
      res[7]=fmin(x1-x0+1,y1-y0+1);u8*t=Q;Q=L;L=t;hgt=1;continue;}
    hgt++;
    /* distance (in cells, travelling inside this layer) from plastic below */
    long un=0;int head=0,tail=0;
    for(size_t p=0;p<P;p++){D[p]=1<<29;if(L[p]){if(Q[p]){D[p]=0;stk[tail++]=p;}else un++;}}
    if(un){
      while(head<tail){int p=stk[head++],i=p/nc,j=p%nc;for(int di=-1;di<=1;di++)for(int dj=-1;dj<=1;dj++){int x=i+di,y=j+dj;if(x<0||y<0||x>=nb||y>=nc)continue;int q=x*nc+y;if(L[q]&&D[q]>D[p]+1){D[q]=D[p]+1;stk[tail++]=q;}}}
      memset(G,0,P);
      /* bridges: along b, c: run of unsupported cells with held cells both ends */
      for(int i=0;i<nb;i++){int s=-1;for(int j=0;j<nc;j++){size_t p=(size_t)i*nc+j;if(!L[p]){s=-1;continue;}if(D[p]<=1){if(s>=0&&j-s-1<=bridge)for(int q=s+1;q<j;q++)G[(size_t)i*nc+q]=1;s=j;}}}
      for(int j=0;j<nc;j++){int s=-1;for(int i=0;i<nb;i++){size_t p=(size_t)i*nc+j;if(!L[p]){s=-1;continue;}if(D[p]<=1){if(s>=0&&i-s-1<=bridge)for(int q=s+1;q<i;q++)G[(size_t)q*nc+j]=1;s=i;}}}
      /* diagonal bridges */
      for(int dir=-1;dir<=1;dir+=2)for(int e=0;e<nb+nc-1;e++){int i=e<nc?0:e-nc+1,j=e<nc?(dir>0?e:nc-1-e):(dir>0?0:nc-1);if(dir>0&&e<nc){i=0;j=nc-1-e;}
        int sx=-1,sl=0,l=0;for(;i<nb&&j>=0&&j<nc;i++,j+=dir,l++){size_t p=(size_t)i*nc+j;if(!L[p]){sx=-1;continue;}
          if(D[p]<=1){if(sx>=0&&(l-sl-1)*1.42<=bridge){int x=i-1,y=j-dir;for(int q=l-1;q>sl;q--,x--,y-=dir)G[(size_t)x*nc+y]=1;}sx=1;sl=l;}}}
      /* a ceiling with plastic all round it is a bridge too, whatever its shape */
      memset(S,0,P);
      for(size_t p0=0;p0<P;p0++)if(L[p0]&&D[p0]>1&&D[p0]<(1<<28)&&!S[p0]){int h0=0,t0=0,open=0,far=0;run[t0++]=p0;S[p0]=1;
        while(h0<t0){int p=run[h0++],i=p/nc,j=p%nc;if(D[p]>far)far=D[p];for(int q4=0;q4<4;q4++){int x=i+(q4==0)-(q4==1),y=j+(q4==2)-(q4==3);if(x<0||y<0||x>=nb||y>=nc){open++;continue;}int q=x*nc+y;if(!L[q])open++;else if(D[q]>1&&!S[q]){S[q]=1;run[t0++]=q;}}}
        if(!open&&far*2<=bridge)for(int q=0;q<t0;q++)G[run[q]]=1;}
      /* what's left hanging, piece by piece */
      memset(S,0,P);
      for(size_t p0=0;p0<P;p0++)if(L[p0]&&D[p0]>2&&!S[p0]){int h0=0,t0=0,far=0,isl=D[p0]>=(1<<28),nb_=0;run[t0++]=p0;S[p0]=1;
        while(h0<t0){int p=run[h0++],i=p/nc,j=p%nc;if(G[p])nb_++;else if(!isl&&D[p]>far)far=D[p];
          for(int q4=0;q4<4;q4++){int x=i+(q4==0)-(q4==1),y=j+(q4==2)-(q4==3);if(x<0||y<0||x>=nb||y>=nc)continue;int q=x*nc+y;if(L[q]&&D[q]>2&&!S[q]){S[q]=1;run[t0++]=q;}}}
        int a=t0-nb_;res[5]+=nb_;if(!a)continue;
        if(isl?hgt-1<=pillar:(hgt-1<=pillar/2&&far>ledge&&(far>ledge2||a>area2))){res[8]+=a;for(int q=0;q<t0;q++)if(!G[run[q]]&&!mark[run[q]])mark[run[q]]=hgt-1;continue;}
        if(getenv("HANG_LOG"))printf("layer %d area %d cells reach %d %s at %d,%d\n",hgt,a,far,isl?"ISLAND":"",(int)(p0/nc),(int)(p0%nc));
        if(isl){res[1]+=a;res[0]+=a;if(a>res[9])res[9]=a;}else{if(far>res[3])res[3]=far;if(far<=ledge||(far<=ledge2&&a<=area2))continue;res[0]+=a;}
        if(res[6]<0)res[6]=hgt;res[10]=hgt;}
    }
    u8*t=Q;Q=L;L=t;}
  res[4]=hgt;free(L);free(Q);free(S);free(G);free(D);free(stk);free(run);return 0;}
