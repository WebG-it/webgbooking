# extract: runs with the environment prepared like t_v380_decide.py (WGB_ENGINE, WGB_STATE and WGB_DECIDE point to the engine script, the state of the mock and t_v380_decide.py)
import os
src=open(os.environ['WGB_DECIDE'],encoding='utf-8').read(); src=src[:src.index("GONE=")].replace("'30','phone',%d","'30','meet',%d"); exec(src)
ST=os.environ['WGB_STATE']; EN=shlex.split(os.environ['WGB_ENGINE'])
log=lambda:[json.loads(l) for l in open(ST+'/log.jsonl',encoding='utf-8')] if os.path.exists(ST+'/log.jsonl') else []
ev=lambda:json.load(open(ST+'/events.json',encoding='utf-8')) if os.path.exists(ST+'/events.json') else {}
sh=lambda:json.load(open(ST+'/sheet.json',encoding='utf-8'))['tabs']['Prenotazioni'] if os.path.exists(ST+'/sheet.json') else []
row=lambda i:([r for r in sh() if (r[-1] if isinstance(r,list) else '')==str(i) or str(i) in map(str,r[14:15])] or [[]])[0]
def eng(*a):
    r=subprocess.run(EN+['%s=%s'%(m,json.dumps(x)) for m,x in a],capture_output=True,text=True,encoding='utf-8'); o=[json.loads(l) for l in r.stdout.splitlines() if l[:1] in '{[']
    return o if o else [r.stdout[-300:]+r.stderr[-600:]]
par.update(json.loads(sql("select params from jp_extensions where element='com_webgbooking'"))); opt(mail_decide=1)
o=op(); AD=B+'administrator/index.php'; tk=re.search(r'name="([0-9a-f]{32})" value="1"',req(o,AD)[1])[1]
req(o,AD,{'username':os.environ['WGB_ADMIN'],'passwd':os.environ['WGB_ADMIN_PASS'],'option':'com_login','task':'login','return':base64.b64encode(b'index.php').decode(),tk:'1'}); req(o,AD+'?option=com_webgbooking&view=bookings')

n=[0,0]
def ck(t,ok,d=''):
    n[1]+=1; n[0]+=bool(ok)
    if not ok: print('FAIL',t,str(d)[:900])
