"""Native Tk Canvas VORQELI application UI.

No screenshots, static mockup screens, click-through bitmap regions or fake
connectivity states. Every surface, label, button and focusable control is
constructed at runtime from trusted local application data. No OS/network
mutations occur in this renderer; existing ConnectApp callbacks own actions.
"""
from __future__ import annotations

import math
import os
import sys
import webbrowser
from functools import lru_cache
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk, ImageDraw, ImageFilter
from typing import Callable

from . import __version__ as VERSION
from .diagnostics import SERVICES
from .event_log import recent_events
from .flowseal_alts import ALT_MODES, ALL_ALT_MODES
from .history import load_history

W, H = 1536, 1024
MIN_READABLE_SCALE = 0.80  # smaller screens scroll; never shrink the UI to illegibility
PAGES = ('Главная','Диагностика','История','О проекте','Настройки','Сеть и стратегии')
SERVICE_NAMES = tuple(SERVICES)
# Aurora Glass: deep aubergine-black base, violet glass surfaces, luminous
# lavender CTA, teal/amber/rose state colours. Offline palette only.
C = {
    'bg':'#07040C', 'sidebar':'#0E0817', 'surface':'#150D21',
    'surface2':'#21142F', 'edge':'#2E2142', 'edgehi':'#C9A6FF',
    'text':'#F6F2FB','muted':'#ADA4BE','dim':'#8A7FA3',
    'cyan':'#C77BFF','blue':'#B565FF','strong':'#E9D2FF',
    'green':'#7FE9D4','amber':'#FFD08F','red':'#FF9AAE',
}


def classify_service(value: str) -> tuple[str,str]:
    """Never report 403/429 as a working service."""
    value=str(value)
    if value=='Доступен': return 'HTTPS OK',C['green']
    if value in ('Не проверено','Ожидание'): return value,C['dim']
    if value.startswith('HTTP '): return value+' · ограничение',C['amber']
    if 'Copilot:' in value:
        parts=[x.strip() for x in value.split('|')]
        count=sum(x.endswith(': OK') for x in parts)
        return f'{count}/3 HTTPS OK' if count else 'Нет полного ответа', C['green'] if count==3 else C['amber'] if count else C['red']
    if value=='Нет ответа': return value,C['red']
    return value[:54],C['amber']



def diagnostic_scope(app):
    """Keep the active job independent of progress text, which other modules may update.

    The text-only fallback is strictly for older standalone test harnesses.
    Production ConnectApp always provides _diagnostic_scope explicitly.
    """
    if not bool(getattr(app, 'running_job', False)):
        return None
    if hasattr(app, '_diagnostic_scope'):
        scope = app._diagnostic_scope
        return scope if scope == 'all' or scope in SERVICES else None
    detail = str(getattr(app, 'detail', ''))
    if detail.startswith('Диагностика выполняется'):
        return 'all'
    if detail.startswith('Проверяем сервис: '):
        target = detail[len('Проверяем сервис: '):].strip()
        return target if target in SERVICES else None
    return None


def diagnostic_result(name: str, value: str, fresh_names=None):
    """Do not present results restored from a previous app run as live checks."""
    label, color = classify_service(value)
    if fresh_names is not None and name not in fresh_names and value not in ('Не проверено', 'Ожидание'):
        return 'Ранее: ' + label, C['dim']
    return label, color

def flowseal_v2_installed(app) -> bool:
    """True only when the verified cached WinWS bundle is Flowseal 2.0.0.

    Test doubles without ``_installed_bundle`` keep the pinned 1.10.4 view.
    """
    installed = getattr(app, '_installed_bundle', None)
    if not callable(installed):
        return False
    try:
        bundle = installed()
    except (OSError, ValueError):
        return False
    return bool(bundle) and bundle[0] == '2.0.0'


def history_events(app):
    all_items=recent_events(limit=100)
    current=getattr(app,'_native_history_filter','Все события')
    keys={
        'Подключение':('connection','connect','подключ','winws','telegram','dns'),
        'Настройки':('setting','настрой','стратег','профил','запуск'),
        'Ошибки':('error','failed','ошибка','сбой','отказ','не удалось'),
    }
    if current in keys:
        all_items=[e for e in all_items if any(k in (' '.join(str(e.get(z,'')) for z in ('action','kind','message'))).lower() for k in keys[current])]
    return all_items


@lru_cache(maxsize=80)
def _scaled_icon(file: Path, pixels: int):
    """Read only icon pixels (never entire-screen images), close handles immediately.

    Caches Pillow images across frequent status redraws. Tk PhotoImage instances
    remain per-window and are retained by app._native_images until next redraw.
    """
    with Image.open(file) as source:
        # Keep the genuine approved violet mark (including texture/alpha).
        return source.convert('RGBA').resize((pixels,pixels),Image.Resampling.LANCZOS)


@lru_cache(maxsize=2)
def _atmosphere() -> Image.Image:
    """Aurora Glass lighting at the logical resolution; never alters input state."""
    img = Image.new('RGBA', (W, H), C['bg'])
    d = ImageDraw.Draw(img)
    top=(16, 8, 24); bottom=(6, 3, 11)
    for y in range(H):
        k = y / max(H - 1, 1)
        d.line((0,y,W,y), fill=tuple(round(a+(b-a)*k) for a,b in zip(top, bottom))+(255,))
    halo = Image.new('RGBA', (W,H), (0,0,0,0))
    h = ImageDraw.Draw(halo)
    # Top-left magenta/violet aurora, bottom-right indigo, soft pink at top.
    h.ellipse((-260,-330,760,520), fill=(208,84,255,168))
    h.ellipse((760,420,1900,1420), fill=(104,86,255,128))
    h.ellipse((700,-260,1350,330), fill=(255,140,220,54))
    h.ellipse((-380,300,360,1120), fill=(150,70,255,52))
    halo = halo.filter(ImageFilter.GaussianBlur(150))
    return Image.alpha_composite(img, halo).convert('RGB')


