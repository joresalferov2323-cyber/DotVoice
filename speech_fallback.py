"""Local exact-text fallback; no recordings or transcripts are saved."""
import json,re,math
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
from vosk import Model,KaldiRecognizer,SetLogLevel
from paths import MODEL_ROOT
def normalize(text):return ' '.join(re.findall(r"[^\W\d_]+",text.casefold(),re.UNICODE))
class TextFallback:
    def __init__(self,phrase):
        SetLogLevel(-1);self.model=Model(str(MODEL_ROOT/'vosk-model-small-ru-0.22'))
        self.allowed={normalize(phrase)};self.last_debug={}
        known=self.allowed
        self.grammar=sorted(known|{'не '+x for x in known}|{x+' потом' for x in known}|{x+' завтра' for x in known}|{'[unk]','позвонить'}|{'не звонить '+x.split()[-1] for x in known if x.startswith('позвонить ')})
    def decode(self,pcm,grammar=None):
        args=[self.model,16000]
        if grammar is not None:args.append(json.dumps(grammar,ensure_ascii=False))
        r=KaldiRecognizer(*args);r.SetWords(True);results=[]
        for i in range(0,len(pcm),8000):
            if r.AcceptWaveform(pcm[i:i+8000]):
                v=json.loads(r.Result())
                if v.get('text'):results.append(v)
        v=json.loads(r.FinalResult())
        if v.get('text'):results.append(v)
        return results
    def allowed_result(self,rs,confidence):
        if len(rs)!=1:return False
        r=rs[0];words=r.get('result',[])
        phrase=normalize(r.get('text',''))
        return phrase in self.allowed and len(words)==len(phrase.split()) and all(float(w.get('conf',0))>=confidence for w in words)
    def match(self,pcm,rate):
        self.last_debug={'attempts':[]};x=np.asarray(pcm,dtype=np.float32)
        if not len(x) or len(x)/rate>6:return False
        if rate!=16000:
            g=math.gcd(rate,16000);x=resample_poly(x,16000//g,rate//g)
        peak=float(np.max(np.abs(x)))
        if peak<80:return False
        gain=min(4.,16000/max(peak,1))
        # Try normalized and raw only, requiring both a free decoding and grammar confirmation.
        for amp in dict.fromkeys((max(1.,gain),1.)):
            b=np.clip(x*amp,-32767,32767).astype('<i2').tobytes()
            free=self.decode(b)
            free_ok=self.allowed_result(free,.50)
            grammar_ok=self.allowed_result(self.decode(b,self.grammar),.58) if free_ok else False
            self.last_debug['attempts'].append({'gain':round(amp,2),'free_exact':free_ok,'grammar_exact':grammar_ok,'segments':len(free),'word_count':sum(len(v.get('result',[])) for v in free),'peak':round(peak)})
            if free_ok and grammar_ok:return True
        return False
