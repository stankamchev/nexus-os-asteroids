// SPDX-License-Identifier: MIT
// decode an H.264 stream on the video chip into memory from: m = the chip's own, h = dma heap, g = graphics (msm GEM, write-combined), c = graphics, cached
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
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <drm/drm.h>
#include <drm/msm_drm.h>
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <gbm.h>
static PFNEGLCREATEIMAGEKHRPROC pCreate; static PFNEGLDESTROYIMAGEKHRPROC pDestroy; static PFNGLEGLIMAGETARGETTEXTURE2DOESPROC pTarget;
static void gpu(int fd, uint8_t*m, size_t stride, size_t h){
  static EGLDisplay d; static uint8_t *px; if(!px){ int r=open("/dev/dri/renderD128",O_RDWR); struct gbm_device*g=gbm_create_device(r); d=eglGetPlatformDisplay(EGL_PLATFORM_GBM_KHR,g,0); eglInitialize(d,0,0); eglBindAPI(EGL_OPENGL_ES_API); EGLint ca[]={EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE}; EGLContext x=eglCreateContext(d,EGL_NO_CONFIG_KHR,0,ca); if(!eglMakeCurrent(d,0,0,x))printf("egl bad %x\n",eglGetError()); px=malloc(1920*1088*4); pCreate=(void*)eglGetProcAddress("eglCreateImageKHR"); pDestroy=(void*)eglGetProcAddress("eglDestroyImageKHR"); pTarget=(void*)eglGetProcAddress("glEGLImageTargetTexture2DOES"); printf("GPU: %s\n",glGetString(GL_RENDERER)); }
  for(int mod=0;mod<2;mod++) for(int pl=0;pl<2;pl++){
    EGLint w=pl?960:1920, hh=pl?h/2:h; EGLint a[40]={EGL_WIDTH,w,EGL_HEIGHT,hh,EGL_LINUX_DRM_FOURCC_EXT,pl?0x38385247:0x20203852,EGL_DMA_BUF_PLANE0_FD_EXT,fd,EGL_DMA_BUF_PLANE0_OFFSET_EXT,pl?(EGLint)(stride*h):0,EGL_DMA_BUF_PLANE0_PITCH_EXT,(EGLint)stride}; int n=12; if(mod){ a[n++]=EGL_DMA_BUF_PLANE0_MODIFIER_LO_EXT;a[n++]=0;a[n++]=EGL_DMA_BUF_PLANE0_MODIFIER_HI_EXT;a[n++]=0; } a[n]=EGL_NONE;
    EGLImageKHR im=pCreate(d,0,EGL_LINUX_DMA_BUF_EXT,0,a); if(!im){printf("  import failed %x\n",eglGetError());continue;}
    GLuint t,f,t2,p; glGenTextures(1,&t); glBindTexture(GL_TEXTURE_2D,t); pTarget(GL_TEXTURE_2D,im); glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST); glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST); glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE); glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glGenTextures(1,&t2); glBindTexture(GL_TEXTURE_2D,t2); glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA,w,hh,0,GL_RGBA,GL_UNSIGNED_BYTE,0); glGenFramebuffers(1,&f); glBindFramebuffer(GL_FRAMEBUFFER,f); glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,t2,0); glViewport(0,0,w,hh);
    const char*vs="attribute vec2 p;varying vec2 v;void main(){v=p*.5+.5;gl_Position=vec4(p,0,1);}",*fs="precision highp float;varying vec2 v;uniform sampler2D s;void main(){gl_FragColor=texture2D(s,v);}"; p=glCreateProgram(); GLuint sh=glCreateShader(GL_VERTEX_SHADER); glShaderSource(sh,1,&vs,0); glCompileShader(sh); glAttachShader(p,sh); sh=glCreateShader(GL_FRAGMENT_SHADER); glShaderSource(sh,1,&fs,0); glCompileShader(sh); glAttachShader(p,sh); glBindAttribLocation(p,0,"p"); glLinkProgram(p); glUseProgram(p); glBindTexture(GL_TEXTURE_2D,t);
    static const float q[]={-1,-1,3,-1,-1,3}; glVertexAttribPointer(0,2,GL_FLOAT,0,0,q); glEnableVertexAttribArray(0); glDrawArrays(GL_TRIANGLES,0,3); memset(px,7,w*hh*4); glReadPixels(0,0,w,hh,GL_RGBA,GL_UNSIGNED_BYTE,px);
    long same=0,zero=0,tot=0; for(int y=0;y<hh;y++)for(int x=0;x<w;x++){ uint8_t*o=m+(pl?stride*h:0)+y*stride+x*(pl?2:1); uint8_t*g=px+4*(y*w+x); int ok=g[0]==o[0]&&(!pl||g[1]==o[1]); same+=ok; zero+=!g[0]; tot++; }
    printf("  %s plane, %s: %ld%% equal, %ld%% zero, err %x\n",pl?"colour":"light ",mod?"linear stated":"layout unstated",same*100/tot,zero*100/tot,glGetError()); glDeleteTextures(1,&t); pDestroy(d,im); } }

