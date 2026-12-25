"""Local simulated mowing history, separate from live position/visit data."""
from collections import OrderedDict
import json
from pathlib import Path
import time
from tempfile import NamedTemporaryFile

import shapely as geo
from shapely.geometry import LineString

from .map_grid import CELL_MM
from .continuous_route import TRANSIT, sweep, xy


def cut_prefix(trace,until):
    """Only the portion actually played, including a partially finished leg."""
    lines = []
    ages = {}
    cutting = False
    for start,end,x,y,u,v,*_,flags in trace:
        if start>=until:
            break
        if flags & TRANSIT:
            cutting=False
            continue
        t=min(end,until)
        if t<end:
            f=(t-start)/(end-start)
            u,v=xy((x+(u-x)*f,y+(v-y)*f))
        if (x,y)==(u,v):
            continue
        if not cutting:
            lines.append([(x,y)])
        lines[-1].append((u,v))
        # Simulator legs already end at terrain grid crossings.
        ages[(x+u)//(2*CELL_MM),(y+v)//(2*CELL_MM)]=t
        cutting=True
    return lines,ages


def coverage(history):
    if not history['lines']:
        return None
    return geo.union_all(sweep([LineString(l) for l in history['lines']]))


def advanced(history,mode,trace,until):
    """Project one played trip without mutating the saved installation history."""
    lines,times=cut_prefix(trace,until)
    if not lines:
        raise ValueError('Play until the mower has cut some grass before saving.')
    history=history or dict(ages=[],clock=0,lines=[],version=0)
    ages={(x,y):stamp for x,y,stamp in history['ages']}
    ages.update({pos:history['clock']+ms for pos,ms in times.items()})
    return dict(version=history['version']+1,clock=history['clock']+until,
                ages=[[*pos,stamp] for pos,stamp in sorted(ages.items())],
                lines=(history['lines'] if mode=='resume' else [])+lines)


class Progress:
    def __init__(self,root,frame):
        # Same registered local frame after map edits. A new origin starts
        # an independent simulation history and cannot inherit cut credit.
        self.path=Path(root)/('cut-'+frame.hex()+'.json')
        self.results=OrderedDict()

    def read(self):
        if not self.path.exists():
            return dict(version=0,clock=0,lines=[],ages=[])
        return json.loads(self.path.read_bytes())

    def remember(self,result,version,mode,first=None):
        if not result.get('trace'):
            return
        key=str(time.time_ns())
        raw=json.dumps(result['trace'],separators=(',',':'))
        self.results[key]=(version,mode,raw,first)
        if len(self.results)>6:
            self.results.popitem(last=False)
        result['trial_id']=key
        if result.get('followup'):
            self.remember(result['followup'],version,mode,raw)

    def save(self,key,until):
        if key not in self.results:
            raise ValueError('The trial expired. Run a new simulation.')
        history=self.read()
        version,mode,raw,first=self.results[key]
        if history['version']!=version:
            raise ValueError('Progress changed. Reload the yard and continue the latest saved cut.')
        trace=json.loads(raw)
        if not 0<until<=trace[-1][1]:
            raise ValueError('Choose a point within this trial.')
        if first:
            previous=json.loads(first)
            history=advanced(history,mode,previous,previous[-1][1])
            mode='resume'
        history=advanced(history,mode,trace,until)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with NamedTemporaryFile('w',dir=self.path.parent,delete=False,encoding='utf8') as f:
            json.dump(history,f,separators=(',',':'))
        Path(f.name).replace(self.path)
        self.results.clear()
        return dict(progress=history['version'])
