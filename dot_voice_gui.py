from __future__ import annotations
import json,hashlib,sys,time,queue,ctypes,winreg,subprocess
from collections import deque
from pathlib import Path
import numpy as np
import sounddevice as sd
from PySide6.QtCore import Qt,QThread,Signal,QTimer
from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor,QFont,QFontDatabase
from PySide6.QtWidgets import QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QLineEdit,QComboBox,QPushButton,QProgressBar,QGroupBox,QCheckBox,QSystemTrayIcon,QMenu,QMessageBox,QDialog,QFormLayout
from dot_call import ROOT,load,call_state,launch_call
from paths import APP_ROOT,MODEL_ROOT,PYTHON,PYTHONW
from app_backend import bind
from adaptive_gate import AdaptiveGate
from wake_phrase import WakeProfile,Settings,feature,Rejected
NETWORK_STATUS='Проверьте VPN / интернет'
NETWORK_WARNING='ChatGPT недоступен. Проверьте интернет или включите VPN, если он нужен. Затем повторите фразу.'
NOT_READY_WARNING='Чат Dot не готов. Проверьте интернет, VPN и вход в ChatGPT. Затем повторите фразу.'
PROFILE=ROOT/'voice_profile.npz'; VALID=ROOT/'voice_profile_validation.json'; CONFIG=ROOT/'config.json'
def profile_ok(phrase=None):
    try:
        v=json.loads(VALID.read_text(encoding='utf-8'))
        p=WakeProfile.load(PROFILE)
        return bool(v['passed'] and v['sha256']==hashlib.sha256(PROFILE.read_bytes()).hexdigest() and p.armed and (phrase is None or p.phrase==phrase))
    except Exception:return False
def phrase_ready(c,phrase):
    return bool(c.get('identity') and c.get('active_call') and phrase.strip() and (profile_ok(phrase) if c.get('mode')=='sample' else ((MODEL_ROOT/'zipformer_model'/'encoder.int8.onnx').is_file() or (MODEL_ROOT/'vosk-model-small-ru-0.22').is_dir())))
def command_key(c):
    return hashlib.sha256(json.dumps({'identity':c.get('identity'),'phrase':c.get('phrase','').strip(),'device':c.get('device'),'recognizer':c.get('mode','text'),'profile':hashlib.sha256(PROFILE.read_bytes()).hexdigest() if c.get('mode')=='sample' and PROFILE.exists() else None},sort_keys=True,ensure_ascii=False).encode('utf-8')).hexdigest()
def save_profile(p,r):
    if not p.armed or not r.get('passed'):raise RuntimeError('Проверка не пройдена.')
    p.save(PROFILE)
    VALID.write_text(json.dumps({'passed':True,'sha256':hashlib.sha256(PROFILE.read_bytes()).hexdigest(),'results':r},ensure_ascii=False,indent=2),encoding='utf-8')
def app_icon():
    pix=QPixmap(48,48);pix.fill(Qt.GlobalColor.transparent)
    q=QPainter(pix);q.setRenderHint(QPainter.RenderHint.Antialiasing);q.setBrush(QColor('#62e6b5'));q.setPen(Qt.PenStyle.NoPen)
    q.drawRoundedRect(2,2,44,44,12,12);q.setBrush(QColor('#182338'));q.drawRoundedRect(19,8,10,20,5,5)
    q.setPen(QColor('#182338'));q.drawArc(14,15,20,20,180*16,180*16);q.drawLine(24,35,24,40);q.drawLine(19,40,29,40);q.end();return QIcon(pix)
def get_autostart():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as k:
            v,_=winreg.QueryValueEx(k,'DotVoiceLauncher');return str(APP_ROOT/'dot_voice_gui.py') in v
    except OSError:return False
def autostart(enabled):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run',0,winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k,'DotVoiceLauncher',0,winreg.REG_SZ,f'"{PYTHONW}" "{APP_ROOT / "dot_voice_gui.py"}" --background')
        else:
            try:winreg.DeleteValue(k,'DotVoiceLauncher')
            except FileNotFoundError:pass
def diagnostic(event,**fields):
    # Bounded local debug log: only state, timings, numeric metrics, no audio/text transcripts.
    try:
        log=ROOT/'dot_voice_events.jsonl'
        if log.exists() and log.stat().st_size>256000:
            old=ROOT/'dot_voice_events.previous.jsonl'
            log.replace(old)
        with log.open('a',encoding='utf-8') as f:
            f.write(json.dumps({'at':time.strftime('%Y-%m-%dT%H:%M:%S%z'),'event':event,**fields},ensure_ascii=False,allow_nan=False)+'\n')
    except (OSError,ValueError):pass
def status_lite(state):
    diagnostic('state',state=state)
    try:(ROOT/'app_status.json').write_text(json.dumps({'state':state,'at':time.time()},ensure_ascii=False),encoding='utf-8')
    except OSError:pass
