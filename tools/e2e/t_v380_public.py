import os
# the public page: first free day, errors next to the field, rules to move or cancel, the end page, the elements for YOOtheme
import html as H,datetime
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl.py'),encoding='utf-8').read(); exec(src[:src.index("t('asset parent is the component'")])
F='http://127.0.0.1:8092/index.php'; AJ=F+'?option=com_ajax&group=system&plugin=webgbooking&format=json'; EM='wgbpub@example.invalid'
V0=S(); clean="delete from jp_webgbooking_bookings where customer_email='%s'"%EM; sql(clean)
par=sql("select params from jp_extensions where element='com_webgbooking'")
def opt(**k):
    p=json.loads(par); p.update(k); sql("update jp_extensions set params='%s' where element='com_webgbooking'"%json.dumps(p,ensure_ascii=True).replace('\\','\\\\').replace("'","\\'"))
def cfg(u,s=None): h=(s or V0).req(u)[1]; return json.loads(H.unescape(re.search(r'data-wgb="([^"]+)"',h)[1])),h
def js(r):
    try: return json.loads(r[1])
    except Exception: return {'raw':r[1][:200]}
PG=F+'/prenota/visita'
def book(s,c,**k):
    tk=js(s.req(AJ+'&action=token')); d={'action':'book','name':'Prova Pubblica','email':EM,'phone':'011 0000099','privacy':'1','form':c.get('form') or c.get('formToken') or c.get('sig') or '','ev':c.get('ev',''),'operator':'0','tz':'Europe/Rome'}
    if tk.get('token'): d[tk['token']]='1'
    d.update(k); return js(s.req(AJ+'&action=book',d))
