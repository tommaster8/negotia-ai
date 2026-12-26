"""Original 90 s score and sound design, synthesised from scratch. D minor, 60 bpm feel with a 120 bpm pulse."""
import json,numpy as np,soundfile as sf
from numpy.fft import rfft,irfft
T=json.load(open("src/times.json")); st=[x["start"]/30 for x in T]; sr=48000; D=90; N=D*sr; rng=np.random.default_rng(11)
dry=np.zeros((N,2)); wet=np.zeros((N,2)); fx=np.zeros((N,2)); hz=lambda m:440*2**((m-69)/12)
def add(b,x,t,g=1,pan=0):
    i=int(t*sr)
    if i>=N: return
    if i<0: x=x[-i:]; i=0
    x=x[:N-i]; b[i:i+len(x),0]+=x*g*np.sqrt((1-pan)/2)*1.414; b[i:i+len(x),1]+=x*g*np.sqrt((1+pan)/2)*1.414
tt=lambda d:np.arange(int(d*sr))/sr
def lp(x,fc):  # gentle FFT low-pass
    X=rfft(x); f=np.fft.rfftfreq(len(x),1/sr); return irfft(X/(1+(f/fc)**4)**.5,len(x))
def strings(ms,d,bright=1400,att=1.6,rel=1.8):
    t=tt(d+rel); L=np.zeros(len(t))
    for m in ms:
        for dt in(-.09,-.03,.04,.1):
            f=hz(m+dt); ph=2*np.pi*f*t+.12*np.sin(2*np.pi*(4.6+dt*4)*t+rng.random()*6)+rng.random()*6
            for k in range(1,9): L+=np.sin(k*ph)/k**1.25
    L=lp(L,bright); e=np.minimum(1,t/att)**1.4*np.clip((d+rel-t)/rel,0,1)**1.4; return L*e/len(ms)/7
def piano(m,v=1,d=4):
    t=tt(d); f=hz(m); x=0
    for k in range(1,9): x=x+np.sin(2*np.pi*f*k*np.sqrt(1+.0004*k*k)*t)*np.exp(-t*(1.0+.55*k))/k**1.15
    return x*np.minimum(1,t*400)*v
def sub(m,d,g=1):
    t=tt(d); return np.sin(2*np.pi*hz(m)*t)*np.minimum(1,t*4)*np.clip((d-t)*2,0,1)*g
def pulse(m):
    t=tt(.34); f=hz(m); return (np.sin(2*np.pi*f*t)+.5*np.sin(4*np.pi*f*t)+.25*np.sin(6*np.pi*f*t))*np.exp(-13*t)*np.minimum(1,t*250)
def boom():
    t=tt(3.2); return np.tanh(1.8*np.sin(2*np.pi*(34*t+5*(1-np.exp(-16*t))))*np.exp(-1.7*t))+.25*lp(rng.standard_normal(len(t)),240)*np.exp(-4*t)
def drum():
    t=tt(.8); return np.sin(2*np.pi*(50*t+3.4*(1-np.exp(-22*t))))*np.exp(-6*t)+.12*lp(rng.standard_normal(len(t)),700)*np.exp(-20*t)
def riser(d):
    t=tt(d); x=rng.standard_normal(len(t)); y=np.zeros(len(t)); n=12
    for i in range(n):
        w=np.clip(1-abs(t/d*n-i-.5),0,1); y+=lp(x,300+420*i)*w
    return y*(t/d)**2.4
def air(d=1.0):
    t=tt(d); return lp(rng.standard_normal(len(t)),1500)*np.sin(np.pi*t/d)**3
def tick():
    t=tt(.05); return np.diff(rng.standard_normal(len(t)),prepend=0)*np.exp(-t*160)
def ping(m):
    t=tt(2.4); return (np.sin(2*np.pi*hz(m)*t)+.3*np.sin(2*np.pi*hz(m+12)*t))*np.exp(-2.6*t)*np.minimum(1,t*300)
