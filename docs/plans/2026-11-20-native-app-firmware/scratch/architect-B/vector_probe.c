
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int edge_parked(int tick, int m){ if(m<=0) return 0; int a=tick, b=4095-tick; int d=a<b?a:b; return d<m; }
static int cmd_clamp(int tick, int m){ if(m<=0) return tick; int hi=4095-m; if(tick>hi) tick=hi; if(tick<m) tick=m; return tick; }
static int wrong_way(int g, int p, int th){ if(th<=0) return 0; int e=g-p; int naive=e<0?-e:e; int wrapped=4096-naive; return naive>th && wrapped<naive; }
static uint32_t crc_tab[256];
static void crc_init(void){ for(uint32_t i=0;i<256;i++){ uint32_t c=i; for(int k=0;k<8;k++) c = (c&1)? 0xEDB88320u^(c>>1) : c>>1; crc_tab[i]=c; } }
static uint32_t crc32(const uint8_t*d,size_t n){ uint32_t c=0xFFFFFFFFu; for(size_t i=0;i<n;i++) c=crc_tab[(c^d[i])&0xFF]^(c>>8); return c^0xFFFFFFFFu; }
static size_t cobs(const uint8_t*in,size_t n,uint8_t*out){ size_t idx=0,o=1; uint8_t code=1; out[0]=0;
  for(size_t i=0;i<n;i++){ if(in[i]==0){ out[idx]=code; idx=o++; out[idx]=0; code=1; } else { out[o++]=in[i]; code++; if(code==0xFF){ out[idx]=code; idx=o++; out[idx]=0; code=1; } } }
  out[idx]=code; return o; }
static int hexval(char c){ return c<='9'? c-'0' : (c|32)-'a'+10; }
int main(int argc,char**argv){ crc_init(); FILE*f=fopen(argv[1],"r"); char line[8192]; long bad=0,n=0;
  while(fgets(line,sizeof line,f)){ char kind[8]; int a,b,c,d;
    if(sscanf(line,"E %d %d %d",&a,&b,&c)==3){ n++; bad += edge_parked(b,a)!=c; }
    else if(sscanf(line,"C %d %d %d",&a,&b,&c)==3){ n++; bad += cmd_clamp(b,a)!=c; }
    else if(sscanf(line,"W %d %d %d %d",&a,&b,&c,&d)==4){ n++; bad += wrong_way(b,c,a)!=d; }
    else if(line[0]=='R'){ char hx[1024], cb[1200]; unsigned long want; hx[0]=0; cb[0]=0;
      char*p=line+2; char*s1=strchr(p,' '); *s1=0; strcpy(hx,p); p=s1+1; char*s2=strchr(p,' '); *s2=0; want=strtoul(p,0,10); p=s2+1; p[strcspn(p,"\n")]=0; strcpy(cb,p);
      size_t len=strlen(hx)/2; uint8_t buf[600], enc[700]; for(size_t i=0;i<len;i++) buf[i]=hexval(hx[2*i])*16+hexval(hx[2*i+1]);
      n++; if(crc32(buf,len)!=(uint32_t)want) bad++; size_t el=cobs(buf,len,enc); char eh[1500]; for(size_t i=0;i<el;i++) sprintf(eh+2*i,"%02x",enc[i]); eh[2*el]=0; if(strcmp(eh,cb)) bad++; }
  }
  printf("C runner: %ld cases, %ld mismatches\n", n, bad); return bad?1:0; }
