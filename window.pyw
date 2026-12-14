from windows_ui import focus_app,foreground_app,Glass,Tray,preferences,restore_existing,backdrop_gray
import ctypes, json, queue, threading, time, math
from datetime import datetime, timezone, timedelta
from pathlib import Path
from http.client import HTTPConnection
import tkinter as tk
from ctypes import wintypes as wt

user = ctypes.windll.user32
user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
user.GetDpiForWindow.argtypes=[ctypes.c_void_p]
user.GetAncestor.restype=ctypes.c_void_p
user.FindWindowExW.argtypes=[wt.HWND,wt.HWND,wt.LPCWSTR,wt.LPCWSTR]
user.FindWindowExW.restype=wt.HWND
user.GetWindow.argtypes=[wt.HWND,wt.UINT]
user.GetWindow.restype=wt.HWND
user.SetWindowPos.argtypes=[wt.HWND,wt.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wt.UINT]
ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Local.LLM.SessionMonitor')
title = '구독 세션 관리'
prefs = Path(__file__).with_name('window.json')
try:
    cfg = json.loads(prefs.read_text())
except (OSError, ValueError):
    cfg = {}
bg, panel, line = '#10151d', '#19212c', '#354254'
fg, muted, green = '#eff5fc', '#adbdcf', '#85e8c5'
colors = {'Claude':'#ffab7e', 'Codex':'#78caff'}
kst = timezone(timedelta(hours=9))
def fmt(t):
    return datetime.fromtimestamp(t,kst).strftime('%H:%M') if t else '—'

def reset_pair(t,now,idle=False):
    if idle:return '5:00 / —'
    if not t:return '— / —'
    hours,minutes=divmod(max(0,math.ceil((t-now)/60)),60)
    return f'{hours}:{minutes:02d} / {fmt(t)}'

def weekly_label(t,now):
    if not t or t<=now:return '—'
    remaining=t-now
    if remaining<=86400:return f'{math.ceil(remaining/3600)}h'
    return 'd'+str(math.ceil(remaining/86400))

if __name__=='__main__' and restore_existing():raise SystemExit
app = tk.Tk()
app.overrideredirect(True)
app.title(title)
app.configure(bg=bg)
hwnd=glass=tray=theme=None
light=False
def monitor_scale():return (user.GetDpiForWindow(hwnd) or 96)/96
scale=monitor_scale()
def px(n): return round(n*scale)
def font(size,bold=False): return ('Malgun Gothic',-px(size),'bold' if bold else 'normal')
dual=prefs.with_name('dual-codex.enabled').is_file()
MIN_W,MIN_H=(366 if dual else 244),114
app.minsize(px(MIN_W),px(MIN_H))
if not cfg.get('compact'):
    cfg.update(compact=True,h=max(188,cfg.get('h',264)-30))
if not cfg.get('slim'):
    cfg.update(slim=True,w=MIN_W if cfg.get('w',336)<=337 else cfg['w'])
if not cfg.get('inline_time'):
    cfg.update(inline_time=True,h=max(MIN_H,cfg['h']-16))
if not cfg.get('full_bars'):
    cfg.update(full_bars=True,h=MIN_H if cfg['h']==172 else cfg['h'])
if dual!=cfg.get('dual',False):
    cfg.update(dual=dual,w=max(MIN_W,round(cfg['w']*(1.5 if dual else 2/3))))
if not cfg.get('tight_spacing'):
    cfg.update(tight_spacing=True,h=max(MIN_H,cfg['h']-34))
logical=[cfg['w'],cfg['h']]
app.geometry('%dx%d'%tuple(map(px,logical)))
icon = tk.PhotoImage(width=32,height=32)
icon.put(panel,to=(0,0,32,32))
for y,w,c in [(8,19,colors['Claude']),(19,13,colors['Codex'])]:
    icon.put(line,to=(5,y,27,y+5))
    icon.put(c,to=(5,y,5+w,y+5))
