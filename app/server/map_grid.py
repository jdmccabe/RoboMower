"""Shared east/north metre grid for historic tracks and terrain."""
import math
from .terrain import CELL_MM


def split_leg(a,b):
    """Split exactly on grid crossings, so the sensor source changes per tile."""
    cuts = {0.,1.}
    for start,end in zip(a,b):
        for k in range(min(start,end)//CELL_MM+1, math.ceil(max(start,end)/CELL_MM)):
            cuts.add((k*CELL_MM-start)/(end-start))
    last = a
    for t in sorted(cuts)[1:]:
        end = tuple(round(x+(y-x)*t) for x,y in zip(a,b))
        if last != end:
            yield last,end
        last = end


def traversed(a,b):
    """Grid traversal with latest visit time in every crossed tile."""
    dx,dy=b['x']-a['x'],b['y']-a['y']
    cuts={0.,1.}
    for start,end,delta in ((a['x'],b['x'],dx),(a['y'],b['y'],dy)):
        if delta:
            for line in range(math.floor(min(start,end)/CELL_MM)+1,math.ceil(max(start,end)/CELL_MM)):
                t=(line*CELL_MM-start)/delta
                if 0<t<1:cuts.add(t)
    ordered=sorted(cuts)
    for left,right in zip(ordered,ordered[1:]):
        t=(left+right)/2
        yield (math.floor((a['x']+t*dx)/CELL_MM),math.floor((a['y']+t*dy)/CELL_MM),
               round(a['when']+right*(b['when']-a['when'])))
    yield math.floor(b['x']/CELL_MM),math.floor(b['y']/CELL_MM),b['when']