#define OUT V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
#define CAP V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
#define N 10
static int vd; static int X(unsigned long r, void *a, const char *n){ int e; do e=ioctl(vd,r,a); while(e<0&&errno==EINTR); if(e<0&&errno!=EAGAIN){ printf("%s: %s\n",n,strerror(errno)); } return e; }
#define Q(r,a) X(r,a,#r)
static int alloc(char k, size_t sz){
  if(k=='h'){ int h=open("/dev/dma_heap/system",O_RDWR); struct dma_heap_allocation_data d={.len=sz,.fd_flags=O_RDWR|O_CLOEXEC}; if(h<0||ioctl(h,DMA_HEAP_IOCTL_ALLOC,&d)<0){perror("heap");exit(1);} close(h); return d.fd; }
  static int dr=-1; if(dr<0) dr=open("/dev/dri/renderD128",O_RDWR); struct drm_msm_gem_new g={.size=sz,.flags=k=='g'?MSM_BO_WC:MSM_BO_CACHED}; if(ioctl(dr,DRM_IOCTL_MSM_GEM_NEW,&g)<0){perror("gem");exit(1);}
  struct drm_prime_handle p={.handle=g.handle,.flags=DRM_RDWR|DRM_CLOEXEC}; if(ioctl(dr,DRM_IOCTL_PRIME_HANDLE_TO_FD,&p)<0){perror("prime");exit(1);} return p.fd; }
