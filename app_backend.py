from pathlib import Path
import json,re,sys,time,os,subprocess
from dot_call import ROOT,windows,process,prop,find,launch_call,is_app_path
SETTINGS=ROOT/'app_settings.json'
RESULT=ROOT/'app_result.json'
CONFIG=ROOT/'config.json'
def read_settings():
    return json.loads(SETTINGS.read_text(encoding='utf-8'))
def save_result(ok,message,**more):
    RESULT.write_text(json.dumps({'ok':ok,'message':message,**more},ensure_ascii=False,indent=2),encoding='utf-8')
def discover_dots():
    names=set()
    for w in windows():
        if w.element_info.name.casefold()!='chatgpt':continue
        pe=process(w.element_info.process_id)
        if not is_app_path(pe):continue
        for label in ('Начать звонок',):
            if not any(find(w,{'name':label,'id':'','type':'Button','parent':parent}) for parent in ('Элементы управления dot','Dot controls')):continue
            for btn in w.descendants(control_type='Button'):
                nm=prop(btn)['name']
                for prefix in ('Открыть профиль ','Open profile '):
                    if nm.startswith(prefix) and btn.is_visible():names.add(nm[len(prefix):])
    return sorted(names)
def bind(dot):
    if not dot.strip() or len(dot)>70 or '\n' in dot:raise ValueError('Укажите настоящее имя Dot.')
    name=dot.strip()
    identities=['Открыть профиль '+name,'Open profile '+name]
    calls=['Начать звонок']
    parents=['Элементы управления dot','Dot controls']
    ready=[]
    for w in windows():
        if w.element_info.name.casefold()!='chatgpt':continue
        pe=process(w.element_info.process_id)
        if not is_app_path(pe):continue
        for ident in identities:
            identity={'name':ident,'id':'','type':'Button'}
            if not find(w,identity):continue
            for lbl in calls:
                for parent in parents:
                    voice={'name':lbl,'id':'','type':'Button','parent':parent}
                    if find(w,voice):
                        nav={'name_re':re.escape(name)+r'(?:\s*\d+\s+(?:непрочитанн\w+\s+сообщени\w*|unread messages?))?','type':'ListItem','id':'','parent_type':'List'}
                        if not find(w,nav):nav=None
                        ready.append({'exe':pe,'title':w.element_info.name,'identity':identity,'voice':voice,'nav':nav,'device':None,'dot_name':name})
    if len(ready)!=1:raise RuntimeError('Откройте личный чат нужного Dot. Не найдена одна однозначная кнопка звонка; ничего не нажато.')
    old=json.loads(CONFIG.read_text(encoding='utf-8')) if CONFIG.exists() else {}
    new=ready[0]
    if old.get('identity',{}).get('name')==new['identity']['name']:
        for k in ('device','gain','active_call','activation_profile','phrase'):
            if k in old:new[k]=old[k]
    CONFIG.write_text(json.dumps(new,ensure_ascii=False,indent=2),encoding='utf-8')
    return new
def main():
    action=sys.argv[1]
    try:
        if action=='bind':
            c=bind(read_settings()['dot_name']);save_result(True,'Чат и кнопка подтверждены.',nav=bool(c['nav']))
        elif action=='check':
            c=json.loads(CONFIG.read_text(encoding='utf-8'))
            ok=launch_call(c,dry=True);save_result(bool(ok),'Проверка кнопки успешна.' if ok else 'Откройте нужный диалог.')
        elif action=='devices':
            import sounddevice as sd
            data=[{'id':i,'name':d['name'],'rate':d['default_samplerate']} for i,d in enumerate(sd.query_devices()) if d['max_input_channels']>0]
            save_result(True,'Микрофоны обнаружены.',devices=data)
        else:raise ValueError('Неизвестная операция')
    except Exception as e:save_result(False,str(e));return 1
    return 0
if __name__=='__main__':sys.exit(main())
