V="[0]highpass=f=70,equalizer=f=180:t=q:w=1:g=1.5,equalizer=f=4500:t=q:w=1.2:g=2,acompressor=threshold=-22dB:ratio=2.5:attack=8:release=160:makeup=2.2,asplit[v][k];[1]volume=0.8[m0];[m0][k]sidechaincompress=threshold=0.03:ratio=2.6:attack=60:release=700[m];[2]volume=0.7[f]"
ffmpeg -v error -y -i v.wav -i m.wav -i f.wav -filter_complex "$V;[v]asplit[v1][v2];[m]asplit[m1][m2];[v1][m1][f]amix=3:normalize=0[o]" -map "[o]" -t 90 -c:a pcm_f32le raw.wav -map "[v2]" -t 90 sv.wav -map "[m2]" -t 90 sm.wav
L(){ ffmpeg -hide_banner -nostats -i $1 -af ebur128=peak=true:framelog=quiet -f null - 2>&1 | grep -E " (I|LRA|Peak):" | tr -s ' \n' ' '; echo; }
I=$(L raw.wav | sed 's/.*I: \(-[0-9.]*\).*/\1/'); G=$(python3 -c "print(-15-($I))")
ffmpeg -v error -y -i raw.wav -af "volume=${G}dB,alimiter=limit=0.82:attack=4:release=80:level=false" -ar 48000 public/mix.wav
for f in sv.wav sm.wav public/mix.wav; do echo $f; L $f; done
