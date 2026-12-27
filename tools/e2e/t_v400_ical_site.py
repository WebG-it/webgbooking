import os
# a calendar connected with a link: the panel, the hours that disappear, what happens when it does not answer, addresses that must not be read
import http.server,time,datetime
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_public.py'),encoding='utf-8').read(); exec(src[:src.index("try:\n    c,h=cfg(PG)")])
X='jp_webgbooking_icalfeeds'; mine0=sql("select count(*) from "+X); su=U['t_super']; mg=U['t_mgr']
if mine0!='0': raise SystemExit('ci sono gia\' calendari collegati: non tocco')
body={'x':''}; code={'x':200}; hits=[]; TOK='chiaveprova'+os.urandom(6).hex()
class M(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):
        hits.append(s.path); k=s.path.split('?')[0].strip('/').split('/')[-1]
        if k=='loop': s.send_response(302); s.send_header('Location','/loop'); s.end_headers(); return
        if k=='hop': s.send_response(302); s.send_header('Location','/x'); s.end_headers(); return
        if k=='meta': s.send_response(302); s.send_header('Location','http://169.254.169.254/latest'); s.end_headers(); return
        if k=='huge':
            s.send_response(200); s.end_headers()
            try:
                for _ in range(200): s.wfile.write(b'BEGIN:VCALENDAR\r\n'+b'x'*131072)
            except OSError: pass
            return
        b=body.get(k,body['x']).encode(); s.send_response(code['x']); s.send_header('Content-Type','text/calendar'); s.end_headers(); s.wfile.write(b)
srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),M); threading.Thread(target=srv.serve_forever,daemon=True).start(); Q='http://127.0.0.1:%d/'%srv.server_port
MSG=lambda h:' '.join(x.replace('\\/','/') for x in [re.sub(r'\s+',' ',m.encode().decode('unicode_escape').encode('latin1','replace').decode('utf-8','replace')) for m in re.findall(r'"joomla\.messages":(\[.*?\}\])',h)[:1]])
GP=P+'&view=google'
def go(task,s=su,**d): return s.req(P+'&task=google.'+task,dict(d,**{s.t:'1'}))
def add(url,op=0,title='',s=su): return go('addfeed',s,ical_url=url,ical_operator=op,ical_title=title)
D=datetime.date.today()+datetime.timedelta(days=20)
def free(op,svc=1): j=json.loads(mg.req(P,{'task':'booking.slots','service':svc,'from':D.isoformat(),'days':'10','operator':str(op),mg.t:'1'})[1]); return j.get('days') or {}
ev=lambda uid,d,a,b,x='':'BEGIN:VEVENT\r\nUID:%s\r\nDTSTART;TZID=Europe/Rome:%sT%s00\r\nDTEND;TZID=Europe/Rome:%sT%s00\r\nSUMMARY:Titolo Riservato\r\n%sEND:VEVENT\r\n'%(uid,d.replace('-',''),a,d.replace('-',''),b,x)
cal=lambda *e:'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-WR-CALNAME:Agenda <b>Prova</b>\r\n'+''.join(e)+'END:VCALENDAR\r\n'
def age(sec,err=None): sql("update %s set read_ok=read_ok-%d, tried=tried-%d, failing=if(failing=0,0,failing-%d)"%(X,sec,sec,sec)+('' if err is None else ", error='%s'"%err))
logf=HERE+'/site/administrator/logs/webgbooking.php'
try:
    g=su.req(GP)[1]; t('page: link first, how to find it',0<g.find('id="wgb-ical"')<g.find('Google Calendar</h2>') and g.count('<li>')>=4 and 'COM_WEBGBOOKING' not in g,g.count('<li>'))
    t('page: only who runs the component',mg.req(GP)[0]==403 and U['t_med'].req(GP)[0]==403)
    c0=sql('select count(*) from '+X); t('add: refused to others',add(Q+'x',s=mg)[0]==403 and sql('select count(*) from '+X)==c0)
    r=su.req(P+'&task=google.addfeed',{'ical_url':Q+'x'}); t('add: needs the token of the form',sql('select count(*) from '+X)==c0)
    body['x']=cal()
    # guards, as on a real site
    t('http refused','https://' in MSG(add(Q+'x')[1])); n1=len(hits)
    for u,w in {'https://127.0.0.1:%d/x'%srv.server_port:'rete interna','https://localhost/x.ics':'rete interna','https://169.254.169.254/latest':'rete interna','https://10.0.0.1/a.ics':'rete interna','https://[::1]/a.ics':'rete interna','https://nonesiste.invalid/a.ics':'non esiste','file:///etc/passwd':'Non sembra un link','https://a:b@example.org/x':'Non sembra un link','':'Incolla il link','https://calendar.google.com/calendar/u/0/r':'pagina di Google Calendar','https://calendar.google.com/calendar/embed?src=x':'pagina di Google Calendar'}.items():
        m=MSG(add(u)[1]); t('refused '+u,w in m,m[:200])
    t('nothing was read, nothing saved',len(hits)==n1 and sql('select count(*) from '+X)==c0,hits[n1:])
    opt(webhook_allow_private='1')
    F0={o:free(o) for o in (1,2)}; day=[x for x in sorted(F0[1]) if x in F0[2] and len(F0[1][x])>3 and len(F0[2][x])>3][0]; s1=F0[1][day]; a=s1[1]; hh=a.replace(':',''); e='%02d%s'%(int(hh[:2])+1,hh[2:]); print('giorno',day,'orario',a)
    r=add(Q+'loop'); t('endless redirect','non risponde' in MSG(r[1]),MSG(r[1])); r=add(Q+'huge'); t('too big','troppo grande' in MSG(r[1]),MSG(r[1])); body['web']='<html>entra</html>'; r=add(Q+'web'); t('a page, not a calendar',"non c'è un calendario" in MSG(r[1]),MSG(r[1]))
    code['x']=404; r=add(Q+'x'); t('404','reimpostato' in MSG(r[1]),MSG(r[1])); code['x']=200; t('still nothing saved',sql('select count(*) from '+X)==c0)
    body['x']=cal(ev('uno',day,hh,e)); r=add(Q+'hop?'+TOK,1); t('connected, through a redirect','collegato' in MSG(r[1]) and sql('select operator_id,events,error from '+X)=='1\t1',(MSG(r[1]),sql('select operator_id,events,error from '+X)))
    g=su.req(GP)[1]; t('the name is text, the key is not on the page','&lt;b&gt;Prova&lt;/b&gt;' in g and '<b>Prova' not in g and TOK not in g and TOK not in r[1]); t('state: read, one busy time','30 giorni: 1.' in g)
    d=sql('select url,busy,title from '+X); t('stored encrypted, no titles',d.startswith('g:') and TOK not in d and 'Riservato' not in d)
    f=free(1); t('busy hour not offered, the others are',a not in f[day] and len(f[day])<len(s1) and s1[-1] in f[day],(s1,f.get(day))); t('the colleague is not touched',free(2)==F0[2])
    r=add(Q+'hop?'+TOK,1); t('twice','già collegato' in MSG(r[1]),MSG(r[1]))
    cc,_=cfg(PG); mo=js(V0.req(AJ+'&action=month&from=%s&to=%s&ev=%s'%(day,day,urllib.parse.quote(cc['ev'])))); t('public page: the other one is still free then',(a in mo['days'].get(day,[]))==(a in F0[2][day]),mo)
    # all: both blocked
    body['tutti']=cal(ev('due',day,hh,e)); r=add(Q+'tutti',0,'Per tutti'); f=free(2); t('a calendar for everybody blocks everybody',a not in f[day]); mo=js(V0.req(AJ+'&action=month&from=%s&to=%s&ev=%s'%(day,day,urllib.parse.quote(cc['ev'])))); t('public page: the hour is gone',a not in mo['days'].get(day,[]),mo)
    # cache and fresh read at the moment of booking
    n1=len(hits); free(1); t('a fresh reading is reused',len(hits)==n1); body['x']=body['tutti']=cal(); age(400); f=free(1); t('after five minutes it is read again: the hour is back',a in f[day] and len(hits)>n1)
    body['tutti']=cal(ev('tre',day,'0000','2359')); age(30); cc['form']=[v for k,v in cc.items() if isinstance(v,str) and len(v)>80 and k!='ev'][0]; r=book(V0,cc,date=day,time=a); t('taken in the calendar a moment ago: the booking is refused',r.get('ok') is False and sql("select count(*) from jp_webgbooking_bookings where customer_email='%s'"%EM)=='0',r)
    body['tutti']=cal(); age(30); r=book(V0,cc,date=day,time=a); t('free again: the booking goes in',r.get('ok'),r); i=sql("select max(id) from jp_webgbooking_bookings where customer_email='%s'"%EM); op=int(q(i,'operator_id'))
    # the .ics of the booking, back from the calendar, after a cancellation
    ics=V0.req(r['links']['ics'])[1]; uid=re.search(r'UID:(\S+)',ics)[1]; dm=int(q(i,'duration_min')); mm=int(hh[:2])*60+int(hh[2:])+dm; oe='%02d%02d'%(mm//60,mm%60); body['tutti']=cal(ev(uid,day,hh,oe)); sql("update jp_webgbooking_bookings set status='cancelled' where id="+i); age(400); f=free(op); t('own booking in the calendar does not block after it is cancelled',a in f[day]); body['tutti']=cal(ev(uid,day,s1[-1].replace(':',''),'2359')); age(400); f=free(op); t('own booking moved by hand in the calendar blocks where it is now',s1[-1] not in f[day] and a in f[day]); body['tutti']=cal(ev(uid.replace(uid[8:20],'0'*12),day,hh,e)); age(400); f=free(op); t('a made-up mark blocks as any appointment',a not in f[day])
    # not answering
    body['tutti']=cal(ev('sei',day,hh,e)); age(400); free(1); code['x']=500; age(400); f=free(1); t('no answer: the last good reading holds',f and a not in f[day] and sql("select group_concat(error) from "+X)=='down,down',sql('select error from '+X)); g=su.req(GP)[1]; t('the page says it','ultima lettura riuscita' in g and 'Dopo 6 ore' in g)
    n1=len(hits); free(1); t('not asked again at once',len(hits)==n1); age(22000); f=free(1); t('after six hours nothing is offered',not f,str(f)[:200]); r=js(V0.req(AJ+'&action=month&from=%s&to=%s&ev=%s'%(day,day,urllib.parse.quote(cc['ev'])))); t('public page: closed',not (r.get('days') or {}).get(day),r); t('the page explains',"non propone orari per chi lo usa" in su.req(GP)[1])
    sql("update %s set error='',failing=0,tried=read_ok"%X); f=free(1); t('one failure after a quiet night: the last reading still holds',f and a not in f[day],str(f)[:200]); age(22000); free(1); one=sql('select id from %s where operator_id=1'%X); sql("update %s set operator_id=2,url_hash='x' where operator_id=0"%X); sql("update %s set error='',failing=0,read_ok=unix_timestamp(),tried=read_ok where operator_id=2"%X); f=free(1); g2=free(2); t('one calendar stopped: only its owner',not f and g2,(str(f)[:80],str(g2)[:80])); mo=js(V0.req(AJ+'&action=month&from=%s&to=%s&ev=%s'%(day,day,urllib.parse.quote(cc['ev'])))); t('public page: the colleague is still offered',mo['days'].get(day),mo); sql("update %s set operator_id=0,url_hash='y' where operator_id=2"%X)
    L=open(logf,encoding='utf-8').read(); t('the log names the calendar by number, never the key','numero' in L and TOK not in L)
    code['x']=200; ids=sql('select id from %s order by id'%X).split(); r=go('readfeed',id=ids[0]); t('read now','letto adesso' in MSG(r[1]),MSG(r[1])); go('readfeed',id=ids[1]); f=free(1); t('it answers again: the hours are back',f and a not in f[day])
    r=go('readfeed',id=999); t('read: not there','non è più collegato' in MSG(r[1])); sql("update %s set url='g:AAAA'"%X); r=go('readfeed',id=ids[0]); t('address not readable any more: says what to do','chiave di sicurezza' in MSG(r[1]),MSG(r[1]))
    t('remove: refused to others',go('removefeed',mg,id=ids[0])[0]==403 and sql('select count(*) from '+X)=='2')
    for k in ids: r=go('removefeed',id=k)
    t('removed: everything as before','tolto' in MSG(r[1]) and sql('select count(*) from '+X)=='0' and free(1)==F0[1] and free(2)==F0[2])
finally:
    opt(); sql(clean); sql("delete from "+X); sql("delete from jp_webgbooking_kv where k like 'alert:ical%'"); srv.shutdown()
print('ICAL %d/%d'%(n[1],n[0]))