app.iconphoto(True,icon)
canvas = tk.Canvas(app,bg=bg,highlightthickness=0)
canvas.pack(fill='both',expand=True)
logos={}
def logo(n,x,y,size):
    side=min((16,20,24,30,32,36,40,48,60,64,72),key=lambda s:abs(s-px(size)))
    if light and n=='Codex':n='Codex-light'
    if (n,side) not in logos:
        logos[n,side]=tk.PhotoImage(file=str(prefs.parent/'icons'/f'{n}-{side}.png'))
    return canvas.create_image(px(x),px(y),image=logos[n,side],anchor='w')
import os
from activity import Monitor,claude,codex,session_url
monitor=Monitor()
updates=queue.Queue()
rows={}
marquees={}
dot_targets={}
grid_targets={}
failed_open={}
summary_top=0
flashes=0
blink_ink=None
def contrast_ink(gray):
    level=round(max(12,gray*.48-62) if gray>=128 else min(255,208+gray*.4))
    return '#'+f'{level:02x}'*3

def flash():
    global flashes
    flashes+=2
    if flashes==2:pulse()
def pulse():
    global flashes,blink_ink
    if not flashes:return
    if flashes%2==0:
        gray=sum(bytes.fromhex(bg[1:]))/3
        if glass and glass.enabled:
            gray=backdrop_gray(hwnd,px(3),gray)
        blink_ink=contrast_ink(gray)
    canvas.delete('blink')
    canvas.create_rectangle(0,0,canvas.winfo_width(),canvas.winfo_height(),
        outline=blink_ink,width=px(9),tags='blink')
    fade(.58)
    app.after(160,restore)
def restore():
    global flashes
    canvas.delete('blink')
    fade(1)
    flashes-=1
    if flashes:app.after(165,pulse)
def observe():
    while True:
        for name,reader in [('Claude',claude),('Codex',codex)]:
            try:
                result=claude(foreground=foreground_app('Claude')) if name=='Claude' else reader()
                updates.put((name,result))
            except Exception:updates.put((name,None))
        time.sleep(2)
def open_session(n,sid):
    if not sid:return
    try:
        os.startfile(session_url(n,sid))
    except (OSError,ValueError):
        failed_open[n]=time.time()+4
        app.after(4100,draw)
    else:
        failed_open.pop(n,None)
        monitor.opened(n,sid)
    draw()

def shift(age,period):
    # Pixel-aligned copies: only the first lap pauses for one second.
    speed=32*scale
    laps=math.ceil((180-1)*speed/period)
    travel=max(0,age-1)*speed
    if age<0 or travel>=laps*period:return None
    return round(travel)%period

def position_ticker(item,offset):
    _,left,cy,period,right,copy=marquees[item]
    x=left+copy*period-offset
    if item in moving_text:
        layer,top=moving_text[item]
        start=max(left,x)
        layer.show(start,top,right-start,start-x,opacity)
    else:canvas.coords(item,x+1,cy)

bars={}
transitions={}
bar_job=None
def bar_duration(start,target):
    return 2.0 if target<start else .8

def bar_value(key,at):
    start,target,since=transitions[key]
    if since is None:return target
    t=min(1,max(0,(at-since)/bar_duration(start,target)))
    return start+(target-start)*t*t*(3-2*t)

