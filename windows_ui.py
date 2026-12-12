"""Windows 11 backdrop, theme and notification-area integration."""
import ctypes as c
from ctypes import wintypes as w
import winreg
from collections import deque

u=c.windll.user32
dwm=c.windll.dwmapi
shell=c.windll.shell32
ctl=c.windll.comctl32
PTR=c.c_size_t
RESULT=c.c_ssize_t
PROC=c.WINFUNCTYPE(RESULT,w.HWND,w.UINT,PTR,RESULT,PTR,PTR)
ctl.DefSubclassProc.argtypes=[w.HWND,w.UINT,PTR,RESULT]
ctl.DefSubclassProc.restype=RESULT
u.SendMessageW.argtypes=[w.HWND,w.UINT,PTR,RESULT]
u.SendMessageW.restype=RESULT
u.GetDC.restype=w.HDC
u.WindowFromPoint.argtypes=[w.POINT]
u.WindowFromPoint.restype=w.HWND
gdi=c.windll.gdi32
gdi.GetPixel.argtypes=[w.HDC,c.c_int,c.c_int]
gdi.GetPixel.restype=w.DWORD

def backdrop_gray(hwnd,margin,fallback):
    """Read only the widget's unobstructed, empty top/bottom margins."""
    rect=w.RECT()
    if not hwnd or not u.IsWindowVisible(hwnd) or not u.GetWindowRect(hwnd,c.byref(rect)):
        return fallback
    values=[]
    dc=w.HDC(u.GetDC(None))
    if not dc:return fallback
    try:
        for y in (rect.top+margin,rect.bottom-margin):
            for i in (1,3,5,7,9):
                x=rect.left+(rect.right-rect.left)*i//10
                hit=u.WindowFromPoint(w.POINT(x,y))
                if not hit or u.GetAncestor(w.HWND(hit),2)!=hwnd.value:continue
                rgb=gdi.GetPixel(dc,x,y)
                if rgb!=0xffffffff:
                    values.append(.2126*(rgb&255)+.7152*((rgb>>8)&255)+.0722*((rgb>>16)&255))
    finally:
        u.ReleaseDC(None,dc)
    return sum(values)/len(values) if values else fallback

def preferences():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            def setting(name,default):
                try:return bool(winreg.QueryValueEx(key,name)[0])
                except OSError:return default
            light=setting('SystemUsesLightTheme',setting('AppsUseLightTheme',True))
            transparent=setting('EnableTransparency',True)
    except OSError:
        light,transparent=True,False
    hc=(w.DWORD*4)(16)
    if u.SystemParametersInfoW(0x42,16,c.byref(hc),0) and hc[1]&1:
        transparent=False
        light=(u.GetSysColor(5)&255)>127
    return light,transparent

class CompositionData(c.Structure):
    _fields_=[('attr',c.c_int),('data',c.c_void_p),('size',c.c_size_t)]

class Glass:
    def __init__(self,hwnd,canvas):
        self.hwnd=hwnd
        self.child=w.HWND(canvas.winfo_id())
        self.enabled=False
        self.key=0
    def apply(self,light,transparent):
        def attr(k,v):
            return dwm.DwmSetWindowAttribute(self.hwnd,k,c.byref(c.c_int(v)),4)==0
        attr(20,int(not light))
        self.key=0xF4F4F4 if light else 0x282828
        ex=u.GetWindowLongW(self.child,-20)
        self.enabled=False
        # A dashboard normally sits behind the foreground app. The DWM
        # transient backdrop alone turns solid as soon as focus changes.
        attr(38,1)
        accent=False
        if hasattr(u,'SetWindowCompositionAttribute'):
            policy=(c.c_uint*4)(4 if transparent else 0,0,0x90fffdfb if light else 0xa6332d28,0)
            buf=CompositionData(19,c.addressof(policy),c.sizeof(policy))
            accent=bool(u.SetWindowCompositionAttribute(self.hwnd,c.byref(buf)))
        if transparent and (accent or attr(38,3)):
            margins=(c.c_int*4)(-1,-1,-1,-1)
            if dwm.DwmExtendFrameIntoClientArea(self.hwnd,c.byref(margins))==0:
                u.SetWindowLongW(self.child,-20,ex|0x80000)
                self.enabled=bool(u.SetLayeredWindowAttributes(self.child,self.key,255,3))
        if not self.enabled:
            attr(38,1)
            dwm.DwmExtendFrameIntoClientArea(self.hwnd,c.byref((c.c_int*4)()))
            u.SetWindowLongW(self.child,-20,ex&~0x80000)
        # Clip the compositor's own acrylic surface, not only the Tk window region.
        attr(33,2)  # DWMWA_WINDOW_CORNER_PREFERENCE / DWMWCP_ROUND
        attr(34,0xfffffffe)  # no contrasting frame
        u.RedrawWindow(self.hwnd,None,None,0x185)
        return self.enabled
    def fade(self,opacity):
        u.SetLayeredWindowAttributes(self.child,self.key,round(255*opacity),3)

class IconData(c.Structure):
    _fields_=[('size',w.DWORD),('hwnd',w.HWND),('id',w.UINT),('flags',w.UINT),
        ('message',w.UINT),('icon',w.HICON),('tip',w.WCHAR*128),('state',w.DWORD),
        ('mask',w.DWORD),('info',w.WCHAR*256),('version',w.UINT),
        ('infoTitle',w.WCHAR*64),('infoFlags',w.DWORD),('guid',c.c_byte*16),('balloon',w.HICON)]

SINK_TITLE='LLM-Session-18751-Notification-Area'
RESTORE=0x8000+174

def restore_existing():
    u.FindWindowW.restype=w.HWND
    handle=u.FindWindowW('STATIC',SINK_TITLE)
    return bool(handle and u.PostMessageW(w.HWND(handle),RESTORE,0,0))

