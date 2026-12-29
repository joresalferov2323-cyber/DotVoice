from collections import deque
import numpy as np

class AdaptiveGate:
    # Estimate the noise floor from all recent blocks, including ongoing
    # candidates. Otherwise a changing background can prevent end-of-speech.
    def __init__(self):
        self.history=deque(maxlen=30)
        self.floor=-65.0
    def update(self,db):
        self.history.append(float(db))
        estimate=float(np.percentile(self.history,20))
        # Rise gradually; unexpected persistent background should settle.
        self.floor=min(self.floor+1.5,estimate) if estimate>self.floor else max(self.floor-4,estimate)
        gate=max(-68.0,min(-28.0,self.floor+7.0))
        return db>gate
