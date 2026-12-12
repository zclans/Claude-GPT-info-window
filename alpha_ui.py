"""Per-pixel alpha for foreground elements above the acrylic canvas."""
import ctypes as c
from ctypes import wintypes as w
import struct, math
from functools import lru_cache

u=c.windll.user32
g=c.windll.gdi32
for fn in (g.CreateCompatibleDC,g.CreateDIBSection,g.SelectObject,g.CreateFontW,u.CreateWindowExW):
    fn.restype=c.c_void_p

@lru_cache(maxsize=32)
def channels(color):
    return [bytes(round(i*k/255) for i in range(256)) for k in bytes.fromhex(color[1:])[::-1]]

def pixels(mask,color):
    bgra=bytearray(len(mask)*4)
    for i,table in enumerate(channels(color)):
        bgra[i::4]=mask.translate(table)
    bgra[3::4]=mask
    return bytes(bgra)

def capsule_mask(width,height):
    radius=min(width,height)/2
    mask=bytearray()
    for y in range(height):
        edges=[]
        for k in range(8):
            dy=max(0,abs(y+(k+.5)/8-height/2)-(height/2-radius))
            edges.append(radius-math.sqrt(max(0,radius*radius-dy*dy)))
        for x in range(width):
            depth=min(x+1,width-x)
            mask.append(round(255*sum(min(1,max(0,depth-edge)) for edge in edges)/8))
    return bytes(mask)

class Sprite:
    def __init__(self,parent):
        # Clicks must pass through to the widget, never to the program behind it.
        self.h=w.HWND(u.CreateWindowExW(0x8080020,'STATIC','',0x40000000,
            0,0,0,0,w.HWND(parent),None,None,None))
        if not self.h:raise c.WinError()
        self.dc=w.HDC(g.CreateCompatibleDC(None))
        self.bitmap=None
        self.key=self.placement=None
        self.shown=False
        self.pos=None

    def render(self,width,height,color,label=None,size=0,bold=False):
        key=(width,height,color,label,size,bold)
        if self.key==key:return
        header=struct.pack('<IiiHHIIiiII',40,width,-height,1,32,0,0,0,0,0,0)
        addr=c.c_void_p()
        bmp=w.HBITMAP(g.CreateDIBSection(self.dc,header,0,c.byref(addr),None,0))
        if not bmp:raise c.WinError()
        old=w.HANDLE(g.SelectObject(self.dc,bmp))
        if self.bitmap:g.DeleteObject(old)
        else:self.stock=old
        self.bitmap=bmp
        if label is None:
            mask=capsule_mask(width,height)
        else:
            # Grayscale coverage, not ClearType RGB subpixels on a solid matte.
            font=w.HANDLE(g.CreateFontW(-size,0,0,0,700 if bold else 400,0,0,0,1,0,0,4,0,'Malgun Gothic'))
            prev=w.HANDLE(g.SelectObject(self.dc,font))
            c.memset(addr,0,width*height*4)
            g.SetTextColor(self.dc,0xffffff)
            g.SetBkMode(self.dc,1)
            rect=w.RECT(1,0,width-1,height)
            u.DrawTextW(self.dc,label,-1,c.byref(rect),0x824)
            g.GdiFlush()
            g.SelectObject(self.dc,prev)
            g.DeleteObject(font)
            mask=c.string_at(addr,width*height*4)[::4]
        c.memmove(addr,pixels(mask,color),width*height*4)
        self.key=key
        self.placement=None

    def show(self,x,y,width,offset=0,opacity=255):
        width=min(width,self.key[0]-offset)
        if width<=0:return self.hide()
        dest=w.POINT(x,y)
        src=w.POINT(offset,0)
        dims=w.SIZE(width,self.key[1])
        blend=(c.c_ubyte*4)(0,0,opacity,1)
        self.pos=(x,y,width,offset)
        if self.placement!=(self.pos,opacity):
            if not u.UpdateLayeredWindow(self.h,None,c.byref(dest),c.byref(dims),self.dc,
                                         c.byref(src),0,c.byref(blend),2):
                raise c.WinError()
            self.placement=(self.pos,opacity)
        if not self.shown:
            u.SetWindowPos(self.h,0,0,0,0,0,0x53)
            self.shown=True

    def hide(self):
        if self.shown:u.ShowWindow(self.h,0)
        self.shown=False

    def close(self):
        if self.bitmap:
            g.SelectObject(self.dc,self.stock)
            g.DeleteObject(self.bitmap)
        g.DeleteDC(self.dc)
        u.DestroyWindow(self.h)