class Tray:
    def __init__(self,app,hwnd,toggle,popup):
        self.app=app
        self.hwnd=hwnd
        self.toggle=toggle
        self.popup=popup
        self.restart=u.RegisterWindowMessageW('TaskbarCreated')
        # Use a dedicated invisible message sink; never subclass Tk's WndProc.
        u.CreateWindowExW.restype=w.HWND
        self.sink=w.HWND(u.CreateWindowExW(0x80,'STATIC',SINK_TITLE,0x80000000,
                                           0,0,0,0,None,None,None,None))
        self.pending=deque()
        self.proc=PROC(self.handle)
        self.data=IconData(c.sizeof(IconData),self.sink,1,7,0x8000+173)
        self.data.tip='구독 세션 관리'
        # Create a 32-bit notification icon even when Tk has no native frame icon.
        pixels=(w.DWORD*1024)()
        for y in range(32):
            for x in range(32):
                rgba=0xff263447
                if (max(0,6-x,x-25)**2+max(0,6-y,y-25)**2)>36:rgba=0
                elif 5<=x<27 and (8<=y<13 or 19<=y<24):
                    rgba=0xffffa36c if y<13 and x<24 else 0xff63c7ff if y>13 and x<19 else 0xff53647a
                pixels[y*32+x]=rgba
        u.CreateIcon.restype=w.HICON
        self.data.icon=u.CreateIcon(None,32,32,1,32,(c.c_byte*128)(),pixels)
        self.installed=bool(ctl.SetWindowSubclass(self.sink,self.proc,1,0))
        self.active=False
        self.add()
        self.dispatch()
    def dispatch(self):
        if not self.installed:return
        self.app.after(60,self.dispatch)
        while self.pending:
            event=self.pending.popleft()
            if event=='restart':self.app.after(300,self.add)
            elif event=='toggle':self.toggle()
            elif event=='restore':
                if not u.IsWindowVisible(self.hwnd):self.toggle()
                else:u.SetForegroundWindow(self.hwnd)
            else:self.popup(event)
    def add(self):
        if not self.installed:return
        self.active=bool(shell.Shell_NotifyIconW(0,c.byref(self.data)) or
                         shell.Shell_NotifyIconW(1,c.byref(self.data)))
        if not self.active:self.app.after(3000,self.add)
    def handle(self,h,msg,wp,lp,ident,ref):
        if msg==self.restart:
            self.pending.append('restart')
        elif msg==RESTORE:
            self.pending.append('restore')
            return 0
        elif msg==self.data.message:
            if lp==0x202:self.pending.append('toggle')
            if lp==0x205:
                point=w.POINT()
                u.GetCursorPos(c.byref(point))
                self.pending.append(point)
            return 0
        return ctl.DefSubclassProc(h,msg,wp,lp)
    def popup_menu(self,point,labels):
        u.CreatePopupMenu.restype=w.HMENU
        handle=w.HMENU(u.CreatePopupMenu())
        try:
            for i,label in enumerate(labels,1):
                u.AppendMenuW(handle,0 if label else 0x800,i,label)
            u.ShowWindow(self.sink,4)
            u.SetForegroundWindow(self.sink)
            return u.TrackPopupMenuEx(handle,0x102,point.x,point.y,self.sink,None)
        finally:
            u.PostMessageW(self.sink,0,0,0)
            u.ShowWindow(self.sink,0)
            u.DestroyMenu(handle)
    def remove(self):
        if self.installed:
            shell.Shell_NotifyIconW(2,c.byref(self.data))
            ctl.RemoveWindowSubclass(self.sink,self.proc,1)
            self.active=self.installed=False
        if self.sink:
            u.DestroyWindow(self.sink)
            self.sink=None
        if self.data.icon:
            u.DestroyIcon(w.HICON(self.data.icon))
            self.data.icon=None

# Package application IDs, not session URLs or command-line executables.
APP_IDS={'Claude':'Claude_pzs8sxrjxfjjc!Claude','Codex':'OpenAI.Codex_2p2nqsd0c76g0!App'}

def matches_app(hwnd,name):
    if not hwnd or not u.IsWindowVisible(hwnd) or u.GetWindowLongW(hwnd,-20)&0x80:return False
    if u.GetWindow(hwnd,4):return False  # owned popup
    k=c.windll.kernel32
    k.OpenProcess.restype=w.HANDLE
    pid=w.DWORD()
    u.GetWindowThreadProcessId(hwnd,c.byref(pid))
    process=w.HANDLE(k.OpenProcess(0x1000,False,pid))
    if not process:return False
    try:
        buf=c.create_unicode_buffer(256)
        length=w.UINT(len(buf))
        return k.GetApplicationUserModelId(process,c.byref(length),buf)==0 and buf.value.casefold()==APP_IDS[name].casefold()
    finally:k.CloseHandle(process)

def foreground_app(name):
    u.GetForegroundWindow.restype=w.HWND
    hwnd=w.HWND(u.GetForegroundWindow())
    return bool(hwnd and not u.IsIconic(hwnd) and matches_app(hwnd,name))

def app_window(name):
    found=[]
    @c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def visit(handle,_):
        hwnd=w.HWND(handle)
        if not matches_app(hwnd,name):return True
        found.append(hwnd)
        return False
    u.EnumWindows(visit,0)
    return found[0] if found else None

def focus_app(name):
    import os
    hwnd=app_window(name)
    if hwnd:
        if u.IsIconic(hwnd):u.ShowWindow(hwnd,9)
        u.SetForegroundWindow(hwnd)
    else:
        os.startfile('shell:AppsFolder\\'+APP_IDS[name])