int main(int c,char**v){
  char k=v[2][0]; FILE*f=fopen(v[1],"rb"); fseek(f,0,2); size_t len=ftell(f); rewind(f); uint8_t*d=malloc(len); fread(d,1,len,f); vd=open("/dev/video12",O_RDWR|O_NONBLOCK);
  struct v4l2_event_subscription es={.type=V4L2_EVENT_SOURCE_CHANGE}; Q(VIDIOC_SUBSCRIBE_EVENT,&es);
  struct v4l2_format o={.type=OUT}; o.fmt.pix_mp.pixelformat=V4L2_PIX_FMT_H264; o.fmt.pix_mp.width=1920; o.fmt.pix_mp.height=1080; o.fmt.pix_mp.num_planes=1; o.fmt.pix_mp.plane_fmt[0].sizeimage=2<<20; Q(VIDIOC_S_FMT,&o);
  struct v4l2_requestbuffers r={.count=4,.type=OUT,.memory=V4L2_MEMORY_MMAP}; Q(VIDIOC_REQBUFS,&r); uint8_t*om[8]; size_t ol[8]; int no=r.count; if(no>8)no=8;
  for(int i=0;i<no;i++){ struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.index=i,.type=OUT,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; Q(VIDIOC_QUERYBUF,&b); ol[i]=p[0].length; om[i]=mmap(0,ol[i],PROT_READ|PROT_WRITE,MAP_SHARED,vd,p[0].m.mem_offset); }
  int ty=OUT; Q(VIDIOC_STREAMON,&ty);
  // split into access units at each start code of an AUD, SPS or first slice
  size_t *au=malloc(8*100000); int na=0; int vcl=1; for(size_t i=0;i+4<len;i++) if(!d[i]&&!d[i+1]&&d[i+2]==1){ int t=d[i+3]&31; int first=(t==1||t==5)&&(d[i+4]&128); if(t==9||t==7||t==6||first){ if(vcl){ size_t s=i; if(s&&!d[s-1])s--; au[na++]=s; vcl=0; } } if(t==1||t==5)vcl=1; i+=3; } au[na]=len;
  int next=0, freeo[8], nf=0; for(int i=0;i<no;i++) freeo[nf++]=i; int cap=0, got=0, zero=0, err=0; size_t csz=0,ystride=0,h=0; int fd[N]; uint8_t*cm[N]; uint64_t sum=1469598103934665603ULL;
  for(int idle=0; idle<12 && got<60;){
    while(nf&&next<na){ int i=freeo[--nf]; size_t n=au[next+1]-au[next]; if(n>ol[i])break; memcpy(om[i],d+au[next],n); struct v4l2_plane p[1]={{.bytesused=n,.length=ol[i]}}; struct v4l2_buffer b={.index=i,.type=OUT,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; b.timestamp.tv_sec=next; if(Q(VIDIOC_QBUF,&b)<0)return 1; next++; }
    struct pollfd pf={vd,POLLIN|POLLOUT|POLLPRI,0}; if(poll(&pf,1,150)<=0){idle++;continue;}
    if(pf.revents&POLLPRI){ struct v4l2_event e; while(ioctl(vd,VIDIOC_DQEVENT,&e)==0) if(e.type==V4L2_EVENT_SOURCE_CHANGE&&!cap){
      struct v4l2_format g={.type=CAP}; Q(VIDIOC_G_FMT,&g); g.fmt.pix_mp.pixelformat=V4L2_PIX_FMT_NV12; Q(VIDIOC_S_FMT,&g); csz=g.fmt.pix_mp.plane_fmt[0].sizeimage; ystride=g.fmt.pix_mp.plane_fmt[0].bytesperline; h=g.fmt.pix_mp.height; printf("picture %ux%zu stride %zu size %zu planes %d\n",g.fmt.pix_mp.width,h,ystride,csz,g.fmt.pix_mp.num_planes);
      struct v4l2_requestbuffers q={.count=N,.type=CAP,.memory=k=='m'?V4L2_MEMORY_MMAP:V4L2_MEMORY_DMABUF}; Q(VIDIOC_REQBUFS,&q); cap=1;
      for(int i=0;i<N;i++){ struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.index=i,.type=CAP,.memory=q.memory,.length=1,.m.planes=p}; if(k=='m'){ Q(VIDIOC_QUERYBUF,&b); cm[i]=mmap(0,csz,PROT_READ,MAP_SHARED,vd,p[0].m.mem_offset); } else { fd[i]=alloc(k,(csz+4095)&~4095UL); cm[i]=mmap(0,csz,PROT_READ,MAP_SHARED,fd[i],0); if(cm[i]==MAP_FAILED)perror("mmap"); p[0].m.fd=fd[i]; p[0].length=csz; } Q(VIDIOC_QBUF,&b); }
      ty=CAP; Q(VIDIOC_STREAMON,&ty); } }
    idle=0;
    { struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.type=OUT,.memory=V4L2_MEMORY_MMAP,.length=1,.m.planes=p}; while(ioctl(vd,VIDIOC_DQBUF,&b)==0) freeo[nf++]=b.index; }
    if(cap) for(;;){ struct v4l2_plane p[1]={0}; struct v4l2_buffer b={.type=CAP,.memory=k=='m'?V4L2_MEMORY_MMAP:V4L2_MEMORY_DMABUF,.length=1,.m.planes=p}; if(ioctl(vd,VIDIOC_DQBUF,&b)<0)break;
      if(b.flags&V4L2_BUF_FLAG_ERROR)err++; if(p[0].bytesused){ uint8_t*m=cm[b.index]; struct dma_buf_sync s={DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ}; if(k!='m'&&ioctl(fd[b.index],DMA_BUF_IOCTL_SYNC,&s)<0&&!got)perror("sync"); int nz=0; for(size_t y=0;y<1080;y+=8)for(size_t x=0;x<1920;x+=8){ uint8_t a=m[y*ystride+x]; nz+=a!=0; sum=(sum^a)*1099511628211ULL; } if(nz<100)zero++; s.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ; if(k!='m')ioctl(fd[b.index],DMA_BUF_IOCTL_SYNC,&s); got++; if(got==1||got==40){ int e=-1; if(k=='m'){ struct v4l2_exportbuffer x={.type=CAP,.index=b.index,.flags=O_RDWR|O_CLOEXEC}; Q(VIDIOC_EXPBUF,&x); e=x.fd; } else e=fd[b.index]; gpu(e,m,ystride,h); if(k=='m')close(e); } if(got==1)printf("first picture: %d of 32400 points not zero\n",nz); }
      if(k!='m'){p[0].m.fd=fd[b.index];p[0].length=csz;} b.flags=0; if(got<60)Q(VIDIOC_QBUF,&b); }
  }
  printf("%c: pictures %d, empty %d, errors %d, sum %016llx\n",k,got,zero,err,(unsigned long long)sum); return 0; }
