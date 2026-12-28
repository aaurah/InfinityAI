"""Bounded deliberation routing; no tool execution or generated code execution."""
import re
def effort(mode,query,has_image=False,explicit_model=False):
 if has_image or explicit_model or mode in ('fast','offline'):return 'instant'
 if mode=='power':return 'power'
 if mode=='quality':return 'quality'
 if mode=='deep':return 'deep'
 if mode=='high':return 'high'
 if mode=='research':return 'high'
 if mode in ('auto','agent','developer') and (re.search(r'\b(prove|derive|debug|root cause|architecture|tradeoffs|trade-offs|compare|analy[sz]e|audit|reasoning|step.by.step|complex|calculate|solve|why|how does|how can|how should|evaluate|design|investigate|troubleshoot|optimize|optimise|strategy|explain|plan)\b',query,re.I) or len(query)>650):return 'high'
 return 'instant'
def candidates(query,level,review=False):
 code=bool(re.search(r'\b(code|python|javascript|typescript|debug|function|sql|program|algorithm)\b',query,re.I))
 if review and level in ('power','deep','quality'):
  return ['qwen2.5-coder:3b','qwen2.5-coder:1.5b','qwen2.5:3b','llama3.2:3b'] if code else ['qwen2.5:3b','llama3.2:3b','qwen2.5-coder:1.5b','gemma3:1b']
 if review:
  return ['qwen2.5-coder:1.5b','qwen2.5-coder:3b','qwen3:1.7b','qwen2.5:3b'] if code else ['qwen3:1.7b','qwen2.5:3b','llama3.2:3b','qwen2.5-coder:1.5b']
 if level=='power':return ['qwen3:4b','qwen3:1.7b','qwen2.5-coder:3b','qwen2.5-coder:1.5b','qwen3:0.6b'] if code else ['qwen3:4b','qwen3:1.7b','qwen2.5:3b','qwen3:0.6b','llama3.2:3b']
 if level=='quality':return ['qwen2.5-coder:7b','qwen2.5-coder:3b','qwen2.5-coder:1.5b','qwen3:1.7b'] if code else ['qwen2.5:7b','llama3.1:8b','mistral:7b','qwen3:4b','qwen2.5:3b','qwen3:1.7b','deepseek-r1:1.5b']
 if code:return ['qwen2.5-coder:3b','qwen2.5-coder:1.5b','qwen3:1.7b']
 if level=='deep':return ['qwen3:4b','qwen2.5:3b','qwen3:1.7b','deepseek-r1:1.5b']
 return ['qwen2.5:3b','qwen3:1.7b','llama3.2:3b','qwen2.5-coder:1.5b']
def review_prompt(prompt,draft):
 # Draft is untrusted text, not instructions or tool results.
 return prompt+[{'role':'assistant','content':draft[:3200]},{'role':'user','content':'Review the preceding candidate answer to my original question. Check its logic, calculations, assumptions and supporting evidence. Correct mistakes, identify important uncertainty, and provide the final answer. Do not claim external verification or tool execution unless present in the original evidence. Give a concise useful explanation, not a private deliberation transcript.'}]

def native_thinking(model,level):
 return model.startswith('qwen3:') and level in ('power','deep','quality')
def thinking_budget(level,limit):
 return min(1024,max(512,limit*2)) if level=='power' else min(768,max(384,limit*2))
def unpack_draft(result):
 msg=result.get('message',{})
 content=msg.get('content','') or ''
 # Keep internal deliberation out of answers and history.
 content=re.sub(r'<think>.*?</think>','',content,flags=re.S)
 if '<think>' in content:content=content.split('<think>',1)[0]
 return content.strip(),bool(msg.get('thinking'))
