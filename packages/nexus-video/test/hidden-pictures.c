// SPDX-License-Identifier: MIT
// hidden-pictures IN.ivf OUT.ivf: what the driver sends to the chip for each picture of a VP9 file
#include "../nexus-va.c"
#include <assert.h>
// split superframes as the browser does, give each picture through the same code as EndPicture, write a new ivf
int main(int c,char**v){ FILE*f=fopen(v[1],"rb"),*o=fopen(v[2],"wb"); int late=c>3; uint8_t h[32]; fread(h,1,32,f); fwrite(h,1,32,o); static uint8_t d[4<<20]; uint8_t fh[12]; unsigned pts=0,hid=0,tot=0,ex=0; (void)late;
 while(fread(fh,1,12,f)==12){ uint32_t n=*(uint32_t*)fh; assert(fread(d,1,n,f)==n); uint32_t sz[8]; int k=1; sz[0]=n; uint8_t m=d[n-1]; if((m&0xe0)==0xc0){ int fr=(m&7)+1,mg=(m>>3&3)+1; uint32_t is=2+mg*fr; if(n>=is&&d[n-is]==m){ uint8_t*q=d+n-is+1; k=fr; for(int i=0;i<fr;i++){ sz[i]=0; for(int b=0;b<mg;b++)sz[i]|=*q++<<8*b; } } }
  uint8_t*p=d; for(int i=0;i<k;i++){ if(!sz[i])continue; tot++; static uint8_t b[4<<20]; memcpy(b,p,sz[i]); p+=sz[i]; uint32_t l=sz[i]; if((b[0]&8)&&l<4)ex++; unsigned r=hidden_refs(b,l); if(r){ hid++; uint32_t a=l; uint8_t*q=b+l; *q++=0x88|__builtin_ctz(r); *q++=0xd9; for(int x=0;x<2;x++){uint32_t z=x?1:a;for(int y=0;y<4;y++)*q++=z>>8*y;} *q++=0xd9; l=q-b; }
   uint64_t t=pts++; fwrite(&l,4,1,o); fwrite(&t,8,1,o); fwrite(b,1,l,o); fprintf(stderr,"%c",r?'H':(b[0]&8&&l<4)?'E':'.'); } }
 fprintf(stderr,"\npictures %u, hidden %u, show-existing %u\n",tot,hid,ex); return 0; }
