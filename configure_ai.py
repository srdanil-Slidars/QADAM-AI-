"""Configure the official Gemini API without exposing the key in shell history."""
import argparse
import getpass
import json
import os
from pathlib import Path
import tempfile
import warnings
from qadam.llm import generate, AIUnavailable, SYSTEM

ROOT=Path(__file__).resolve().parent
DEFAULT_MODEL='gemini-3.1-flash-lite'


def verify(cfg):
    # Synthetic smoke test only: never send student records during setup.
    return generate([{'role':'user','content':'Return exactly this JSON object: {"reply":"Connection OK","actions":[]}'}],cfg)


def diagnose(cfg):
    """Replicate application prompts with synthetic context, without opening its DB."""
    context={'role':'guest','tasks':[{'id':1,'title':'Составить план на учебную неделю','done':0}],
             'latest_self_report':None,'university_materials':[],'requests':[]}
    system=[{'role':'system','content':SYSTEM+'\nОтвечай только на русском языке.'},
            {'role':'system','content':'APP_CONTEXT_DATA: '+json.dumps(context,ensure_ascii=False)}]
    cases=[('simple_connection',[{'role':'user','content':'Return exactly this JSON object: {"reply":"Connection OK","actions":[]}'}]),
           ('application_dialogue',system+[{'role':'user','content':'Это вымышленная проверка. Я первокурсник Артём. Помоги подготовиться к семинару.'}]),
           ('application_task',system+[{'role':'user','content':'Добавь в мой план задачу: Подготовить два тезиса к семинару.'}])]
    print('DIAGNOSTICS: synthetic prompts only; keys, prompts and reply text are not printed.')
    print('Model:',cfg['model'])
    for name,messages in cases:
        try:
            metadata={}
            result=generate(messages,cfg,diagnostics=metadata)
            print(json.dumps({'case':name,'ok':True,'reply_chars':len(result['reply']),
                              'action_count':len(result.get('actions',[])) if isinstance(result.get('actions',[]),list) else None,
                              'metadata':metadata}))
        except AIUnavailable as error:print(json.dumps({'case':name,'ok':False,'code':error.code,'metadata':error.details}))


def main():
    parser=argparse.ArgumentParser(description='Qadam AI: configure Gemini or check the existing connection')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--check',action='store_true')
    mode.add_argument('--diagnose',action='store_true')
    args=parser.parse_args()
    filename=ROOT/'instance'/'ai.json'
    if args.check or args.diagnose:
        if not filename.exists():raise SystemExit('No configuration. Run: python configure_ai.py')
        cfg=json.loads(filename.read_text(encoding='utf-8'))
        key=os.environ.get('GEMINI_API_KEY') or cfg.get('api_key','')
        model=cfg.get('model',DEFAULT_MODEL)
    else:
        print('Official Google Gemini API. The key is hidden and is not sent to GitHub.')
        print('Only a synthetic connection test will be sent to Google.')
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            try:key=getpass.getpass('Gemini API key (input hidden): ').strip()
            except getpass.GetPassWarning:raise SystemExit('Hidden input is unavailable. Run this command in a Bash console.')
        if not key:raise SystemExit('No key entered. Nothing changed.')
        model=input(f'Model [Enter = {DEFAULT_MODEL}]: ').strip() or DEFAULT_MODEL
    cfg={'provider':'gemini','key':key,'model':model,'url':'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'}
    if args.diagnose:
        diagnose(cfg)
        return
    try:verify(cfg)
    except AIUnavailable as error:raise SystemExit('Connection failed; settings were not changed. '+str(error))
    if not args.check:
        filename.parent.mkdir(exist_ok=True)
        handle,name=tempfile.mkstemp(prefix='ai-',suffix='.json',dir=filename.parent)
        try:
            with os.fdopen(handle,'w',encoding='utf-8') as f:json.dump({'provider':'gemini','model':model,'api_key':key},f)
            os.replace(name,filename)
            os.chmod(filename,0o600)
        finally:
            if Path(name).exists():Path(name).unlink()
    print('Connection OK. In PythonAnywhere Web click Reload, then enable cloud consent in the chat.')


if __name__=='__main__':main()