def ui_job(mode):
    if mode=="network":
        code="from connectivity import assess; print(\"RESULT:\"+assess(),flush=True)"
        return subprocess.Popen([str(PYTHON),"-X","utf8","-c",code],cwd=str(APP_ROOT),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    code = "import pythoncom; pythoncom.CoInitialize(); from dot_call import load,call_state,launch_call; import sys; exec(\"try:\\n print('RESULT:'+str(call_state(load()) if sys.argv[1]=='state' else launch_call(load())),flush=True)\\nexcept Exception as e:\\n print('ERROR:'+str(e),flush=True)\")"
    return subprocess.Popen([str(PYTHON),'-X','utf8','-c',code,mode],cwd=str(APP_ROOT),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
def ui_result(proc):
    out=proc.communicate()[0].decode('utf-8','replace')
    for line in out.splitlines():
        if line.startswith('STEP:'):diagnostic('uia_step',step=line[5:][:300])
    error=next((line[6:] for line in reversed(out.splitlines()) if line.startswith('ERROR:')),None)
    if error:
        diagnostic('uia_error',reason=error[:300]);return 'unknown' if any('exact button enabled' in l for l in out.splitlines() if l.startswith('STEP:')) else 'not_ready'
    return next((line[7:] for line in reversed(out.splitlines()) if line.startswith('RESULT:')),'unknown')
def cancel_job(proc):
    if proc is not None and proc.poll() is None:
        proc.kill()
        try:proc.wait(timeout=1)
        except subprocess.TimeoutExpired:pass
def bounded_state():
    proc=ui_job('state')
    try:
        proc.wait(timeout=8)
        return ui_result(proc)
    except subprocess.TimeoutExpired:
        cancel_job(proc);return 'unknown'
class Record(QThread):
    result=Signal(object); error=Signal(str)
    def __init__(self,dev):super().__init__();self.dev=dev
    def run(self):
        try:
            if bounded_state()=='active':raise RuntimeError('Сначала завершите звонок.')
            rate=int(sd.query_devices(self.dev,'input')['default_samplerate'])
            x=sd.rec(int(rate*4),samplerate=rate,channels=1,dtype='int16',device=self.dev,blocking=True)[:,0].copy()
            f=feature((x,rate),Settings())
            self.result.emit(((x,rate),f.seconds,f.signal_rms_dbfs))
        except Exception as e:self.error.emit(str(e))
class Hear(QThread):
    message=Signal(str);warning=Signal(str)
    def __init__(self,c):super().__init__();self.c=c
    def say(self,s):status_lite(s);self.message.emit(s)
    def stopped(self):return self.isInterruptionRequested()
    def probe(self,mode,limit):
        proc=ui_job(mode);end=time.monotonic()+limit
        try:
            while not self.stopped() and time.monotonic()<end:
                if proc.poll() is not None:return ui_result(proc)
                self.msleep(100)
            return 'unknown'
        finally:cancel_job(proc)
    def wait_network(self,first=None):
        reach=first if first is not None else self.probe('network',8)
        warned=False
        while reach in ('unreachable','unknown') and not self.stopped():
            if not warned:
                self.say(NETWORK_STATUS);self.warning.emit(NETWORK_WARNING)
                diagnostic('network_unavailable',result=reach);warned=True
            for _ in range(50):
                if self.stopped():return False
                self.msleep(100)
            reach=self.probe('network',8)
        if warned and not self.stopped():diagnostic('network_restored',result=reach)
        return not self.stopped()
    def run(self):
        try:
            phrase=self.c.get('phrase','').strip()
            if not phrase_ready(self.c,phrase):raise RuntimeError('Сначала настройте ключевую фразу и кнопку звонка.')
            dev=self.c.get('device');rate=int(sd.query_devices(dev,'input')['default_samplerate'])
            sample_mode=self.c.get('mode')=='sample'
            if sample_mode:
                self.say('Загружаю локальный образец')
                p=WakeProfile.load(PROFILE);lexical=None
            else:
                self.say('Загружаю локальный Zipformer')
                try:
                    from zipformer_recognizer import ZipformerText
                    lexical=ZipformerText(phrase)
                    diagnostic('recognizer',engine='zipformer')
                except Exception as e:
                    from speech_fallback import TextFallback
                    lexical=TextFallback(phrase)
                    diagnostic('recognizer',engine='vosk-fallback',reason=type(e).__name__)
                p=None
            self.say('Проверяю состояние звонка')
            initial=self.probe('state',8)
            if initial=='active' and not self.until_end():return
            while not self.stopped():
                self.say('Слушаю ключевую фразу · локально')
                candidate=False;paused=False;overflow=False
                lead=deque(maxlen=5);noise=deque(maxlen=50);adaptive=AdaptiveGate();chunks=[];quiet=0
                audio_q=queue.Queue(maxsize=60)
                rolling=deque(maxlen=65);roll_count=0
                def cb(data,frames,when,flags):
                    try:audio_q.put_nowait(bytes(data))
                    except queue.Full:pass
                proc=None;due=time.monotonic()+2;started=0
                try:
                    with sd.RawInputStream(samplerate=rate,blocksize=rate//10,device=dev,dtype='int16',channels=1,callback=cb):
                        while not self.stopped():
                            now=time.monotonic()
                            if proc is not None:
                                if proc.poll() is not None:
                                    state=ui_result(proc);proc=None;due=now+3
                                    if state=='active':paused=True;break
                                elif now-started>8:
                                    cancel_job(proc);proc=None;due=now+3
                            elif now>=due:
                                proc=ui_job('state');started=now
                            try:d=audio_q.get(timeout=.15)
                            except queue.Empty:continue
                            x=np.frombuffer(d,dtype=np.int16).copy()
                            z=x.astype(np.float32)/32768
                            db=20*np.log10(max(1e-8,float(np.sqrt(np.mean(z*z)))))
                            floor=float(np.percentile(noise,20)) if noise else -65
                            gate=max(-67,min(-40,floor+5))
                            voiced=(db>gate) if sample_mode else adaptive.update(db)
                            if not sample_mode and getattr(lexical,'supports_continuous',False):
                                rolling.append(x);roll_count+=1
                                if len(rolling)>=35 and roll_count>=8:
                                    roll_count=0
                                    current=bool(lexical.match(np.concatenate(rolling),rate,continuous=True))
                                    if not current and len(rolling)>=40:
                                        current=bool(lexical.match(np.concatenate(rolling),rate,continuous=True,beam=True))
                                    if current:
                                        diagnostic('continuous_candidate',accepted=True,confirmations=1,details=lexical.last_debug)
                                    if current:
                                        candidate=True;break
                            if not chunks and not voiced:noise.append(db);lead.append(x);continue
                            if not chunks and voiced:chunks=list(lead);lead.clear();quiet=0;overflow=False
                            chunks.append(x);quiet=0 if voiced else quiet+1
                            if len(chunks)>65:overflow=True
                            if quiet>=(9 if sample_mode else 7):
                                if not overflow:
                                    pcm=np.concatenate(chunks)
                                    if sample_mode:
                                        r=p.match((pcm,rate));ok=bool(r['accepted'])
                                        diagnostic('candidate',route='sample',accepted=ok,seconds=round(len(pcm)/rate,2),score=r.get('score'),threshold=r.get('threshold'),reason=r.get('reason'))
                                    else:
                                        ok=bool(not self.stopped() and lexical.match(pcm,rate))
                                        diagnostic('candidate',route='text',accepted=ok,seconds=round(len(pcm)/rate,2),text_confirmed=ok,details=lexical.last_debug)
                                    if self.stopped():break
                                    if ok:
                                        self.say('Распознана команда по образцу' if sample_mode else 'Распознана точная команда по словам');candidate=True;break
                                    self.say('Слушаю · ключевая фраза не распознана')
                                if overflow:diagnostic('candidate_discarded',reason='overlong')
                                chunks=[];lead.clear();quiet=0;overflow=False
                            elif overflow and len(chunks)>80:chunks=chunks[-70:]
                finally:cancel_job(proc)
                if self.stopped():break
                if paused:
                    if not self.until_end():break
                elif candidate:
                    self.say('Фраза распознана · проверяю звонок')
                    reach=self.probe('network',8)
                    diagnostic('network_check',result=reach,source='voice_command')
                    if self.stopped():break
                    if reach in ('unreachable','unknown'):
                        if not self.wait_network(reach):break
                        continue
                    launched=self.probe('launch',150)
                    if launched=='not_ready':
                        self.say(NETWORK_STATUS);self.warning.emit(NOT_READY_WARNING)
                        diagnostic('call_not_started',reason='chat_not_ready')
                        for _ in range(50):
                            if self.stopped():break
                            self.msleep(100)
                        continue
                    if launched!='True':
                        if not self.stopped():self.say('Звонок не подтверждён; повтор запрещён')
                        return
                    self.say('Звонок активен · микрофон слушателя выключен')
                    diagnostic('call_confirmed',source='voice_command')
                    if not self.until_end():break
                    diagnostic('call_ended',source='voice_command')
                    (ROOT/'live_call_verified.json').write_text(json.dumps({'command_sha256':command_key(self.c),'mode':self.c.get('mode','text'),'at':time.time()}),encoding='utf-8')
        except Exception as e:self.say('Остановка: '+str(e))
        finally:status_lite('выключен')
    def until_end(self):
        self.say('Звонок активен · микрофон слушателя выключен')
        stable=0
        while not self.stopped():
            if self.probe('state',8)=='idle':stable+=1
            else:stable=0
            if stable>=2:return True
            for _ in range(10):
                if self.stopped():return False
                self.msleep(100)
        return False
class SetupTask(QThread):
    result=Signal(object);error=Signal(str)
    def __init__(self,mode,name=''):super().__init__();self.mode=mode;self.name=name
    def run(self):
        code="import json,sys,pythoncom; pythoncom.CoInitialize(); from app_backend import bind,discover_dots; from dot_call import load,launch_call; print('RESULT:'+json.dumps(discover_dots() if sys.argv[1]=='discover' else (launch_call(load(),dry=True) if sys.argv[1]=='check' else bind(sys.argv[2])),ensure_ascii=False),flush=True)"
        proc=None
        try:
            if self.mode=='check':
                proc=ui_job('network')
                try:
                    proc.wait(timeout=8)
                    reach=ui_result(proc)
                except subprocess.TimeoutExpired:
                    cancel_job(proc);reach='unknown'
                diagnostic('network_check',result=reach,source='check_button')
                if reach=='unreachable':self.error.emit(NETWORK_WARNING);return
            proc=subprocess.Popen([str(PYTHON),'-X','utf8','-c',code,self.mode,self.name],cwd=str(APP_ROOT),stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
            out,err=proc.communicate(timeout=18)
            line=next((x[7:] for x in out.decode('utf-8','replace').splitlines() if x.startswith('RESULT:')),None)
            if proc.returncode or line is None:raise RuntimeError('Откройте личный чат своего Dot в ChatGPT и повторите поиск.')
            self.result.emit(json.loads(line))
        except subprocess.TimeoutExpired:
            cancel_job(proc);self.error.emit('Поиск занял слишком много времени. Откройте чат и повторите.')
        except Exception as e:self.error.emit(str(e))
class FirstRun(QDialog):
    def __init__(self,parent):
        super().__init__(parent);self.setWindowTitle('Dot Voice · первое включение');self.resize(630,385);self.task=None
        self.setModal(True)
        lay=QVBoxLayout(self);lay.setContentsMargins(24,22,24,22);lay.setSpacing(12)
        title=QLabel('Давайте настроим Dot Voice');title.setObjectName('hero');lay.addWidget(title)
        info=QLabel('Откройте личный чат своего Dot в ChatGPT. Найдите его, напишите команду и выберите микрофон.');info.setWordWrap(True);lay.addWidget(info)
        f=QFormLayout();row=QHBoxLayout();self.name=QComboBox();self.name.setEditable(True);row.addWidget(self.name,1)
        self.scan=QPushButton('Найти Dot');self.scan.clicked.connect(self.discover);row.addWidget(self.scan);f.addRow('Имя Dot',row)
        self.phrase=QLineEdit();self.phrase.setPlaceholderText('Например: позвонить помощнику');f.addRow('Ключевая фраза',self.phrase)
        self.dev=QComboBox();self.dev.addItem('Микрофон Windows по умолчанию',None)
        for i in range(parent.devices.count()):
            if parent.devices.itemData(i) is not None:self.dev.addItem(parent.devices.itemText(i),parent.devices.itemData(i))
        f.addRow('Микрофон',self.dev);lay.addLayout(f)
        self.msg=QLabel('Распознавание работает по тексту. Обучать голос не нужно.');self.msg.setWordWrap(True);lay.addWidget(self.msg)
        row=QHBoxLayout();self.go=QPushButton('Подтвердить и продолжить');self.go.clicked.connect(self.confirm);row.addWidget(self.go)
        self.cancel=QPushButton('Позже');self.cancel.clicked.connect(self.reject);row.addWidget(self.cancel);lay.addLayout(row)
        self.phrase.textChanged.connect(self.update_ready);self.name.currentTextChanged.connect(self.update_ready);self.update_ready()
    def update_ready(self):
        busy=bool(self.task and self.task.isRunning())
        self.go.setEnabled(not busy and bool(self.name.currentText().strip()) and bool(self.phrase.text().strip()))
        self.scan.setEnabled(not busy);self.cancel.setEnabled(not busy)
    def discover(self):
        self.msg.setText('Ищу открытый личный чат Dot…');self.task=SetupTask('discover')
        self.task.result.connect(self.found);self.task.error.connect(self.failed);self.task.finished.connect(self.update_ready);self.task.start();self.update_ready()
    def found(self,names):
        self.name.clear();self.name.addItems(names)
        self.msg.setText('Dot обнаружен. Напишите ключевую фразу.' if names else 'Dot не найден. Откройте его личный чат и повторите поиск.')
    def failed(self,msg):self.msg.setText(msg)
    def confirm(self):
        self.msg.setText('Проверяю точную кнопку звонка…');self.task=SetupTask('bind',self.name.currentText().strip())
        self.task.result.connect(self.bound);self.task.error.connect(self.failed);self.task.finished.connect(self.update_ready);self.task.start();self.update_ready()
    def bound(self,c):
        c['phrase']=self.phrase.text().strip();c['device']=self.dev.currentData()
        name=c['dot_name']
        if c['voice']['name']=='Начать звонок':
            c['active_call']={'name':'Завершить звонок','id':'','type':'Button','parent':'Управление звонком'}
            c['active_sidebar']={'name':'Звонок в процессе','id':'','type':'Button','parent':name}
        CONFIG.write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
        self.parent().c=c;self.parent().dot.setText(name);self.parent().phrase.setText(c['phrase'])
        idx=self.parent().devices.findData(c['device'])
        if idx>=0:self.parent().devices.setCurrentIndex(idx)
        self.parent().setstatus('Настройка подтверждена. Включите слушатель и произнесите команду.');self.parent().refresh();self.accept()
    def reject(self):
        if self.task and self.task.isRunning():return
        super().reject()
class App(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('Dot Voice · голосовой запуск');self.setWindowIcon(app_icon());self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint,False);self.setFixedSize(460,480)
        self.rec=None;self.hear=None;self.setup_task=None;self.samples=[];self.profile=None
        try:c=load()
        except Exception:c={}
        self.c=c;self.cfg=Settings()
        root=QWidget();self.setCentralWidget(root);outer=QHBoxLayout(root);outer.setContentsMargins(16,16,16,16);outer.setSpacing(14)
        main=QWidget();main.setFixedWidth(428);outer.addWidget(main);lay=QVBoxLayout(main);lay.setContentsMargins(8,4,8,4);lay.setSpacing(12)
        self.side=QWidget();self.side.setFixedWidth(488);self.side_layout=QVBoxLayout(self.side);self.side_layout.setContentsMargins(0,0,0,0);outer.addWidget(self.side);self.side.hide();self.panel=None
        title=QLabel('DOT VOICE');title.setObjectName('hero');lay.addWidget(title)
        desc=QLabel('Распознавание команды по тексту · без обучения');desc.setObjectName('muted');desc.setWordWrap(True);lay.addWidget(desc)
        self.status=QLabel('●  Слушатель выключен');self.status.setObjectName('status');self.status.setWordWrap(True);lay.addWidget(self.status)
        group=QGroupBox('Ассистент и устройство');g=QGridLayout(group)
        self.dot=QLineEdit(c.get('dot_name',c.get('identity',{}).get('name','').removeprefix('Открыть профиль ')))
        self.phrase=QLineEdit(c.get('phrase',''))
        if c.get('identity') and not self.phrase.text() and PROFILE.exists():
            try:self.phrase.setText(WakeProfile.load(PROFILE).phrase)
            except Exception:pass
        self.devices=QComboBox()
        self.devices.addItem('Микрофон Windows по умолчанию',None)
        try:
            for i,d in enumerate(sd.query_devices()):
                if d['max_input_channels']>0:self.devices.addItem(f'{i} · {d["name"]}',i)
        except Exception:pass
        idx=self.devices.findData(c.get('device'))
        if idx>=0:self.devices.setCurrentIndex(idx)
        g.addWidget(QLabel('Имя Dot'),0,0);g.addWidget(self.dot,0,1)
        self.scan=QPushButton('Найти чат');self.scan.clicked.connect(self.binding);g.addWidget(self.scan,0,2)
        g.addWidget(QLabel('Ключевая фраза'),1,0);g.addWidget(self.phrase,1,1,1,2)
        g.addWidget(QLabel('Микрофон'),2,0);g.addWidget(self.devices,2,1,1,2);self.sample_mode=QCheckBox('Распознавать по голосовому образцу');self.sample_mode.setChecked(c.get('mode')=='sample');g.addWidget(self.sample_mode,3,0,1,3);self.device_panel=group;self.side_layout.addWidget(group);group.hide()
        group=QGroupBox('Обучение и контроль');g=QVBoxLayout(group)
        self.help=QLabel('Необязательная экспериментальная настройка голосового профиля. Основной слушатель распознаёт текст, голосовой профиль не используется.');self.help.setWordWrap(True);g.addWidget(self.help)
        self.progress=QProgressBar();self.progress.setRange(0,11);self.progress.setValue(0);self.progress.setMinimumHeight(28);g.addWidget(self.progress)
        self.step=QLabel('Введите фразу и начните обучение.');self.step.setWordWrap(True);g.addWidget(self.step)
        row=QHBoxLayout();self.record=QPushButton('Записать пример');self.record.clicked.connect(self.record_next);row.addWidget(self.record)
        self.reset=QPushButton('Сбросить образцы');self.reset.clicked.connect(self.reset_samples);row.addWidget(self.reset);g.addLayout(row);self.training_panel=group;self.side_layout.addWidget(group);group.hide()
        group=QGroupBox('Работа в фоне');g=QVBoxLayout(group);g.setSpacing(9);row=QHBoxLayout()
        self.start=QPushButton('Включить слушатель');self.start.clicked.connect(self.start_listen);row.addWidget(self.start)
        self.stop=QPushButton('Остановить');self.stop.clicked.connect(self.stop_listen);row.addWidget(self.stop)
        self.check=QPushButton('Проверить кнопку');self.check.clicked.connect(self.check_binding);g.addLayout(row);g.addWidget(self.check)
        self.auto=QCheckBox('Автозапуск Windows · тихо в трее');self.auto.setChecked(get_autostart());self.auto.toggled.connect(self.toggle_auto);g.addWidget(self.auto);lay.addWidget(group)
        self.device_toggle=QPushButton('Ассистент и устройство  ›');self.device_toggle.clicked.connect(lambda:self.toggle_panel('device'));lay.addWidget(self.device_toggle)
        self.training_toggle=QPushButton('Обучение и контроль  ›');self.training_toggle.clicked.connect(lambda:self.toggle_panel('training'));lay.addWidget(self.training_toggle);self.training_toggle.setVisible(self.sample_mode.isChecked())
        for button in (self.start,self.stop,self.check,self.device_toggle,self.training_toggle,self.record,self.reset,self.scan):button.setMinimumHeight(44)
        self.side_layout.addStretch()
        foot=QLabel('Микрофон обрабатывается локально. Во время звонка слушатель приостановлен.');foot.setObjectName('muted');foot.setWordWrap(True);lay.addWidget(foot);lay.addStretch()
        self.tray=QSystemTrayIcon(self.windowIcon(),self);self.tray.setToolTip('Dot Voice — выключен')
        menu=QMenu();menu.addAction('Настройки',self.open_settings);menu.addAction('Остановить',self.stop_listen);menu.addAction('Выход',self.quit_all);self.tray.setContextMenu(menu);self.tray.activated.connect(lambda reason:self.open_settings() if reason==QSystemTrayIcon.ActivationReason.Trigger else None);self.tray.show()
        self.phrase.textChanged.connect(self.refresh);self.sample_mode.toggled.connect(self.mode_changed)
        self.step.setText(self.plan()[0] if not profile_ok(self.phrase.text().strip()) else 'Профиль проверен.')
        self.raise_timer=QTimer(self);self.raise_timer.timeout.connect(self.check_raise_request);self.raise_timer.start(1000)
        self.refresh();self.mode_changed(persist=False)
    def mode_changed(self,value=None,persist=True):
        enabled=self.sample_mode.isChecked()
        if not enabled and self.panel=='training':self.toggle_panel('training')
        self.training_toggle.setVisible(enabled)
        self.setFixedSize(962 if self.panel else 460,540 if enabled else 480)
        if persist:
            self.c['mode']='sample' if enabled else 'text'
            if self.c.get('identity'):
                self.c['phrase']=self.phrase.text().strip();self.c['device']=self.devices.currentData()
                CONFIG.write_text(json.dumps(self.c,ensure_ascii=False,indent=2),encoding='utf-8')
            if get_autostart():autostart(False);self.auto.blockSignals(True);self.auto.setChecked(False);self.auto.blockSignals(False)
        self.refresh()
    def toggle_panel(self,part,force=False):
        target=None if self.panel==part and not force else part
        self.panel=target
        self.device_panel.setVisible(target=='device')
        self.training_panel.setVisible(target=='training')
        self.side.setVisible(target is not None)
        self.device_toggle.setText('Ассистент и устройство  ‹' if target=='device' else 'Ассистент и устройство  ›')
        self.training_toggle.setText('Обучение и контроль  ‹' if target=='training' else 'Обучение и контроль  ›')
        self.layout().activate()
        self.setFixedSize(962 if target else 460,540 if self.sample_mode.isChecked() else 480)
        if target:
            area=self.screen().availableGeometry()
            if self.frameGeometry().right()>area.right():self.move(max(area.left(),area.right()-self.width()),self.y())
    def open_settings(self):
        self.showNormal();self.show();self.raise_();self.activateWindow();self.refresh()
    def check_raise_request(self):
        marker=ROOT/'show_window.request'
        if marker.exists():
            marker.unlink(missing_ok=True);self.open_settings()
    def setstatus(self,s):self.status.setText('●  '+s);self.tray.setToolTip('Dot Voice — '+s[:70])
    def warn_voice_network(self,s):
        self.warn_network(s)
        if s not in (NETWORK_WARNING,NOT_READY_WARNING):return
        self.open_settings()
        # Promote only for this alert, then restore normal z-order.
        import ctypes.wintypes as wt
        fn=ctypes.windll.user32.SetWindowPos
        fn.argtypes=[wt.HWND,wt.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_uint]
        fn.restype=wt.BOOL
        hwnd=int(self.winId())
        fn(hwnd,-1,0,0,0,0,0x0001|0x0002|0x0040)
        QTimer.singleShot(1500,lambda:fn(hwnd,-2,0,0,0,0,0x0001|0x0002|0x0010))
    def warn_network(self,s):
        self.setstatus(NETWORK_STATUS if s in (NETWORK_WARNING,NOT_READY_WARNING) else s)
        now=time.monotonic()
        if now-getattr(self,'last_network_warning',-1000)>30:
            self.last_network_warning=now
            self.tray.showMessage('Dot Voice',s,QSystemTrayIcon.MessageIcon.Warning,10000)

    def binding(self):
        if self.hear and self.hear.isRunning():self.setstatus('Сначала остановите слушатель');return
        self.setstatus('Ищу точную кнопку звонка…')
        self.setup_task=SetupTask('bind',self.dot.text().strip())
        self.setup_task.result.connect(self.bound_config);self.setup_task.error.connect(self.setstatus);self.setup_task.finished.connect(self.refresh);self.setup_task.start();self.refresh()
    def bound_config(self,c):
        self.c=c;name=self.dot.text().strip()
        if c['voice']['name']=='Начать звонок':
            c['active_call']={'name':'Завершить звонок','id':'','type':'Button','parent':'Управление звонком'}
            c['active_sidebar']={'name':'Звонок в процессе','id':'','type':'Button','parent':name}
        c['device']=self.devices.currentData();c['phrase']=self.phrase.text().strip();c['mode']='sample' if self.sample_mode.isChecked() else 'text'
        CONFIG.write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
        self.setstatus('Диалог и кнопка подтверждены')
    def check_binding(self):
        self.setstatus('Проверяю кнопку без звонка…')
        self.setup_task=SetupTask('check')
        self.setup_task.result.connect(lambda ok:self.setstatus('Кнопка подтверждена' if ok else 'Откройте диалог'))
        self.setup_task.error.connect(self.warn_network);self.setup_task.finished.connect(self.refresh);self.setup_task.start();self.refresh()
    def plan(self):
        phrase=self.phrase.text().strip()
        return [f'Произнеси: «{phrase}» — обычное расстояние']*3+[f'Произнеси: «{phrase}» — чуть дальше']+[f'Не {phrase}',f'{phrase} потом','Сегодня хорошая погода']+[f'Независимая проба: «{phrase}»',f'Не {phrase}',f'{phrase} завтра','Позвонить другому человеку']
    def record_next(self):
        if not self.phrase.text().strip():self.setstatus('Введите ключевую фразу');return
        if self.hear and self.hear.isRunning():self.setstatus('Сначала остановите слушатель');return
        if len(self.samples)>=11:self.samples=[];self.profile=None
        if not self.samples:self.progress.setFormat('%p%');self.progress.setValue(0)
        self.step.setText('Говори сейчас, один раз: '+self.plan()[len(self.samples)])
        self.record.setEnabled(False);self.reset.setEnabled(False);self.phrase.setEnabled(False)
        self.rec=Record(self.devices.currentData());self.rec.result.connect(self.got);self.rec.error.connect(self.record_error);self.rec.finished.connect(self.refresh);self.rec.start()
    def record_error(self,e):self.setstatus('Повтори пример: '+e);self.phrase.setEnabled(not self.samples);self.refresh()
    def got(self,value):
        x,sec,db=value;self.samples.append(x);self.progress.setValue(len(self.samples));self.setstatus(f'Образец {len(self.samples)}/11 · {sec:.1f} с · {db:.1f} dBFS')
        if len(self.samples)==7:
            try:
                self.profile=WakeProfile.calibrate(self.phrase.text().strip(),self.samples[:4],self.samples[4:7],self.cfg)
                if not self.profile.armed:raise RuntimeError('Фразы не разделяются; повторите обучение в тишине.')
            except Exception as e:self.setstatus(str(e));self.samples=[];self.profile=None;self.phrase.setEnabled(True);self.progress.setValue(0)
        if len(self.samples)==11:
            try:
                r=self.profile.test_independent(self.samples[7:8],self.samples[8:11])
                save_profile(self.profile,r);self.setstatus('Профиль готов: независимая проверка пройдена')
            except Exception as e:self.setstatus('Профиль не активирован: '+str(e))
            self.samples=[];self.profile=None;self.phrase.setEnabled(True)
        self.step.setText(self.plan()[len(self.samples)] if len(self.samples)<11 else 'Готово');self.refresh()
    def reset_samples(self):
        self.samples=[];self.profile=None;self.progress.setValue(0);self.phrase.setEnabled(True)
        if QMessageBox.question(self,'Удалить локальный профиль?','Удалить сохранённые признаки и результаты проверки?')==QMessageBox.StandardButton.Yes:
            WakeProfile.reset(PROFILE);VALID.unlink(missing_ok=True)
            if get_autostart():autostart(False);self.auto.blockSignals(True);self.auto.setChecked(False);self.auto.blockSignals(False)
        self.setstatus('Образцы сброшены');self.refresh()
    def start_listen(self):
        try:
            if self.hear and self.hear.isRunning():return
            c=load()
            if not c.get('active_call'):raise RuntimeError('Не настроено обнаружение активного звонка.')
            c['mode']='sample' if self.sample_mode.isChecked() else 'text'
            if not phrase_ready(c,self.phrase.text()):raise RuntimeError('Укажите ключевую фразу и настройте кнопку.')
            expected=c.get('dot_name',c.get('identity',{}).get('name','').removeprefix('Открыть профиль ').removeprefix('Open profile '))
            if expected!=self.dot.text().strip():raise RuntimeError('Сначала подтвердите нового Dot кнопкой «Найти чат».')
            c['phrase']=self.phrase.text().strip();c['device']=self.devices.currentData();self.c=c;CONFIG.write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
            self.hear=Hear(c);self.hear.message.connect(self.setstatus);self.hear.warning.connect(self.warn_voice_network);self.hear.finished.connect(self.listener_finished);self.hear.start();self.refresh()
        except Exception as e:self.setstatus(str(e))
    def listener_finished(self):
        if self.status.text().endswith("Останавливаю…") or "Останов" in self.status.text():self.setstatus("Слушатель выключен")
        self.refresh()
    def stop_listen(self):
        if self.hear and self.hear.isRunning():self.hear.requestInterruption();self.setstatus('Останавливаю…')
        else:self.setstatus('Слушатель выключен')
        self.refresh()
    def toggle_auto(self,enabled):
        try:
            if enabled:
                live=ROOT/'live_call_verified.json'
                c=load();c['phrase']=self.phrase.text().strip();c['device']=self.devices.currentData()
                if not phrase_ready(c,c['phrase']) or not live.exists() or json.loads(live.read_text(encoding='utf-8')).get('command_sha256')!=command_key(c):raise RuntimeError('Сначала пройдите настройку и один полный живой звонок.')
            autostart(enabled);self.setstatus('Тихий автозапуск '+('включён' if enabled else 'выключен'))
        except Exception as e:
            self.auto.blockSignals(True);self.auto.setChecked(False);self.auto.blockSignals(False);self.setstatus(str(e))
    def refresh(self):
        busy=bool((self.rec and self.rec.isRunning()) or (self.setup_task and self.setup_task.isRunning()));running=bool(self.hear and self.hear.isRunning())
        ready=profile_ok(self.phrase.text().strip())
        if not self.samples and not busy:
            self.progress.setFormat('Профиль готов · 100%' if ready else '%p%')
            self.progress.setValue(11 if ready else 0)
            if ready:self.step.setText('Профиль проверен. Новые образцы нужны только для переобучения.')
        self.start.setEnabled(not busy and not running and phrase_ready(dict(self.c,mode='sample' if self.sample_mode.isChecked() else 'text'),self.phrase.text()));self.sample_mode.setEnabled(not busy and not running);self.dot.setEnabled(not busy and not running);self.devices.setEnabled(not busy and not running);self.phrase.setEnabled(not busy and not running)
        self.stop.setEnabled(running);self.record.setEnabled(not busy and not running);self.reset.setEnabled(not busy and not running);self.scan.setEnabled(not busy and not running);self.check.setEnabled(not busy and not running)
    def closeEvent(self,event):event.ignore();self.hide()
    def quit_all(self):
        self.stop_listen()
        self._quit_pending=True
        self.setstatus('Завершаю Dot Voice…')
        def check():
            if (self.hear and self.hear.isRunning()) or (self.rec and self.rec.isRunning()) or (self.setup_task and self.setup_task.isRunning()):
                QTimer.singleShot(100,check)
            else:QApplication.instance().quit()
        check()

STYLE="""QWidget{background:#121a2a;color:#ecf0f7;font-family:'Segoe UI';font-size:13px} QLabel#hero{font-size:31px;font-weight:700;color:#62e6b5} QLabel#muted{color:#97a9be} QLabel#status{background:#243349;padding:10px;border-radius:8px;color:#62e6b5;font-weight:600} QGroupBox{border:1px solid #34445c;border-radius:10px;margin-top:12px;padding:12px; font-weight:600} QGroupBox::title{subcontrol-origin:margin;left:12px;color:#99e8cb} QLineEdit,QComboBox{background:#25354b;border:1px solid #3a4e69;border-radius:6px;padding:7px;min-height:18px} QPushButton{background:#304b66;border:0;border-radius:6px;padding:8px 14px;min-height:26px;min-width:120px;font-weight:600} QPushButton:hover{background:#3e6481} QPushButton:disabled{background:#212b39;color:#718096} QProgressBar{border:0;background:#23354c;border-radius:5px;text-align:center;min-height:24px} QProgressBar::chunk{background:#62e6b5;border-radius:5px}"""
def main():
    a=QApplication(sys.argv);a.setQuitOnLastWindowClosed(False)
    import os
    font_path=Path(os.environ.get('WINDIR',r'C:\Windows'))/'Fonts'/'segoeui.ttf'
    if font_path.exists():QFontDatabase.addApplicationFont(str(font_path))
    a.setFont(QFont('Segoe UI',10));a.setStyleSheet(STYLE)
    if '--selftest' in sys.argv:
        w=App();w.tray.hide();w.show();a.processEvents();w.grab().save(str(ROOT/'ui_preview.png'));w.toggle_panel('device');a.processEvents();w.grab().save(str(ROOT/'device_preview.png'));w.toggle_panel('device');a.processEvents();assert not w.side.isVisible();w.sample_mode.blockSignals(True);w.sample_mode.setChecked(True);w.sample_mode.blockSignals(False);w.mode_changed(persist=False);w.toggle_panel('training');a.processEvents();w.grab().save(str(ROOT/'training_preview.png'));w.toggle_panel('training');w.sample_mode.blockSignals(True);w.sample_mode.setChecked(False);w.sample_mode.blockSignals(False);w.mode_changed(persist=False);d=FirstRun(w);d.show();a.processEvents();d.grab().save(str(ROOT/'setup_preview.png'));d.close();print('GUI and first-run dialog loaded without microphone or call.');return 0
    k=ctypes.WinDLL('kernel32',use_last_error=True);k.CreateMutexW.restype=ctypes.c_void_p
    ctypes.set_last_error(0)
    h=k.CreateMutexW(None,False,r'Local\DotVoiceLauncherApp')
    if not h:raise OSError(ctypes.get_last_error(),'CreateMutexW')
    if ctypes.get_last_error()==183:
        if '--background' not in sys.argv:(ROOT/'show_window.request').write_text('show',encoding='utf-8')
        return 0
    w=App()
    if '--background' in sys.argv:
        if phrase_ready(w.c,w.phrase.text()) and (ROOT/'live_call_verified.json').exists() and json.loads((ROOT/'live_call_verified.json').read_text(encoding='utf-8')).get('command_sha256')==command_key(w.c):QTimer.singleShot(3000,w.start_listen)
    else:
        w.show()
        if not w.c.get("identity") or not w.phrase.text().strip():QTimer.singleShot(100,lambda:FirstRun(w).exec())
    return a.exec()
if __name__=='__main__':
    try:sys.exit(main())
    except Exception:
        import traceback
        text=traceback.format_exc();(ROOT/'dot_voice_error.log').write_text(text,encoding='utf-8')
        if sys.stderr:print(text,file=sys.stderr)
        raise
