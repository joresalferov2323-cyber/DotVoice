"""Local phrase enrollment, spectral templates + constrained DTW. No mic/network.
Not speaker authentication; caller controls user-triggered recording and action.
Requires Python 3.10+, NumPy and SciPy. WAV PCM16 or mono ndarray supplied in memory.
"""
from __future__ import annotations
import json, math, os, tempfile, wave
from dataclasses import dataclass, asdict
from pathlib import Path
import numpy as np
from scipy.fft import dct
from scipy.signal import resample_poly
from scipy.spatial.distance import cdist

VERSION=1
TARGET_SR=16000
class Rejected(ValueError): pass
@dataclass(frozen=True)
class Settings:
    min_seconds: float=.40
    max_seconds: float=4.0
    max_recording_seconds: float=8.0
    min_rms_dbfs: float=-45.0
    max_clipped_fraction: float=.01
    duration_ratio_min: float=.72
    duration_ratio_max: float=1.38
    dtw_band_fraction: float=.27
    step_penalty: float=.16
    min_separation_ratio: float=1.08
    min_margin: float=.035
    min_positive_count: int=3
    max_positive_count: int=5
    min_negative_count: int=3
    def __post_init__(self):
        if not (0.25<=self.min_seconds<self.max_seconds<=6 and self.max_seconds<=self.max_recording_seconds<=12): raise ValueError('invalid duration settings')
        if not (.4<=self.duration_ratio_min<1<self.duration_ratio_max<=1.8): raise ValueError('invalid duration gate')
        if not (.1<=self.dtw_band_fraction<=.45 and 0<=self.step_penalty<=1):raise ValueError('invalid dtw settings')
        if not (3<=self.min_positive_count<=self.max_positive_count<=5 and 3<=self.min_negative_count<=15):raise ValueError('invalid required counts')
@dataclass
class Feature:
    values: np.ndarray
    seconds: float
    signal_rms_dbfs: float


def read_wav(path):
    with wave.open(str(path),'rb') as f:
        if f.getnchannels()!=1 or f.getsampwidth()!=2 or f.getcomptype()!='NONE':raise Rejected('WAV must be mono PCM16')
        sr=f.getframerate()
        if sr<8000 or sr>96000 or f.getnframes()>12*sr:raise Rejected('unsupported rate or recording too long')
        x=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float32)/32768
    return x,sr


def _input(audio):
    if isinstance(audio,(str,os.PathLike)):return read_wav(audio)
    x,sr=audio;x=np.asarray(x)
    if x.ndim!=1:raise Rejected('mono audio required')
    if x.dtype==np.int16:x=x.astype(np.float32)/32768
    elif np.issubdtype(x.dtype,np.floating):x=x.astype(np.float32)
    else:raise Rejected('PCM16 or normalized float audio required')
    return x,int(sr)


