"""Local Russian Zipformer recognizer. No audio or transcripts retained."""
from pathlib import Path
import math,re,time
import numpy as np
from scipy.signal import resample_poly

def normalize(text):
    return ' '.join(re.findall(r"[^\W\d_]+",str(text).casefold(),re.UNICODE))



def distance(a,b):
    if a==b:return 0
    prev=list(range(len(b)+1)); prevprev=None
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):
            v=min(row[-1]+1,prev[j]+1,prev[j-1]+(x!=y))
            if i>1 and j>1 and x==b[j-2] and a[i-2]==y:
                v=min(v,prevprev[j-2]+1)
            row.append(v)
        prevprev,prev=prev,row
    return prev[-1]

def near_metrics(text,allowed):
    words=normalize(text).split()
    best=None
    for phrase in allowed:
        key=phrase.split()
        if not key:continue
        for i in range(len(words)):
            parts=words[i:i+len(key)]
            ds=[min(9,distance(x,y)) for x,y in zip(parts,key)]+[9]*(len(key)-len(parts))
            score=sum(ds)
            if best is None or score<best[0]:best=(score,ds)
    return [] if best is None else best[1]

def contains_command(text,allowed,whole=False):
    words=normalize(text).split()
    before={'\u043d\u0435','\u043d\u0435\u043b\u044c\u0437\u044f','\u043d\u0435\u043d\u0443\u0436\u043d\u043e','\u043e\u0442\u043c\u0435\u043d\u0430','not','no','never','cancel'}
    after={'\u043f\u043e\u0442\u043e\u043c','\u043f\u043e\u0437\u0436\u0435','\u043d\u0435','\u0437\u0430\u0432\u0442\u0440\u0430','\u043d\u0435\u043d\u0430\u0434\u043e','later','tomorrow','not','cancel'}
    for phrase in allowed:
        key=phrase.split()
        if not key:continue
        joined=''.join(key)
        for i in ([0] if whole else range(len(words))):
            if any(w in before for w in words[max(0,i-3):i]):continue
            candidate=''
            for j in range(i,min(len(words),i+len(key)*3+1)):
                candidate+=words[j]
                if not joined.startswith(candidate):break
                if candidate==joined:
                    if (not whole or j==len(words)-1) and not any(w in after for w in words[j+1:j+3]):return True
                    break
            # A long phrase can tolerate two small errors, one per long word.
            # Short words stay exact; word count and sequence must still match.
            budget=2 if len(key)>=2 and len(joined)>=12 else 1
            if len(key)==1 and len(key[0])<8:budget=0
            def walk(k,pos,cost):
                if k==len(key):
                    return (not whole or pos==len(words)) and not any(w in after for w in words[pos:pos+2])
                target=key[k]
                value=''
                for end in range(pos,min(len(words),pos+3)):
                    value+=words[end]
                    if len(value)>len(target)+1:break
                    if abs(len(value)-len(target))>1:continue
                    d=distance(value,target)
                    if d>(1 if len(target)>=5 else 0) or cost+d>budget:continue
                    if walk(k+1,end+1,cost+d):return True
                return False
            if walk(0,i,0):return True
    return False

class ZipformerText:
    supports_continuous=True
    def __init__(self,phrase,model_dir=None):
        import sherpa_onnx
        root=Path(model_dir) if model_dir else Path(__file__).resolve().parent/'zipformer_model'
        self.allowed={normalize(phrase)}
        self.recognizer=sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(root/'encoder.int8.onnx'),decoder=str(root/'decoder.onnx'),joiner=str(root/'joiner.int8.onnx'),tokens=str(root/'tokens.txt'),num_threads=1,decoding_method='greedy_search')
        self.beam_recognizer=sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(root/'encoder.int8.onnx'),decoder=str(root/'decoder.onnx'),joiner=str(root/'joiner.int8.onnx'),tokens=str(root/'tokens.txt'),num_threads=1,decoding_method='modified_beam_search',max_active_paths=4)
        self.last_debug={}
    def match(self,pcm,rate,continuous=False,denoise=True,beam=False):
        self.last_debug={'engine':'zipformer','search':'beam' if beam else 'greedy','attempts':[],'window_seconds':round(len(pcm)/rate,2)}; x=np.asarray(pcm,dtype=np.float32)
        if not len(x) or len(x)/rate>8:return False
        if continuous and denoise:
            # Remove low stationary background between speech sounds without
            # requiring the listener to observe silence as an endpoint.
            step=max(1,rate//50)
            samples=x.copy()
            n=len(samples)//step
            if n>5:
                frames=samples[:n*step].reshape(n,step)
                rms=np.sqrt(np.mean(frames*frames,axis=1))
                floor=float(np.percentile(rms,20))
                frames[rms<min(500.,max(25.,floor*2.2))]=0
                x=samples
        peak=float(np.max(np.abs(x)))
        if peak<80:return False
        if rate!=16000:
            g=math.gcd(rate,16000);x=resample_poly(x,16000//g,rate//g)
        gain=min(8.,13107/max(peak,1))
        y=np.clip(x*max(1.,gain)/32768,-1,1).astype(np.float32)
        engine=self.beam_recognizer if beam else self.recognizer
        t=time.monotonic();stream=engine.create_stream();stream.accept_waveform(16000,y);engine.decode_stream(stream)
        out=normalize(stream.result.text);ok=contains_command(out,self.allowed,whole=not continuous)
        self.last_debug['attempts'].append({'gain':round(gain,2),'exact':out in self.allowed,'matched':ok,'word_count':len(out.split()),'key_distances':near_metrics(out,self.allowed),'peak':round(peak),'decode_ms':round((time.monotonic()-t)*1000)})
        return ok
