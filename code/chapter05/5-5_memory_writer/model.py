"""Load a frozen causal LM, optionally with the trained LoRA adapter."""
import time
import torch
from transformers import AutoModelForCausalLM,AutoTokenizer


class LocalModel:
    def __init__(self,path,adapter=None):
        self.tokenizer=AutoTokenizer.from_pretrained(path,padding_side='left')
        self.tokenizer.pad_token=self.tokenizer.eos_token
        self.model=AutoModelForCausalLM.from_pretrained(path,torch_dtype=torch.bfloat16,
                                                      attn_implementation='sdpa').to('cuda')
        if adapter:
            from peft import PeftModel
            self.model=PeftModel.from_pretrained(self.model,adapter)
        self.model.eval()

    def generate(self,requests,max_new_tokens=650):
        prompts=[self.tokenizer.apply_chat_template(m,tokenize=False,add_generation_prompt=True) for m in requests]
        batch=self.tokenizer(prompts,return_tensors='pt',padding=True).to('cuda')
        if batch.input_ids.shape[1]>4096:raise ValueError('Input exceeds the explicit 4096 token limit')
        start=time.perf_counter()
        with torch.inference_mode():
            result=self.model.generate(**batch,do_sample=False,max_new_tokens=max_new_tokens,
                                       pad_token_id=self.tokenizer.pad_token_id)
        elapsed=time.perf_counter()-start
        output=[]
        for i,ids in enumerate(result[:,batch.input_ids.shape[1]:]):
            tokens=ids.tolist();eos=self.tokenizer.eos_token_id
            ended=eos in tokens
            length=tokens.index(eos)+1 if ended else len(tokens)
            output.append({'text':self.tokenizer.decode(ids,skip_special_tokens=True),
                'input_tokens':int(batch.attention_mask[i].sum()),'output_tokens':length,
                'finished':ended,'batch_seconds':elapsed,'batch_size':len(requests)})
        return output
