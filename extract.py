import os, sys, glob, csv, struct, io, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from epoch_pkg import parse, TAG, unwrap_container
from PIL import Image

def chain_total(side, fmt):
    tot=0; s=side; bl=8 if fmt==1 else 16
    while True:
        tot += ((s+3)//4)**2 * bl
        if s==1: return tot
        s=max(1,s//2)

def solve(raw):
    T=len(raw)
    return [(fmt,1<<e) for fmt in (1,5) for e in range(2,13) if chain_total(1<<e,fmt)==T]

def dds_blob(w,h,fmt,raw):
    fo=(b'DXT1',b'DXT5')[fmt==5]
    return b'DDS '+struct.pack('<7I',124,0x1007,h,w,0,0,0)+b'\0'*44+struct.pack('<4I',32,4,*struct.unpack('<I',fo),0)+b'\0'*36+raw

def san(n):
    return ''.join(c if c.isalnum() or c in '._-' else '_' for c in n)[:120]

def tfc_chunks(path):
    data=open(path,'rb').read(); out=[]; i=0
    while True:
        j=data.find(TAG,i)
        if j<0: break
        f1=int.from_bytes(data[j+4:j+8],'little')
        if f1==131072:   # 131072 == 0x20000 container magic
            try:
                inner,end=unwrap_container(data,j); out.append(inner); i=end; continue
            except Exception: pass
        i=j+4
    return out

def group_mips(chunks):
    """chunks are mip levels per texture, ordered small→big; new texture when size drops."""
    texs=[]; cur=[]
    for c in chunks:
        if cur and len(c) < len(cur[-1]):
            texs.append(cur); cur=[]
        cur.append(c)
    if cur: texs.append(cur)
    return texs

def mip0_dims(T):
    out=[]
    for (f,bl) in ((1,8),(5,16)):
        for w in [1<<e for e in range(0,13)]:
            for h in [1<<e for e in range(0,13)]:
                if ((w+3)//4)*((h+3)//4)*bl==T: out.append((f,w,h))
    return out

def chain_dims(T):
    if isinstance(T,(bytes,bytearray)): T=len(T)
    out=[]
    for (f,bl) in ((1,8),(5,16),(0,4)):
        for w in [1<<e for e in range(0,13)]:
            for h in [1<<e for e in range(0,13)]:
                tot=0; W,H=w,h
                while True:
                    tot+=((W+3)//4)*((H+3)//4)*bl
                    if W==1 and H==1: break
                    W=max(1,W//2); H=max(1,H//2)
                if tot==T: out.append((f,w,h))
    return out

def run(game, root, outroot):
    man=[]
    for p in sorted(glob.glob(root+r'/*.xxx')):
        f=os.path.basename(p)
        try:
            body,names,imports,exports=parse(p)
        except Exception as e:
            print("PARSE-FAIL",f,repr(e)[:60]); continue
        for e in exports:
            ci=e['class']
            if ci<0: cname=imports[-ci-1]['name']
            elif 0<=ci<len(exports): cname=exports[ci]['name']
            else: cname='?'
            man.append((f,e['i'],e['name'],cname,e['size'],hex(e['off'])))
            if cname in ('SoundNodeWave','SoundWave'):
                pay=body[e['off']:e['off']+e['size']]
                i=pay.find(b'RIFF')
                if i>=0:
                    sz=struct.unpack('<I',pay[i+4:i+8])[0]
                    fn=pay[i:i+8+sz]; ext='.wav'
                else:
                    i=pay.find(b'OggS')
                    if i<0: continue
                    fn=pay[i:]; ext='.ogg'
                d=os.path.join(outroot,'audio'); os.makedirs(d,exist_ok=True)
                open(os.path.join(d,san(f[:-4])+'__'+san(e['name'])+ext),'wb').write(fn)
            elif 'Mesh' in cname or cname in ('AnimSet','AnimSequence'):
                d=os.path.join(outroot,'models'); os.makedirs(d,exist_ok=True)
                open(os.path.join(d,san(f[:-4])+'__'+san(e['name'])+'.'+san(cname)+'.bin'),'wb').write(body[e['off']:e['off']+e['size']])
    for p in sorted(glob.glob(root+r'/*.tfc')):
        f=os.path.basename(p); base=f.rsplit('.',1)[0]
        dxt = '_DXT' in f.upper()
        runs=group_mips(tfc_chunks(p))
        for k,run in enumerate(runs):
            full=b''.join(reversed(run))
            d=os.path.join(outroot,'textures',base); os.makedirs(d,exist_ok=True)
            if not dxt:
                open(os.path.join(d,base+f'_{k:04d}'+'.bin'),'wb').write(full)
                man.append((f,k,'texture','raw-mipchain',len(full),f'{len(run)} mip chunks'))
                continue
            cands=chain_dims(full)
            real=[c for c in cands if c[0]!=0]
            pick=[c for c in real if c[1]==c[2]] or real
            if not pick:
                w0,h0=(cands[0][1],cands[0][2]) if cands else (0,0)
                open(os.path.join(d,base+f'_{k:04d}.raw.bin'),'wb').write(full)
                man.append((f,k,'texture',f'2bpp-chain {w0}x{h0}' if cands else 'unaligned',len(full),f'{len(run)} mip chunks')); continue
            fmt,w,h=pick[0]
            blob=dds_blob(w,h,fmt,full)
            open(os.path.join(d,base+f'_{k:04d}.dds'),'wb').write(blob)
            bl=8 if fmt==1 else 16; mip0=((w+3)//4)*((h+3)//4)*bl
            try:
                b0=dds_blob(w,h,fmt,full[:mip0])
                im=Image.open(io.BytesIO(b0)); im.convert('RGB').save(os.path.join(d,base+f'_{k:04d}.png'))
            except Exception as ex: print("png fail",f,k,repr(ex)[:40])
            man.append((f,k,'texture',f'DXT{1 if fmt==1 else 5} {w}x{h} {len(run)}mips',len(full),''))
    for m in set(glob.glob(root+r'/Music/*.mp3')+glob.glob(root+r'/*.mp3')+glob.glob(root+r'/**/*.mp3',recursive=True)):
        if os.path.basename(m).lower().endswith('.mp3'):
            md=os.path.join(outroot,'audio','music'); os.makedirs(md,exist_ok=True)
            shutil.copy2(m,os.path.join(md,os.path.basename(m)))
    os.makedirs(os.path.join(outroot,'manifest'),exist_ok=True)
    with open(os.path.join(outroot,'manifest','exports.csv'),'w',newline='',encoding='utf-8') as fh:
        w=csv.writer(fh); w.writerow(['package','export_idx','name','class','size','offset']); w.writerows(man)
    print(game,'manifest rows',len(man))

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='epoch2':
        run('epoch2', r"E:/GAMES/EPOCH/work/epoch2/obb_x", r"E:/GAMES/EPOCH/out/epoch2")
    else:
        run('epoch1', r"E:/GAMES/EPOCH/work/epoch1/obb_dir/extracted", r"E:/GAMES/EPOCH/out/epoch1")
