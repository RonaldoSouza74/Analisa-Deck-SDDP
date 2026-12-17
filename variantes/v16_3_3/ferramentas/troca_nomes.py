import re,io,tokenize,glob,os,sys
ART={'do':'da','dos':'das','no':'na','nos':'nas','ao':'à','aos':'às','pelo':'pela','pelos':'pelas','o':'a','os':'as','um':'uma','nenhum':'nenhuma','algum':'alguma','este':'esta','esse':'essa','todo':'toda','mesmo':'mesma','outro':'outra','dois':'duas'}
def caso(orig,novo):
    if orig.isupper() and len(orig)>1: return novo.upper()
    if orig[:1].isupper(): return novo[:1].upper()+novo[1:]
    return novo
def trad(t,asc=False):
    e,g=('eletrica','energetica') if asc else ('elétrica','energética')
    r='restricao' if asc else 'restrição'; rs='restricoes' if asc else 'restrições'; cx='conexao' if asc else 'conexão'
    L=r'(?<![\w\\/.\-{])'; R=r'(?![\w\\/]|\.(?:png|csv|py|txt|bat))'
    art=r'((?:\b(?:'+'|'.join(ART)+r')\s+(?:mesmo |outro )?)?)'
    def f(novo):
        def g_(m):
            a,p=m.group(1),m.group(2)
            a2=re.sub(r'\w+',lambda x:caso(x.group(),ART.get(x.group().lower(),x.group())) if len(x.group())>1 else ('A' if x.group()=='O' else 'a'),a) if a else ''
            return a2+(novo.upper() if p.split()[0].isupper() and len(p)>1 else novo[:1].upper()+novo[1:] if p[:1].isupper() else novo)
        return g_
    RX=[(r'gargalos de (?:rede )?(?:de )?transmiss[ãa]o',f'{rs} {e}s'),(r'gargalo de rede(?: de transmiss[ãa]o)?',f'{r} {e} por rede'),
        (r'gargalo da rede',f'{r} {e} da rede'),
        (r'gargalo de transmiss[ãa]o',f'{r} {e}'),(r'gargalo de conex[ãa]o',f'{r} {e} por {cx}'),
        (r'gargalo (?:por|de|da|pela) soma de circuitos?',f'{r} {e} por soma de circuitos'),(r'gargalo (?:por|de|pela|da) soma',f'{r} {e} por soma de circuitos'),
        (r'gargalos',f'{rs} {e}s'),(r'gargalo',f'{r} {e}'),
        (r'excesso (?:no|do) sistema',f'{r} {g}'),(r'excesso de energia no sistema',f'{r} {g}'),(r'excesso',f'{r} {g}')]
    for rx,n in RX: t=re.sub(L+art+'('+rx+')'+R,f(n),t,flags=re.I)
    return t
def py(src,asc=False):
    linhas=src.splitlines(True); ed=[]
    for k in tokenize.generate_tokens(io.StringIO(src).readline):
        if tokenize.tok_name[k.type] in('STRING','FSTRING_MIDDLE'):
            ls=src.splitlines(True); a,b=k.start,k.end
            txt=ls[a[0]-1][a[1]:b[1]] if a[0]==b[0] else ls[a[0]-1][a[1]:]+''.join(ls[a[0]:b[0]-1])+ls[b[0]-1][:b[1]]
            if txt.strip('\'"') in('gargalo','excesso'): continue
            n=trad(txt,asc)
            if n!=txt: ed.append((a,b,n))
    for (l0,c0),(l1,c1),n in reversed(ed):
        linhas[l0-1:l1]=[linhas[l0-1][:c0]+n+linhas[l1-1][c1:]]
    return ''.join(linhas)
if __name__=='__main__':
    d=sys.argv[1]
    for p in glob.glob(d+'/*.py'):
        s=open(p,encoding='utf-8',newline='').read(); n=py(s,os.path.basename(p)=='rodar_etapas.py')
        if n!=s: open(p,'w',encoding='utf-8',newline='').write(n)
