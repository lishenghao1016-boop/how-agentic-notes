"""Serve both baseline and adapter from one frozen model; loopback only."""
import argparse
import contextlib
import os
import secrets
import threading
import time
from fastapi import FastAPI,HTTPException,Request
from pydantic import BaseModel,Field
from model import LocalModel


class Completion(BaseModel):
    model:str
    messages:list[dict]
    max_tokens:int=Field(default=650,ge=1,le=1400)
    temperature:float=0


def create_service(model_path,adapter_path,token):
    if not token:raise ValueError('Set FEYA_WRITER_TOKEN before starting the local service')
    lm=LocalModel(model_path,adapter_path);lock=threading.Lock()
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    @app.get('/health')
    def health():return {'ready':True,'models':['feya-base','feya-trained']}
    @app.post('/v1/chat/completions')
    def generate(body:Completion,request:Request):
        if not secrets.compare_digest(request.headers.get('authorization',''),f'Bearer {token}'):
            raise HTTPException(401,'Invalid local service token')
        if body.model not in ('feya-base','feya-trained'):raise HTTPException(400,'Unknown model')
        if len(str(body.messages))>24000:raise HTTPException(400,'Input too long')
        if not lock.acquire(False):raise HTTPException(409,'Local writer is busy')
        try:
            ctx=lm.model.disable_adapter() if body.model=='feya-base' else contextlib.nullcontext()
            with ctx:r=lm.generate([body.messages],max_new_tokens=body.max_tokens)[0]
            return {'model':body.model,'choices':[{'index':0,'message':{'role':'assistant','content':r['text']},
                'finish_reason':'stop' if r['finished'] else 'length'}],
                'usage':{'prompt_tokens':r['input_tokens'],'completion_tokens':r['output_tokens'],
                         'total_tokens':r['input_tokens']+r['output_tokens']}}
        finally:lock.release()
    return app


if __name__=='__main__':
    import uvicorn
    p=argparse.ArgumentParser();p.add_argument('--model',required=True);p.add_argument('--adapter',required=True)
    p.add_argument('--port',type=int,default=18791);a=p.parse_args()
    uvicorn.run(create_service(a.model,a.adapter,os.environ.get('FEYA_WRITER_TOKEN','')),
                host='127.0.0.1',port=a.port,access_log=False)