class Scene:
    def __init__(self,app):
        self.app=app;self.cv=app.canvas
        # A uniform scale preserves circles, the VORQELI logo and touch targets.
        # On small or high-DPI windows prefer scrollbars over tiny unreadable text.
        available_w=max(1,self.cv.winfo_width())
        available_h=max(1,self.cv.winfo_height())
        scale=max(MIN_READABLE_SCALE,min(available_w/W,available_h/H))
        self.sx=self.sy=self.sf=scale
        self.content_width=round(W*scale)
        self.content_height=round(H*scale)
        # ConnectApp._focus_control relies on this extent when a Canvas
        # control is clicked or focused with Tab.  Without it every click
        # raises AttributeError on a fresh native-UI application instance.
        self.app._logical_size=(self.content_width,self.content_height)
        self.count=0
        self.report=app.controller.status()
        self.settings=app.settings
        self.cv.delete('all')
        self.app._controls=[]
        self.app._widgets=[]
        self.app._button_images=[]
        self.app._native_images=[]
        self.cv.configure(background=C['bg'],cursor='')
        # Keep the native Tk shell and letterboxed viewport the same shade.
        # Older releases used a blue root background that leaked at small sizes.
        for widget in (app, getattr(app, 'viewport', None)):
            method = getattr(widget, 'configure', None)
            if callable(method):
                try:
                    method(bg=C['bg'])
                except (tk.TclError, TypeError):
                    pass

    def xy(self,x,y):return round(x*self.sx),round(y*self.sy)
    def _rect_coords(self,rect):
        a,b,c,d=rect
        return (*self.xy(a,b),*self.xy(c,d))
    def rr(self,rect,fill='surface',outline='edge',radius=15,width=1,tags=()):
        x1,y1,x2,y2=self._rect_coords(rect)
        rad=max(0,min(round(radius*self.sf),(x2-x1)//2,(y2-y1)//2))
        color=C.get(fill,fill); edge=C.get(outline,outline) if outline else ''
        if rad<2:return self.cv.create_rectangle(x1,y1,x2,y2,fill=color,outline=edge,width=max(1,round(width*self.sf)),tags=tags)
        points=[x1+rad,y1,x2-rad,y1,x2,y1,x2,y1+rad,x2,y2-rad,
                x2,y2,x2-rad,y2,x1+rad,y2,x1,y2,x1,y2-rad,x1,y1+rad,x1,y1]
        return self.cv.create_polygon(points,smooth=True,splinesteps=14,fill=color,outline=edge,width=max(1,round(width*self.sf)),tags=tags)
    def line(self,x1,y1,x2,y2,color='edge',width=1):
        return self.cv.create_line(*self.xy(x1,y1),*self.xy(x2,y2),fill=C.get(color,color),width=max(1,round(width*self.sf)))
    def circle(self,x,y,r,color='cyan',outline='',tags=()):
        x1,y1=self.xy(x-r,y-r);x2,y2=self.xy(x+r,y+r)
        return self.cv.create_oval(x1,y1,x2,y2,fill=C.get(color,color),outline=C.get(outline,outline) if outline else '',tags=tags)
    def txt(self,x,y,s,size=18,color='text',bold=False,width=None,anchor='nw',tags=()):
        if s is None:s=''
        opts=dict(text=str(s),font=('Segoe UI',max(8,round(size*self.sf)),'bold' if bold else 'normal'),
                  fill=C.get(color,color),anchor=anchor,tags=tags)
        if width:opts['width']=round(width*self.sx)
        return self.cv.create_text(*self.xy(x,y),**opts)
    def header(self,index,title,description):
        """Consistent 2026 desktop hierarchy; one-line description never overlaps content."""
        self.txt(357,109,f'{index:02d} / {self.app.selected_page.upper()}',13,'cyan',True)
        self.txt(357,147,title,34,'text',True,width=1090)
        self.txt(358,205,description,15,'muted',width=805 if self.app.selected_page in ('Диагностика','История') else 1085)

    def button(self,rect,label,callback:Callable,*,kind='primary',size=18,enabled=True):
        self.count+=1
        name=f'control_{self.count}'
        fill='strong' if kind=='primary' else 'surface2' if kind=='secondary' else 'surface'
        hover='#FBF2FF' if kind=='primary' else '#2C1B40'
        if not enabled:fill='#1A1226'
        shape=self.rr(rect,fill, 'edgehi' if kind=='primary' and enabled else 'edge',radius=11,tags=(name,))
        x1,y1,x2,y2=rect
        self.txt((x1+x2)/2,(y1+y2)/2,label,size, '#1B0A2E' if kind=='primary' and enabled else 'text' if enabled else 'dim',True,anchor='center',width=x2-x1-15,tags=(name,))
        if enabled:
            ix=self.app._register_control(self._rect_coords(rect),callback,str(label))
            self.cv.tag_bind(name,'<Button-1>',lambda e,n=ix:self.activate_mouse(n))
            self.cv.tag_bind(name,'<Enter>',lambda e,s=shape,h=hover:self._hover(s,h))
            self.cv.tag_bind(name,'<Leave>',lambda e,s=shape,c=fill:self._hover(s,C.get(c,c)))
        return shape
    def activate_mouse(self,index):
        """Pointer input activates repeatedly without a keyboard-only focus ring.

        Keyboard Tab/Enter/Space remain handled by ConnectApp for accessibility.
        Capture the callback before redraw; a toggle may recreate all controls.
        """
        if not 0 <= index < len(self.app._controls):
            return
        callback = self.app._controls[index][1]
        self.app._focused_control_index = None
        self.cv.delete('keyboard_focus_ring')
        callback()

    def _hover(self,item,color):
        try:self.cv.itemconfigure(item,fill=color)
        except Exception:pass
    def card(self,rect,title,subtitle='',*,color='edge'):
        self.rr(rect,'surface',color,14)
        x1,y1,x2,y2=rect
        self.txt(x1+24,y1+22,title,21,'text',True,width=x2-x1-45)
        if subtitle:self.txt(x1+24,y1+59,subtitle,16,'muted',width=x2-x1-45)
    def pill(self,rect,text,foreground='muted'):
        self.rr(rect,'surface2','edge',11)
        x1,y1,x2,y2=rect
        self.txt((x1+x2)/2,(y1+y2)/2,text,16,foreground,True,anchor='center',width=x2-x1-12)
    def logo(self,x,y,side):
        """Show the real, unchanged bundled VORQELI logo. No drawn substitute."""
        try:
            from .app import asset
            file=asset('VORQELI-logo.png')
            pixels=max(12,round(side*self.sf))
            pic=_scaled_icon(file,pixels)
            photo=ImageTk.PhotoImage(pic,master=self.app)
            self.app._native_images.append(photo)
            self.cv.create_image(*self.xy(x,y),image=photo,anchor='nw')
            return True
        except (OSError,ValueError,ImportError,RuntimeError,tk.TclError):
            return False

    def brand_icon(self,stem,x,y,size=42):
        """Existing individual service pictogram, not an entire-screen mockup."""
        if stem not in ('discord','youtube','telegram','chatgpt','microsoft'):
            return False
        try:
            icon_file=Path(__file__).resolve().parent / 'ui_assets' / 'premium' / 'brand' / (stem+'.png')
            side=max(8,round(size*self.sf))
            pic=_scaled_icon(icon_file,side)
            photo=ImageTk.PhotoImage(pic,master=self.app)
            self.app._native_images.append(photo)
            self.cv.create_image(*self.xy(x,y),image=photo,anchor='nw')
            return True
        except (OSError,ValueError,ImportError,RuntimeError,tk.TclError):
            return False

    def section(self,title,subtitle=''):
        self.txt(365,248,title,24,'text',True)
        if subtitle:self.txt(365,285,subtitle,17,'muted')


    def nav_icon(self, kind, x, y, tag, active=False):
        """Canvas-native pictograms. All shapes share the navigation row's hit tag."""
        color=C['cyan'] if active else C['muted']
        weight=max(2,round(self.sf*2.2))
        def path(*coords):
            transformed=[]
            for j in range(0,len(coords),2):
                transformed.extend(self.xy(coords[j],coords[j+1]))
            return self.cv.create_line(*transformed,fill=color,width=weight,
                capstyle='round',joinstyle='round',tags=(tag,))
        def ring(cx,cy,r):
            return self.cv.create_oval(*self.xy(cx-r,cy-r),*self.xy(cx+r,cy+r),
                fill='',outline=color,width=weight,tags=(tag,))
        if kind=='home':
            path(x-12,y-1,x,y-11,x+12,y-1)
            path(x-9,y-3,x-9,y+11,x+9,y+11,x+9,y-3)
        elif kind=='activity':
            path(x-13,y,x-8,y,x-4,y-8,x+2,y+9,x+6,y-2,x+13,y-2)
        elif kind=='history':
            ring(x,y,12)
            path(x,y-8,x,y,x+7,y+4)
        elif kind=='about':
            ring(x,y,12)
            path(x,y-1,x,y+7)
            ring(x,y-7,1)
        elif kind=='settings':
            ring(x,y,9)
            ring(x,y,3)
            for k in range(8):
                angle=math.pi*k/4
                a,b=math.cos(angle),math.sin(angle)
                path(x+11*a,y+11*b,x+14*a,y+14*b)
        elif kind=='network':
            path(x,y-9,x-10,y+9,x+10,y+9,x,y-9)
            ring(x,y-9,3)
            ring(x-10,y+9,3)
            ring(x+10,y+9,3)

    def chrome(self):
        """Calm Windows desktop shell: one prominent accent, not a neon frame."""
        # Cached atmospheric gradient: dim metallic glows without heavy animations.
        # Tk owns native PhotoImage handles. Headless Canvas harnesses used by
        # CI must exercise all real controls without needing a Tk interpreter.
        if isinstance(self.app, tk.Misc):
            backdrop = ImageTk.PhotoImage(_atmosphere().resize(
                (self.content_width,self.content_height), Image.Resampling.BILINEAR),
                master=self.app)
            self.app._native_images.append(backdrop)
            self.cv.create_image(0,0,image=backdrop,anchor='nw')
        else:
            self.cv.create_rectangle(0,0,self.content_width,self.content_height,
                                     fill=C['bg'],outline='')
        self.rr((18,19,1518,1005),'#0C0715','#33254A',25)
        self.rr((21,21,312,1002),'sidebar','',23)
        self.line(320,29,320,990,'edge')
        self.txt(356,41,'VORQELI',17,'text',True)
        self.txt(478,43,'/ CONNECT',14,'muted')
        self.txt(356,73,'Твоя сеть. Под твоим контролем.',13,'dim')
        self.line(346,953,1490,953,'edge')
        self.txt(357,972,'VORQELI Connect · Только локальные данные',13,'dim')
        self.txt(1490,972,'Windows 10 / 11',13,'dim',anchor='ne')
        status=getattr(self.report,'overall','off')
        clr='green' if status=='connected' else 'amber' if status=='partial' else 'red' if status=='error' else 'dim'
        text='АКТИВНО' if status=='connected' else 'ЧАСТИЧНО' if status=='partial' else 'ОШИБКА' if status=='error' else 'ОЖИДАНИЕ'
        self.pill((1130,36,1328,76),text,clr)
        self.button((1351,30,1409,76),'—',lambda:self._minimize(),kind='secondary')
        self.button((1449,30,1505,76),'✕',self.app._window_close,kind='secondary')
        if not self.logo(52,42,68):
            self.rr((52,42,120,110),'strong','edgehi',12)
            self.txt(86,77,'V',38,'text',True,anchor='center')
        self.txt(135,51,'VORQELI',25,'text',True)
        self.txt(136,83,'C O N N E C T',12,'cyan',True)
        self.line(48,145,285,145,'edge')
        self.txt(48,171,'НАВИГАЦИЯ',12,'dim',True)
        nav=[('Главная','home'),('Диагностика','activity'),('История','history'),
             ('О проекте','about'),('Настройки','settings'),('Сеть и стратегии','network')]
        for i,(page,icon) in enumerate(nav):
            y=202+i*65
            selected=self.app.selected_page==page
            tag=f'nav_{i}'
            fill='surface2' if selected else 'sidebar'
            shape=self.rr((34,y,298,y+54),fill,'edge' if selected else '',10,tags=(tag,))
            if selected:
                self.rr((35,y+10,39,y+44),'cyan','',2,tags=(tag,))
            self.nav_icon(icon,62,y+27,tag,active=selected)
            self.txt(104,y+27,page,17,'text' if selected else 'muted',
                     selected,anchor='w',tags=(tag,))
            idx=self.app._register_control(self._rect_coords((34,y,298,y+54)),
                lambda p=page:self.app._page(p),'Раздел: '+page)
            self.cv.tag_bind(tag,'<Button-1>',lambda e,n=idx:self.activate_mouse(n))
            self.cv.tag_bind(tag,'<Enter>',lambda e,s=shape,a=selected:
                self._hover(s,C['surface2'] if a else '#1B1129'))
            self.cv.tag_bind(tag,'<Leave>',lambda e,s=shape,c=fill:
                self._hover(s,C.get(c,c)))
        self.rr((35,842,298,976),'surface','edge',12)
        self.circle(61,869,6,clr)
        self.txt(80,854,'Модули запущены' if status=='connected' else 'Частично запущены' if status=='partial' else 'Ошибка соединения' if status=='error' else 'Готово к работе',15,'text',True,width=202)
        self.txt(52,905,'WINWS  /  TG-WS-PROXY',13,'muted')
        self.line(52,938,277,938,'edge')
        self.txt(54,950,'v'+VERSION+' · WINDOWS',12,'dim')
        from .frameless import begin_move,move,end_move
        def begin(e):
            xx=self.cv.canvasx(e.x)/self.sx; yy=self.cv.canvasy(e.y)/self.sy
            if 320<=xx<=1090 and yy<=85:begin_move(self.app,e.x_root,e.y_root)
        def drag(e):
            if getattr(self.app,'_frameless_mouse',None) is not None:move(self.app,e.x_root,e.y_root)
        self.cv.bind('<ButtonPress-1>',begin)
        self.cv.bind('<B1-Motion>',drag)
        self.cv.bind('<ButtonRelease-1>',lambda e:end_move(self.app))
    def _minimize(self):
        from .frameless import minimize
        minimize(self.app)

    def home(self):
        """Two live engines, one real action, no marketing mock states."""
        report = self.report
        status = getattr(report, 'overall', 'off')
        desired = bool(self.settings.desired_enabled)
        busy = bool(getattr(self.app, 'running_job', False))
        disconnecting = bool(getattr(self.app, '_disconnecting', False))
        active = status == 'connected'
        color = ('green' if active else 'amber' if status == 'partial'
                 else 'red' if status == 'error' else 'muted')
        self.txt(365,141,'ВОТ ТВОЯ СЕТЬ.',51,'text',True)
        self.txt(369,216,'Два движка. Одна кнопка. Всё под контролем.',21,'muted')
        self.rr((344,276,1490,556),'surface','edge',25)
        self.rr((370,308,880,360),'surface2','edge',21)
        self.circle(401,334,8,color)
        title = ('Все выбранные модули запущены' if active else
                 'Частичное подключение' if status == 'partial' else
                 'Ошибка подключения' if status == 'error' else 'Можно подключаться')
        self.txt(423,320,title,19,'text',True,width=420)
        self.txt(372,395,'Подключено' if active else
                 'Частично запущено' if status == 'partial' else
                 'Ошибка подключения' if status == 'error' else 'Не подключено',
                 38,'text',True)
        self.txt(373,463,'Локальные процессы: программа не обещает доступность сайтов.',
                 16,'muted',width=1080)
        self.txt(372,510,'WINWS  +  TG-WS-PROXY',15,'dim',True)
        action = ('ОТКЛЮЧАЕМ…' if disconnecting else
                  'ОТМЕНИТЬ ПОДКЛЮЧЕНИЕ' if desired and busy else
                  'ОТКЛЮЧИТЬ' if desired else 'ПОДКЛЮЧИТЬ')
        self.button((1090,385,1451,476),action,
                    self.app._start_disconnect if desired else self.app._start_connect,
                    kind='secondary' if desired else 'primary',
                    size=19,enabled=not disconnecting and (desired or not busy))
        chosen = tuple(k for k in ('dpi','telegram')
                       if getattr(self.settings, 'connect_'+k, False))
        started = sum(getattr(report,k,'off') == 'on' for k in chosen)
        self.txt(1270,496,f'Запущено модулей: {started} / {len(chosen)}',
                 14,'muted',anchor='center')
        alt_range = 'ALT1–ALT14' if flowseal_v2_installed(self.app) else 'ALT1–ALT13'
        modules = (
            ('01','WINWS  /  DPI','dpi','Flowseal zapret',
             f'Профили {alt_range}, IPSet и игровой фильтр.'),
            ('02','TELEGRAM  /  PROXY','telegram','Flowseal tg-ws-proxy',
             'Локальное подключение Telegram Desktop.'),
        )
        for i,(number,title,key,source,description) in enumerate(modules):
            left=344+i*573
            right=left+560
            self.rr((left,580,right,790),'surface','edge',24)
            self.txt(left+27,608,number,15,'dim',True)
            self.txt(left+83,601,title,24,'text',True)
            self.txt(left+28,649,source,16,'muted')
            self.txt(left+28,688,description,15,'dim',width=480)
            selected=getattr(self.settings,'connect_'+key,False)
            observed=getattr(report,key,'off')
            label=('В РАБОТЕ' if observed=='on' and selected else
                   'ОШИБКА' if observed=='error' and selected else
                   'ОТКЛЮЧЕН В НАСТРОЙКАХ' if not selected else 'ОЖИДАЕТ')
            tone='green' if observed=='on' and selected else 'red' if observed=='error' and selected else 'muted'
            self.circle(left+36,752,6,tone)
            self.txt(left+54,739,label,14,tone,True)
            self.button((right-84,723,right-26,772),'›',
                        lambda p=('Сеть и стратегии' if key=='dpi' else 'Настройки'):
                            self.app._page(p),kind='secondary',size=23)
        self.rr((344,812,1490,934),'surface','edge',23)
        self.txt(374,832,'БЫСТРЫЕ ДЕЙСТВИЯ',15,'dim',True)
        for i,(label,page) in enumerate((
            ('Проверить сервисы','Диагностика'),
            ('История соединений','История'),
            ('Настроить стратегии','Сеть и стратегии'))):
            x=370+i*373
            self.button((x,872,x+349,916),label+'  ↗',
                        lambda p=page:self.app._page(p),
                        kind='secondary',size=16)

    def diagnostics(self):
        self.header(2,'Диагностика сервисов','HTTPS-ответы не подтверждают авторизацию или обход ограничений')
        busy=bool(getattr(self.app,'running_job',False))
        scope=diagnostic_scope(self.app)
        all_pending=scope=='all'
        one_pending=scope if scope in SERVICES else None
        # None in old test harnesses retains their original semantics;
        # a production application always owns an explicit set of fresh names.
        fresh=getattr(self.app,'_diagnostic_fresh',None)
        self.button((1207,153,1487,215),'ВЫПОЛНЯЕТСЯ…' if all_pending else 'ЗАНЯТО' if busy else 'ПРОВЕРИТЬ ВСЁ',
                    self.app._diagnose,size=19,enabled=not busy)
        result=dict(getattr(self.app,'last_results',[]) or [])
        brand=('discord','youtube','telegram')
        fallback=('green','red','cyan')
        for i,name in enumerate(SERVICE_NAMES):
            y=254+i*103
            self.rr((344,y,1490,y+91),'surface','edge',12)
            symbol=brand[i] if i<len(brand) else name.lower()
            if not self.brand_icon(symbol,356,y+25,42):
                self.circle(377,y+46,15,fallback[i] if i<len(fallback) else 'cyan')
            self.txt(416,y+16,name,21,'text',True,width=540)
            self.txt(416,y+53,'Проверка HTTPS-ответа',15,'muted')
            pending=busy and (all_pending or one_pending==name)
            state,col=('Проверяется…','amber') if pending else diagnostic_result(name,result.get(name,'Не проверено'),fresh)
            self.txt(963,y+31,state if len(state)<=32 else state[:31]+'…',16,col,True,width=253)
            self.button((1269,y+20,1464,y+73),'ПРОВЕРЯЕТСЯ…' if pending else 'ЗАНЯТО' if busy else 'ПРОВЕРИТЬ',
                        lambda n=name:self.app._diagnose_service(n),kind='secondary',size=16,
                        enabled=not busy)
        if busy:
            # The app's existing worker updates detail; do not invent progress.
            caption=('Проверяем все сервисы…' if all_pending else
                     'Проверяем: '+one_pending if one_pending else
                     str(getattr(self.app,'detail','Выполняется другая операция…')))
            self.txt(360,777,caption,15,'amber',width=1070)
        else:
            self.txt(360,787,'Дополнительная проверка',20,'text',True)
        for i,(name,cb) in enumerate((('ЖУРНАЛЫ',self.app._show_engine_logs),('TELEGRAM WEB',self.app._show_telegram_web_audit),('ПРОФИЛИ WINWS',lambda:self.app._page('Сеть и стратегии')))):
            x=352+i*380
            self.button((x,836,x+364,914),name,cb,kind='secondary',size=18)
        # Three service rows end at y=551; keep the extra tools reachable but
        # leave breathing room so the page does not look like it lost rows.
        self.txt(360,673,'HTTPS-проверка использует HEAD-запрос и не выполняет вход.',14,'dim',width=1070)

    def history(self):
        self.header(3,'История событий','Журнал действий, ошибок и проверок · хранится локально')
        from .history import load_history as _load_history
        from tkinter import filedialog
        import json
        def export():
            events=recent_events(limit=100)
            if not events:
                messagebox.showinfo('История','Сохранённых событий пока нет.',parent=self.app);return
            path=filedialog.asksaveasfilename(parent=self.app,defaultextension='.json',filetypes=[('JSON','*.json')],initialfile='VORQELI-history.json')
            if path:
                try:Path(path).write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding='utf-8')
                except OSError as exc:messagebox.showerror('История',str(exc),parent=self.app)
        self.button((1251,140,1490,213),'ЭКСПОРТ JSON',export)
        current=getattr(self.app,'_native_history_filter','Все события')
        for i,name in enumerate(('Все события','Подключение','Настройки','Ошибки')):
            left=344+i*235
            self.button((left,247,left+218,296),name,lambda n=name:self._filter(n),kind='primary' if current==name else 'secondary',size=16)
        events=history_events(self.app)
        page_count=max(1,math.ceil(len(events)/10))
        page=min(max(0,int(getattr(self.app,'_native_history_page',0))),page_count-1)
        self.app._native_history_page=page
        self.rr((344,318,1490,922),'surface','edge',14)
        for x,s in ((377,'ВРЕМЯ'),(566,'СОБЫТИЕ'),(1200,'ТИП')):
            self.txt(x,337,s,15,'muted',True)
        self.line(370,375,1468,375,'edge')
        visible=events[page*10:(page+1)*10]
        if not visible:self.txt(560,630,'Нет сохранённых событий для выбранного фильтра',21,'muted')
        for i,event in enumerate(visible):
            y=385+i*48
            name=f'history_row_{i}'
            fill='surface2' if i%2==0 else 'surface'
            shape=self.rr((354,y,1480,y+46),fill,fill,8,tags=(name,))
            msg=str(event.get('message','')).replace('\n',' ')[:110]
            action=str(event.get('action',event.get('kind','событие')))
            timestamp=str(event.get('timestamp',''))
            col='red' if any(word in (action+' '+msg).lower() for word in ('error','failed','ошибка','сбой')) else 'green'
            self.circle(376,y+22,7,col,tags=(name,))
            self.txt(395,y+14,timestamp[11:19] or '--:--:--',14,'muted',tags=(name,))
            self.txt(563,y+12,msg[:67]+'…' if len(msg)>67 else msg,15,'text',width=601,tags=(name,))
            self.txt(1200,y+14,action[:23],15,col,width=240,tags=(name,))
            # Real row action: truncated text can always be opened in full.
            callback=lambda item=event:self._show_history_event(item)
            index=self.app._register_control(self._rect_coords((354,y,1480,y+46)),
                                             callback,'Событие: '+(msg[:50] or action))
            self.cv.tag_bind(name,'<Button-1>',lambda e,n=index:self.activate_mouse(n))
            self.cv.tag_bind(name,'<Enter>',lambda e,s=shape:self._hover(s,'#2C1B40'))
            self.cv.tag_bind(name,'<Leave>',lambda e,s=shape,c=fill:self._hover(s,C[c]))
        self.txt(370,875,f'Событий: {len(events)} · Диагностик: {len(_load_history())}',14,'muted')
        self.txt(1280,875,f'{page+1} / {page_count}',15,'muted',True)
        self.button((1370,865,1414,902),'‹',lambda:self._turn(-1),kind='secondary',enabled=page>0)
        self.button((1424,865,1468,902),'›',lambda:self._turn(1),kind='secondary',enabled=page+1<page_count)

    def _show_history_event(self,item):
        timestamp=str(item.get('timestamp',''))[:80]
        action=str(item.get('action',item.get('kind','событие')))[:100]
        message=str(item.get('message',''))[:2000]
        messagebox.showinfo('VORQELI · событие',
            f'Время: {timestamp}\nТип: {action}\n\n{message}',parent=self.app)

    def _filter(self,name):
        self.app._native_history_filter=name
        self.app._native_history_page=0
        self.app._draw()
    def _turn(self,step):
        self.app._native_history_page=max(0,int(getattr(self.app,'_native_history_page',0))+step)
        self.app._draw()

    def about(self):
        self.header(4,'О проекте VORQELI','Локальное приложение для управления сетевыми компонентами Windows')
        self.rr((344,242,1490,489),'surface2','edge',16)
        self.txt(405,288,'VORQELI CONNECT',42,'text',True)
        self.txt(405,357,'Flowseal WinWS + tg-ws-proxy · Windows 10/11',21,'muted')
        self.pill((1210,266,1450,313),'v'+VERSION,'cyan')
        self.txt(406,427,'Исходный код и информация о лицензиях доступны в GitHub',16,'muted')
        self.txt(364,510,'Сетевые компоненты',25,'text',True)
        alt_range = 'ALT1–ALT14' if flowseal_v2_installed(self.app) else 'ALT1–ALT13'
        for i,(title,key,details) in enumerate((('WinWS / DPI','dpi','Стратегии '+alt_range),('Telegram','telegram','Локальный MTProto'))):
            left=344+i*573
            self.card((left,559,left+560,777),title,details)
            active=getattr(self.report,key,'off')=='on'
            self.circle(left+39,709,10,'green' if active else 'dim')
            self.txt(left+64,693,'Запущен' if active else 'Не запущен',17,'green' if active else 'muted',True)
        self.button((352,808,710,899),'GitHub · Исходный код',lambda:webbrowser.open('https://github.com/Zeihos/VORQELI'),kind='secondary',size=19)
        self.button((725,808,1081,899),'Проверить обновления',self.app._check_updates,kind='secondary',size=19)
        self.button((1095,808,1483,899),'Диагностика сети',lambda:self.app._page('Диагностика'),kind='secondary',size=19)

    def settings_page(self):
        self.header(5,'Настройки','Управление Windows и двумя сетевыми компонентами')
        rows=[
            (('Автозапуск с Windows','Запускать при входе в систему','launch_at_startup'),
             ('WinWS / DPI','Flowseal zapret · профили ALT','connect_dpi')),
            (('Восстановление режима','Сохранять выбор между запусками','restore_last_mode'),
             ('Telegram MTProto','Flowseal tg-ws-proxy · MTProto','connect_telegram')),
            (('Сворачивать в трей','Оставлять соединение при закрытии окна','minimize_to_tray'),None),
            (('Запуск от администратора','Запрашивать UAC для WinWS','admin_on_launch'),None),
        ]
        self.card((344,238,939,751),'ПРИЛОЖЕНИЕ','Поведение и автозапуск Windows')
        self.card((954,238,1490,751),'КОМПОНЕНТЫ','Только WinWS и tg-ws-proxy')
        for i,(left,right) in enumerate(rows):
            y=348+i*94
            self._setting(363,y,920,left)
            if right:self._setting(974,y,1470,right)
        self.rr((976,553,1468,722),'surface2','edge',16)
        # Legacy cleanup is the sole remaining HOSTS/DNS entry point; never
        # strand users who upgraded with a managed block still installed.
        from .config import APP_DIR
        from .geohide import STATE_FILE
        from .geohide_doh import DOH_STATE_FILE
        journal = APP_DIR / 'geohide-hosts-restore.json'
        pending_hosts = journal.exists()
        host_audit_failed = False
        # Include old optional VORQELI blocks even without a GeoHide journal.
        # Never read the host machine's HOSTS from headless test doubles.
        if os.name == 'nt' and isinstance(self.app, tk.Misc):
            try:
                from .hosts_overlay import hosts_path
                from .geohide_uninstall_guard import inspect_pending
                pending_hosts = inspect_pending(hosts_path(), journal)['pending']
            except (OSError, ValueError, RuntimeError):
                host_audit_failed = True
        pending_dns = STATE_FILE.exists() or DOH_STATE_FILE.exists()
        if pending_hosts or pending_dns or host_audit_failed:
            self.txt(1000,570,'Остались правила прежней версии',19,'amber',True)
            self.txt(1000,604,'Проверьте старые настройки перед удалением.',15,'muted')
            if pending_hosts or host_audit_failed:
                self.button((991,644,1221,704),'ОЧИСТИТЬ HOSTS',
                            lambda:self.app._restore_legacy_hosts(),
                            kind='secondary',size=15)
            if pending_dns:
                self.button((1227 if pending_hosts else 991,644,1462,704),
                            ('ВОССТАНАВЛИВАЕМ…' if getattr(self.app,'_dns_restore_busy',False)
                             else 'ВОССТАНОВИТЬ DNS'),self.app._restore_dns,
                            kind='secondary',size=14,
                            enabled=not getattr(self.app,'_dns_restore_busy',False)
                            and not getattr(self.app,'running_job',False)
                            and not getattr(self.app,'_disconnecting',False))
        else:
            self.txt(1001,581,'Без изменения DNS / HOSTS',20,'text',True)
            self.txt(1001,632,'Новые подключения не меняют системные',
                     15,'muted')
            self.txt(1001,655,'правила или настройки адаптеров.',15,'muted')
        self.rr((344,772,1490,924),'surface2','edge',19)
        self.txt(378,797,'Стратегии WinWS',22,'text',True)
        alt_range = 'ALT1–ALT14' if flowseal_v2_installed(self.app) else 'ALT1–ALT13'
        self.txt(379,840,f'AUTO {alt_range} · профили · Game Filter · IPSet',15,'muted',width=330)
        version=str(getattr(self.settings,'winws_version','latest'))
        version_label='последняя (авто)' if version=='latest' else version
        auto_update=bool(getattr(self.settings,'flowseal_update_check',True))
        def cycle_version():
            callback=getattr(self.app,'_cycle_winws_version',None)
            if callable(callback):
                callback()
        self.button((716,801,980,890),'WinWS: '+version_label,cycle_version,
                    kind='secondary',size=16)
        self.button((990,801,1188,890),
                    'Автообновление: '+('вкл' if auto_update else 'выкл'),
                    lambda:self.app._toggle_setting('flowseal_update_check'),
                    kind='secondary',size=14)
        self.button((1200,801,1464,890),'НАСТРОИТЬ  →',
                    lambda:self.app._page('Сеть и стратегии'),size=19)

    def _setting(self,x,y,right,setting):
        name,desc,key=setting
        state=bool(getattr(self.settings,key,False))
        locked=(key in ('connect_dpi','connect_telegram','connect_dns')
                and (bool(getattr(self.settings,'desired_enabled',False))
                     or bool(getattr(self.app,'running_job',False))))
        tag=f'opt_{key}'
        rect=(x,y,right,y+88)
        fill='surface2'
        shape=self.rr(rect,fill,'edge',14,tags=(tag,))
        self.txt(x+22,y+17,name,19,'text',True,width=right-x-153,tags=(tag,))
        self.txt(x+22,y+49,('Отключите VORQELI для изменения' if locked else desc),15,'muted',width=right-x-153,tags=(tag,))
        cx=right-67;cy=y+44
        self.rr((cx-42,cy-20,cx+43,cy+20),'blue' if state else '#2A1E3C','edgehi' if state else 'edge',18,tags=(tag,))
        self.circle(cx+19 if state else cx-20,cy,15,'text',tags=(tag,))
        if not locked:
            idx=self.app._register_control(self._rect_coords(rect),lambda k=key:self.app._toggle_setting(k),'Переключить '+name)
            self.cv.tag_bind(tag,'<Button-1>',lambda e,n=idx:self.activate_mouse(n))
            self.cv.tag_bind(tag,'<Enter>',lambda e,s=shape:self._hover(s,'#33234A'))
            self.cv.tag_bind(tag,'<Leave>',lambda e,s=shape,c=fill:self._hover(s,C[c]))

    def network(self):
        self.header(6,'WinWS и Telegram','Только два движка Flowseal. Без GeoHide, DNS и HOSTS.')
        self.card((344,242,995,717),'WinWS / DPI','Автовыбор или фиксированный профиль')
        mode=str(self.settings.dpi_mode)
        installed=getattr(self.app,'_installed_bundle',None)
        kind=None
        if callable(installed):
            try: kind=(installed() or (None,None))[0]
            except (OSError,ValueError): kind=None
        v2=kind=='2.0.0'
        modes=ALL_ALT_MODES if v2 else ALT_MODES
        auto_label='АВТО 1–14' if v2 else 'АВТО 1–13'
        self.button((780,314,966,368),auto_label,
                    lambda:self.app._set_dpi_mode('alt_auto'),
                    kind='primary' if mode=='alt_auto' else 'secondary',size=16)
        self.txt(369,379,'ВЫБОР ПРОФИЛЯ',15,'muted',True)
        for i,m in enumerate(modes):
            row,col=divmod(i,7)
            x=370+col*87; y=416+row*75
            self.button((x,y,x+79,y+58),m.upper(),
                        lambda mm=m:self.app._set_dpi_mode(mm),
                        kind='primary' if m==mode else 'secondary',size=15)
        # Keep both legacy direct modes reachable alongside the 13 official ALT
        # presets. Do not silently remove a user's saved manual selection.
        for i, legacy in enumerate(('fake','multisplit')):
            x=370+i*207
            self.button((x,562,x+197,621),legacy.upper(),
                        lambda m=legacy:self.app._set_dpi_mode(m),
                        kind='primary' if mode==legacy else 'secondary',size=15)
        self.txt(787,580,'Выбрано: '+('AUTO '+('ALT1–14' if v2 else 'ALT1–13') if mode=='alt_auto' else mode.upper()),
                 14,'muted',True,width=170)
        self.button((370,643,690,700),'ДРУГИЕ ПРОФИЛИ',
                    lambda:self.app._show_extra_profiles(),kind='secondary',size=15)
        self.button((705,643,968,700),'GAME FILTER',
                    lambda:self.app._show_game_filter_settings(),kind='secondary',size=15)
        self.card((1010,242,1490,717),'TG-WS-PROXY','Локальный Telegram MTProto')
        self.txt(1036,361,'TELEGRAM',15,'dim',True)
        self.txt(1035,416,'Один локальный прокси.',25,'text',True)
        self.txt(1035,475,'Нет системного DNS, HOSTS и',16,'muted')
        self.txt(1035,503,'сторонних сетевых настроек.',16,'muted')
        t_on=getattr(self.report,'telegram','off')=='on'
        self.circle(1043,571,8,'green' if t_on else 'dim')
        self.txt(1064,559,'РАБОТАЕТ' if t_on else 'ОЖИДАЕТ',16,
                 'green' if t_on else 'muted',True)
        self.button((1035,649,1463,706),'ОТКРЫТЬ В TELEGRAM  ↗',
                    lambda:self.app._open_telegram_proxy(),kind='secondary',size=15)
        self.txt(365,744,'Дополнительные действия',24,'text',True)
        for i,(label,cb) in enumerate((
            ('Диагностика',lambda:self.app._page('Диагностика')),
            ('IPSET / ОБНОВЛЕНИЯ',lambda:self.app._show_flowseal_extra_settings()),
            ('Журналы',self.app._show_engine_logs),
            ('Настройки',lambda:self.app._page('Настройки')))):
            x=345+i*287
            self.button((x,796,x+274,866),label,cb,kind='secondary',size=17)
        self.rr((344,889,1490,939),'surface2','edge',13)
        self.txt(365,900,'WinWS: HTTPS-проба не гарантирует обход ограничений. Доступность сервисов проверяйте отдельно.',
                 15,'muted',width=1070)


def draw(app):
    """Render six real-time vector scenes from the current application state."""
    if getattr(app,'_quitting',False) or not app.winfo_exists():return
    cw=app.canvas.winfo_width();ch=app.canvas.winfo_height()
    if cw<10 or ch<10:
        app.after(100,app._draw);return
    painter=Scene(app)
    painter.chrome()
    current=app.selected_page
    targets={
        'Главная':painter.home,'Диагностика':painter.diagnostics,'История':painter.history,
        'О проекте':painter.about,'Настройки':painter.settings_page,'Сеть и стратегии':painter.network,
    }
    targets.get(current,painter.home)()
    app._sync_scrollbars(painter.content_width,painter.content_height)
    app._render_focus()