def paint_bars():
    global bar_job
    bar_job=None
    at=time.monotonic()
    moving=False
    for key,(image,width,height,color) in bars.items():
        start,target,since=transitions[key]
        moving |= start!=target and at-since<bar_duration(start,target)
        end=width*bar_value(key,at)
        track=bytes.fromhex(line[1:])
        fill=bytes.fromhex(color[1:])
        base=bytes.fromhex(panel[1:])
        radius=height/2
        def blend(a,b,k):
            return bytes(round(x+(z-x)*k) for x,z in zip(a,b))
        # Render horizontal spans with fractional coverage at the rounded cap.
        rows=[]
        for y in range((height+1)//2):
            inset=radius-math.sqrt(radius**2-(radius-y-.5)**2)
            left=math.ceil(inset)
            right=width-left
            tip=max(left,min(right,end-inset))
            whole=int(tip)
            row=base*int(inset)
            if inset%1:
                row+=blend(base,fill if end>=height else track,1-inset%1)
            row+=fill*(whole-left)
            if whole<right:
                row+=blend(track,fill,tip-whole)+track*(right-whole-1)
            if inset%1:
                row+=blend(base,blend(track,fill,max(0,1-width+end)),1-inset%1)
            row+=base*int(inset)
            rows.append(row)
        data=b''.join(rows+rows[:height//2][::-1])
        image.configure(data=f'P6\n{width} {height}\n255\n'.encode()+data,format='PPM')
    if moving:bar_job=app.after(16,paint_bars)

def animate():
    app.after(33 if marquees else 250,animate)
    now=time.time()
    for item,(stamp,_,_,period,_,_) in list(marquees.items()):
        offset=shift(now-stamp,period)
        if offset is None:
            draw()
            return
        position_ticker(item,offset)

def save():
    if app.state()=='normal':
        cfg.update(w=round(app.winfo_width()/scale),h=round(app.winfo_height()/scale))
    prefs.write_text(json.dumps(cfg))
def pin(change=True):
    enabled=bool(cfg.get('pin',False)) ^ change
    app.attributes('-topmost',enabled)
    cfg['pin']=enabled
    if 'menu' in globals():menu.entryconfigure(0,label='항상 위 해제' if enabled else '항상 위 고정')
    if change: save()
pin(False)
data={}
online=False
busy=False
results=queue.Queue()
def request(name=None):
    if busy or (name and not online):return
    def fetch():
        try:
            if name:
                c=HTTPConnection('127.0.0.1',18751,timeout=2)
                c.request('POST','/'+name,headers={'Origin':'http://127.0.0.1:18751','X-Local':'1'})
                if c.getresponse().status!=200:raise ValueError()
                c.close()
            c=HTTPConnection('127.0.0.1',18751,timeout=2)
            c.request('GET','/state')
            state=json.loads(c.getresponse().read())
            c.close()
            results.put(state if all(k in state for k in ('Claude','Codex','logs')) else None)
        except Exception:results.put(None)
    start(fetch)
def start(fn):
    global busy
    busy=True
    threading.Thread(target=fn,daemon=True).start()
def fade(value):
    global opacity
    opacity=round(255*value)
    if glass and glass.enabled:
        glass.fade(value)
        for layer in sprites.values():
            if layer.shown:layer.show(*layer.pos,opacity)
    else:app.attributes('-alpha',value)

def set_theme(options):
    global theme,light,bg,panel,line,fg,colors
    theme=options
    light,transparent=options
    if app.attributes('-alpha')==1:
        user.SetWindowLongW(hwnd,-20,user.GetWindowLongW(hwnd,-20)&~0x80000)
    acrylic=glass.apply(light,transparent)
    bg,panel,line,fg=('#f3f5f8','#f3f5f8','#d3dbe4','#253448') if light else (
        '#191a1d','#292a2d','#50545b','#f6f7fa')
    colors=({'Claude':'#db8867','Codex':'#6196c8'} if light else
            {'Claude':'#e99c7b','Codex':'#82b4e7'})
    if acrylic:bg=panel='#f4f4f4' if light else '#282828'
    app.configure(bg='#000000' if acrylic else bg)
    canvas.configure(bg=bg)
    draw()

def watch_theme():
    app.after(1500,watch_theme)
    current=preferences()
    if current!=theme and not flashes:set_theme(current)

from alpha_ui import Sprite
sprites={}
moving_text={}
opacity=255
def overlay(key):
    if key not in sprites:sprites[key]=Sprite(app.winfo_id())
    return sprites[key]

def composite_text():
    moving_text.clear()
    used=set()
    if glass and glass.enabled:
        for index,item in enumerate(canvas.find_all()):
            if canvas.type(item)!='text':continue
            label=canvas.itemcget(item,'text')
            if not label:continue
            x,y,r,b=canvas.bbox(item)
            family,size,weight=app.tk.splitlist(canvas.itemcget(item,'font'))
            key=('text',index)
            try:
                layer=overlay(key)
                layer.render(r-x,b-y,canvas.itemcget(item,'fill'),label,abs(int(size)),weight=='bold')
                if item in marquees:
                    stamp,_,_,period,_,_=marquees[item]
                    moving_text[item]=(layer,y)
                    position_ticker(item,shift(time.time()-stamp,period) or 0)
                else:layer.show(x,y,r-x,0,opacity)
                canvas.itemconfigure(item,state='hidden')
                used.add(key)
            except OSError:
                moving_text.pop(item,None)
                used.discard(key)
        for key,(x,y,r,b,_) in dot_targets.items():
            item=alert_items[key]
            try:
                layer=overlay(key)
                layer.render(r-x,b-y,canvas.itemcget(item,'fill'))
                layer.show(x,y,r-x,0,opacity)
                canvas.itemconfigure(item,state='hidden')
                used.add(key)
            except OSError:continue
    for key in list(sprites):
        if key not in used:sprites.pop(key).close()
alert_items={}


last_display=None
def columns():
    if not dual:return colors
    return {**colors,'Codex2':'#309887' if light else '#61cdba'}

def usage_display(now):
    return tuple((reset_pair(d.get('reset'),now,d.get('idle')),weekly_label(d.get('weeklyReset'),now),
                  d.get('used'),d.get('weekly'),d.get('msg'),d.get('on'))
                 for d in (data.get(n,{}) for n in columns()))

def draw(event=None):
    global summary_top,last_display
    w,h=app.winfo_width()/scale,app.winfo_height()/scale
    if w<MIN_W-1:return
    canvas.delete('all')
    bars.clear()
    rows.clear()
    marquees.clear()
    moving_text.clear()
    dot_targets.clear()
    grid_targets.clear()
    alert_items.clear()
    def text(x,y,s,size=12,color=fg,bold=False,right=False,**kw):
        return canvas.create_text(px(x),px(y),text=s,anchor='e' if right else 'w',
            font=font(size,bold),fill=color,**kw)
    def box(x,y,r,b,c):
        canvas.create_rectangle(px(x),px(y),px(r),px(b),fill=c,outline='')
    cols=columns()
    narrow=w<155*len(cols)
    gap=4 if narrow else 7
    width=(w-gap*(len(cols)+1))/len(cols)
    extra=min(1,max(0,(h-MIN_H)/80))
    bottom=64+extra*26
    now=time.time()
    last_display=usage_display(now)
    for i,(n,color) in enumerate(cols.items()):
        d=data.get(n,{})
        x=gap+i*(width+gap)
        grid_targets[n]=(px(x-gap/2),px(x+width+gap/2))
        box(x,4,x+width,bottom,panel)
        pad=6 if narrow else 9
        l,r=x+pad,x+width-pad
        timing,weekly=last_display[i][:2]
        for j,(label,key) in enumerate([(timing,'used'),(weekly,'weekly')]):
            val=d.get(key)
            y=14+extra*6+j*(28+extra*12)
            label_id=text(l,y,label,11 if narrow else 12)
            ink=fg
            pct=text(r,y,'—' if val is None else f'{100-val:.0f}%',12 if narrow else 13,ink,True,True)
            for size in (11,10,9):
                if canvas.bbox(label_id)[2]+px(2)<=canvas.bbox(pct)[0]:break
                canvas.itemconfigure(label_id,font=font(size))
            if j:
                left=canvas.bbox(label_id)[2]+px(4)
                right=canvas.bbox(pct)[0]-px(4)
                if not online or n in monitor.errors or '실패' in d.get('msg','') or '로그인' in d.get('msg',''):
                    text(right/scale-3,y,'!',11,'#924000' if light else '#ffbd65',True)
                    right-=px(10)
                kinds=[k for k in ('done','wait') if k in monitor.markers.get(n,{}).values()]
                spacing=px(4)
                if len(kinds)==2 and right-left<px(32):
                    spacing=px(2)
                    canvas.itemconfigure(label_id,font=font(9))
                    left=canvas.bbox(label_id)[2]+px(2)
                size=max(px(4),min(px(16),(right-left-spacing*(len(kinds)-1))//max(1,len(kinds))))
                for idx,kind in enumerate(kinds):
                    x1=left+idx*(size+spacing)
                    x2=x1+size
                    y1,y2=px(y-6),px(y+6)
                    fill=('#347cd4' if light else '#69adff') if kind=='done' else ('#db5363' if light else '#ff7e86')
                    diameter=min(y2-y1,x2-x1-1)
                    alert_items[(n,kind)]=canvas.create_line(x1+diameter/2,px(y),x2-diameter/2,px(y),
                        width=diameter,capstyle=tk.ROUND,fill=fill,tags=('alert',kind))
                    dot_targets[(n,kind)]=(x1,y1,x2,y2,monitor.row(n,kind)[2])
            if val is not None:
                ident=(n,key)
                target=max(0,min(1,(100-val)/100))
                at=time.monotonic()
                if ident not in transitions or transitions[ident][2] is None:
                    transitions[ident]=(target,target,at)
                elif transitions[ident][1]!=target:
                    transitions[ident]=(bar_value(ident,at),target,at)
            else:
                ident=(n,key)
                transitions[ident]=(0,0,None)
            image=tk.PhotoImage()
            canvas.create_image(px(l),px(y+12),anchor='nw',image=image)
            bars[ident]=(image,px(r)-px(l),px(5),color)
    if bar_job is not None:app.after_cancel(bar_job)
    paint_bars()
    box(gap,bottom+3,w-gap,h-3,panel)
    divider='#d3dae4' if light else '#505560'
    for i in range(1,len(cols)):
        mid=px(gap/2+i*(width+gap))
        canvas.create_line(mid,px(7),mid,px(bottom-4),fill=divider,width=1)
    canvas.create_line(px(gap+6),px(bottom+2),px(w-gap-6),px(bottom+2),fill=divider,width=1)
    summary_top=px(bottom+3)
    for i,(n,color) in enumerate(colors.items()):
        y=bottom+14+i*21
        stamp,summary,sid=monitor.row(n)
        if n in monitor.errors:summary,sid='상태 조회 불가',None
        if failed_open.get(n,0)>now:summary='세션을 열 수 없습니다'
        rows[n]=sid
        x=gap+28
        item=text(x,y,summary or '—',11)
        left,_,end,_=canvas.bbox(item)
        right=px(w-gap-4)
        overflow=end-right
        period=end-left+px(24)
        offset=shift(now-stamp,period) if overflow>0 else None
        if offset is not None:
            # Two identical copies, clipped to the same strip on both renderers.
            for copy,part in enumerate((item,text(x,y,summary,11))):
                marquees[part]=(stamp,left,px(y),period,right,copy)
                position_ticker(part,offset)
            box(0,y-10,gap,y+10,bg)
            box(gap,y-10,x,y+10,panel)
            box(w-gap-4,y-10,w-gap,y+10,panel)
            box(w-gap,y-10,w,y+10,bg)
        elif overflow>0 and summary:
            lo,hi=0,len(summary)
            while hi-lo>1:
                mid=(lo+hi)//2
                canvas.itemconfigure(item,text=summary[:mid]+'…')
                if canvas.bbox(item)[2]<=px(w-gap-4):lo=mid
                else:hi=mid
            canvas.itemconfigure(item,text=summary[:lo]+'…')
        logo(n,gap+6,y,16)
    composite_text()

def poll_activity():
    changed=dirty=False
    while not updates.empty():
        n,res=updates.get()
        if res is None:
            dirty|=n not in monitor.errors
            monitor.errors.add(n)
            continue
        dirty|=n in monitor.errors
        monitor.errors.discard(n)
        before=(dict(monitor.markers.get(n,{})),monitor.row(n))
        changed|=monitor.update(n,*res)
        dirty|=before!=(monitor.markers.get(n),monitor.row(n))
    return dirty,changed
def poll():
    global busy,online,data
    app.after(120,poll)
    dirty,changed=poll_activity()
    if not results.empty():
        item=results.get()
        busy=False
        dirty|=online!=(item is not None)
        online=item is not None
        if online:data=item
        dirty|=last_display!=usage_display(time.time())
    if dirty:draw()
    if changed:flash()
def refresh():
    request()
    app.after(10000,refresh)
def close():
    save()
    if tray:tray.remove()
    for layer in sprites.values():layer.close()
    sprites.clear()
    app.destroy()

def hide_frame():
    ex=user.GetWindowLongW(hwnd,-20)
    user.SetWindowLongW(hwnd,-20,(ex & ~0x40000)|0x80)
    user.SetWindowPos(hwnd,0,0,0,px(logical[0]),px(logical[1]),0x16)

def resize_for_monitor(new):
    global scale
    scale=new
    app.minsize(px(MIN_W),px(MIN_H))
    app.geometry('%dx%d'%tuple(map(px,logical)))
    hide_frame()
    pin(False)
    draw()

def overlapping_bars():
    rect,bar_rect,intersection=wt.RECT(),wt.RECT(),wt.RECT()
    if not user.GetWindowRect(hwnd,ctypes.byref(rect)):return set()
    bars=set()
    for cls in ('Shell_TrayWnd','Shell_SecondaryTrayWnd'):
        bar=None
        while (bar:=user.FindWindowExW(None,bar,cls,None)):
            handle=wt.HWND(bar)
            if (user.IsWindowVisible(handle) and user.GetWindowRect(handle,ctypes.byref(bar_rect))
                    and user.IntersectRect(ctypes.byref(intersection),ctypes.byref(rect),ctypes.byref(bar_rect))):
                bars.add(bar)
    return bars

def above_taskbar():
    if not cfg.get('pin') or not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):return
    bars=overlapping_bars()
    if not bars:return
    other=user.GetWindow(hwnd,3)  # GW_HWNDPREV: only windows above this one
    seen=set()
    while other and other not in seen:
        if other in bars:
            # HWND_TOPMOST, no move, resize, activation or owner reordering
            return user.SetWindowPos(hwnd,-1,0,0,0,0,0x213)
        seen.add(other)
        other=user.GetWindow(other,3)

def sync_monitor():
    app.after(200,sync_monitor)
    if app.state()=='normal' and not user.IsIconic(hwnd):
        current=monitor_scale()
        if current!=scale:resize_for_monitor(current)
        elif user.GetWindowLongW(hwnd,-16)&0x00c40000:hide_frame()
        else:
            logical[:]=[max(MIN_W,round(app.winfo_width()/scale)),
                        max(MIN_H,round(app.winfo_height()/scale))]
        if not drag and not menu.winfo_ismapped():above_taskbar()

def edge(e):
    border=px(5)
    x='w' if e.x<border else 'e' if e.x>=canvas.winfo_width()-border else ''
    y='n' if e.y<border else 's' if e.y>=canvas.winfo_height()-border else ''
    return y+x

drag=None
pending_click=None
def grid_at(e):
    if edge(e) or not 0<=e.y<summary_top:return None
    for name,(left,right) in grid_targets.items():
        if not left<=e.x<right:continue
        # Split overlapping hit areas at the midpoint between the two markers.
        pad=px(3)
        hits=[(abs(2*e.x-l-r),sid) for (n,_),(l,t,r,b,sid) in dot_targets.items()
              if n==name and l-pad<=e.x<r+pad and t-pad<=e.y<b+pad and sid]
        return name,min(hits)[1] if hits else None

def begin(e):
    global drag,pending_click
    drag=None
    pending_click=grid_at(e)
    if not edge(e) and summary_top<=e.y<summary_top+px(43):
        name='Claude' if e.y<summary_top+px(22) else 'Codex'
        open_session(name,rows.get(name))
        return
    drag=(edge(e),e.x_root,e.y_root,app.winfo_rootx(),app.winfo_rooty(),app.winfo_width(),app.winfo_height())
def motion(e):
    global pending_click
    if not drag:
        side=edge(e)
        hover=grid_at(e)
        app.configure(cursor={'n':'size_ns','s':'size_ns','e':'size_we','w':'size_we',
            'nw':'size_nw_se','se':'size_nw_se','ne':'size_ne_sw','sw':'size_ne_sw'}.get(side,'hand2' if hover else 'arrow'))
        return
    side,sx,sy,x,y,w,h=drag
    dx,dy=e.x_root-sx,e.y_root-sy
    if pending_click:
        if max(abs(dx),abs(dy))<px(4):return
        pending_click=None
    if not side:
        user.SetWindowPos(hwnd,0,x+dx,y+dy,0,0,0x15)
        return
    nw=max(px(MIN_W),w+(dx if 'e' in side else -dx if 'w' in side else 0))
    nh=max(px(MIN_H),h+(dy if 's' in side else -dy if 'n' in side else 0))
    logical[:]=[round(nw/scale),round(nh/scale)]
    user.SetWindowPos(hwnd,0,x+(w-nw if 'w' in side else 0),y+(h-nh if 'n' in side else 0),nw,nh,0x14)
def release(e):
    global drag,pending_click
    action=pending_click
    pending_click=None
    start=drag
    drag=None
    motion(e)
    if not action or not start or max(abs(e.x_root-start[1]),abs(e.y_root-start[2]))>=px(4):return
    name,sid=action
    if sid:
        if monitor.markers.get(name,{}).get(sid):open_session(name,sid)
    else:
        try:focus_app('Codex' if name=='Codex2' else name)
        except OSError:app.bell()

def init_window():
    global hwnd,glass
    app.update_idletasks()
    hwnd=ctypes.c_void_p(user.GetAncestor(app.winfo_id(),2))
    user.ShowWindow(hwnd,0)
    resize_for_monitor(monitor_scale())
    glass=Glass(hwnd,canvas)
    watch_theme()
    user.ShowWindow(hwnd,5)
    sync_monitor()

def toggle_window():
    if user.IsWindowVisible(hwnd):
        if tray and tray.active:user.ShowWindow(hwnd,0)
    else:
        user.ShowWindow(hwnd,5)
        user.SetForegroundWindow(hwnd)
        pin(False)
        draw()

def tray_menu(point):
    selection=tray.popup_menu(point,[
        '트레이로 숨기기' if user.IsWindowVisible(hwnd) else '창 열기',
        '항상 위 해제' if cfg.get('pin') else '항상 위 고정',None,'전용 창 종료'])
    if selection==1:toggle_window()
    elif selection==2:pin()
    elif selection==4:close()

menu=tk.Menu(app,tearoff=False)
menu.add_command(label='항상 위 전환',accelerator='Ctrl+T',command=pin)
pin(False)
def show_menu(e):
    for idx,n in enumerate(columns(),1):
        on=data.get(n,{}).get('on',False)
        menu.entryconfigure(idx,label=({'Codex':'Codex 1','Codex2':'Codex 2'}.get(n,n) if dual else n)+' 자동 시작 '+('끄기' if on else '켜기'),
                            state='normal' if online else 'disabled')
    menu.entryconfigure(len(columns())+2,label='트레이로 숨기기' if user.IsWindowVisible(hwnd) else '창 열기')
    menu.tk_popup(e.x_root,e.y_root)
for n in columns():
    menu.add_command(label=n,command=lambda name=n:request(name))
menu.add_separator()
menu.add_command(label='트레이로 숨기기',command=toggle_window)
menu.add_command(label='전용 창 종료',accelerator='Alt+F4',command=close)
app.bind('<Button-3>',show_menu)
app.bind('<ButtonPress-1>',begin)
app.bind('<Motion>',motion)
app.bind('<ButtonRelease-1>',release)
app.protocol('WM_DELETE_WINDOW',close)
canvas.bind('<Configure>',draw)
app.bind('<Control-t>',lambda e:pin())
if __name__=='__main__':
    init_window()
    tray=Tray(app,hwnd,toggle_window,tray_menu)
    threading.Thread(target=observe,daemon=True).start()
    refresh()
    poll()
    animate()
    app.mainloop()
