// SPDX-License-Identifier: MIT
// play each IVF file on one open decoder, the way Chromium does: drain, (start), stream off, new format, stream on.  drc [-s skip CMD_START] [-r reset without drain] files...
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/videodev2.h>
#define OUT V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define CAP V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
static int vd; static int X(unsigned long r, void *a, const char *n){ int e; do e=ioctl(vd,r,a); while(e<0&&errno==EINTR); if(e<0&&errno!=EAGAIN) printf("   %s: %s\n",n,strerror(errno)); return e; }
#define Q(r,a) X(r,a,#r)
static int noo, started, ncap; static uint8_t*om[8]; static size_t ol[8];
static void capinit(void){ struct v4l2_format g={.type=CAP}; Q(VIDIOC_G_FMT,&g); g.fmt.pix_mp.pixelformat=V4L2_PIX_FMT_NV12; Q(VIDIOC_S_FMT,&g); struct v4l2_requestbuffers q={.count=10,.type=CAP,.memory=V4L2_MEMORY_MMAP}; Q(VIDIOC_REQBUFS,&q); ncap=q.count; int t=CAP; Q(VIDIOC_STREAMON,&t);
  for(int i=0;i<ncap;i++){ struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.index=i,.type=CAP,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; Q(VIDIOC_QUERYBUF,&b); Q(VIDIOC_QBUF,&b);} printf("   capture set up %ux%u, %d buffers\n",g.fmt.pix_mp.width,g.fmt.pix_mp.height,ncap); started=1; }
int main(int c,char**v){ int skip=0,reset=0; vd=open("/dev/video12",O_RDWR|O_NONBLOCK); setvbuf(stdout,0,_IONBF,0);
  struct v4l2_event_subscription es={.type=V4L2_EVENT_SOURCE_CHANGE}; int first=1, bad=0;
  for(int a=1;a<c;a++){ if(!strcmp(v[a],"-s")){skip=1;continue;} if(!strcmp(v[a],"-r")){reset=1;continue;}
    FILE*f=fopen(v[a],"rb"); fseek(f,0,2); long len=ftell(f); rewind(f); uint8_t*d=malloc(len); fread(d,1,len,f); fclose(f);
    if(!first){ int t=OUT; Q(VIDIOC_STREAMOFF,&t); t=CAP; if(started)Q(VIDIOC_STREAMOFF,&t); for(int i=0;i<noo;i++)munmap(om[i],ol[i]); struct v4l2_requestbuffers z={.count=0,.type=OUT,.memory=V4L2_MEMORY_MMAP}; Q(VIDIOC_REQBUFS,&z); }
    struct v4l2_format o={.type=OUT}; o.fmt.pix_mp.pixelformat=V4L2_PIX_FMT_VP9; o.fmt.pix_mp.num_planes=1; o.fmt.pix_mp.plane_fmt[0].sizeimage=2<<20; Q(VIDIOC_S_FMT,&o);
    struct v4l2_requestbuffers r={.count=2,.type=OUT,.memory=V4L2_MEMORY_MMAP}; Q(VIDIOC_REQBUFS,&r); noo=r.count>8?8:r.count;
    for(int i=0;i<noo;i++){ struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.index=i,.type=OUT,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; Q(VIDIOC_QUERYBUF,&b); ol[i]=p[0].length; om[i]=mmap(0,ol[i],PROT_READ|PROT_WRITE,MAP_SHARED,vd,p[0].m.mem_offset); }
    int t=OUT; Q(VIDIOC_STREAMON,&t); if(first)Q(VIDIOC_SUBSCRIBE_EVENT,&es); 
    int fr[8],nf=0; for(int i=0;i<noo;i++)fr[nf++]=i; long pos=32; int in=0,outn=0,empty=0,last=0,stop=0,ev=0; int need=!first; (void)need; first=0;
    printf("%s\n",v[a]);
    for(int idle=0;idle<12&&!last;){ 
      while(nf&&pos<len&&!(reset&&in>=40)){ uint32_t n=*(uint32_t*)(d+pos); int i=fr[--nf]; memcpy(om[i],d+pos+12,n); pos+=12+n; struct v4l2_plane p[1]={{.bytesused=n,.length=ol[i]}}; struct v4l2_buffer b={.index=i,.type=OUT,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; b.timestamp.tv_sec=in; Q(VIDIOC_QBUF,&b); in++; }
      if(reset&&in>=40)break;
      if(pos>=len&&!stop){ struct v4l2_decoder_cmd k={.cmd=V4L2_DEC_CMD_STOP}; Q(VIDIOC_DECODER_CMD,&k); stop=1; }
      struct pollfd pf={vd,POLLIN|POLLOUT|POLLPRI,0}; if(poll(&pf,1,150)<=0){idle++;continue;} 
      if(pf.revents&POLLPRI){ struct v4l2_event e; while(ioctl(vd,VIDIOC_DQEVENT,&e)==0){ ev++; if(e.type==V4L2_EVENT_SOURCE_CHANGE){ if(started&&ev>=1){ int z=CAP; Q(VIDIOC_STREAMOFF,&z); struct v4l2_requestbuffers q={.count=0,.type=CAP,.memory=V4L2_MEMORY_MMAP}; Q(VIDIOC_REQBUFS,&q); } capinit(); } } }
      int did=0; { struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.type=OUT,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; while(ioctl(vd,VIDIOC_DQBUF,&b)==0){fr[nf++]=b.index;did=1;} }
      if(started)for(;;){ struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.type=CAP,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; if(ioctl(vd,VIDIOC_DQBUF,&b)<0)break; did=1; if(p[0].bytesused)outn++; else empty++; if(b.flags&V4L2_BUF_FLAG_LAST)last=1; else { b.flags=0; Q(VIDIOC_QBUF,&b);} }
      if(did)idle=0; else {idle++;usleep(50000);} }
    printf("   in %d, pictures %d, empty %d, events %d, last %d  %s\n",in,outn,empty,ev,last,reset?"":last?"ok":"STALLED"); if(!last&&!reset)bad=1;
    if(last&&!skip){ struct v4l2_decoder_cmd k={.cmd=V4L2_DEC_CMD_START}; Q(VIDIOC_DECODER_CMD,&k); } free(d); }
  return bad; }
