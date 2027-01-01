"""drag.py x0 y0 x1 y1 [hold]: press, move, release with a virtual pointer (logical 405x897)."""
import os, socket, struct, sys, time
s=socket.socket(socket.AF_UNIX); s.connect(os.path.join(os.environ['XDG_RUNTIME_DIR'],os.environ['WAYLAND_DISPLAY']))
def req(o,op,b=b''): s.sendall(struct.pack('<II',o,(len(b)+8)<<16|op)+b)
def st(t): b=t.encode()+b'\0'; return struct.pack('<I',len(b))+b+b'\0'*(-len(b)%4)
req(1,1,struct.pack('<I',2)); req(1,0,struct.pack('<I',3))
buf=b''; g={}; done=False
while not done:
    buf+=s.recv(65536)
    while len(buf)>=8:
        o,h=struct.unpack('<II',buf[:8]); n=h>>16
        if len(buf)<n: break
        p=buf[8:n]; buf=buf[n:]
        if o==2 and h&0xffff==0:
            name,l=struct.unpack('<II',p[:8]); g[p[8:8+l-1].decode()]=name
        elif o==3: done=True
i='zwlr_virtual_pointer_manager_v1'
req(2,0,struct.pack('<I',g[i])+st(i)+struct.pack('<II',1,4)); req(4,0,struct.pack('<II',0,5))
t=lambda:int(time.monotonic()*1000)&0xffffffff
def move(x,y): req(5,1,struct.pack('<IIIII',t(),int(x*10),int(y*10),4050,8970)); req(5,4)
def btn(v): req(5,2,struct.pack('<III',t(),0x110,v)); req(5,4)
x0,y0,x1,y1=map(float,sys.argv[1:5]); hold=float(sys.argv[5]) if len(sys.argv)>5 else 0.03
move(x0,y0); time.sleep(.05); btn(1); time.sleep(hold)
if (x0,y0)!=(x1,y1):
    for k in range(1,13): move(x0+(x1-x0)*k/12,y0+(y1-y0)*k/12); time.sleep(.016)
    if len(sys.argv)>6: time.sleep(float(sys.argv[6]))
btn(0); time.sleep(.1)
