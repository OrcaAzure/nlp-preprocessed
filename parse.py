import re, sys, csv, collections
import subprocess, os
# usage: python parse.py [dictionary.pdf] [output_folder]   (defaults: Ilokano-dictionary.pdf and the current folder)
src = sys.argv[1] if len(sys.argv) > 1 else 'Ilokano-dictionary.pdf'
outdir = sys.argv[2] if len(sys.argv) > 2 else '.'
if not os.path.exists(src):
    sys.exit(f'PDF not found: {src}\nPut the PDF next to parse.py or run: python parse.py path/to/Ilokano-dictionary.pdf')
# extract the PDF's text with poppler's pdftotext
try:
    text = subprocess.run(['pdftotext', '-layout', src, '-'], capture_output=True, text=True, encoding='utf-8', check=True).stdout
except FileNotFoundError:
    sys.exit('pdftotext was not found. It comes with poppler.\n'
             'Windows: download poppler (github.com/oschwartz10612/poppler-windows/releases), unzip it, and add its Library\\bin folder to PATH, then restart PyCharm.\n'
             'Mac: brew install poppler   |   Linux: sudo apt install poppler-utils')
text = text.replace('\x02','').replace('\u00ad','').replace('\x0c','\n')
# pdftotext puts blank lines where the original text file had none: tidy them up
text = re.sub(r'(ILOKANO DICTIONARY\n)\n+', r'\1', text)   # header directly followed by its page number
text = re.sub(r'[ \t]+', ' ', text)                          # justified text has runs of spaces
text = re.sub(r'^ ?(\d) ?\n ?(?=[A-ZÑ][A-ZÑ\'\-]*[ ,\[])', r'\1', text, flags=re.M)   # homograph number on its own line
lines = text.split('\n')
# start of body: first "ILOKANO DICTIONARY" followed by page 1
start = next(i for i,l in enumerate(lines) if l.strip()=='ILOKANO DICTIONARY' and lines[i+1].strip()=='1')
body = lines[start:]
clean=[]; page=0
for i,l in enumerate(body):
    s=l.strip()
    if s=='ILOKANO DICTIONARY': continue
    if re.fullmatch(r'\d{1,3}', s) and i+1<len(body) and body[i+1].strip()=='' and (i==0 or body[i-1].strip() in ('','ILOKANO DICTIONARY') or True):
        # page number only if next line blank and number == plausible page
        n=int(s)
        if n in (page+1, page+2) or page==0:
            page=n; continue
    if s=='' : continue
    clean.append((page,s))
HW = re.compile(r"^(\d)?([A-ZÑ][A-ZÑ0-9’'\-\. ]*?)(?: \[([^\]]*)\])?, (.*)$")
entries=[]; cur=None
for pg,s in clean:
    m=HW.match(s)
    ok=False
    if m:
        rest=m.group(4)
        if m.group(3) or re.match(r"(n,|v,|n|v|adj|adv|conj|prep|pron|interj|num|dem|inter|art|par|pl|var|see|syn|aux|contr|abbr|prefix|suffix|a|cl|part|dem|loc|poss|det|obj|sbj)\b|\(?see|var\.|pl\.|[a-z]+\.", rest):
            ok=True
    if ok:
        cur={'page':pg,'num':m.group(1) or '','hw':m.group(2).strip(),'br':m.group(3) or '','text':m.group(4)}
        entries.append(cur)
    elif cur is not None:
        t=cur['text']
        cur['text']= t[:-1]+s if t.endswith('-') and not t.endswith(' -') else t+' '+s
POS = r"(?:n|v|adj|adv|conj|prep|pron|interj|num|dem|inter|art|par|aux|part|cl|contr)"
rows=[]
for k,e in enumerate(entries,1):
    t=e['text']
    br=e['br']; pron=''; orig=''
    if br:
        parts=[p.strip() for p in br.split(';')]
        for p in parts:
            if p.startswith('f.'): orig=p[2:].strip()
            elif p.startswith('pl.'): t='[pl. '+p[3:].strip()+'] '+t
            else: pron=p
    syn=ant=var=see=''
    def grab(label,t):
        found=re.findall(r'--'+label+r'\.?\s+([^.\n]*?)(?=\s--|\.\s|\.$|$)',t)
        return '; '.join(f.strip() for f in found), t
    syn,_=grab('syn',t); ant,_=grab('ant',t); var,_=grab('var',t)
    see=' ; '.join(re.findall(r'--see\s+([^.]*)',t))
    # pos list in order
    poss=[]
    for m in re.finditer(r'(?:(?<=^)|(?<=\s))('+POS+r')\.\s',t+' '):
        if m.group(1) not in poss: poss.append(m.group(1))
    aff=[]
    for m in re.finditer(r'/([^/]{1,40})/',t):
        if m.group(1) not in aff: aff.append(m.group(1))
    # definition: text with affix frames, examples dropped is hard; keep first gloss + full text
    full=t
    # first gloss: after pos, before first sentence-cap example
    g=re.sub(r'^(?:'+POS+r'[.,]\s*(?:\[[^\]]*\]\s*)?)','',t)
    g=re.split(r'\s--(?:syn|ant|var|see)',g)[0]
    segs=[x for x in re.split(r'/[^/]{1,40}/|\s(?=\d\.\s)|\b(?:'+POS+r')\.\s',' '+g) if x and x.strip()]
    glosses=[];exs=[]
    for sg in segs:
        sg=re.sub(r'^\s*\d\.\s*','',sg).strip(' :')
        if not sg: continue
        parts=re.split(r'(?<=[.?!])\s+(?=[A-Z\u2018\u201c"])',sg,maxsplit=1)
        glosses.append(parts[0].strip())
        if len(parts)>1: exs.append(parts[1].strip())
    g=' | '.join(glosses); examples=' | '.join(exs)
    rows.append(dict(entry_id=k,headword=e['hw'],homonym_no=e['num'],origin_language=orig,pronunciation=pron,
        pos='; '.join(poss),affixes=' | '.join(aff),definition=g.strip(),sense_count=len(glosses),examples=examples,synonyms=syn,antonyms=ant,variants=var,
        see_also=see,page=e['page'],raw_entry=full))
import json
with open(outdir+'/rows.json','w',encoding='utf-8') as f: json.dump(rows,f,ensure_ascii=False)
print(len(rows))
c=collections.Counter(r['pos'].split(';')[0] for r in rows); print(c.most_common(15))