q=lambda i,f:sql("select ifnull(%s,'') from jp_webgbooking_bookings where id=%s"%(f,i))
try:
    c,h=cfg(PG); t('config: opens on the first day',c.get('openFirst') and c.get('window',0)>0 and 'policy' in c,{k:c.get(k) for k in('openFirst','window','phone','policy')})
    fk=[k for k in c if isinstance(c[k],str) and len(c[k])>80]; print('signed keys',fk); c['form']=c.get('form') or c.get(([k for k in fk if k!='ev'] or [''])[0],'')
    nx=js(V0.req(AJ+'&action=next&ev='+urllib.parse.quote(c['ev']))); t('next: a day and a time',nx.get('ok') and re.match(r'\d{4}-\d\d-\d\d$',nx['date']),nx)
    mo=js(V0.req(AJ+'&action=month&from=%s&to=%s&ev=%s'%(nx['date'][:8]+'01',nx['date'][:8]+'28' if nx['date'][8:]<'28' else nx['date'],urllib.parse.quote(c['ev'])))); t('next: the first of the month too',sorted(mo['days'])[0]==nx['date'] and mo['days'][nx['date']][0]==nx['time'],(nx,sorted(mo['days'])[:2]))
    t('next without a signature: refused or the default, never an error','raw' not in js(V0.req(AJ+'&action=next&ev=zzz')))
    w=dict(date=nx['date'],time=nx['time'])
    for f,k in(('name',{'name':''}),('email',{'email':'no'}),('privacy',{'privacy':'0'}),('phone',{'phone':''})): r=book(V0,c,**dict(w,**k)); t('error on '+f,r.get('ok') is False and r.get('field')==f and len(r.get('message',''))>8,r)
    r=book(V0,c,**w); L=r.get('links') or {}; t('booked, with links',r.get('ok') and all(L.get(k) for k in('google','ics','manage')),r)
    i=sql("select max(id) from jp_webgbooking_bookings where customer_email='%s'"%EM); M=L.get('manage','')
    x=V0.req(L['ics'])[1]; t('ics','BEGIN:VEVENT' in x and 'DTSTART' in x and 'text/html' not in x,x[:200]); t('ics with a wrong key: nothing','BEGIN:VEVENT' not in str(V0.req(re.sub(r'token=.*','token=abc',L['ics']))[1]))
    a=V0.req(M)[1]; t('manage page: cancel asks, with a reason','id="cancel"' in a and 'name="reason"' in a and 'openFirst' in a)
    t('no key in sight','PLG_SYSTEM_WEBGBOOKING' not in a+h)
    fa=H.unescape(re.search(r'<form method="post" action="([^"]+)"',a)[1]); tk=q(i,'manage_token')
    opt(cancel_hours=2400,contact_phone='011 5550000'); b=V0.req(M)[1]; t('too late: no form, the number to call','name="reason"' not in b and '011 5550000' in b,H.unescape(re.sub(r'<[^>]+>',' ',b))[-400:])
    V0.req(fa,{'token':tk,'reason':'x'}); t('too late: a post changes nothing',q(i,'status')=='confirmed',q(i,'status'))
    c2,_=cfg(PG); t('rule told before booking','2400' in str(c2['policy'].get('free')),c2['policy'])
    opt(open_first=0); c3,_=cfg(PG); t('option off: page as before',not c3['openFirst'])
    opt()
    V0.req(fa,{'token':tk,'reason':'Prova <b>motivo</b> '+'z'*600}); t('cancelled with the reason',q(i,'status')=='cancelled' and q(i,'cancel_reason').startswith('Prova') and len(q(i,'cancel_reason'))<=500,(q(i,'status'),q(i,'cancel_reason')[:60]))
    su=U['t_super']; k=su.req(P+'&view=booking&id='+i)[1]; g=su.req(V('agenda','&layout=booking&id='+i))[1]
    t('reason in the card, escaped','Prova &lt;b&gt;motivo' in k or ('Prova motivo' in k)); t('reason in the panel of the agenda',('Prova &lt;b&gt;motivo' in g or 'Prova motivo' in g) and 'F_CANCEL_WHY' not in g)
    lg=sql("select message from jp_action_logs where extension='com_webgbooking.booking' and item_id=%s order by id desc limit 1"%i); t('reason not in the log','motivo' not in lg and lg!='',lg)
    r=book(V0,c,**w); i2=sql("select max(id) from jp_webgbooking_bookings where customer_email='%s'"%EM); r and t('old cancel form: token only',r.get('ok') and (V0.req(re.sub('token=[^&]*','token='+q(i2,'manage_token'),fa),{'token':q(i2,'manage_token')}) and q(i2,'status')=='cancelled'),r)
    for ph in('0','1'): pass
    # the guest: per service, and never in the sector of the clinics
    sid=sql("select id from jp_webgbooking_eventtypes where slug='visita'"); g0=sql("select allow_guest from jp_webgbooking_eventtypes where id=%s"%sid); GU='guest@example.invalid'
    ET='http://127.0.0.1:8092/administrator/index.php?option=com_webgbooking&task=eventtype.edit&id='+sid
    try:
        for on in ('0','1'): sql("update jp_webgbooking_eventtypes set allow_guest=%s where id=%s"%(on,sid)); t('guest of the service '+on,cfg(PG)[0]['allowGuest'] is (on=='1'))
        t('guest: the switch is in the service','jform[allow_guest]' in su.req(ET)[1])
        for sec,want in (('generic',GU),('clinic','')):
            sql(clean); opt(sector=sec); c4,_=cfg(PG); t('guest shown, '+sec,c4['allowGuest'] is (sec=='generic')); c4['form']=c['form']
            nx4=js(V0.req(AJ+'&action=next&ev='+urllib.parse.quote(c4['ev']))); r=book(V0,c4,date=nx4['date'],time=nx4['time'],guest=GU); i4=sql("select max(id) from jp_webgbooking_bookings where customer_email='%s'"%EM)
            t('guest kept or left out, '+sec,r.get('ok') and (q(i4,'guest_email') or '')==want,(r,q(i4,'guest_email')))
            d=su.req('http://127.0.0.1:8092/administrator/index.php?option=com_webgbooking&view=booking&id='+i4)[1]; t('guest in the edit window, '+sec,('booking[guest_email]' in d)==(want!='') and 'booking[customer_name]' in d)
        t('clinic: no switch in the service','jform[allow_guest]' not in su.req(ET)[1])
    finally:
        opt(); sql("update jp_webgbooking_eventtypes set allow_guest=%s where id=%s"%(g0,sid))
    aid=sql("select id from jp_content where alias='prova-elementi'")
    if aid:
        y=V0.req(F+'?option=com_content&view=article&id=%s&templateStyle=13'%aid)[1]; t('elements on a YOOtheme page',y.count('data-wgb-first')>=1 and 'wgb-services' in y and 'wgb-providers' in y and y.count('data-wgb="')==4,(y.count('data-wgb-first'),y.count('data-wgb="')))
        pv=y[y.index('wgb-providers'):]; t('providers: no email, no phone out',not re.search(r'mailto:|tel:|\w@\w+\.\w',pv[:pv.index('</section>')] if '</section>' in pv else pv[:6000]))
        ln=[H.unescape(u) for u in re.findall(r'class="el-link[^"]*" href="([^"]+)"',y)]; bad=[u for u in ln if V0.req(u if u.startswith('http') else 'http://127.0.0.1:8092'+u)[0]!=200]; t('every link opens',ln and not bad,(ln,bad))
finally:
    opt(); sql(clean)
print('PUB %d/%d'%(n[1],n[0]))
