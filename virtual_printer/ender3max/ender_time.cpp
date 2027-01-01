// Print time of a G-code file on Glen's Ender 3 Max: a re-write of the firmware's planner maths (cornering + 16-move look-ahead)
// with the numbers from the Configuration.h files next to this.
//   g++ -O2 -o ender_time ender_time.cpp && ./ender_time file.gcode [--marlin]
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <vector>
#include <map>
#include <string>
#include <algorithm>
using namespace std;
// --jyers (default): classic jerk, Jyers' limits.  --marlin: stock Marlin 2.1.3.1, junction deviation.
static bool JERK=true; static double MAXF[4]={500,500,5,25}, MAXA[4]={500,500,100,1000}, JK[4]={10,10,0.3,5}; static const double JD=0.013;
static const int BUF=16; static const double MINV2=0.05*0.05;
struct B{double mm,v,a,ve2;int feat;};
static bool arg(const char*s,char k,double&o){for(const char*p=s+1;*p&&*p!=';';p++)if(*p==k&&(p[-1]==' '||p==s+1)){o=atof(p+1);return true;}return false;}
int main(int c,char**v){
  if(c<2){fprintf(stderr,"ender_time file.gcode [--marlin]\n");return 1;}
  if(c>2&&!strcmp(v[2],"--marlin")){JERK=false;MAXA[0]=MAXA[1]=3000;MAXA[3]=10000;}
  FILE*f=fopen(v[1],"r"); if(!f){perror(v[1]);return 1;} char l[4096];
  double pos[4]={0,0,0,0},F=1500,aP=500,aT=1000,aR=JERK?500:1000,dwell=0; bool relE=false; long arcs=0;
  double pu[4]={0,0,0,0},pv=0; bool have=false; vector<B> b; vector<string> names{"startup"}; map<string,int> id{{"startup",0}}; int feat=0;
  while(fgets(l,sizeof l,f)){
    if(l[0]==';'){char*q=strstr(l,"FEATURE:"); int n=8; if(!q){q=strstr(l,";TYPE:");n=6;} if(q){string s(q+n); while(!s.empty()&&isspace(s.back()))s.pop_back(); while(!s.empty()&&s[0]==' ')s.erase(0,1); if(!id.count(s)){id[s]=names.size();names.push_back(s);} feat=id[s];} continue;}
    double x;
    if(!strncmp(l,"M83",3)){relE=true;continue;} if(!strncmp(l,"M82",3)){relE=false;continue;}
    if(!strncmp(l,"M204",4)){if(arg(l,'S',x))aP=aT=x; if(arg(l,'P',x))aP=x; if(arg(l,'T',x))aT=x; if(arg(l,'R',x))aR=x; continue;}
    if(!strncmp(l,"G4 ",3)){if(arg(l,'S',x))dwell+=x; if(arg(l,'P',x))dwell+=x/1000; continue;}
    if(!strncmp(l,"G92",3)){const char*k="XYZE";for(int i=0;i<4;i++)if(arg(l,k[i],x))pos[i]=x;continue;}
    if(!strncmp(l,"G2 ",3)||!strncmp(l,"G3 ",3)){arcs++;continue;}
    if(strncmp(l,"G0 ",3)&&strncmp(l,"G1 ",3))continue;
    double t[4]={pos[0],pos[1],pos[2],pos[3]},d[4]; const char*k="XYZE";
    for(int i=0;i<3;i++)if(arg(l,k[i],x))t[i]=x; if(arg(l,'E',x))t[3]=relE?pos[3]+x:x; if(arg(l,'F',x)&&x>0)F=x;
    for(int i=0;i<4;i++){d[i]=t[i]-pos[i];pos[i]=t[i];}
    double xyz=sqrt(d[0]*d[0]+d[1]*d[1]+d[2]*d[2]); bool eo=xyz<0.0125; double mm=eo?fabs(d[3]):xyz; if(mm<0.0125&&!(eo&&mm>0.0005))continue;
    double V=F/60, A=eo?aR:(d[3]!=0?aP:aT);
    for(int i=0;i<4;i++){double r=fabs(d[i])/mm; if(r>0){V=min(V,MAXF[i]/r);A=min(A,MAXA[i]/r);}}
    double u[4],n=0; for(int i=0;i<4;i++){u[i]=d[i]/mm;n+=u[i]*u[i];} n=sqrt(n); for(double&q:u)q/=n;
    double j2=MINV2; static double ps[4]={0,0,0,0},cs[4]; for(int i=0;i<4;i++)cs[i]=d[i]/mm*V;
    if(have&&JERK){ double vj=min(V,pv),sf=pv>V?V/pv:1,cf=pv>V?1:(V>0?pv/V:0),k=1; bool lim=false;
      for(int i=0;i<4;i++){ double ve=ps[i]*sf,vi=cs[i]*cf; if(lim){ve*=k;vi*=k;}
        double jk=ve>vi?((vi>0||ve<0)?ve-vi:max(ve,-vi)):((vi<0||ve>0)?vi-ve:max(-ve,vi)); if(jk>JK[i]){k*=JK[i]/jk;lim=true;} }
      j2=vj*k*vj*k; }
    else if(have){ double ct=0; for(int i=0;i<4;i++)ct-=pu[i]*u[i];
      if(ct<=0.999999){ ct=max(ct,-0.999999); double w[4],m=0; for(int i=0;i<4;i++){w[i]=u[i]-pu[i];m+=w[i]*w[i];} m=sqrt(m);
        double ja=A; if(m>0)for(int i=0;i<4;i++){double q=fabs(w[i]/m); if(q*ja>MAXA[i])ja=MAXA[i]/q;}
        double s=sqrt(0.5*(1-ct)); j2=ja*JD*s/(1-s);
        if(mm<1&&ct<-0.7071067812){double th=acos(-ct); if(th>0)j2=min(j2,mm*ja/th);} }
      j2=min(j2,min(V*V,pv*pv)); }
    b.push_back({mm,V,A,max(j2,MINV2),feat}); for(int i=0;i<4;i++)pu[i]=u[i]; pv=V; for(int i=0;i<4;i++)ps[i]=cs[i]; have=true;
  }
  size_t N=b.size(); vector<double> T(names.size(),0); double e2=MINV2,tot=0;
  for(size_t i=0;i<N;i++){ // what the 16-move buffer can see: the last move in it must be able to stop
    size_t z=min(N,i+BUF-1); double x2=MINV2; for(size_t j=z;j-->i+1;)x2=min(b[j].ve2,x2+2*b[j].a*b[j].mm);
    
    B&q=b[i]; x2=min(x2,e2+2*q.a*q.mm); double pk2=min(q.v*q.v,(2*q.a*q.mm+e2+x2)/2); pk2=max(pk2,max(e2,x2));
    double p=sqrt(pk2),s=sqrt(e2),e=sqrt(x2),da=(pk2-e2)/(2*q.a),dd=(pk2-x2)/(2*q.a),cr=max(0.0,q.mm-da-dd);
    double t=(p-s)/q.a+(p-e)/q.a+cr/p; T[q.feat]+=t; tot+=t; e2=x2; }
  tot+=dwell; printf("%s: %.0f s = %dh %02dm  (moves %zu, arcs skipped %ld)\n",v[1],tot,int(tot/3600),int(tot/60)%60,N,arcs);
  for(size_t i=0;i<T.size();i++)if(T[i]>60)printf("   %-26s %5.1f h\n",names[i].c_str(),T[i]/3600);
}
