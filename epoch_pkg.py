import zlib, struct, os

TAG = b'\xc1\x83\x2a\x9e'

def split_units(data):
    units=[]; i=0
    while i < len(data):
        j = data.find(TAG, i)
        if j < 0: break
        f1 = int.from_bytes(data[j+4:j+8],'little',signed=True)
        if f1 not in (868, 131072):
            i = j+4; continue
        units.append((j, f1)); i = j+4
    return units

def unwrap_container(data, start):
    totalR=int.from_bytes(data[start+12:start+16],'little')
    for N in range(1,2000):
        hdr=start+16+8*N
        if hdr>len(data): break
        pairs=struct.unpack_from(f'<{2*N}I',data,start+16); cs,rs=list(pairs[0::2]),list(pairs[1::2])
        if sum(rs)!=totalR: continue
        out=b''; pos=hdr
        for c,r in zip(cs,rs):
            if c==r: out+=data[pos:pos+r]; pos+=r
            else:
                raw=None
                for wb in (-15,15):
                    try:
                        z=zlib.decompressobj(wb); raw=z.decompress(data[pos:]); raw+=z.flush()
                        if len(raw)!=r: raw=None; continue
                        break
                    except Exception: raw=None
                if raw is None: out+=data[pos:pos+r]; pos+=r
                else:
                    out+=raw; pos=len(data)-len(z.unused_data)
                    while pos<len(data) and data[pos]==0: pos+=1
        if len(out)==totalR: return out, pos
    raise RuntimeError('unwrap fail')

def looks_like(d,p):
    ln=int.from_bytes(d[p:p+4],'little')
    if not (1<=ln<=8192): return None
    s=d[p+4:p+4+ln]
    if len(s)!=ln or s[-1]!=0: return None
    b=s[:-1]
    try: t=b.decode('ascii')
    except: return None
    if b!=t.encode('ascii') or not all(32<=ord(c)<127 for c in t): return None
    return t

def chain_names(d, X, cnt):
    out=[]; pos=X
    while len(out)<cnt:
        t=looks_like(d,pos)
        if t is None: raise RuntimeError(f"bad name {len(out)}@{pos:#x}")
        out.append(t)
        if len(out)==cnt: break
        e=pos+4+len(t)+1
        for k in range(0,9):
            if looks_like(d,e+k) is not None: pos=e+k; break
        else: raise RuntimeError(f"tail fail {len(out)}@{e:#x}")
    end = pos+4+len(out[-1])+1 if out else X
    return out, end

def logical(path):
    """return (logical buffer w/ absolute offsets, content start offset or None if single plain pkg)"""
    data=open(path,'rb').read()
    us=split_units(data)
    if not us: raise RuntimeError('no tag '+path)
    conts=[j for j,f1 in us if f1==131072]
    if us[0][1]==868 and not conts:
        return data[us[0][0]:], None   # plain uncompressed package (bogus inner TAGs ignored)
    body = data[us[0][0]:conts[0]] if us[0][1]==868 else b''
    xc = conts[0]-us[0][0] if us[0][1]==868 else None
    for j in (conts if us[0][1]==868 else [us[0][0]]):
        inner,end=unwrap_container(data,j)
        body+=inner
    return body, xc

def walk_exports(body, EO, EC, names):
    """export table with variable field count: locate each record's serial-offset dword
    by the invariant off_i == off_{i-1}+size_{i-1}; field layout shifts per record"""
    g=lambda o: int.from_bytes(body[o:o+4],'little',signed=True)
    exports=[]; cur=EO; prev=None
    while len(exports)<EC:
        w=[g(cur+4*j) for j in range(22)]
        for j in range(9,22):
            if not (0<=w[j-6]<len(names) and 0<=w[j-1]<10**8): continue
            if prev is None or w[j]==prev: break
        else: raise RuntimeError(f"export chain break @{hex(cur)} n={len(exports)}")
        exports.append({'i':len(exports),'class':w[j-9],'super':w[j-8],'name':names[w[j-6]],'flags':w[j-2],'size':w[j-1],'off':w[j]})
        prev=w[j]+w[j-1]; cur=cur+4*(j+1)
    return exports

def parse(path):
    body, xc = logical(path)
    s=lambda o: int.from_bytes(body[o:o+4],'little',signed=True)
    NC,NO,EC,EO,IC,IO = s(0x19),s(0x1d),s(0x21),s(0x25),s(0x29),s(0x2d)
    if xc is None:                      # single self-contained package: fields absolute
        X, m = NO, 0
    else:                               # multi-unit: tables live in raws, field coords relative to NO
        X, m = xc, xc-NO
    names,nend = chain_names(body, X, NC)
    imports=[]
    for i in range(IC):
        f=[s(IO+m+28*i+4*q) for q in range(7)]
        imports.append({'pkg':names[f[0]],'class':names[f[2]],'outer':f[4],'name':names[f[5]]})
    exports=walk_exports(body, EO+m, EC, names)
    return body,names,imports,exports
