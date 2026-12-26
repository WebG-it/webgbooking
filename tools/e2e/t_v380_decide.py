# Confirm or decline a request from the email of the staff: the link, what it can and cannot do, what is told and logged.
# Needs a Joomla 6 of its own (it empties the bookings) that sends mail to a folder of .eml files:
#   WGB_URL http://127.0.0.1:8093/  WGB_MAIL folder  WGB_SQL "mariadb.exe ... joomla"  WGB_ADMIN user  WGB_ADMIN_PASS password
#   WGB_SITE_KEY the made-up value given to 'secret' on that test site (cli: config:set secret=...), to sign links of other times
import os,re,json,time,glob,base64,html as H,shlex,subprocess,email,email.policy,hmac,hashlib,http.cookiejar,urllib.parse,urllib.request,urllib.error
B=os.environ['WGB_URL']; MD=os.environ['WGB_MAIL']; Q=shlex.split(os.environ['WGB_SQL']); F=B+'index.php'; A=F+'?option=com_ajax&group=system&plugin=webgbooking'
def sql(q):
    r=subprocess.run(Q+['-Ne',q],capture_output=True,text=True,encoding='utf-8')
    if r.returncode: raise SystemExit(r.stderr)
    return r.stdout.strip()
op=lambda:urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def req(o,u,d=None,method=None,h={}):
    try: r=o.open(urllib.request.Request(u,data=urllib.parse.urlencode(d).encode() if d is not None else None,headers=h,method=method),timeout=60); return r.status,r.read().decode('utf-8','replace'),r.headers
    except urllib.error.HTTPError as e: return e.code,e.read().decode('utf-8','replace'),e.headers
n=[0,0]
def t(name,c,x=''):
    n[0]+=1
    if c: n[1]+=1
    else: print('FAIL',name,str(x)[:400])
par=json.loads(sql("select params from jp_extensions where element='com_webgbooking'") or '{}')
def store(p): sql("update jp_extensions set params='%s' where element='com_webgbooking'"%json.dumps(p).replace('\\','\\\\').replace("'","\\'"))
def opt(**k): store({**par,'limit_ip_hour':500,'notify_email':'staff@example.invalid','work_days':['0','1','2','3','4','5','6'],'window_days':'30',**k})
sql("delete from jp_webgbooking_bookings"); sql("delete from jp_webgbooking_kv where k in ('staff_root','decide_since') or k like 'decided:%'"); sql("delete from jp_webgbooking_eventtypes where slug like 'dec-%'")
for s,m in(('dec-man',1),('dec-auto',0)): sql("insert into jp_webgbooking_eventtypes (slug,title,state,listed,duration,location,confirm_manual,created,modified) values ('%s','Prova %s',1,1,'30','phone',%d,now(),now())"%(s,s,m))
seq=[0]
def mails(since):
    out=[]
    for f in sorted(glob.glob(MD+'/*.eml')):
        if int(os.path.basename(f)[:-4])>since:
            m=email.message_from_bytes(open(f,'rb').read(),policy=email.policy.default); g=lambda k:(lambda p:p.get_content() if p else '')(m.get_body((k,)))
            out.append((m['X-Rcpt'],m['Subject'],H.unescape(g('html'))+'\n'+g('plain'),m.as_string()))
    return out
def book(slug='dec-man',host=None):
    o=op(); seq[0]+=1; who='cli%d@example.invalid'%seq[0]; hd={'Host':host} if host else {}; t0=time.time_ns()
    pg=req(o,F+'?option=com_webgbooking&view=book&event='+slug)[1]; m=re.search(r'data-wgb="([^"]+)"',pg)
    if not m: raise SystemExit('no booking page: '+re.sub(r'<[^>]+>|\s+',' ',pg)[:300])
    c=json.loads(H.unescape(m[1])); form=c.get('form') or [v for k,v in c.items() if isinstance(v,str) and len(v)>80 and k!='ev'][0]
    nx=json.loads(req(o,A+'&format=json&action=next&ev='+urllib.parse.quote(c['ev']))[1]); tk=json.loads(req(o,A+'&format=json&action=token')[1])['token']
    d={'action':'book','name':'Cliente <b>%d</b>'%seq[0],'email':who,'phone':'011 0000099','privacy':'1','form':form,'ev':c['ev'],'date':nx['date'],'time':nx['time'],'notes':'nota riservata',tk:'1'}
    r=json.loads(req(o,A+'&format=json&action=book',d,h=hd)[1]); i=sql("select ifnull(max(id),0) from jp_webgbooking_bookings where customer_email='%s'"%who)
    if not r.get('ok'): raise SystemExit('book: %s'%r)
    ms=[]
    for _ in range(24):
        ms=mails(t0)
        if [x for x in ms if 'staff@' in x[0]] and [x for x in ms if who in x[0]]: break
        time.sleep(.25)
    st=[x for x in ms if 'staff@' in x[0]]; cu=[x for x in ms if who in x[0]]
    l=re.search(r'(https?://[^\s"<>]+?action=decide&key=[\w.-]+)',st[0][2] if st else ''); return i,(l[1] if l else ''),st,cu,who
