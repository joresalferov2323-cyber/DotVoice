"""Verified UI Automation of the installed ChatGPT desktop app."""
import json,re,subprocess,time
from pathlib import Path
from paths import ROOT
CONFIG=ROOT/'config.json'
# A small origin Easter egg: https://taxox.ru
def is_app_path(path,previous=''):
    p=path.casefold()
    # Accept version updates of the same official Store package, or the exact
    # already-bound executable; never allow a similarly named arbitrary program.
    if previous and p==previous.casefold():return True
    return bool(re.search(r'\\windowsapps\\openai\.codex_[^\\]+_2p2nqsd0c76g0\\app\\(?:chatgpt|codex)\.exe$',p))

def desktop():
    from pywinauto import Desktop
    return Desktop(backend='uia')

def windows(): return [w for w in desktop().windows() if w.element_info.name and w.is_visible()]

def prop(w):
    e=w.element_info
    return dict(name=e.name or '',id=e.automation_id or '',type=e.control_type or '')

def find(w,s):
    if not s:return None
    f=[]
    criteria={'control_type':s['type']}
    if 'name_re' not in s:criteria['title']=s['name']
    for x in w.descendants(**criteria):
        try:
            a=prop(x)
            if a['type']!=s['type'] or not x.is_visible():continue
            if 'name_re' in s:
                if not re.fullmatch(s['name_re'],a['name'],re.I):continue
            elif a['name']!=s['name']:continue
            if s.get('id') and a['id']!=s['id']:continue
            if s.get('parent'):
                if prop(x.parent())['name']!=s['parent']:continue
            if s.get('parent_type'):
                if prop(x.parent())['type']!=s['parent_type']:continue
            f.append(x)
        except Exception:continue
    return f[0] if len(f)==1 else None

def process(pid):
    import ctypes
    k=ctypes.windll.kernel32
    k.OpenProcess.restype=ctypes.c_void_p
    k.CloseHandle.argtypes=[ctypes.c_void_p]
    k.QueryFullProcessImageNameW.argtypes=[ctypes.c_void_p,ctypes.c_ulong,ctypes.c_wchar_p,ctypes.POINTER(ctypes.c_ulong)]
    h=k.OpenProcess(0x1000,False,pid)
    if not h:return ''
    try:
        n=ctypes.c_ulong(32768); b=ctypes.create_unicode_buffer(n.value)
        return b.value.casefold() if k.QueryFullProcessImageNameW(h,0,b,ctypes.byref(n)) else ''
    finally:k.CloseHandle(h)

def load():
    if not CONFIG.exists():raise RuntimeError('Сначала настройте Dot Voice.')
    return json.loads(CONFIG.read_text(encoding='utf-8'))

def window(c,launch=False):
    # When ChatGPT has just started, do not treat an uninitialized window as a ready Dot chat.
    deadline=time.monotonic()+(35 if launch else 0)
    opened=False
    while True:
        cand=[w for w in windows() if is_app_path(process(w.element_info.process_id),c.get('exe',''))]
        def has(w,key):
            try:return find(w,c.get(key)) is not None
            except Exception:return False
        chat=[w for w in cand if has(w,'identity')]
        if len(chat)==1:return chat[0]
        if len(chat)>1:raise RuntimeError('Неоднозначный диалог.')
        nav=[w for w in cand if has(w,'nav')]
        if len(nav)==1:return nav[0]
        exact=[w for w in cand if w.element_info.name==c['title']]
        if not launch:
            if len(exact)==1:return exact[0]
            if len(cand)>1:raise RuntimeError('Неоднозначное окно.')
            break
        if not cand and not opened:
            subprocess.Popen(['explorer.exe',r'shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App']);opened=True
        if time.monotonic()>=deadline:break
        time.sleep(.5)
    raise RuntimeError('Окно Dot не готово или кнопка перехода не найдена.')

def invoke(e):
    if not e.is_enabled():raise RuntimeError('Элемент недоступен.')
    from pywinauto.uia_defines import NoPatternInterfaceError
    try:
        # Check whether a supported Invoke pattern exists before performing any action.
        iface=e.iface_invoke
    except (NoPatternInterfaceError,AttributeError):
        e.click_input()
    else:
        iface.Invoke()

def call_state(c):
    try:
        w=window(c)
        if find(w,c.get('active_call')) or find(w,c.get('active_sidebar')):return 'active'
        if find(w,c['identity']):
            v=find(w,c['voice'])
            if v and v.is_enabled():return 'idle'
    except Exception:pass
    return 'unknown'

def confirm_after_click(observe, seconds=15, clock=time.monotonic, sleep=time.sleep):
    deadline=clock()+seconds
    idle_streak=0;uncertain=False
    while clock()<deadline:
        state=observe()
        if state=='active':return 'active'
        if state=='idle':idle_streak+=1
        else:uncertain=True;idle_streak=0
        sleep(.6)
    # A missing/disabled control may be a pending connection. Never retry then.
    return 'idle' if idle_streak>=3 and not uncertain else 'unknown'

def launch_call(c,dry=False):
    w=window(c,not dry)
    if not dry and call_state(c)=='active':
        print('Звонок уже идёт; повторно не нажимаю.')
        return True
    if not dry:
        try:
            if w.is_minimized():w.restore()
            w.set_focus()
        except Exception:pass
        time.sleep(.25)
    if not find(w,c['identity']) and c.get('nav'):
        n=find(w,c['nav'])
        if not n:raise RuntimeError('Кнопка перехода не найдена.')
        if dry:print('Переход найден. Для проверки голоса откройте нужный диалог вручную.');return False
        invoke(n)
        for _ in range(30):
            time.sleep(.25)
            try:w=window(c)
            except RuntimeError:continue
            if find(w,c['identity']):break
    if not find(w,c['identity']):raise RuntimeError('Не подтверждён нужный диалог.')
    # Wait for the exact enabled voice control, not a fixed delay.
    deadline=time.monotonic()+(35 if not dry else 0)
    for attempt in range(1,4):
        v=None
        while True:
            try:
                w=window(c)
                if find(w,c.get('active_call')) or find(w,c.get('active_sidebar')):
                    print('STEP:active already',flush=True)
                    return not dry
                if find(w,c['identity']):
                    button=find(w,c['voice'])
                    if button and button.is_enabled():
                        v=button;break
            except Exception:pass
            if time.monotonic()>=deadline:break
            time.sleep(.5)
        if v is None:raise RuntimeError('Чат открыт, но кнопка звонка не стала доступной.')
        if dry:return True
        print(f'STEP:attempt {attempt}: exact button enabled',flush=True)
        try:invoke(v)
        except Exception as e:
            print(f'STEP:attempt {attempt}: invoke exception {type(e).__name__}',flush=True)
        result=confirm_after_click(lambda:call_state(c))
        print(f'STEP:attempt {attempt}: {result}',flush=True)
        if result=='active':return True
        if result!='idle':raise RuntimeError('Начало звонка не подтверждено и состояние неоднозначно; повтор запрещён.')
        if attempt>=3:break
        # The idle state must still be confirmed immediately before another click.
        if call_state(c)!='idle':raise RuntimeError('Состояние изменилось; повтор запрещён.')
        deadline=time.monotonic()+10
    raise RuntimeError('Три подтверждённые попытки, кнопка осталась доступной, звонок не начался.')