def since(k): return [l for l in log()[k:] if 'oauth2' not in l['host'] and 'freeBusy' not in l['path']]
G=lambda k:[l for l in since(k) if 'calendar' in l['path']]
W=lambda k:[(l['body'] if isinstance(l['body'],dict) else json.loads(l['body'] or '{}')) for l in since(k) if l['path'].endswith('/hook')]
names=lambda k:[w.get('event') for w in W(k)]
def done(t,i): f=json.loads(q(i,'fx_steps') or '{}'); ck(t+': passi fatti',f and all(v is True for v in f.values()),f)
def mailto(k): return [x[0].strip('<>') for x in mails(k)]
k=len(log()); i,u,*_=book(); ck('richiesta: evento con invitato',G(k)[0]['method']=='POST' and len(G(k)[0]['body']['attendees'])==1,G(k)); ck('richiesta: foglio',row(i)[8:9]==['pending'],row(i)); ck('richiesta: webhook',names(k)==['booking.created'],names(k)); done('richiesta',i)
k=len(log()); m=time.time_ns(); post(key(u),'confirm'); time.sleep(1.5); ck('conferma dalla mail: stato',q(i,'status')=='confirmed'); ck('conferma: foglio',row(i)[8:9]==['confirmed'],row(i)); ck('conferma: webhook una volta',names(k)==['booking.confirmed'],names(k)); ck('conferma: evento non cancellato',not any(l['method']=='DELETE' for l in G(k))); ck('conferma: mail al cliente','cli1@example.invalid' in mailto(m),mailto(m))
k=len(log()); post(key(u),'confirm'); time.sleep(.7); ck('stesso link di nuovo: niente',since(k)==[] ,since(k))
i2,u2,*_=book(); k=len(log()); post(key(u2),'decline'); time.sleep(1.5); ck('rifiuto: stato',q(i2,'status')=='cancelled'); ck('rifiuto: evento tolto',[l['method'] for l in G(k)]==['DELETE'],G(k)); ck('rifiuto: foglio',row(i2)[8:9]==['cancelled'],row(i2)); ck('rifiuto: webhook una volta',names(k)==['booking.cancelled'],names(k))
i3,u3,*_=book(); open(ST+'/google_fail','w').write('delete'); k=len(log()); p=post(key(u3),'decline'); time.sleep(1.5); os.remove(ST+'/google_fail'); ck('rifiuto con Google fermo: annullata lo stesso',q(i3,'status')=='cancelled'); ck('rifiuto con Google fermo: lo dice','Google' in re.sub(r'<style.*?</style>|<[^>]+>','',p,flags=re.S),re.sub(r'<[^>]+>','',p)[-300:])
svc=int(sql("select id from jp_webgbooking_eventtypes where slug='dec-auto'")); d0=time.strftime('%Y-%m-%d',time.localtime(time.time()+5*86400)); s=eng(('slots',{'service':svc,'from':d0}))[0]; day=sorted(s['days'])[0]; a,b=s['days'][day][0],s['days'][day][-1]
k=len(log()); m=time.time_ns(); r=eng(('create',{'service':svc,'operator':0,'date':day,'time':a,'name':'Senza Mail','email':'','phone':'+39 333 1112223','notes':'','notify':True}))[0]; ck('staff senza email: creata',r.get('status')=='ok',r); j=r['id']
ck('senza email: nessun invitato',G(k)[0]['body'].get('attendees',[])==[],G(k)[0]['body']); ck('senza email: foglio',row(j)[3:5]==['Senza Mail',''],row(j)); ck('senza email: webhook',names(k)==['booking.created'] and '""' not in json.dumps([x for x in W(k) if x.get('email')]),W(k)); done('senza email',j); ck('senza email: solo allo staff',set(mailto(m))<={'staff@example.invalid'},mailto(m))
k=len(log()); r=eng(('move',{'id':j,'date':day,'time':b}))[0]; ck('spostata',r.get('status')=='ok' and G(k)[-1]['body']['start']['dateTime'].endswith(b+':00'),(r,G(k))); ck('spostata: foglio',row(j)[2]==b,row(j)); ck('spostata: webhook',names(k)==['booking.rescheduled'],names(k))
k=len(log()); m=time.time_ns(); r=eng(('edit',{'id':j,'in':{'customer_email':'dopo@example.invalid'},'resend':True}))[0]; ck('email aggiunta: evento',r.get('status')=='ok' and G(k)[-1]['body']['attendees']==[{'email':'dopo@example.invalid'}],(r,G(k))); ck('email aggiunta: foglio',row(j)[4]=='dopo@example.invalid',row(j)); ck('email aggiunta: conferma partita','dopo@example.invalid' in mailto(m),mailto(m))
for x in (2,3): ck('reinvio %d'%x,eng(('edit',{'id':j,'in':{},'resend':True}))[0].get('status')=='ok')
m=time.time_ns(); r=eng(('edit',{'id':j,'in':{},'resend':True}))[0]; ck('quarto reinvio fermato',r.get('status')=='limit' and mailto(m)==[],r)
for x in (1,2,3): sql("update jp_webgbooking_bookings set status='pending' where id=%d"%int(i)); k=len(log()); r=eng(('confirm',{'id':int(i)}))[0]; ck('conferma e avvisa %d'%x,r=={'status':'ok','mail':True} and names(k)==['booking.confirmed'],(r,names(k)))
sql("update jp_webgbooking_bookings set status='pending' where id=%d"%int(i)); m=time.time_ns(); k=len(log()); r=eng(('confirm',{'id':int(i)}))[0]; ck('quarta conferma e avvisa fermata',r.get('status')=='limit' and q(i,'status')=='pending' and mailto(m)==[] and since(k)==[],r)
k=len(log()); eng(('edit',{'id':j,'in':{'customer_email':''}})); ck('email tolta: evento senza invitati',G(k)[-1]['body']['attendees']==[],G(k)); ck('email tolta: foglio',row(j)[4]=='',row(j))
sql("update jp_webgbooking_bookings set status='pending' where id=%d"%j); r0=q(j,'resends'); r=eng(('confirm',{'id':j}))[0]; ck('conferma senza email non consuma',r.get('mail')=='none' and q(j,'resends')==r0,r)
k=len(log()); m=time.time_ns(); r=eng(('cancel',{'id':j}))[0]; ck('annullata',r.get('status')=='ok' and [l['method'] for l in G(k)]==['DELETE'],(r,G(k))); ck('annullata: foglio e webhook',row(j)[8]=='cancelled' and names(k)==['booking.cancelled'],(row(j),names(k))); ck('annullata: nessuna mail a indirizzo vuoto',set(mailto(m))<={'staff@example.invalid'},mailto(m))
other=int(sql("select max(id)+50 from jp_webgbooking_operators")); r=eng(('slots',{'service':svc,'from':d0,'op':other}))[0]; ck('chi non svolge il servizio: lo dice',r.get('status')=='invalid' and ('service' in r['message'] or 'servizio' in r['message']),r)
print('GOOGLE %d/%d'%tuple(n))