def feature(audio, cfg=Settings()):
    x,sr=_input(audio)
    if not (8000<=sr<=96000) or len(x)==0 or len(x)>cfg.max_recording_seconds*sr:raise Rejected('invalid duration or sample rate')
    if not np.all(np.isfinite(x)) or np.max(np.abs(x))>1.01:raise Rejected('invalid audio samples')
    if np.mean(np.abs(x)>=.995)>cfg.max_clipped_fraction:raise Rejected('clipped recording')
    if sr!=TARGET_SR:
        g=math.gcd(sr,TARGET_SR);x=resample_poly(x,TARGET_SR//g,sr//g).astype(np.float32)
    x=x-np.mean(x)
    # 25 ms windows with 10 ms hop. Conservative low level/no-speech gate.
    win,hop=400,160
    if len(x)<win:raise Rejected('too short')
    frames=np.lib.stride_tricks.sliding_window_view(x,win)[::hop]
    energy=np.sqrt(np.mean(frames**2,axis=1)+1e-12); db=20*np.log10(energy)
    peak=float(np.percentile(db,95)); floor=float(np.percentile(db,10));
    if peak-floor<8:raise Rejected('insufficient speech/noise contrast; leave short silence before and after the phrase')
    gate=max(cfg.min_rms_dbfs,peak-28,floor+8)
    active=np.flatnonzero(db>=gate)
    if len(active)<20:raise Rejected('silence or insufficient speech')
    # Reject isolated spikes and long continuous background; include small context.
    if peak<cfg.min_rms_dbfs:raise Rejected('signal too quiet')
    first=max(0,int(active[0])-2);last=min(len(frames),int(active[-1])+3)
    duration=((last-first-1)*hop+win)/TARGET_SR
    if not cfg.min_seconds<=duration<=cfg.max_seconds:raise Rejected('speech duration outside bounds')
    if len(active)/(last-first)<.22:raise Rejected('mostly silence')
    frame=frames[first:last].copy()
    # Static spectral envelope + first difference + relative frame energy, all local.
    # Pre-emphasis reduces microphone/system coloration without requiring a model.
    frame[:,1:]-=.97*frame[:,:-1].copy();frame[:,0]*=.03
    spec=np.abs(np.fft.rfft(frame*np.hanning(win),n=512,axis=1))**2
    hz=np.arange(spec.shape[1])*TARGET_SR/512
    mel=lambda h:2595*np.log10(1+h/700)
    inv=lambda m:700*(10**(m/2595)-1)
    edges=inv(np.linspace(mel(80),mel(7600),28));bank=[]
    for a,b,c in zip(edges[:-2],edges[1:-1],edges[2:]):bank.append(np.maximum(0,np.minimum((hz-a)/(b-a),(c-hz)/(c-b))))
    logmel=np.log(spec@np.asarray(bank).T+1e-8)
    cep=dct(logmel,type=2,norm='ortho',axis=1)[:,1:14]
    # CMVN with a floor avoids unstable nearly-constant coefficients.
    cep=(cep-np.mean(cep,axis=0))/np.maximum(np.std(cep,axis=0),.7)
    delta=np.gradient(cep,axis=0)
    rel_energy=(db[first:last]-peak)/20
    vals=np.column_stack([cep,.55*delta,.7*np.clip(rel_energy,-2.5,0.5)]).astype(np.float32)
    if not np.isfinite(vals).all():raise Rejected('invalid extracted features')
    return Feature(vals,float(duration),float(peak))


def distance(a:Feature,b:Feature,cfg=Settings(),gate=True):
    ratio=a.seconds/b.seconds
    if gate and not cfg.duration_ratio_min<=ratio<=cfg.duration_ratio_max:return float('inf')
    n,m=len(a.values),len(b.values); cost=cdist(a.values,b.values,'sqeuclidean')/a.values.shape[1]
    D=np.full((n+1,m+1),np.inf,dtype=np.float64);L=np.zeros((n+1,m+1),np.int32);D[0,0]=0
    band=max(.10,cfg.dtw_band_fraction)
    for i in range(1,n+1):
        low=max(1,int((i/n-band)*m)); high=min(m,int((i/n+band)*m)+1)
        for j in range(low,high+1):
            v0=D[i-1,j-1];v1=D[i-1,j]+cfg.step_penalty;v2=D[i,j-1]+cfg.step_penalty
            if v0<=v1 and v0<=v2:prior=(i-1,j-1); v=v0
            elif v1<=v2:prior=(i-1,j);v=v1
            else:prior=(i,j-1);v=v2
            D[i,j]=v+cost[i-1,j-1];L[i,j]=L[prior]+1
    if not np.isfinite(D[-1,-1]):return float('inf')
    # Slight penalty for different total spoken lengths, in addition to hard gate.
    return float(D[-1,-1]/max(1,L[-1,-1])+.18*abs(math.log(ratio)))


def score(candidate,templates,cfg):
    distances=sorted(distance(candidate,t,cfg) for t in templates)
    # Need agreement with at least two templates; no nearest-only accidental trigger.
    return float(np.mean(distances[:2])) if len(distances)>=2 and np.isfinite(distances[1]) else float('inf')

class WakeProfile:
    def __init__(self,phrase,templates,cfg,threshold,diagnostics,armed=False):
        self.phrase=str(phrase);self.templates=templates;self.config=cfg;self.threshold=threshold;self.diagnostics=diagnostics;self.armed=bool(armed)
    @classmethod
    def calibrate(cls,phrase,positives,negatives,config=None):
        cfg=config or Settings();pos=list(positives);neg=list(negatives)
        if not cfg.min_positive_count<=len(pos)<=cfg.max_positive_count:raise ValueError('Record 3–5 actual positive examples')
        if not cfg.min_negative_count<=len(neg)<=20:raise ValueError('Record at least 3 negative examples, including similar phrases and ordinary speech')
        if not str(phrase).strip() or len(str(phrase))>200:raise ValueError('invalid phrase label')
        features=[]
        for i,rec in enumerate(pos):
            try:features.append(feature(rec,cfg))
            except Rejected as ex:raise Rejected(f'positive {i+1}: {ex}') from ex
        loo=[score(f,[g for j,g in enumerate(features) if i!=j],cfg) for i,f in enumerate(features)]
        neg_scores=[];n_reject=[]
        for i,rec in enumerate(neg):
            try:neg_scores.append(score(feature(rec,cfg),features,cfg));n_reject.append(None)
            except Rejected as ex:neg_scores.append(float('inf'));n_reject.append(str(ex))
        finite_neg=[x for x in neg_scores if math.isfinite(x)]
        hi=max(loo);low=min(finite_neg) if finite_neg else float('inf')
        # Do not arm when negatives all hit only cheap gates; at least one near-length negative must be compared acoustically.
        pos_safe=hi+max(cfg.min_margin,.10*hi)
        separation_ok=bool(math.isfinite(hi) and finite_neg and low>=max(pos_safe+.02,hi*cfg.min_separation_ratio))
        # Keep threshold near positives, rather than maximizing ability on the same negative set.
        threshold=float(min(pos_safe,(hi+low)/2)) if separation_ok else None
        conv=lambda v:float(v) if math.isfinite(v) else None
        d={'schema':VERSION,'loo_positive_scores':[conv(v) for v in loo],'negative_scores':[conv(v) for v in neg_scores],'negative_gate_reasons':n_reject,'positive_max':conv(hi),'negative_min':conv(low),'threshold':threshold,'training_only':True,'reason':'calibrated; independent live/noise validation needed' if separation_ok else 'not armed: inconsistent enrollment or insufficient separation; re-record varied positives and confusable negatives'}
        return cls(phrase,features,cfg,threshold,d,separation_ok)
    def match(self,audio):
        if not self.armed or self.threshold is None:return {'accepted':False,'reason':'profile not armed','score':None,'threshold':self.threshold}
        try:cand=feature(audio,self.config)
        except Rejected as ex:return {'accepted':False,'reason':str(ex),'score':None,'threshold':self.threshold}
        s=score(cand,self.templates,self.config)
        return {'accepted':bool(np.isfinite(s) and s<=self.threshold),'reason':'score within calibrated threshold' if np.isfinite(s) and s<=self.threshold else 'acoustic/duration mismatch','score':float(s) if np.isfinite(s) else None,'threshold':self.threshold,'speech_seconds':cand.seconds}
    def test_independent(self,positive_audio,negative_audio):
        """Independent recordings, NOT used in calibrate. Caller must keep actions disabled unless passed.
        This is a local functional check, not security authentication or real-world FAR proof.
        """
        p=[self.match(x) for x in positive_audio];n=[self.match(x) for x in negative_audio]
        passed=bool(self.armed and len(p)>=1 and len(n)>=3 and all(x['accepted'] for x in p) and not any(x['accepted'] for x in n))
        return {'passed':passed,'positive':p,'negative':n,'minimum_positive':1,'minimum_negative':3}
    def save(self,path):
        # Features only. No raw PCM retained, no network. Use a user-chosen private local profile path.
        p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
        data={'schema':VERSION,'phrase':self.phrase,'config':asdict(self.config),'threshold':self.threshold,'diagnostics':self.diagnostics,'armed':self.armed,'seconds':[t.seconds for t in self.templates],'rms':[t.signal_rms_dbfs for t in self.templates]}
        fd,tmp=tempfile.mkstemp(prefix='.wake-',suffix='.npz',dir=p.parent);os.close(fd)
        try:
            with open(tmp,'wb') as f:np.savez_compressed(f,metadata=np.array(json.dumps(data,ensure_ascii=False,allow_nan=False)),**{f't{i}':t.values for i,t in enumerate(self.templates)})
            os.replace(tmp,p)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    @classmethod
    def load(cls,path):
        p=Path(path)
        if p.stat().st_size>5_000_000:raise ValueError('profile exceeds size limit')
        with np.load(p,allow_pickle=False) as z:
            d=json.loads(str(z['metadata'].item()));cfg=Settings(**d['config'])
            if d['schema']!=VERSION or not cfg.min_positive_count<=len(d['seconds'])<=cfg.max_positive_count:raise ValueError('profile schema/count mismatch')
            feats=[]
            for i,sec in enumerate(d['seconds']):
                x=z[f't{i}'].astype(np.float32);rms=float(d['rms'][i]);sec=float(sec)
                if x.ndim!=2 or x.shape[1]!=27 or not 20<=len(x)<=700 or not np.isfinite(x).all() or not cfg.min_seconds<=sec<=cfg.max_seconds or not math.isfinite(rms):raise ValueError('invalid saved template')
                feats.append(Feature(x,sec,rms))
            threshold=d['threshold'];armed=bool(d['armed']) and isinstance(threshold,(float,int)) and math.isfinite(threshold) and 0<threshold<10
            return cls(d['phrase'],feats,cfg,threshold if armed else None,d['diagnostics'],armed)
    @staticmethod
    def reset(path):
        try:Path(path).unlink();return True
        except FileNotFoundError:return False