# harmony, one chord every 4 s, aligned to the film
CH={"Dm":(26,[50,57,62,65]),"Bb":(22,[50,53,58,65]),"F":(29,[48,57,60,65]),"C":(24,[48,55,60,64]),"Gm":(31,[50,55,58,62]),"A":(33,[49,57,61,64]),"D":(26,[50,57,62,66])}
def sect(a,b,ch,step,g,bright,pul,dr):
    t=a;k=0
    while t<b-.05:
        d=min(step,b-t); r,c=CH[ch[k%len(ch)]]
        add(wet,strings(c,d,bright),t,g,0); add(dry,sub(r+12 if r<27 else r,d),t,.30*min(1,g*3))
        if pul:
            n=int(round(d/.25))
            for i in range(n): add(wet if i%4==0 else dry,pulse(c[[0,2,1,3,2,1,3,1][i%8]]+(12 if i%8 in(3,6) else 0)),t+i*.25,pul*(1 if i%4==0 else .62),(-.45,.45)[i%2])
        if dr:
            for i in range(int(round(d/2))): add(dry,drum(),t+i*2,dr); add(dry,drum(),t+i*2+1.5,dr*.45)
        t+=step;k+=1
s1,s2,s3,s4,s5,s6,s7,s8,s9,s10=st
sect(0,s2,["Dm","Bb"],4.6,.16,700,0,0); sect(s2,s3-.4,["Gm","Dm","A"],4,.24,900,.05,0)
for i,m in enumerate([74,69,72,65,70,69]): add(wet,piano(m,.16),1.2+i*2.9,.9,(-.25,.25)[i%2])
sect(s3,s4,["D"],6,.40,2200,0,0)
sect(s4,s6,["Dm","Bb","F","C"],4,.24,1300,.11,.32)
sect(s6,s7,["Gm","A"],4.5,.22,900,.07,0)
sect(s7,s8-.3,["Dm","Bb"],3.4,.24,1200,.09,.2)
sect(s8,s10,["Bb","F","C","Dm"],3.2,.40,2300,.13,.42)
sect(s10,D-.6,["D"],6,.36,2000,0,0)
for i,m in enumerate([74,78,81,86]): add(wet,piano(m,.2),s3+.8+i*.55,.9,(-.3,.3)[i%2]); add(wet,piano(m,.2),s10+1.0+i*.6,.9,(.3,-.3)[i%2])
for t,g in((s3+.05,.75),(s8+.05,.6),(s9,.45),(s10+.1,.7),(s2+2.6,.35)): add(wet,boom(),t,g)
for t,d,g in((s3,2.6,.30),(s8,2.2,.24),(s9,1.6,.16)): add(wet,riser(d),t-d,g)
for t in(s4,s4+5.15,s5,s5+5.5,s6,s7,s7+2.75): add(fx,air(),t-.5,.38,rng.uniform(-.4,.4))
for i in range(5): add(fx,ping(74+[0,-2,-4,-5,-7][i]),s5+6.0+i*.62,.07,-.3+i*.12)
add(fx,ping(81),s5+12,.12); add(fx,ping(76),s4+3.3,.08); add(fx,ping(69),s4+4.2,.08)
add(fx,boom(),s6+7,.55); add(fx,tick(),s6+7,.5); add(fx,tick(),s7+4.7,.7); add(fx,ping(81),s7+5.0,.13)
for a in(4.6,6.8,9.3): add(fx,ping(74),s8+a+.1,.07)
# hall reverb
t=tt(3.4)
def rev(x):
    out=np.zeros_like(x); n=1<<int(np.ceil(np.log2(N+len(t))))
    for c in(0,1):
        ir=lp(rng.standard_normal(len(t)),4200)*np.exp(-2.1*t)*np.minimum(1,t*60); ir/=np.sqrt((ir**2).sum()); out[:,c]=irfft(rfft(x[:,c],n)*rfft(ir,n),n)[:N]
    return out
m=dry+wet*.75+rev(wet)*.5; fx=fx*.8+rev(fx)*.35
e=np.clip((D-np.arange(N)/sr)/1.8,0,1)[:,None]*np.minimum(1,np.arange(N)/sr/.8)[:,None]; m*=e; fx*=e
vo=np.zeros((N,2))
for i,x in enumerate(T):
    a,r0=sf.read(f"public/vo_{i+1}.wav"); a=np.interp(np.arange(int(len(a)*sr/r0))*r0/sr,np.arange(len(a)),a); add(vo,a/1.414,x["vo"]/30)
for n,x in(("m",m/abs(m).max()*.8),("f",fx/abs(fx).max()*.6),("v",vo)): sf.write(f"{n}.wav",x,sr); print(n,abs(x).max(),np.sqrt((x**2).mean()))
