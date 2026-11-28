"""Render the sampled 3-D tracer as a soft projection into the USD camera."""
import bisect

import numpy as np
from PIL import Image, ImageFilter


class Projection:
    def __init__(self, axes, frames, cutoff):
        x,y,z = axes
        zz,yy,xx = np.meshgrid(z,y,x,indexing="ij")
        self.xyz = np.stack([xx.ravel(),yy.ravel(),zz.ravel()],axis=1)
        self.times = [frame['t'] for frame in frames]
        self.data = np.nan_to_num(np.asarray([f['field'] for f in frames],dtype=np.float32))
        self.cut = cutoff
        self.visible = np.max(self.data,axis=0) > self.cut
        self.data = self.data[:,self.visible]
        self.xyz = self.xyz[self.visible]

    def render(self, t, matrix, shift, size):
        w,h = size
        out = np.zeros((h,w,4),dtype=np.uint8)
        if t <= 0 or not self.xyz.size:
            return Image.fromarray(out)
        i = min(len(self.times)-2,max(0,bisect.bisect_right(self.times,t)-1))
        f = (t-self.times[i])/(self.times[i+1]-self.times[i])
        signal = self.data[i]*(1-f)+self.data[i+1]*f
        live = signal>self.cut
        pos = self.xyz[live]
        m = np.asarray(matrix)
        clip = pos @ m[:3,:] + m[3,:] + shift*m[1,:]
        keep = clip[:,3] > .05
        clip = clip[keep]
        strength = np.log1p((signal[live][keep]-self.cut)/self.cut)
        x = ((clip[:,0]/clip[:,3]+1)*.5*w).astype(int)
        y = ((1-clip[:,1]/clip[:,3])*.5*h).astype(int)
        keep = (x>=0)&(x<w)&(y>=0)&(y<h)
        rgba_density = np.zeros((h,w),dtype=np.float32)
        np.add.at(rgba_density,(y[keep],x[keep]),strength[keep]*23)
        field = Image.fromarray(np.uint8(np.clip(rgba_density,0,255)))
        dense = np.asarray(field.filter(ImageFilter.GaussianBlur(5)), dtype=np.float32)
        halo = np.asarray(field.filter(ImageFilter.GaussianBlur(12)), dtype=np.float32)
        weight = np.clip((dense*1.7+halo*.66)/23,0,1)
        out[:,:,:3] = (107,220,231)
        out[:,:,3] = np.asarray(190*(1-np.exp(-weight*1.8)),dtype=np.uint8)
        return Image.fromarray(out)
