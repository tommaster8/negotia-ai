import soundfile as sf,json
P=[1.0,.8,1.1,.75,.85,.95,.8,1.0,.8,0]; t=0; S=[]
for i in range(10):
    d=sf.info(f"public/vo_{i+1}.wav").duration; e=90 if i==9 else t+d+P[i]; S.append(dict(start=round(t*30),end=round(e*30),vo=round((t+(.35 if i!=2 else .6))*30))); t=e
json.dump(S,open("src/times.json","w")); print(S)
