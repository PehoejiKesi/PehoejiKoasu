"""KPL (Unicode) -> POJ (Unicode) converter, syllable by syllable."""
import re, unicodedata
TONES = {'́','̀','̂','̄','̍','̋','̌','̆'}
VOW = 'aeiou'
SYL = re.compile(r"[A-Za-z̀-̍͘ⁿ]+")
KPL_OK = re.compile(r"^(tsh|ts|ph|th|kh|ng|[pbmtnlkghsj])?([aeiou]+(nn)?(ng|[mnptkh])?|m|ng|mh|ngh)$")

def place_tone(base, tone):
    """base: POJ syllable (lowercase, no tone; may contain o͘ and ⁿ). returns with tone mark placed."""
    if not tone: return base
    # tokenise into units with their index range
    units=[]; i=0
    while i < len(base):
        c=base[i]
        if c=='ⁿ': i+=1; continue
        if c=='o' and base[i+1:i+2]=='͘': units.append((i,i+2,'O')); i+=2; continue
        if c=='n' and base[i+1:i+2]=='g': units.append((i,i+2,'ng')); i+=2; continue
        units.append((i,i+1,c)); i+=1
    vidx=[k for k,u in enumerate(units) if u[2] in VOW or u[2]=='O']
    if not vidx:
        k=next((k for k,u in enumerate(units) if u[2]=='m'),None)
        if k is None or any(u[2]=='ng' for u in units):
            kk=[k2 for k2,u in enumerate(units) if u[2] in ('ng','n')]
            if kk: k=kk[-1]
        if k is None: return base
    elif len(vidx)==1:
        k=vidx[0]
    else:
        rime=units[vidx[0]:]
        checked=rime[-1][2] in 'ptkh'
        rs=''.join(u[2] for u in rime)
        k=len(units)-2
        t=units[k][2]
        if checked and t in ('i','u'):
            if rs=='iuh': k=len(units)-2
            else: k=len(units)-3
        elif t=='i':
            k=len(units)-1
        if units[k][2] not in VOW and units[k][2]!='O':
            k=vidx[-1]
    s,e,_=units[k]
    # tone mark goes right after the base letter (before U+0358 so NFC composes), for ng after 'n'
    return base[:s+1]+tone+base[s+1:]

def conv_syl(tok):
    d=unicodedata.normalize('NFD',tok)
    tone=''.join(c for c in d if c in TONES)
    base=''.join(c for c in d if c not in TONES)
    low=base.lower()
    if not KPL_OK.match(low): return tok
    if len(tone)>1: return tok
    if tone=='̋': tone='̆'
    b=low
    b=re.sub(r'^tsh','chh',b); b=re.sub(r'^ts','ch',b)
    m=re.match(r'^(chh|ch|ph|th|kh|ng(?=[aeiou])|[pbmtnlkghsj])?(.*)$',b)
    ini,rime=m.group(1) or '',m.group(2)
    # nasal nn
    nas=False
    mm=re.match(r'^([aeiou]+)nn(h?)$',rime)
    if mm: rime=mm.group(1)+mm.group(2); nas=True
    rime=rime.replace('oo','o͘')
    if nas: rime=rime.replace('o͘','o')   # onn -> oⁿ
    rime=re.sub(r'^ua','oa',rime); rime=re.sub(r'^ue','oe',rime)
    if rime=='ing': rime='eng'
    if rime=='ik': rime='ek'
    out=ini+rime+('ⁿ' if nas else '')
    out=place_tone(out,tone)
    if base[:1].isupper(): out=out[0].upper()+out[1:]
    return unicodedata.normalize('NFC',out)

def kpl2poj(text):
    text=unicodedata.normalize('NFD',text)
    return unicodedata.normalize('NFC',SYL.sub(lambda m: conv_syl(m.group(0)),text))

if __name__=='__main__':
    tests={'tsi̍t-ê':'chi̍t-ê','guá':'góa','tshuē':'chhōe','khuànn':'khòaⁿ','kiánn':'kiáⁿ','tuā':'tōa','hōo':'hō͘','tsing':'cheng','si̍k':'se̍k','guān':'goān','gue̍h':'goe̍h','hua̍t':'hoa̍t','siūnn':'siūⁿ','ke-āu':'ke-āu','thinn':'thiⁿ','nn̄g':'nn̄g','m̄':'m̄','sǹg':'sǹg','kuí':'kúi','tiû':'tiû','tsuí':'chúi','hiong':'hiong','uē':'ōe','guâ':'gôa','hannh':'hahⁿ','koo':'ko͘','sió':'sió','kuè':'kòe','uân':'oân','tsiah':'chiah','tsia̍h':'chia̍h','Lí':'Lí','n̂g':'n̂g','khuàinn':'khòaiⁿ','áu':'áu','phuē':'phōe','tshiò':'chhiò','iông':'iông','bue̍h':'boe̍h','honn':'hoⁿ','ti̍k':'te̍k','tshiú':'chhiú','lâng':'lâng','muá':'móa','suah':'soah','gōo':'gō͘','tsuân':'choân','kuainn':'koaiⁿ','hueh':'hoeh','ióng':'ióng','tsióng':'chióng','iáu':'iáu','ia̍h':'ia̍h','uì':'ùi','tuì':'tùi','tshuì':'chhùi','khuì':'khùi'}
    bad=0
    for k,v in tests.items():
        r=kpl2poj(k)
        if r!=unicodedata.normalize('NFC',v): bad+=1; print('FAIL',k,r,v)
    print('tests',len(tests),'failed',bad)
