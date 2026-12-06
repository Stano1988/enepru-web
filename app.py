"""PENB website. Python 3.12+, standard library only. Run behind a TLS reverse proxy."""
import uuid
import argparse, base64, collections, hashlib, hmac, html, http.cookies, io, ipaddress, json, os, re, secrets, smtplib, sqlite3, ssl, threading, time, zipfile
from email.message import EmailMessage
import crm_bridge
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('APP_DATA_DIR', str(ROOT / '.local')))
HOUSE_AREA_SIZES = ('area-0', 'area-1', 'area-2')
ROUTES = ['uvod','penb','pasporty','cenik','dotazy','kontakty','gdpr','podminky','cookies']
LOCK = threading.RLock()
LIMITS = collections.defaultdict(collections.deque)
SESSIONS = {}
LOGIN_TOKENS = {}

class Invalid(ValueError): pass

def db():
    c = sqlite3.connect(DATA / 'site.sqlite3', timeout=15)
    c.execute('PRAGMA journal_mode=WAL')
    return c

def initialize():
    DATA.mkdir(parents=True,exist_ok=True,mode=0o700)
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS crm_pending(id TEXT PRIMARY KEY,body TEXT NOT NULL,next_attempt INTEGER NOT NULL,attempts INTEGER NOT NULL DEFAULT 0)')
        c.executescript('CREATE TABLE IF NOT EXISTS content(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, body TEXT NOT NULL); CREATE TABLE IF NOT EXISTS auth(id INTEGER PRIMARY KEY CHECK(id=1),salt TEXT,hash TEXT); CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS views(day TEXT,page TEXT,count INTEGER, PRIMARY KEY(day,page));')
        c.execute('INSERT OR IGNORE INTO content VALUES(1,1,?)',(ROOT.joinpath('content.default.json').read_text(),))
        saved_rev,saved_body=c.execute('SELECT revision,body FROM content WHERE id=1').fetchone()
        saved=json.loads(saved_body);defaults=json.loads(ROOT.joinpath('content.default.json').read_text());missing={k:v for k,v in defaults.items() if k not in saved}
        if missing:
            saved.update(missing);c.execute('UPDATE content SET revision=revision+1,body=? WHERE id=1',(json.dumps(saved,ensure_ascii=False),))
        # Add new editable captions, preserve owner changes, migrate unchanged payment copy.
        extra={k:v for k,v in defaults['texts'].items() if k not in saved['texts']}
        extra_ui = {key: value for key, value in defaults['ui'].items() if key not in saved['ui']}
        changed=bool(extra or extra_ui);saved['texts'].update(extra)
        saved['ui'].update(extra_ui)
        for key in ('seo', 'pricing'):
            additions = {name: value for name, value in defaults[key].items() if name not in saved[key]}
            saved[key].update(additions)
            changed = changed or bool(additions)
        # Install the organizer's December tariff once, retaining unrelated owner content.
        if 'public' not in saved['pricing']['house']:
            for key in ('house', 'apartment', 'other', 'regions', 'expressFee'):
                saved['pricing'][key] = defaults['pricing'][key]
            saved['pricing'].pop('travelOnRequestFrom', None)
            for key in ('ui_house_area_sizes','ui_apartment_sizes','ui_area_note','ui_house_area_note','ui_size_apartment','ui_other'):
                saved['ui'][key] = defaults['ui'][key]
            for key in ('text_0078','text_0084','home_size_label','text_0121','text_0217'):
                saved['texts'][key] = defaults['texts'][key]
            changed = True
        prior_captions={'image_penb_alt': 'Ilustrační průkaz energetické náročnosti budovy s barevnou stupnicí a dokumentace stavby', 'image_penb_caption': 'PENB přehledně zachytí energetickou náročnost budovy. Ilustrační náhled dokumentace.', 'image_survey_alt': 'Pracovní stůl s půdorysem stavby, laserovým dálkoměrem a podklady pro zaměření', 'image_survey_caption': 'Od zaměření ke zjednodušené dokumentaci skutečného stavu. Ilustrační obrázek vytvořený pomocí AI.'}
        previous_copy = {
            'home_document_caption': 'Ilustrační ukázka průkazu PENB',
            'image_contact_caption': 'Pro první domluvu stačí popsat nemovitost a poslat dostupné podklady. Ilustrační obrázek vytvořený pomocí AI.',
            'image_penb_alt': 'Dvě ilustrační strany PENB s energetickou stupnicí a vzorovým razítkem energetického specialisty, oprávnění 2321',
            'image_penb_caption': 'Ukázka přední a zadní strany průkazu energetické náročnosti budovy.',
            'image_survey_caption': 'Zaměření stávajícího domu jako podklad pro pasport. Ilustrační obrázek vytvořený pomocí AI.',
            'partner_copy': 'Hledáte partnera pro externí zpracování PENB a pasportů staveb? Při pravidelné spolupráci nabízím zvýhodněné ceny a předem dohodnuté termíny. Napište mi, jaké zakázky řešíte, a domluvíme podmínky spolupráce.',
            'text_0015': 'Energetický štítek PENB a pasport stavby',
            'text_0017': 'Hledáte energetický štítek levně? Spočítejte si cenu podle typu a plochy domu. Průkaz zpracuji pro prodej, pronájem i stavební řízení.',
            'text_0213': 'Průkaz hodnotí energetickou náročnost budovy při standardizovaném užívání.',
            'text_0217': 'V kalkulaci vyberte pásmo podle celkové podlahové plochy domu. Pokud plochu neznáte, napište mi a pomohu vám ji určit z podkladů.',
            'text_0225': 'Povinnost se týká zejména výstavby nových budov, větších změn dokončených budov a prodeje či pronájmu budovy nebo její ucelené části. Zajišťuje jej podle situace stavebník, vlastník budovy nebo společenství vlastníků jednotek. Zákon stanovuje také výjimky.',
            'text_0227': 'U novostavby je PENB součástí doložení energetických požadavků na budovu. Zpracovává se podle projektové dokumentace. Pošlete nám situační plán, technickou zprávu, půdorysy, řezy, pohledy a popis vytápění, ohřevu vody i dalších technologií.',
            'text_0244': 'Za jak dlouho bude hotový pasport stavby?',
            'text_0245': 'Pasport standardně zpracujeme do 30 dnů od zaměření. Konkrétní termín potvrdíme při domluvě zakázky podle rozsahu stavby. Pokud potřebujete také PENB, můžeme obě služby koordinovat.',
        }
        for key,old_copy in previous_copy.items():
            if saved['texts'].get(key) == old_copy:
                saved['texts'][key] = defaults['texts'][key]
                changed = True
        for key,old_copy in prior_captions.items():
            if saved['texts'].get(key)==old_copy and defaults['texts'][key]!=old_copy:
                saved['texts'][key]=defaults['texts'][key];changed=True
        if saved['texts'].get('text_0239')=='Za PENB vystavíme fakturu. Platební podmínky a splatnost vám potvrdíme při domluvě zakázky. Termín zpracování se počítá od potvrzení zakázky a dodání kompletních podkladů. Nejsme plátci DPH.':
            saved['texts']['text_0239']=defaults['texts']['text_0239'];changed=True
        if 'Okamžik vystavení, splatnost a případné zálohy budou dohodnuty v potvrzení zakázky; tento web je neurčuje.' in saved['legal']['podminky']:
            saved['legal']['podminky']=saved['legal']['podminky'].replace('Okamžik vystavení, splatnost a případné zálohy budou dohodnuty v potvrzení zakázky; tento web je neurčuje.','Faktura má splatnost 14 dnů od vystavení. Okamžik vystavení a případné zálohy budou dohodnuty v potvrzení zakázky.');changed=True
        if changed:
            c.execute('UPDATE content SET revision=revision+1,body=? WHERE id=1',(json.dumps(saved,ensure_ascii=False),))
        # Update only the former defaults; leave owner-edited text intact.
        prior_intro = {
            'text_0015': 'PENB – průkaz energetické náročnosti budovy (energetický štítek) levně a rychle pro celou ČR',
            'text_0017': 'Potřebujete energetický štítek budovy kvůli prodeji, pronájmu nebo kolaudaci? Jako certifikovaný energetický specialista MPO (č. oprávnění 2321) vám vypracuji oficiální PENB za nejnižší možnou cenu, bez skrytých poplatků a s garancí rychlého dodání.',
            'text_0044': 'PENB s jasnou cenou.',
            'text_0133': 'Připravit nezávaznou poptávku',
            'text_0216': 'Počítá se sklep jako podlaží?',
            'text_0217': 'Ano, v této kalkulačce připočítejte i sklep. Přízemí + patro + sklep = 3 podlaží.',
            'cta_note': 'Cenu uvidíte hned · nezávazně a bez zadávání kontaktu',
            'ux_express_copy': 'Příplatek dle kalkulačky. Od potvrzení zakázky a kompletních podkladů.',
        }
        previous_intro = {
            'text_0015': ('Dokumenty k domu.', 'PENB a pasporty staveb', 'Prodáváte nebo pronajímáte?', 'Energetický průkaz pro vaši nemovitost', 'Zpracuji vám energetický průkaz', 'Energetický průkaz pro vaši stavbu'),
            'text_0017': (
                'Potřebujete energetický průkaz nebo chybějící dokumentaci k domu? Připravím PENB i pasport stavby. Cenu průkazu zjistíte předem; pokud při prodeji či pronájmu nemáte podklady, přijedu zaměřit.',
                'Prodáváte nebo pronajímáte nemovitost? Zjistěte, kolik bude stát energetický průkaz. Zpracovávám PENB i pro novostavby a rekonstrukce.',
                'Připravím vám energetický průkaz. Vyberte typ a velikost nemovitosti a hned zjistíte cenu. Pokud vám chybí plány, můžu stavbu přijet zaměřit.',
                'Zpracuji PENB pro prodej, pronájem i stavební řízení. Pokud při prodeji nebo pronájmu chybí plány, můžu stavbu zaměřit.',
                'Pro prodej, pronájem i stavební řízení. Pokud u prodeje nebo pronájmu chybí plány, můžu stavbu zaměřit.',
                'Prodáváte, pronajímáte nebo stavíte? Zpracuji vám PENB. Pokud při prodeji nebo pronájmu chybí plány, můžu stavbu zaměřit.',
            ),
            'text_0018': ('Zjistit cenu PENB', 'Přejít do kalkulačky PENB'),
            'cta_note': ('Kalkulace je nezávazná a bez zadání kontaktu.', 'Kalkulace bez zadání kontaktu.', 'V kalkulačce můžete vybrat i jiný typ stavby. Kontakt zadáte až u poptávky.'),
            'home_example_label': ('Příklad ceny PENB', 'Cena v příkladu'),
            'home_quote_heading': ('Kolik stojí PENB?',),
            'home_hero_note': ('Cenu zjistíte i bez zadání kontaktu.',),
            'home_quote_purpose': ('prodej nebo pronájem',),
            'home_pricing_intro': ('Zvolte podlahovou plochu rodinného domu a hned uvidíte cenu. Jiný typ stavby nebo účel vyberete v plné kalkulačce.',),
            'home_proof_penb': ('PENB ukazuje energetickou třídu budovy a hodnotí její spotřebu při běžném užívání.',),
            'home_proof_passport': ('Pasport je dokumentace skutečného stavu stavby. Pomůže, když původní plány chybějí.',),
            'home_example_terms': (
                'Prodej nebo pronájem, kompletní podklady, bez zaměření a expresu.',
                'Cena za standardní zpracování s kompletními podklady. V kalkulačce lze přidat zaměření nebo expres.',
            ),
            'home_terms_heading': ('Jak dlouho trvá zpracování',),
            'home_plans_copy': (
                'Při prodeji nebo pronájmu můžu stavbu pro PENB zaměřit. Pokud potřebujete nové výkresy, připravím pasport skutečného stavu.',
                'Pokud potřebujete doplnit výkresy, zaměřím stavbu a připravím pasport skutečného stavu. Zavolejte mi, pokud si chcete ujasnit, který dokument potřebujete.',
            ),
            'text_0170': ('Dokumentace chybí?',),
            'text_0171': ('Pomůžeme ji doplnit.',),
            'text_0252': ('Ozvěte se.',),
            'text_0253': ('Domluvíme další krok.',),
        }
        intro_changed = False
        for key, previous in prior_intro.items():
            previous_intro[key] = (*previous_intro.get(key, ()), previous)
        for key, previous in previous_intro.items():
            if saved['texts'].get(key) in previous and saved['texts'][key] != defaults['texts'][key]:
                saved['texts'][key] = defaults['texts'][key]
                intro_changed = True
        prior_home_seo = {
            'title': 'PENB – energetický štítek levně a rychle | Ing. Stanislav Lahodný',
            'description': 'PENB – průkaz energetické náročnosti budovy pro celou ČR. Spočítejte cenu energetického štítku online bez zadávání kontaktu. Ing. Stanislav Lahodný, oprávnění 2321.',
        }
        for key, previous in prior_home_seo.items():
            if saved['seo']['uvod'].get(key) == previous:
                saved['seo']['uvod'][key] = defaults['seo']['uvod'][key]
                intro_changed = True
        if intro_changed:
            c.execute('UPDATE content SET revision=revision+1,body=? WHERE id=1',(json.dumps(saved,ensure_ascii=False),))
        old_map_palette={'Vysočina': '#e9ddc9', 'Pardubický': '#d8c0a1', 'Jihomoravský': '#d8c0a1', 'Královéhradecký': '#c2a07a', 'Praha': '#af835e', 'Středočeský': '#af835e', 'Jihočeský': '#af835e', 'Olomoucký': '#af835e', 'Liberecký': '#af835e', 'Plzeňský': '#c0c9ce', 'Karlovarský': '#c0c9ce', 'Ústecký': '#c0c9ce', 'Moravskoslezský': '#c0c9ce', 'Zlínský': '#c0c9ce'}
        palette_changed=False
        for region,previous in old_map_palette.items():
            if saved['mapBands'].get(region)==previous and defaults['mapBands'][region]!=previous:
                saved['mapBands'][region]=defaults['mapBands'][region];palette_changed=True
        if palette_changed:
            c.execute('UPDATE content SET revision=revision+1,body=? WHERE id=1',(json.dumps(saved,ensure_ascii=False),))
        # An interrupted send is deliberately uncertain, never automatically replayed.
        c.execute("UPDATE requests SET state='uncertain' WHERE state='sending'")
        c.execute("UPDATE requests SET state='queued' WHERE id IN (SELECT id FROM crm_pending) AND state IN ('uncertain','sending')")

