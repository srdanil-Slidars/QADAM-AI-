"""Exercise the complete MVP over HTTP with the real configured model.

Uses disposable synthetic accounts locally, or on the exact Slidar HTTPS host
with --allow-slidar. Never accesses the developer's personal profile. Start
run_local.py for local checks. No AI mocks or TopicNet.
"""
import argparse
import http.cookiejar
import json
from pathlib import Path
import secrets
import time
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPCookieProcessor


class Client:
    def __init__(self, base):
        self.base=base
        self.opener=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path, method='GET', data=None):
        body=None if method=='GET' else json.dumps(data or {},ensure_ascii=False).encode()
        req=Request(self.base+'/api/'+path,data=body,method=method,headers={'Content-Type':'application/json'})
        try:
            with self.opener.open(req,timeout=110) as response:return json.load(response)
        except HTTPError as error:
            try:reason=json.load(error).get('error','HTTP error')
            except (ValueError,AttributeError):reason='HTTP error'
            raise RuntimeError(f'{method} {path}: HTTP {error.code}: {reason}') from None


def verify(base, report_path, *, allow_slidar=False, extended=False):
    target=urlparse(base)
    local=target.hostname in ('127.0.0.1','localhost','::1')
    slidar=target.scheme=='https' and target.netloc=='slidar.pythonanywhere.com' and target.path in ('','/')
    if not local and not (allow_slidar and slidar):
        raise ValueError('Remote test accounts require --allow-slidar and the exact Slidar HTTPS host.')
    report={'base':base,'real_model':True,'checks':[],'conversations':[],'status':'running'}
    start=time.time()

    def check(name, condition=True):
        if not condition:raise AssertionError(name)
        report['checks'].append(name)
        print('PASS:',name,flush=True)

    curator,student,outsider=Client(base),Client(base),Client(base)
    suffix=secrets.token_hex(6)
    password=secrets.token_urlsafe(24)
    email='student-'+suffix+'@qadam.example'

    def chat(text):
        clock=time.time()
        result=student.call('chat','POST',{'text':text,'language':'ru'})
        check('Real LLM response: '+str(result.get('model')),bool(result.get('model')) and 'TopicNet' not in result['model'])
        report['conversations'].append({'student':text,'reply':result['reply'],'seconds':round(time.time()-clock,2)})
        print('AI:',result['reply'],flush=True)
        return result

    def rejected(name,client,path,method='POST',data=None):
        try:client.call(path,method,data)
        except RuntimeError:check(name);return
        raise AssertionError(name)

    try:
        cfg=student.call('state')['ai']
        check('AI configuration present',cfg['configured'])
        check('Configured language-model provider',cfg['provider'] in ('local','gemini'))
        if cfg['cloud']:
            student.call('settings','POST',{'ai_cloud_consent':True})
            check('Cloud consent saved for synthetic test data')
        curator.call('auth/register','POST',{'name':'Тестовый куратор','email':'curator-'+suffix+'@qadam.example','password':password,'role':'curator','university':'Тестовый университет','group':'Тестовая группа'})
        student.call('auth/register','POST',{'name':'Артём — вымышленный студент','email':email,'password':password,'role':'student'})
        check('Student and curator accounts created')
        code=curator.call('curator')['group']['invite_code']
        student.call('membership','POST',{'code':code,'consent':True,'share_checkins':False})
        check('Student joined curator group')
        student.call('checkins','POST',{'mood':2,'stress':4,'note':'PRIVATE_NOTE_'+suffix})
        check('Daily check-in saved',len(student.call('state')['checkins'])==1)
        curator_view=json.dumps(curator.call('curator'),ensure_ascii=False)
        check('Private note not visible to curator','PRIVATE_NOTE_'+suffix not in curator_view)
        first=chat('Меня зовут Артём. Я первокурсник, боюсь выступать на семинаре по истории. Кажется, надо мной будут смеяться. Пока просто поговори со мной, без задач и планов.')
        check('Conversation does not mutate the plan',not first['actions'])
        memory=chat('Как меня зовут и какого семинара я боюсь? Ответь коротко.')
        check('Conversation remembers name and situation',any(x in memory['reply'].lower() for x in ['артём','артем']) and 'истори' in memory['reply'].lower())
        before=student.call('state')
        proposal=chat('Добавь в мой план одну задачу: Подготовить два тезиса к семинару по истории. Предложи действие add_task с этим названием.')
        actions=[a for a in proposal['actions'] if a['kind']=='add_task']
        check('AI proposes a validated task',len(actions)==1)
        check('Task not executed before confirmation',len(student.call('state')['tasks'])==len(before['tasks']))
        action=actions[0]['id']
        student.call('ai/actions/'+action+'/confirm','POST')
        student.call('ai/actions/'+action+'/confirm','POST')
        tasks=student.call('state')['tasks']
        check('Confirmed task executed once',len(tasks)==len(before['tasks'])+1)
        check('Other browser cannot see the task',all(t['title']!=actions[0]['arguments']['title'] for t in outsider.call('state')['tasks']))
        requests_before=len(curator.call('requests')['requests'])
        proposal=chat('Отправь моему куратору обращение с точным текстом: «Мне нужна консультация по подготовке к семинару по истории». Подготовь действие send_request. Я проверю текст перед отправкой.')
        actions=[a for a in proposal['actions'] if a['kind']=='send_request']
        check('AI prepares curator request',len(actions)==1)
        check('No message sent before confirmation',len(curator.call('requests')['requests'])==requests_before)
        student.call('ai/actions/'+actions[0]['id']+'/confirm','POST')
        request=curator.call('requests')['requests'][0]
        curator.call(f"requests/{request['id']}/reply",'POST',{'text':'Обсудим подготовку на консультации. Это тестовый ответ куратора.'})
        curator.call(f"requests/{request['id']}",'PATCH',{'status':'in_progress'})
        visible=student.call('requests')['requests'][0]
        check('Student receives curator reply and status',bool(visible['replies']) and visible['status']=='in_progress')
        if extended:
            labels={'name':'Демо-группа "AI Sana"','university':'Демонстрационный вуз & проект'}
            curator.call('curator/group','POST',labels)
            group=curator.call('curator')['group']
            check('Group names survive save without HTML wrappers',all(group[k]==v for k,v in labels.items()))
            student.call('membership','PATCH',{'share_checkins':True})
            shared=curator.call('curator')['students'][0]
            check('Sharing exposes only the latest mood and stress',shared['checkin']['mood']==2 and 'note' not in shared['checkin'])
            student.call('membership','PATCH',{'share_checkins':False})
            check('Withdrawing consent hides check-in','checkin' not in curator.call('curator')['students'][0])
            curator.call('curator/resources','POST',{'title':'Демонстрационная консультация','body':'Это вымышленный материал для теста. Консультация по адаптации проходит в кабинете Б-214. Реальные приёмы здесь не назначаются.'})
            knowledge=chat('По материалам моей группы: в каком кабинете проходит демонстрационная консультация по адаптации? Ответь коротко, не создавай действий.')
            check('AI uses the current group material','214' in knowledge['reply'])
            curator.call('curator/invite','POST')
            new_code=curator.call('curator')['group']['invite_code']
            check('Rotating the invite keeps existing membership',new_code!=code and student.call('state')['membership']['id']==group['id'])
            outsider.call('auth/register','POST',{'name':'Катя — вымышленный второй студент','email':'outsider-'+suffix+'@qadam.example','password':password,'role':'student'})
            rejected('Old invite code is rejected',outsider,'membership',data={'code':code,'consent':True})
            outsider.call('membership','POST',{'code':new_code,'consent':True})
            check('New code admits a second student',len(curator.call('curator')['students'])==2)
            check('A classmate cannot read another request',outsider.call('requests')['requests']==[])
            check('A classmate cannot read another chat',outsider.call('state')['messages']==[])
            rejected('Student cannot enter the curator API',outsider,'curator','GET')
            rejected('Student cannot change request status',student,'requests/'+str(request['id']),'PATCH',{'status':'resolved'})
            rejected('Another student cannot reply to the request',outsider,'requests/'+str(request['id'])+'/reply',data={'text':'Не должен отправиться'})
            rejected('Another student cannot confirm the AI action',outsider,'ai/actions/'+action+'/confirm')
            outsider.call('settings','POST',{'ai_cloud_consent':True})
            second=outsider.call('chat','POST',{'text':'Меня зовут Катя. Это вымышленный тест. Как меня зовут? Ответь только именем.','language':'ru'})
            check('Second student has separate AI context','кат' in second['reply'].lower() and 'арт' not in second['reply'].lower())
            student.call('settings','POST',{'language':'kk'})
            kazakh=student.call('chat','POST',{'text':'Бұл ойдан шығарылған тест. Университетте жаңа достар табу үшін бір қысқа кеңес бер. Ешқандай тапсырма құрма.','language':'kk'})
            check('Kazakh AI reply received',bool(kazakh.get('model')) and len(kazakh['reply'])>15 and not kazakh['actions'])
            student.call('settings','POST',{'language':'en'})
            english=student.call('chat','POST',{'text':'Fictional test: give one short suggestion for planning a study week. No actions. Reply in English.','language':'en'})
            check('English AI reply received',bool(english.get('model')) and len(english['reply'])>15 and not english['actions'])
            report['language_examples']={'kk':kazakh['reply'],'en':english['reply'],'second_student':second['reply']}
            student.call('settings','POST',{'language':'ru','ai_cloud_consent':False})
            rejected('Cloud chat stops after consent is withdrawn',student,'chat',data={'text':'Не отправлять провайдеру','language':'ru'})
            student.call('settings','POST',{'ai_cloud_consent':True})
            outsider.call('membership','DELETE')
            check('Leaving the group removes its current access',outsider.call('state')['membership'] is None and len(curator.call('curator')['students'])==1)
        student.call('auth/logout','POST')
        restored=Client(base)
        restored.call('auth/login','POST',{'email':email,'password':password})
        check('Account and history survive a new browser login',len(restored.call('state')['messages'])>=8)
        check('Tasks persist in SQL',any(t['title']==tasks[-1]['title'] for t in restored.call('state')['tasks']))
        report['status']='passed'
    except Exception as error:
        report['status']='failed';report['failure']=str(error)
        raise
    finally:
        report['elapsed_seconds']=round(time.time()-start,2)
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Report:',report_path,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--base',default='http://127.0.0.1:5000')
    parser.add_argument('--report',type=Path,default=Path('tmp/mvp-verification.json'))
    parser.add_argument('--allow-slidar',action='store_true',help='Explicitly permit synthetic accounts on the published Slidar site')
    parser.add_argument('--extended',action='store_true',help='Also test group materials, invite rotation, consent, roles and three AI languages.')
    args=parser.parse_args()
    verify(args.base.rstrip('/'),args.report,allow_slidar=args.allow_slidar,extended=args.extended)
