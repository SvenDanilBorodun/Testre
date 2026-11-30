/* Review-B probe (not product code): run the ported tick guards over their full domain on the Xtensa build. */
#include <stdint.h>
#include <stdio.h>
#include <limits.h>
static int edge_parked(int tick, int m){ if(m<=0) return 0; int a=tick, b=4095-tick; int d=a<b?a:b; return d<m; }
static int cmd_clamp(int tick, int m){ if(m<=0) return tick; int hi=4095-m; if(tick>hi) tick=hi; if(tick<m) tick=m; return tick; }
static int wrong_way(int g, int p, int th){ if(th<=0) return 0; int e=g-p; int n=e<0?-e:e; int w=4096-n; return n>th && w<n; }
static uint32_t h; static void mix(uint32_t v){ h ^= v; h *= 16777619u; }
void app_main(void){
    static const int TH[] = {0,1,401,2047,2048,2049,3000,4094,4095};
    static const int EM[] = {0,1,39,40,41,2046,2047};
    static const int CM[] = {0,1,127,128,129,130};
    h = 2166136261u;
    for (unsigned i=0;i<sizeof TH/sizeof *TH;i++) for (int e=-4095;e<=4095;e++){ int g=e>=0?e:0, p=e>=0?0:-e; mix((uint32_t)wrong_way(g,p,TH[i])); }
    uint32_t hw=h; h = 2166136261u;
    for (unsigned i=0;i<sizeof EM/sizeof *EM;i++) for (int t=-64;t<=4160;t++) mix((uint32_t)edge_parked(t,EM[i]));
    uint32_t he=h; h = 2166136261u;
    for (unsigned i=0;i<sizeof CM/sizeof *CM;i++) for (int t=0;t<=4095;t++) mix((uint32_t)cmd_clamp(t,CM[i]));
    printf("REVB wrong_way=%08lx edge=%08lx clamp=%08lx char_min=%d sizeof_long=%u sizeof_int=%u\n",
           (unsigned long)hw,(unsigned long)he,(unsigned long)h,(int)CHAR_MIN,(unsigned)sizeof(long),(unsigned)sizeof(int));
}