q=lambda i,f:sql("select ifnull(%s,'') from jp_webgbooking_bookings where id=%s"%(f,i))
key=lambda u:u.split('key=')[-1]
PO=A+'&format=html&action=decide'
def post(k,do): return req(op(),PO,{'key':k,'do':do})[1]
def last(i): return sql("select message_language_key from jp_action_logs where extension='com_webgbooking.booking' and item_id=%s order by id desc limit 1"%i)
GONE='Nothing to decide'
try:
    opt(); i,u,st,cu,w=book(); t('option off: no link',st and u=='' and q(i,'status')=='pending',(len(st),u,q(i,'status')))
    opt(mail_decide=1); i,u,st,cu,w=book(); t('on, but the address is not known yet: no link',st and u=='',u)
    # who manages the bookings opens the administration: the site knows its address
    o=op(); AD=B+'administrator/index.php'; tk=re.search(r'name="([0-9a-f]{32})" value="1"',req(o,AD)[1])[1]
    req(o,AD,{'username':os.environ['WGB_ADMIN'],'passwd':os.environ['WGB_ADMIN_PASS'],'option':'com_login','task':'login','return':base64.b64encode(b'index.php').decode(),tk:'1'})
    adm=o; req(adm,AD+'?option=com_webgbooking&view=bookings'); r=sql("select v from jp_webgbooking_kv where k='staff_root'"); t('address remembered',r==B,r)
    sql("update jp_webgbooking_kv set v='https://sicuro.example/' where k='staff_root'"); req(adm,AD+'?option=com_webgbooking&view=bookings'); r=sql("select v from jp_webgbooking_kv where k='staff_root'"); t('never from https back to http',r=='https://sicuro.example/',r); sql("update jp_webgbooking_kv set v='%s' where k='staff_root'"%B)
    t('the setting is in the options','jform[mail_decide]' in req(o,AD+'?option=com_config&view=component&component=com_webgbooking')[1])

    i,u,st,cu,w=book(); t('link in the email of the staff',u.startswith(B) and key(u).startswith(i+'.'),u)
    t('panel link still there','view=booking&id='+i in st[0][2]); t('never in the email of the customer',cu and 'action=decide' not in cu[0][2] and key(u) not in cu[0][2])
    mt=q(i,'manage_token'); t('not the key of the customer',mt not in st[0][2])
    sql("update jp_webgbooking_bookings set customer_name='Cliente <b>X</b>' where id="+i); s0=q(i,'concat(status,updated,seq)')
    for _ in range(3): s,g,hd=req(op(),u)
    req(op(),u,method='HEAD'); req(op(),u+'&do=confirm'); t('opening it changes nothing',q(i,'concat(status,updated,seq)')==s0 and 'value="confirm"' in g,g[-600:])
    t('page: escaped, no contacts nor notes','Cliente &lt;b&gt;X' in g and '<b>X' not in g and w not in g and '0000099' not in g and 'riservata' not in g and mt not in g)
    t('page: not kept, not framed, no referrer','no-store' in hd.get('Cache-Control','') and hd.get('X-Frame-Options')=='DENY' and hd.get('Referrer-Policy')=='no-referrer',hd)
    t('page: no untranslated text','PLG_SYSTEM' not in g)
    k=key(u); a,b,c=k.split('.')
    bad={'customer key':mt,'empty':'','changed signature':a+'.'+b+'.'+('A' if c[0]!='A' else 'B')+c[1:],'other booking':str(int(a)-1)+'.'+b+'.'+c,'later date':a+'.'+str(int(b)+9)+'.'+c,'cut':k[:-1],'newline':k+'\n','quote':a+"' or 1=1.",
        'plain hash':a+'.'+b+'.'+base64.urlsafe_b64encode(hashlib.sha256((a+b).encode()).digest()).decode().rstrip('=')}
    for nm,x in bad.items(): t('refused: '+nm,GONE in post(x,'confirm') and q(i,'status')=='pending')
    x=req(op(),u,{'do':'confirm'})[1]; t('the key in the address does not decide',GONE in x and q(i,'status')=='pending')
    post(k,'other'); t('unknown action: nothing',q(i,'status')=='pending')
    opt(mail_decide=0); t('option turned off: links stop',GONE in post(k,'confirm') and q(i,'status')=='pending'); opt(mail_decide=1)
    t0=time.time_ns(); x=post(k,'confirm'); t('confirmed',q(i,'status')=='confirmed' and 'Appointment confirmed' in x,x[-300:]); time.sleep(.5); m=mails(t0); sj=[y[:2] for y in m]
    t('customer told once',len([y for y in m if w in y[0]])==1,sj); t('staff told, from the email',any('staff@' in y[0] and 'Confirmed from the email' in y[1] for y in m) and 'from the panel' not in str(sj),sj); t('no new link',not [y for y in m if 'action=decide' in y[2]])
    t('logged as from the email',last(i)=='COM_WEBGBOOKING_LOG_STATUS_MAIL',last(i))
    t0=time.time_ns(); x=post(k,'decline'); t('used: it does not decline afterwards',GONE in x and q(i,'status')=='confirmed' and GONE in post(k,'confirm')); time.sleep(.3); t('used: no more emails',not mails(t0))
    sql("update jp_webgbooking_bookings set status='pending' where id="+i); t('back on hold from the panel: the old link stays dead',GONE in post(k,'confirm') and q(i,'status')=='pending')

    i,u,st,cu,w=book(); t0=time.time_ns(); x=post(key(u),'decline'); time.sleep(.5); m=mails(t0); sj=[y[:2] for y in m]
    t('declined',q(i,'status')=='cancelled' and 'Request declined' in x,x[-300:]); t('declined: customer told once',len([y for y in m if w in y[0]])==1,sj); t('declined: staff told',any('Declined from the email' in y[1] for y in m),sj)
    t('declined: logged',last(i)=='COM_WEBGBOOKING_LOG_CANCELLED_MAIL',last(i)); t('declined: not twice',GONE in post(key(u),'decline'))

    # two servers on the same site: confirm and decline in the same instant, one wins and the customer gets one answer
    if os.environ.get('WGB_URL2'):
        import threading
        for k2 in range(3):
            i,u,st,cu,w=book(); g=threading.Barrier(2); R={}; t0=time.time_ns()
            def go(nm,base,do):
                o=op(); g.wait(); R[nm]=req(o,PO.replace(B,base),{'key':key(u),'do':do})[1]
            T=[threading.Thread(target=go,args=a) for a in(('a',B,'confirm'),('b',os.environ['WGB_URL2'],'decline' if k2 else 'confirm'))]; [x.start() for x in T]; [x.join() for x in T]; time.sleep(.5)
            t('at the same time %d: one decides'%k2,sum(GONE in x for x in R.values())==1,[re.sub(r'<[^>]+>',' ',x)[-160:] for x in R.values()]); m=[y for y in mails(t0) if w in y[0]]; t('at the same time %d: one answer to the customer'%k2,len(m)==1,[y[:2] for y in m])
    # paid: who declines is told of the refund
    i,u,*_=book(); sql("update jp_webgbooking_bookings set payment_status='paid',amount_cents=2900,currency='EUR' where id="+i); x=post(key(u),'decline'); t('paid and declined: the refund is asked for','refund has to be made' in x and '29' in x,x[-300:])
    # the site wrote its own email, with and without the block of the panel
    for nm,tx in(('with the panel button','<p>Testo mio {name}</p>{backend_button}'),('without blocks','<p>Testo mio {name}</p>')):
        sql("delete from jp_webgbooking_emailtexts where email_key='staff_new'"); sql("insert into jp_webgbooking_emailtexts (email_key,lang,data) values ('staff_new','en-GB','%s')"%json.dumps({'text':tx}))
        i,u,st,*_=book(); t('own text '+nm+': the link is there',u.startswith(B) and 'Testo mio' in st[0][2] and '{decide' not in st[0][2],u)
    sql("delete from jp_webgbooking_emailtexts where email_key='staff_new'")
    # off and on again, with the administrator's page after each saving: the links sent before stay dead
    i,u,*_=book(); opt(mail_decide=0); req(adm,AD+'?option=com_webgbooking&view=bookings'); opt(mail_decide=1); time.sleep(1.1); req(adm,AD+'?option=com_webgbooking&view=bookings'); t('option off and on: old links dead',GONE in post(key(u),'confirm') and q(i,'status')=='pending')
    # decided from the panel, then back on hold: the link of the first email stays dead
    i,u,*_=book(); h=req(adm,AD+'?option=com_webgbooking&view=bookings')[1]; k3=re.search(r'name="([0-9a-f]{32})" value="1"',h)[1]
    for task in('confirm','setpending'): req(adm,AD+'?option=com_webgbooking&view=bookings',{'task':'booking.'+task,'cid[]':i,'boxchecked':'1',k3:'1'})
    t('panel: confirmed and back on hold',q(i,'status')=='pending' and sql("select count(*) from jp_action_logs where extension='com_webgbooking.booking' and item_id="+i)>='2'); t('panel: the old link stays dead',GONE in post(key(u),'decline') and q(i,'status')=='pending')
    # the customer moves the request: new email with a new link, the old one is dead even back on the same hour
    i,u,st,cu,w=book(); d0,h0=q(i,'booking_date'),q(i,'booking_time')[:5]; t0=time.time_ns(); o=op(); r=''
    for hh in[x for x in('%02d:%s'%(a,b) for a in range(9,20) for b in('00','30')) if x!=h0]:   # the other bookings of this test are on the same day
        r=req(o,A+'&format=json&action=reschedule',{'action':'reschedule','token':q(i,'manage_token'),'date':d0,'time':hh})[1]
        if q(i,'booking_time')[:5]==hh: break
    for _ in range(24):
        m=[y for y in mails(t0) if 'staff@' in y[0]]
        if m: break
        time.sleep(.25)
    l=re.search(r'(https?://[^\s"<>]+?action=decide&key=[\w.-]+)',m[0][2] if m else ''); t('moved by the customer: a new link',bool(l),(r[:200],[y[:2] for y in m]))
    sql("update jp_webgbooking_bookings set booking_date='%s',booking_time='%s' where id=%s"%(d0,h0,i)); t('moved and back on the same hour: the first link is dead',GONE in post(key(u),'confirm')); sql("update jp_webgbooking_bookings set booking_time='%s' where id=%s"%(hh,i)); t('the new link decides','Appointment confirmed' in post(key(l[1]) if l else '','confirm') and q(i,'status')=='confirmed')
    # emails to the customer off: the page says so and confirming sends nothing
    i,u,st,cu,w=book(); sql("update jp_webgbooking_bookings set cust_cfg='{\"on\":false}' where id="+i); g=req(op(),u)[1]; t0=time.time_ns(); x=post(key(u),'confirm'); time.sleep(.5); t('customer emails off: said and done','are off for this service' in g and 'NOT sent' not in x and not [y for y in mails(t0) if w in y[0]],x[-300:])
    # a forged Host on the decision itself: the emails that follow keep the address of the site
    i,u,st,cu,w=book(); t0=time.time_ns(); req(op(),PO,{'key':key(u),'do':'confirm'},h={'Host':'evil.example'}); time.sleep(.5); m=[y for y in mails(t0) if w in y[0]]; t('forged Host on the decision: not in the emails',m and 'evil.example' not in m[0][2],re.findall(r'https?://evil[^\s"<>]+',m[0][2] if m else '')[:3])
    i,u,*_=book(); sql("update jp_webgbooking_bookings set booking_time='23:30' where id="+i); t('moved: the old link is dead',GONE in post(key(u),'confirm') and q(i,'status')=='pending')
    i,u,*_=book(); sql("update jp_webgbooking_bookings set status='cancelled' where id="+i); t('cancelled by the customer: dead',GONE in post(key(u),'confirm') and q(i,'status')=='cancelled')
    # time: links signed as the site does, for other moments
    sec=os.environ['WGB_SITE_KEY']
    def mint(i,at):
        w=json.dumps(['decide',int(i),at,int(q(i,'seq') or 0),q(i,'booking_date'),q(i,'booking_time')[:5],q(i,'manage_token')],separators=(',',':')); kk=hmac.new(sec.encode(),b'webgbooking/staff-decide/v1',hashlib.sha256).digest()
        return '%s.%d.%s'%(i,at,base64.urlsafe_b64encode(hmac.new(kk,w.encode(),hashlib.sha256).digest()).decode().rstrip('='))
    i,u,*_=book(); at=int(key(u).split('.')[1]); t('the test signs like the site',mint(i,at)==key(u)); now=int(time.time())
    t('older than 7 days: dead',GONE in post(mint(i,now-7*86400-5),'confirm') and q(i,'status')=='pending'); t('from the future: dead',GONE in post(mint(i,now+3600),'confirm') and q(i,'status')=='pending')
    sql("update jp_webgbooking_bookings set booking_date='2026-01-10' where id="+i); t('appointment started: dead',GONE in post(mint(i,now-5),'confirm') and q(i,'status')=='pending')
    # a forged Host in the request of a visitor never moves the link elsewhere
    i,u,st,*_=book(host='evil.example'); t('forged Host: the link goes to the real site',u.startswith(B) and not re.search(r'evil\.example[^\s"<>]*action=decide',st[0][2]),u)
    i,u,st,*_=book('dec-auto'); t('service without approval: no link',st and u=='' and q(i,'status')=='confirmed',u)
finally:
    store(par)
print('%d/%d'%(n[1],n[0]))
