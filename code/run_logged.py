"""Full revised-corpus run. Persist prompts, raw responses, cached calls and city results.
Usage: OPENAI_API_KEY=... python code/run_logged.py --workers 4
Never include credentials in this package or logs.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, logging, os, re, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from data_loader import build_city_bundles
from openai_agents import LLMAgentRunner, digest
from pipeline import flatten_result, write_results
from prompts import SYSTEM_PROMPT
from schemas import CITY_CODING_SCHEMA
ROOT=Path(__file__).resolve().parents[1]
def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)
class LoggedRunner(LLMAgentRunner):
    def __init__(self,archive,**kwargs):
        super().__init__(**kwargs)
        from openai import OpenAI
        base_url = os.environ.get('OPENAI_BASE_URL')
        if not base_url:
            raise RuntimeError('Set OPENAI_BASE_URL to your Responses API endpoint.')
        self.client = OpenAI(base_url=base_url, timeout=240, max_retries=0)
        self.archive=archive
    def code_city(self,bundle):
        self._source_text=bundle.text
        return super().code_city(bundle)
    def _request(self,prompt,city):
        if prompt.startswith('Integrate ALL'):
            prompt += '\nKeep the final response concise: each rationale at most 30 words, at most ONE evidence excerpt per dimension, each excerpt at most 25 words. Keep review reasons and boundary notes at most 30 words each. Preserve all six primary and secondary judgements. Consider ALL reports above; return JSON only.'
        payload={'model':self.model,'input':[{'role':'system','content':SYSTEM_PROMPT},{'role':'user','content':prompt}],
            'text':{'format':{'type':'json_schema','name':'city_doughnut_coding','strict':True,'schema':CITY_CODING_SCHEMA}},
            'temperature':self.temperature,'max_output_tokens':self.max_output_tokens}
        key=digest(payload);folder=self.archive/key; folder.mkdir(parents=True,exist_ok=True)
        cached=folder/'validated.json'
        def grounded(result):
            source=self._source_text
            if 'Policy-text evidence:\n' in prompt:
                source=prompt.split('Policy-text evidence:\n',1)[1].rsplit('\nReturn a structured',1)[0]
            norm=lambda x:' '.join(x.split())
            for value in result.values():
                if isinstance(value,dict):
                    for evidence in value.get('evidence',[]):
                        quote=evidence['quote_or_paraphrase']
                        if norm(quote) not in norm(source):
                            corrected=quote.replace('\xad','-')
                            if norm(corrected) in norm(source):
                                evidence['quote_or_paraphrase']=corrected
                                dump(folder/'typographic_correction.json',{'original':quote,'source_matched':corrected})
                            else:return False
            return True
        if cached.exists():
            result=json.loads(cached.read_text());self.validate_result(result,city)
            if grounded(result):return result
            payload['input'][1]['content'] += '\nPrevious attempt included an excerpt not found verbatim in the source. Recheck every quote character by character. Return only exact contiguous source excerpts, without ellipses, paraphrases, or changed punctuation. Use an empty evidence list when no exact excerpt is available.'
            dump(folder/'repair_request.json',payload)
        dump(folder/'request.json',payload)
        # Failed physical attempts are archived independently; no silent API fallback.
        for attempt in range(1,4):
            stamp=f'{time.time_ns()}';start=time.monotonic()
            dump(folder/(stamp+'_request.json'),payload)
            dump(folder/(stamp+'_started.json'),{'city':city,'attempt':attempt,'started_utc':datetime.now(timezone.utc).isoformat()})
            try:
                from types import SimpleNamespace
                final=None;done=[]
                stream_payload=dict(payload,stream=True)
                with self.client._client.stream('POST',str(self.client.base_url).rstrip('/')+'/responses',
                        json=stream_payload,headers={'Authorization':'Bearer '+self.client.api_key,'Content-Type':'application/json','Accept':'text/event-stream'}) as http:
                    http.raise_for_status()
                    with (folder/(stamp+'_events.jsonl')).open('w',encoding='utf-8') as events:
                        data=[]
                        def consume(lines):
                            nonlocal final
                            raw='\n'.join(lines)
                            if not raw or raw=='[DONE]':return
                            event=json.loads(raw);events.write(json.dumps(event,ensure_ascii=False)+'\n');events.flush()
                            if event.get('type')=='response.output_text.done':done.append(event['text'])
                            if event.get('type') in {'response.completed','response.incomplete','response.failed'}:final=event.get('response')
                        for line in http.iter_lines():
                            if not line:
                                if data:consume(data);data=[]
                            elif line.startswith('data:'):data.append(line[5:].lstrip())
                        if data:consume(data)
                if not final:raise RuntimeError('Missing terminal API response')
                dump(folder/(stamp+'_response.json'),final)
                texts=[c['text'] for item in final.get('output',[]) if item.get('type')=='message' for c in item.get('content',[]) if c.get('type')=='output_text'] or done
                if len(texts)!=1:raise ValueError('Expected exactly one structured output')
                response=SimpleNamespace(status=final.get('status'),output_text=texts[0])
                if response.status!='completed':raise RuntimeError('Incomplete response')
                result=json.loads(response.output_text);self.validate_result(result,city)
                if not grounded(result):
                    payload['input'][1]['content'] += '\nRecheck all evidence: every quote must occur verbatim and contiguously in the source text; omit any evidence that cannot be quoted exactly.'
                    raise ValueError('Unlocatable window evidence')
                dump(cached,result)
                logging.info('API completed %s %.1fs',city,time.monotonic()-start)
                return result
            except Exception as exc:
                # Log exception type only; SDK exception messages may contain credentials.
                dump(folder/(stamp+'_error.json'),{'city':city,'error_type':type(exc).__name__,'elapsed_seconds':time.monotonic()-start})
                payload['input'][1]['content'] += '\nKeep this retry brief: each rationale at most 25 words, one exact evidence excerpt of at most 20 words per dimension, brief review notes. Return all required fields.'
                if attempt==3:raise RuntimeError(f'API failed for {city}: {type(exc).__name__}') from None
                time.sleep(min(2**attempt,8))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workers',type=int,default=4);p.add_argument('--model',default='gpt-6.1-sol');p.add_argument('--output-dir',type=Path,default=ROOT/'outputs');args=p.parse_args()
    if not 1<=args.workers<=8:p.error('workers must be 1..8')
    if not os.getenv('OPENAI_API_KEY'):p.error('Set OPENAI_API_KEY in the environment before running.')
    if not os.getenv('OPENAI_BASE_URL'):p.error('Set OPENAI_BASE_URL to your Responses API endpoint.')
    if os.getenv('OPENAI_MODEL',args.model)!=args.model:p.error('OPENAI_MODEL conflicts with requested model')
    out=args.output_dir;out.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[logging.FileHandler(out/'run.log'),logging.StreamHandler()])
    logging.getLogger('httpx').setLevel(logging.WARNING)
    bundles=build_city_bundles(ROOT/'inputs/document_registry.csv',city_text_dir=ROOT/'inputs/cities')
    lock=threading.Lock();rows={};status={'model':args.model,'expected_cities':len(bundles),'completed':{},'failed':{},'status':'running'}
    dump(out/'run_status.json',status)
    def worker(item):
        index,bundle=item;slug=f'{index:02d}_'+re.sub(r'[^\w-]+','_',bundle.city);path=out/'cities'/slug/'result.json'
        runner=LoggedRunner(out/'requests',model=args.model,max_output_tokens=6000)
        try:
            result=json.loads(path.read_text()) if path.exists() else None
            if result is None or not runner.can_resume(result,bundle):
                dump(path.parent/'input.json',{'city':bundle.city,'documents':bundle.documents,'text':bundle.text})
                result=runner.code_city(bundle);dump(path,result)
            row=flatten_result(result,bundle,index)
            with lock:
                rows[index]=row;status['completed'][bundle.city]=row['T_primary'];dump(out/'run_status.json',status)
                write_results(out/'AI_Predicted_Results.csv',[rows[k] for k in sorted(rows)])
            logging.info('CITY %s complete: %s',bundle.city,row['T_primary'])
        except Exception as exc:
            with lock:
                status['failed'][bundle.city]=str(exc) if isinstance(exc,ValueError) else type(exc).__name__;dump(out/'run_status.json',status)
            logging.error('CITY failed: %s (%s)',bundle.city,type(exc).__name__)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:list(pool.map(worker,enumerate(bundles,1)))
    status['status']='completed' if len(rows)==len(bundles) else 'incomplete';dump(out/'run_status.json',status)
    return 0 if status['status']=='completed' else 1
if __name__=='__main__':raise SystemExit(main())