def content():
    with db() as c: rev,body=c.execute('SELECT revision,body FROM content WHERE id=1').fetchone()
    return rev,json.loads(body)

def password_hash(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()

def check_password(password):
    with db() as c: row=c.execute('SELECT salt,hash FROM auth WHERE id=1').fetchone()
    return bool(row and hmac.compare_digest(password_hash(password,row[0]),row[1]))

def throttle(key, count, seconds):
    with LOCK:
        now=time.monotonic(); q=LIMITS[key]
        while q and q[0]<now-seconds:q.popleft()
        if len(q)>=count: return False
        q.append(now)
        if len(LIMITS)>10000:
            for k in list(LIMITS):
                if not LIMITS[k] or LIMITS[k][-1]<now-3600: LIMITS.pop(k,None)
        return True

def quote(p, data):
    building=data.get('building');purpose=data.get('purpose');size=str(data.get('size',''))
    valid_sizes = ('0', '1', '2', '3', 'custom')
    if building == 'house':
        valid_sizes = ('0', '1', '2') + HOUSE_AREA_SIZES
    if building not in ('house','apartment','other') or purpose not in ('new','sale','renovation','public') or size not in valid_sizes:
        raise Invalid('Neplatná kategorie nebo rozsah stavby.')
    for k in ('survey','express','passport'):
        if type(data.get(k)) is not bool:raise Invalid('Neplatná volba '+k)
    if data['survey'] and purpose!='sale': raise Invalid('Zaměření je dostupné pouze pro prodej či pronájem.')
    if data.get('region') not in p['regions']:raise Invalid('Vyberte platný kraj.')
    if size in HOUSE_AREA_SIZES:
        size = str(HOUSE_AREA_SIZES.index(size))
    base=None if size=='custom' else p[building][purpose][int(size)]
    travel=p['regions'][data['region']] if data['survey'] else 0
    fee=p['expressFee'] if data['express'] else 0
    printed = data.get('printDelivery', False)
    extra = data.get('printExtra', 0)
    if type(printed) is not bool or type(extra) is not int or not 0 <= extra <= 99 or (extra and not printed):
        raise Invalid('Neplatný počet tištěných výtisků.')
    print_fee = p.get('printDeliveryFee', 300) + extra * p.get('printExtraFee', 100) if printed else 0
    request=base is None or travel is None
    result = dict(base=base,travel=travel,expressFee=fee,total=None if request else base+travel+fee+print_fee,onRequest=request,passport=data['passport'],express=data['express'])
    if printed:
        result.update(printFee=print_fee, printCopies=2 + extra)
    return result

def validate_content(data, original):
    if set(data)!=set(original):raise Invalid('Neplatná struktura obsahu.')
    for section in ('texts','ui','seo','legal','contacts','mapBands'):
        if set(data[section])!=set(original[section]):raise Invalid('Změněná struktura textů.')
    def strings(v):
        if isinstance(v,dict):
            for a in v.values():strings(a)
        elif not isinstance(v,str) or len(v)>40000:raise Invalid('Neplatný text.')
    for s in ('texts','ui','seo','legal','contacts','mapBands'):strings(data[s])
    if any(not re.fullmatch(r'#[0-9a-fA-F]{6}',v) for v in data['mapBands'].values()):raise Invalid('Barvy pásem musí mít formát #RRGGBB.')
    if any(len(data['ui'][k].split('|'))!=5 for k in ('ui_house_sizes','ui_apartment_sizes')):raise Invalid('Popisky rozsahu musí obsahovat pět možností oddělených znakem |.')
    house_areas = data['ui']['ui_house_area_sizes'].split('|')
    if len(house_areas) != len(HOUSE_AREA_SIZES) or any(not area.strip() for area in house_areas):
        raise Invalid('Popisky ploch rodinných domů musí obsahovat tři možnosti oddělené znakem |.')
    if not re.fullmatch(r'[^\s@<>\r\n]+@[^\s@<>\r\n]+\.[^\s@<>\r\n]+',data['contacts']['email']):raise Invalid('Neplatný kontaktní e-mail.')
    if not re.fullmatch(r'[+0-9 ()-]{5,30}',data['contacts']['phone']):raise Invalid('Neplatný telefon.')
    def numbers(a,b):
        if isinstance(b,dict):
            if not isinstance(a,dict) or set(a)!=set(b):raise Invalid('Neplatná struktura ceníku.')
            for k in b:numbers(a[k],b[k])
        elif isinstance(b,list):
            if not isinstance(a,list) or len(a)!=len(b):raise Invalid('Neplatný rozsah ceníku.')
            for x,y in zip(a,b):numbers(x,y)
        elif a is not None and (type(a)!=int or not 0<=a<=10000000):raise Invalid('Ceny musí být celé nezáporné částky, případně na dotaz.')
    numbers(data['pricing'],original['pricing'])
    p=data['pricing']
    if p['expressFee'] is None:raise Invalid('Příplatek a minimum vyžadují částku.')
    if any(x is None for b in ('house','apartment','other') for arr in p[b].values() for x in arr):raise Invalid('Základní ceny PENB vyžadují částku.')

def smtp_ready():
    return all(os.environ.get(k) for k in ('SMTP_HOST','SMTP_PORT','SMTP_USER','SMTP_PASSWORD','SMTP_FROM')) and os.environ.get('SMTP_MODE','starttls') in ('starttls','ssl')

def send_mail(payload, attachments, result, site):
    msg=EmailMessage(); msg['Subject']='Nezávazná poptávka – '+{'penb':'PENB','passport':'pasport stavby','contact':'dotaz'}[payload['kind']]
    msg['From']=os.environ['SMTP_FROM'];msg['To']='penb.lahodny@seznam.cz';msg['Reply-To']=payload['email']
    labels={'name':'Jméno','email':'E-mail','phone':'Telefon','address':'Adresa','municipality':'Obec','propertyNumber':'Číslo popisné / parcelní','cadastralArea':'Katastrální území','description':'Popis stavby','notes':'Poznámky','building':'Typ stavby','purpose':'Účel','size':'Kód rozsahu','region':'Kraj','survey':'Zaměření','passport':'Také pasport','express':'Expres'}
    lines=[f'{label}: {payload[k]}' for k,label in labels.items() if k in payload]
    if result:
        lines+=['','Cenový rozpis (Kč, neplátce DPH):']+[f'{k}: {v if v is not None else "Na dotaz"}' for k,v in result.items()]
        size = str(payload['size'])
        size_label = payload.get('sizeLabel')
        if size_label is None and size != 'custom' and payload['building'] in ('house', 'apartment'):
            sizes_key = 'ui_house_sizes' if payload['building'] == 'house' else 'ui_apartment_sizes'
            size_label = site['ui'][sizes_key].split('|')[int(size)]
        lines += ['Rozsah: ' + (size_label or 'Individuální nabídka')]
        if result['travel'] is None:lines+=['Cena zaměření bude potvrzena individuálně.']
        lines+=['PENB do '+('5' if payload['express'] else '10')+' pracovních dnů od potvrzení zakázky a kompletních podkladů.','Pasport samostatně na dotaz, do 30 dnů od zaměření.','Platba na fakturu se splatností 14 dnů od vystavení; okamžik vystavení se potvrdí při objednávce.']
    msg.set_content('\n'.join(lines))
    encoded=crm_bridge.envelope(payload,result,attachments)
    signature=crm_bridge.sign_email(encoded)
    msg['X-CRM-Source']=os.environ.get('CRM_SOURCE_SLUG','enepru')
    if signature:msg['X-CRM-Mail-Signature']=signature
    msg.add_attachment(encoded,maintype='application',subtype='vnd.enepru.inquiry+json',filename=crm_bridge.FILENAME)
    for name,mime,body in attachments:
        main,sub=mime.split('/');msg.add_attachment(body,maintype=main,subtype=sub,filename=name)
    context=ssl.create_default_context();mode=os.environ.get('SMTP_MODE','starttls')
    host=os.environ['SMTP_HOST'];port=int(os.environ['SMTP_PORT'])
    if mode=='ssl': client=smtplib.SMTP_SSL(host,port,context=context,timeout=25)
    else:
        client=smtplib.SMTP(host,port,timeout=25);client.ehlo();client.starttls(context=context);client.ehlo()
    with client:
        client.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
        if client.send_message(msg):raise RuntimeError('Recipient refused')

def attachment(name, body):
    name=Path(name.replace('\\','/')).name
    name=re.sub(r'[\x00-\x1f\x7f]','',name)[:180]
    ext=Path(name).suffix.lower()
    mime={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.zip':'application/zip'}.get(ext)
    if not mime or len(body)>10*1024*1024 or not body:raise Invalid('Příloha musí být PDF, JPG, PNG nebo ZIP, nejvýše 10 MB.')
    valid=body.startswith(b'%PDF-') if ext=='.pdf' else body.startswith(b'\x89PNG\r\n\x1a\n') if ext=='.png' else body.startswith(b'\xff\xd8\xff') if ext in ('.jpg','.jpeg') else zipfile.is_zipfile(io.BytesIO(body))
    if not valid:raise Invalid('Typ přílohy neodpovídá jejímu obsahu.')
    return name,mime,body

def render_legal(text):
    parts=[]
    for paragraph in text.split('\n\n'):
        heading,sep,body=paragraph.partition('\n')
        if sep and len(heading)<=110:
            parts.append('<h2>'+html.escape(heading)+'</h2><p>'+html.escape(body).replace('\n','<br>')+'</p>')
        else:
            parts.append('<p>'+html.escape(paragraph).replace('\n','<br>')+'</p>')
    return ''.join(parts)

def render(route,site,rev):
    source=ROOT.joinpath('templates/site.html').read_text()
    def starting_price(group):
        prices = site['pricing'][group].values()
        amounts = [price for band in prices for price in (band if isinstance(band, list) else [band]) if price is not None]
        return ('od ' + f'{min(amounts):,}'.replace(',', '\u00a0') + ' Kč') if amounts else 'Na dotaz'

    texts = {
        **site['texts'],
        **{f'home_price_{group}': starting_price(group) for group in ('house', 'apartment', 'other')},
        'print_delivery_label': site['texts']['print_delivery_label'].replace('{price}', str(site['pricing']['printDeliveryFee'])),
        'print_extra_label': site['texts']['print_extra_label'].replace('{price}', str(site['pricing']['printExtraFee'])),
    }
    source = re.sub(r'\{\{(\w+)\}\}', lambda m: html.escape(texts.get(m[1], ''), quote=True), source)
    if route not in ROUTES:route='uvod'
    source=re.sub(r'<section class="page wrap" id="(uvod|penb|pasporty|cenik|dotazy|kontakty)"([^>]*)>',lambda m:'<section class="page wrap" id="'+m[1]+'"'+re.sub(r'\s+hidden','',m[2])+(' hidden' if route!=m[1] else '')+'>',source)
    legal=''
    for k,text in site['legal'].items():
        legal+=f'<section class="page wrap" id="{k}"'+(' hidden' if route!=k else '')+'><div class="page-heading"><h1>'+html.escape(site['seo'][k]['title'].split(' | ')[0])+'</h1></div><article class="legal-copy">'+render_legal(text)+'</article></section>'
    source=source.replace('@@LEGAL@@',legal)
    defaults=json.loads(ROOT.joinpath('content.default.json').read_text())['contacts']
    for key,value in site['contacts'].items():
        source=source.replace(html.escape(defaults[key],quote=True),html.escape(value,quote=True))
    name=site['contacts']['name'].rsplit(' ',1)
    brand=html.escape(name[0])+(' <strong>'+html.escape(name[1])+'</strong>' if len(name)>1 else '')
    source=re.sub(r'(<span class="person-name">).*?(</span>)',lambda m:m[1]+brand+m[2],source)
    source=source.replace('tel:+420604572042','tel:'+re.sub(r'[^+0-9]','',site['contacts']['phone']))
    source=source.replace('mailto:penb.lahodny@seznam.cz','mailto:'+html.escape(site['contacts']['email'],quote=True))
    seo=site['seo'][route]
    source=re.sub(r'<title>.*?</title>','<title>'+html.escape(seo['title'])+'</title>',source)
    source=re.sub(r'<meta name="description"[^>]*>','<meta name="description" content="'+html.escape(seo['description'],quote=True)+'">',source)
    domain=os.environ.get('PUBLIC_ORIGIN','').rstrip('/')
    if domain:
        source=source.replace('</head>','<link rel="canonical" href="'+html.escape(domain+('/' if route=='uvod' else '/'+route),quote=True)+'"></head>')
    source=source.replace('</body>','<script src="/site-data.js"></script><script src="/static/navigation.js"></script><script src="/static/building-scene.js"></script><script src="/static/sample-viewer.js"></script><script src="/static/calculator.js"></script><script src="/static/forms.js"></script></body>')
    return source

class Handler(BaseHTTPRequestHandler):
    server_version='Lahodny'
    def log_message(self, *_):pass # Do not log query strings, submitted data or IP addresses.
    def secure(self):
        if isinstance(self.connection,ssl.SSLSocket):return True
        trusted=os.environ.get('TRUSTED_PROXIES','').split(',')
        return self.client_address[0] in trusted and self.headers.get('X-Forwarded-Proto')=='https'
    def local_dev(self):return os.environ.get('APP_ENV','development')=='development' and ipaddress.ip_address(self.client_address[0]).is_loopback
    def origin_ok(self):
        origin=self.headers.get('Origin','')
        expected=os.environ.get('PUBLIC_ORIGIN','').rstrip('/') or ('https' if self.secure() else 'http')+'://'+self.headers.get('Host','')
        return origin==expected and self.headers.get('Sec-Fetch-Site','same-origin') in ('same-origin','none')
    def reply(self,status,body,ctype='text/html; charset=utf-8',headers=None):
        body=body.encode() if isinstance(body,str) else body
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','same-origin');self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if self.secure():self.send_header('Strict-Transport-Security','max-age=31536000')
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.end_headers();self.wfile.write(body)
    def json(self,status,value,headers=None):self.reply(status,json.dumps(value,ensure_ascii=False),'application/json; charset=utf-8',headers)
    def read_body(self,max_size):
        try:n=int(self.headers.get('Content-Length','0'))
        except ValueError:raise Invalid('Chybí délka požadavku.')
        if n<=0 or n>max_size:raise Invalid('Příliš velký nebo prázdný požadavek.')
        self.connection.settimeout(30)
        return self.rfile.read(n)
    def session(self):
        try:
            cookies=http.cookies.SimpleCookie(self.headers.get('Cookie',''));token=cookies.get('sl_session');token=token.value if token else ''
        except http.cookies.CookieError:return None
        with LOCK:
            for key in list(SESSIONS):
                if SESSIONS[key]['expires']<time.time():SESSIONS.pop(key,None)
            return SESSIONS.get(token)
    def admin_allowed(self):return self.secure() or self.local_dev()
    def do_GET(self):
        path=urlsplit(self.path).path
        if path.startswith('/static/'):
            name=path.removeprefix('/static/')
            if '/' in name or name.startswith('.') or not re.fullmatch(r'[\w.-]+',name):return self.reply(404,'Nenalezeno')
            p=ROOT/'static'/name
            if not p.is_file():return self.reply(404,'Nenalezeno')
            mime={'.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.webp':'image/webp','.woff2':'font/woff2'}.get(p.suffix,'application/octet-stream')
            return self.reply(200,p.read_bytes(),mime)
        if path=='/api/status':return self.json(200,{'canSend':(smtp_ready() or crm_bridge.ready()) and self.secure()})
        if path=='/site-data.js':
            rev,site=content();public={k:site[k] for k in ('pricing','ui','seo','mapBands')};public['revision']=rev
            return self.reply(200,'window.SITE='+json.dumps(public,ensure_ascii=True).replace('<','\\u003c')+';','text/javascript; charset=utf-8')
        if path.startswith('/admin') or path.startswith('/api/admin'):
            if not self.admin_allowed():return self.reply(403,'Administrace vyžaduje HTTPS.')
            session=self.session()
            if path=='/admin':
                if not session:
                    token=secrets.token_urlsafe(32)
                    with LOCK:
                        for k in list(LOGIN_TOKENS):
                            if LOGIN_TOKENS[k]<time.time():LOGIN_TOKENS.pop(k,None)
                        LOGIN_TOKENS[token]=time.time()+600
                    return self.reply(200,'<!doctype html><html lang="cs"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><link rel="stylesheet" href="/static/admin.css"><title>Přihlášení</title><main><h1>Správa webu</h1><p>Přihlášení majitele. Heslo se nastavuje příkazem na serveru; žádné výchozí heslo neexistuje.</p><form action="/api/admin/login" method="post"><input type="hidden" name="csrf" value="'+token+'"><label>Heslo <input type="password" name="password" required autocomplete="current-password" maxlength="256"></label><button>Přihlásit</button></form><a href="/">Zpět na web</a></main></html>')
                return self.reply(200,ROOT.joinpath('templates/admin.html').read_text())
            if not session:return self.json(401,{'error':'Přihlaste se.'})
            if path=='/api/admin/content':
                rev,site=content();return self.json(200,{'revision':rev,'content':site,'csrf':session['csrf']})
            if path=='/api/admin/stats':
                with db() as c:
                    rows=c.execute('SELECT day,page,count FROM views ORDER BY day DESC,page LIMIT 500').fetchall()
                    pending=c.execute('SELECT COUNT(*) FROM crm_pending').fetchone()[0]
                    uncertain=c.execute("SELECT COUNT(*) FROM requests WHERE state='uncertain'").fetchone()[0]
                return self.json(200,{'views':rows,'pendingCRM':pending,'uncertainMail':uncertain})
            if path=='/api/admin/export':
                rev,site=content();return self.json(200,{'revision':rev,'content':site}, {'Content-Disposition':'attachment; filename="obsah-zaloha.json"'})
            return self.json(404,{'error':'Nenalezeno'})
        if path=='/robots.txt':
            origin=os.environ.get('PUBLIC_ORIGIN','').rstrip('/')
            return self.reply(200,'User-agent: *\n'+('Disallow: /admin\nDisallow: /api/\nSitemap: '+origin+'/sitemap.xml\n' if origin else 'Disallow: /\n'),'text/plain')
        if path=='/sitemap.xml':
            origin=os.environ.get('PUBLIC_ORIGIN','').rstrip('/')
            if not origin:return self.reply(404,'Produkční doména zatím není nastavená.')
            return self.reply(200,'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+html.escape(origin+('/' if r=='uvod' else '/'+r))+'</loc></url>' for r in ROUTES)+'</urlset>','application/xml')
        route='uvod' if path=='/' else path.strip('/')
        if path!='/' and path!='/'+route or route not in ROUTES:return self.reply(404,'Stránka nenalezena. <a href="/">Úvod</a>')
        if self.headers.get('DNT')!='1' and self.headers.get('Sec-GPC')!='1':
            with db() as c:c.execute('INSERT INTO views VALUES(?,?,1) ON CONFLICT(day,page) DO UPDATE SET count=count+1',(time.strftime('%Y-%m-%d',time.gmtime()),route))
        rev,site=content();return self.reply(200,render(route,site,rev))
    def do_POST(self):
        try:self.post()
        except Invalid as e:self.json(400,{'error':str(e)})
        except (json.JSONDecodeError,UnicodeError,KeyError,TypeError,AttributeError):self.json(400,{'error':'Neplatný požadavek.'})
        except Exception:self.json(500,{'error':'Požadavek se nepodařilo dokončit. Kontaktujte nás přímo.'})
    def post(self):
        path=urlsplit(self.path).path
        if path=='/api/enquiries':
            if not self.secure():return self.json(403,{'error':'Poptávky přijímáme pouze přes HTTPS.'})
            if not self.origin_ok():return self.json(403,{'error':'Nepovolený původ požadavku.'})
            if not throttle(('enquiry',self.client_address[0]),8,600):return self.json(429,{'error':'Příliš mnoho požadavků. Zkuste to později.'})
            if not (smtp_ready() or crm_bridge.ready()):return self.json(503,{'error':'Odesílání není nakonfigurované. Zavolejte nebo napište přímo e-mailem.'})
            ct=self.headers.get('Content-Type','')
            if not ct.startswith('multipart/form-data;'):raise Invalid('Použijte formulář s přílohami.')
            raw=self.read_body(17*1024*1024)
            msg=BytesParser(policy=policy.default).parsebytes(('Content-Type: '+ct+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+raw)
            if not msg.is_multipart() or msg.defects:raise Invalid('Poškozený formulář.')
            payload=None;files=[]
            for part in msg.iter_parts():
                name=part.get_param('name',header='content-disposition');body=part.get_payload(decode=True)
                if name=='payload' and payload is None:
                    if len(body)>64000:raise Invalid('Příliš dlouhý formulář.')
                    payload=json.loads(body)
                elif name=='attachments':files.append(attachment(part.get_filename() or '',body))
                else:raise Invalid('Neznámá nebo opakovaná část formuláře.')
            if len(files)>10 or sum(len(f[2]) for f in files)>15*1024*1024:raise Invalid('Nejvýše 10 souborů a 15 MB celkem.')
            if not isinstance(payload,dict):raise Invalid('Chybí formulář.')
            kind=payload.get('kind')
            if kind not in ('penb','passport','contact'):raise Invalid('Neplatný formulář.')
            if payload.get('_website'):raise Invalid('Poptávku nelze přijmout.')
            fields=('name','email','phone','address','municipality','propertyNumber','cadastralArea','description','notes')
            for k in fields:
                v=payload.get(k,'')
                if not isinstance(v,str) or len(v)> (10000 if k in ('notes','description') else 500) or '\x00' in v:raise Invalid('Neplatné nebo příliš dlouhé pole.')
                payload[k]=v.strip()
            if not payload['name'] or not re.fullmatch(r'[^\s@<>\r\n]+@[^\s@<>\r\n]+\.[^\s@<>\r\n]+',payload['email']) or len(payload['email'])>254:raise Invalid('Vyplňte jméno a platný e-mail.')
            if kind=='passport' and (not payload['municipality'] or not payload['propertyNumber']):raise Invalid('Vyplňte obec a číslo nemovitosti.')
            if kind=='contact' and (not payload['notes'] or files):raise Invalid('Vyplňte dotaz bez příloh.')
            request_id=payload.get('requestId','')
            if not isinstance(request_id,str) or not re.fullmatch(r'[a-fA-F0-9-]{36}',request_id):raise Invalid('Neplatný identifikátor odeslání.')
            try:uuid.UUID(request_id)
            except ValueError:raise Invalid('Neplatný identifikátor odeslání.')
            payload.pop('sizeLabel', None)
            rev,site=content();result=None
            if kind=='penb':
                result=quote(site['pricing'],payload)
                if payload.get('pricing')!=site['pricing'] or payload.get('quoted')!=result:
                    return self.json(409,{'error':'Ceník nebo kalkulace se změnily. Zkontrolujte novou cenu a odešlete znovu.','pricing':site['pricing']})
            fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()+b''.join(hashlib.sha256(f[2]).digest()+f[0].encode() for f in files)).hexdigest()
            if kind == 'penb':
                size = str(payload['size']).removeprefix('area-')
                labels = 'ui_house_area_sizes' if payload['building'] == 'house' else 'ui_apartment_sizes'
                payload['sizeLabel'] = site['ui'][labels].split('|')[-1 if size == 'custom' else int(size)]
            with LOCK, db() as c:
                c.execute('DELETE FROM requests WHERE created<? AND id NOT IN (SELECT id FROM crm_pending)',(int(time.time())-7*86400,))
                row=c.execute('SELECT fingerprint,state FROM requests WHERE id=?',(request_id,)).fetchone()
                if row:
                    if row[0]!=fingerprint:raise Invalid('Identifikátor byl použit pro jiný obsah.')
                    if row[1]=='sent':return self.json(200,{'ok':True})
                    if row[1]=='queued':return self.json(202,{'ok':True,'queued':True})
                    return self.json(409,{'error':'Tato poptávka se již odesílá nebo je její doručení nejisté. Neodesílejte ji opakovaně; kontaktujte nás přímo.'})
                c.execute('INSERT INTO requests VALUES(?,?,?,?)',(request_id,fingerprint,'sending',int(time.time())))
                if crm_bridge.ready():c.execute('INSERT INTO crm_pending VALUES(?,?,?,0)',(request_id,crm_bridge.pending_body(payload,files,result),int(time.time())+60))
            try:
                if crm_bridge.ready():
                    try:crm_bridge.send(payload,files,result)
                    except Exception:
                        if not smtp_ready():raise
                        send_mail(payload,files,result,site)
                else:send_mail(payload,files,result,site)
            except Exception:
                if crm_bridge.ready():
                    with db() as c:c.execute("UPDATE requests SET state='queued' WHERE id=?",(request_id,))
                    return self.json(202,{'ok':True,'queued':True})
                with db() as c:c.execute("UPDATE requests SET state='uncertain' WHERE id=?",(request_id,))
                return self.json(502,{'error':'Poštovní služba nepotvrdila přijetí. Doručení je nejisté, neopakujte odeslání; kontaktujte nás přímo.'})
            with db() as c:
                c.execute("UPDATE requests SET state='sent' WHERE id=?",(request_id,))
                c.execute('DELETE FROM crm_pending WHERE id=?',(request_id,))
            return self.json(200,{'ok':True})
        if path.startswith('/api/admin/'):
            if not self.admin_allowed() or not self.origin_ok():return self.json(403,{'error':'Vyžadováno HTTPS a stejný původ.'})
            if path=='/api/admin/login':
                if not throttle(('login',self.client_address[0]),5,900):return self.json(429,{'error':'Příliš mnoho pokusů. Zkuste za 15 minut.'})
                fields=parse_qs(self.read_body(4096).decode());token=fields.get('csrf',[''])[0]
                with LOCK:expiry=LOGIN_TOKENS.pop(token,0)
                if expiry<time.time() or not check_password(fields.get('password',[''])[0]):return self.reply(403,'Přihlášení se nezdařilo. <a href="/admin">Zkusit znovu</a>')
                token=secrets.token_urlsafe(32)
                with LOCK:SESSIONS[token]={'csrf':secrets.token_urlsafe(32),'expires':time.time()+3600}
                cookie='sl_session='+token+'; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600'+('; Secure' if self.secure() else '')
                return self.reply(303,'',headers={'Location':'/admin','Set-Cookie':cookie})
            session=self.session()
            if not session or not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),session['csrf']):return self.json(403,{'error':'Neplatná relace nebo CSRF token.'})
            if path=='/api/admin/logout':
                with LOCK:
                    for token,s in list(SESSIONS.items()):
                        if s is session:SESSIONS.pop(token,None)
                return self.json(200,{'ok':True},{'Set-Cookie':'sl_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'})
            if path=='/api/admin/content':
                update=json.loads(self.read_body(2000000));rev,original=content();validate_content(update['content'],original)
                with LOCK,db() as c:
                    current=c.execute('SELECT revision,body FROM content WHERE id=1').fetchone()
                    if update['revision']!=current[0]:return self.json(409,{'error':'Obsah mezitím upravil někdo jiný. Exportujte své změny a načtěte aktuální obsah.'})
                    backup=DATA/'backups';backup.mkdir(exist_ok=True,mode=0o700)
                    (backup/f'content-{current[0]}.json').write_text(current[1]);
                    c.execute('UPDATE content SET revision=revision+1,body=? WHERE id=1',(json.dumps(update['content'],ensure_ascii=False),))
                return self.json(200,{'ok':True,'revision':rev+1})
        self.json(404,{'error':'Nenalezeno'})

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8000);parser.add_argument('--bind',default='127.0.0.1');parser.add_argument('--set-password',action='store_true');args=parser.parse_args();initialize()
    if args.set_password:
        import getpass
        p=getpass.getpass('Nové heslo (min. 14 znaků): ')
        if len(p)<14 or p!=getpass.getpass('Znovu: '):raise SystemExit('Hesla se neshodují nebo je heslo příliš krátké.')
        salt=secrets.token_hex(16)
        with db() as c:c.execute('INSERT OR REPLACE INTO auth VALUES(1,?,?)',(salt,password_hash(p,salt)))
        print('Heslo bezpečně nastaveno.');return
    origin=os.environ.get('PUBLIC_ORIGIN','')
    if origin and (not origin.startswith('https://') or urlsplit(origin).path not in ('','/') or urlsplit(origin).username):raise SystemExit('PUBLIC_ORIGIN musí být HTTPS origin bez cesty.')
    def retry_loop():
        while True:
            try:crm_bridge.retry_pending(db,LOCK)
            except Exception:print('Fronta CRM: kontrola se nezdařila, zůstává uložená pro další pokus.',flush=True)
            time.sleep(30)
    threading.Thread(target=retry_loop,daemon=True).start()
    server=ThreadingHTTPServer((args.bind,args.port),Handler)
    print(f'Server běží na portu {args.port}. Produkční odesílání vyžaduje HTTPS a SMTP.',flush=True)
    server.serve_forever()
if __name__=='__main__':main()
