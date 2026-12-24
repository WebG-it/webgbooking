import os
# the page of a booking: edit, move (also to another operator), free times, notes, and who is already known
import json,html as H
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl.py'),encoding='utf-8').read(); exec(src[:src.index("t('asset parent is the component'")])   # who logs in; no API here, so no token
mg=U['t_mgr']; ORD=lambda v:P+'&task=pack.submit&pack=studio&view='+v
start=int(sql('select ifnull(max(id),0) from jp_action_logs'))
def logs(i,x=''): return [l.split('\t') for l in sql("select message_language_key,user_id,message,extension from jp_action_logs where id>%d and extension like 'com_webgbooking%%' and item_id=%d %s order by id"%(start,i,x)).splitlines()]
def last(i): r=logs(i); return r[-1] if r else ['','','','']
import datetime
NM='Zeno Riservato'; EM='zeno.riservato@example.invalid'; TEL='+39 333 999 8887'; V=lambda i:P+'&view=booking&id=%d'%i
js=lambda r:json.loads(r[1]) if r[1][:1]=='{' else {'raw':r[1][:200],'code':r[0]}
q=lambda i,f:sql("select ifnull(%s,'') from jp_webgbooking_bookings where id=%d"%(f,i)).strip('\n')
clean="delete from jp_webgbooking_bookings where customer_email like '%zeno.riservato@example.invalid' or customer_name like '%iservato%'"
sql(clean)
d0=datetime.date(2027,1,12)
def people(s,x): return js(s.req(P,{'task':'booking.people','q':x,s.t:'1'})).get('people',[])
def slots(s,i,f,days=7,op=0): return js(s.req(P,{'task':'booking.slots','id':i,'from':f,'days':days,'operator':op,s.t:'1'}))
def save(s,i,mark=None,resend=0,**kw):
    if mark is None:
        m=re.search(r'name="mark" value="(\w+)"',s.req(V(i))[1]); mark=m[1] if m else ''
    return s.req(P,dict({'task':'booking.save','id':i,'mark':mark,'resend':resend,s.t:'1'},**{'booking[%s]'%k:v for k,v in kw.items()}))
def move(s,i,d,tm,op=0,notify=0): return s.req(P,{'task':'booking.move','id':i,'date':d,'time':tm,'operator':op,'notify':notify,s.t:'1'})
def new(s,d,tm,name=NM,email=EM,tel=TEL,op='2',svc='1'):
    a=int(sql('select max(id) from jp_webgbooking_bookings')); r=s.req(ORD('agenda'),{'action':'booking.create','service':svc,'operator':op,'date':d,'time':tm,'name':name,'email':email,'phone':tel,'notes':'','internal':'',s.t:'1'}); b=int(sql('select max(id) from jp_webgbooking_bookings')); return b if b>a else 0
try:
    way=sql("select concat(id,'|',location) from jp_webgbooking_eventtypes where id=1") if sql("show columns from jp_webgbooking_eventtypes like 'location'") else '1'
    b=new(mg,'2027-01-12','10:00',svc='1|phone') or new(mg,'2027-01-12','10:00',svc=way) or new(mg,'2027-01-12','10:00'); t('created',b>0); assert b
    h=mg.req(V(b))[1]; t('page',all('id="%s"'%x in h for x in('wgbMove','wgbEdit','wgbCancel')) and 'COM_WEBGBOOKING' not in re.sub(r'<script.*?</script>','',h,flags=re.S) and '%customer' not in h,re.findall(r'COM_WEBGBOOKING\w+',h)[:5]); t('two operators to choose',h.count('<option value="')>=2 and 'wgbMoveOp' in h)
    t('future: no "came"','value="booking.complete"' not in h)
    # edit
    save(mg,b,customer_name='Zeno  <b>Riservato</b>',customer_phone='333 999 8886',notes='allergico'); t('edit',(q(b,'customer_name'),q(b,'customer_phone'),q(b,'notes'))==('Zeno  Riservato','333 999 8886','allergico'),q(b,'customer_name'))
    l=last(b); t('edit in the log',l[0].endswith('EDITED_STAFF') and 'allergico' not in l[2] and '8886' not in l[2],l)
    n0=len(logs(b)); save(mg,b,notes='allergico'); t('nothing changed: no line',len(logs(b))==n0)
    h0=save(mg,b,customer_email='non-valida')[1]; t('what was typed comes back, once','value="non-valida"' in h0 and 'data-wgb-now' in h0); h=mg.req(V(b))[1]; t('bad email refused',q(b,'customer_email')==EM); save(mg,b,customer_name='  '); t('empty name refused',q(b,'customer_name')!='')
    save(mg,b,mark='0'*40,customer_name='Altro'); t('changed meanwhile: refused',q(b,'customer_name')!='Altro')
    save(mg,b,internal_notes='segreta'); l=last(b); t('note',q(b,'internal_notes')=='segreta' and l[0].endswith('NOTE_STAFF') and 'segreta' not in l[2],l)
    k0=q(b,'manage_token'); save(mg,b,customer_email='x.'+EM); t('email without resend: the old link stops',q(b,'manage_token')!=k0 and q(b,'customer_email')=='x.'+EM); k0=q(b,'manage_token'); save(mg,b,resend=1,customer_email=EM); t('message in the language of who works','COM_WEBGBOOKING' not in re.sub(r'<script(?! type="application/json").*?</script>','',save(mg,b,notes='altro')[1],flags=re.S)); t('email with resend: new link',len(q(b,'manage_token'))==32 and q(b,'manage_token')!=k0)
    save(mg,b,status='cancelled',id='1',booking_date='2027-02-02'); t('only the listed fields',(q(b,'status'),q(b,'booking_date'))==('confirmed','2027-01-12'))
    c=mg.req(P,{'task':'booking.save','id':b,'booking[customer_name]':'Senza Token'})[0]; t('no token: refused',q(b,'customer_name')!='Senza Token',c)
    # free times and move
    s=slots(mg,b,'2027-01-11'); days=s.get('days',{}); t('free times',s.get('ok') and len(days)>=4 and '10:00' not in days.get('2027-01-12',[]),str(s)[:200])
    d=sorted(days)[-1]; T0=days[d]; move(mg,b,d,T0[1]); t('move',q(b,"concat(booking_date,booking_time)")==d+T0[1]); t('then that time is not offered',T0[1] not in slots(mg,b,'2027-01-11')['days'].get(d,[]))
    o=slots(mg,b,'2027-01-11',7,1); t('free times of the other operator',o.get('ok') and o['days'],str(o)[:200]); d2=sorted(o['days'])[0]; x=o['days'][d2][0]; move(mg,b,d2,x,1); l=last(b); t('move to another operator',(q(b,'operator_id'),q(b,'booking_date'),q(b,'booking_time'))==('1',d2,x),(q(b,'operator_id'),l)); t('both named in the log','Conti' in l[2] and 'Rossi' in l[2],l)
    move(mg,b,d2,x,2 if x in slots(mg,b,d2,1,2)['days'].get(d2,[]) else 1)
    was=q(b,"concat(operator_id,booking_date,booking_time)"); move(mg,b,d2,x,3); t('operator who does not take it: refused',q(b,"concat(operator_id,booking_date,booking_time)")==was); move(mg,b,'2027-01-17','10:00'); t('closed day: refused',q(b,"concat(operator_id,booking_date,booking_time)")==was); move(mg,b,'2020-01-07','10:00'); t('past: refused',q(b,"concat(operator_id,booking_date,booking_time)")==was)
    # somebody else at the same time, off the steps and inside the notice
    cur=q(b,'operator_id'); oth='1' if cur=='2' else '2'; dd,tt=q(b,'booking_date'),q(b,'booking_time'); f=slots(mg,b,dd,1,int(oth))['days'].get(dd,[])
    if tt in f: move(mg,b,dd,tt,int(oth)); t('another person, same time',(q(b,'operator_id'),q(b,'booking_time'))==(oth,tt)); move(mg,b,dd,tt,int(cur))
    else: print('stesso orario non libero per',oth)
    # every offered time of a day is accepted by the engine that writes
    z=slots(mg,b,'2027-01-13',1).get('days',{}).get('2027-01-13',[]); bad=[]
    for tm in (z[0],z[len(z)//2],z[-1]):
        move(mg,b,'2027-01-13',tm); bad+=[] if q(b,'booking_time')==tm else [tm]
    t('offered = accepted',not bad,bad)
    # roles
    for u in('t_nil','t_med'):
        s=U[u]; was=q(b,"concat(customer_name,operator_id,booking_date,booking_time,ifnull(internal_notes,''))"); op=q(b,'operator_id'); can=u=='t_med' and op=='2'
        r=(slots(s,b,'2027-01-11').get('ok'),save(s,b,mark='',customer_name='Intruso')[0],move(s,b,'2027-01-14','11:00')[0]); print(u,op,r)
        t(u+': '+('his own' if can else 'refused'),(q(b,"concat(customer_name,operator_id,booking_date,booking_time,ifnull(internal_notes,''))")!=was) if can else (q(b,"concat(customer_name,operator_id,booking_date,booking_time,ifnull(internal_notes,''))")==was and not r[0]))
        t(u+': people','Zeno' not in str(people(s,'riservato')) if not can else True)
    save(mg,b,customer_name=NM,customer_phone=TEL); 
    st=q(b,'status'); sql("update jp_webgbooking_bookings set status='awaiting_payment' where id=%d"%b); k0=q(b,'manage_token'); save(mg,b,customer_email='y.'+EM); t('while he pays: the way back still works',q(b,'manage_token')==k0 and q(b,'customer_email')=='y.'+EM); save(mg,b,customer_email=EM); sql("update jp_webgbooking_bookings set status='%s' where id=%d"%(st,b))
    # who is known
    ok=lambda x:[p['name'] for p in people(mg,x)]
    t('found by surname',NM in ok('riservato')); t('capitals, order',NM in ok('RISERVATO zen')); t('by phone',NM in ok('3339998887')); t('by phone as it is written',NM in ok('+39 333 999 8887') and NM in ok('333 99 98') and NM in ok('+39 333 99')); t('by email',NM in ok('zeno.ris')); t('one letter wrong',NM in ok('zeno riservatto'),ok('zeno riservatto')); t('% is a letter',ok('%%%')==[]); t('one letter: nothing',ok('z')==[])
    p=people(mg,'riservato')[0]; t('phone and email shown',p['phone']==TEL and p['email']==EM and p['info'],p)
    sql("update jp_webgbooking_bookings set custom_data='%s' where id=%d"%(json.dumps([{'l':'Data di nascita','v':'01/02/1980'},{'l':'Luogo di nascita','v':'Torino'},{'l':'Motivo','v':'privato'}]),b)); t('born, when it was asked',people(mg,'riservato')[0]['born']=='01/02/1980, Torino',people(mg,'riservato')[0])
    f=slots(mg,b,'2027-01-19',7)['days']; e1=sorted(f)[0]; svc=[x for x in('1|phone',way,'1')]
    def again(tm,name,email,tel):
        for x in svc:
            r=new(mg,e1,tm,name,email,tel,q(b,'operator_id'),x)
            if r: return r
        return 0
    a=again(f[e1][0],'RISERVATO  zeno',EM.upper(),'3330000001'); t('same person typed badly: his name',a and q(a,'customer_name')==NM,q(a,'customer_name') if a else 0)
    c=again(f[e1][4],'zeno riservato','nuova.'+EM,'3339998887'); t('new email, same phone: his name',c and q(c,'customer_name')==NM)
    w=again(f[e1][-1],'Ada Riservato',EM,TEL); t('same address, another person: apart',w and q(w,'customer_name')=='Ada Riservato')
    g=people(mg,'riservato'); t('one person each',sorted(x['name'] for x in g)==['Ada Riservato',NM],g)
    h=mg.req(V(b))[1]; t('other bookings of the person','id=%d"'%a in h and 'id=%d"'%c in h and 'id=%d"'%w not in h.split('wgb-bk-others')[1].split('</section>')[0])
    csv=mg.req(P+'&task=export&what=customers&as=csv&'+mg.t+'=1')[1]; t('export: once',csv.count(NM)==1,csv.count(NM))
    # states
    r=mg.req(P,{'task':'booking.cancel','id':a,'cid[]':a,'stay':1,mg.t:'1'}); t('cancel, and stay on the page',q(a,'status')=='cancelled' and 'id="wgb-bk-log"' in r[1] and 'id="wgbMove"' not in r[1])
    was=q(a,'booking_time'); move(mg,a,'2027-01-20','10:00'); t('cancelled: does not move',q(a,'booking_time')==was); t('cancelled: no free times',not slots(mg,a,'2027-01-11').get('ok'))
    sql("update jp_webgbooking_bookings set booking_date='2026-12-01' where id=%d"%c); h=mg.req(V(c))[1]; t('begun: came or not','value="booking.complete"' in h and 'value="booking.noshow"' in h)
    mg.req(P,{'task':'booking.complete','id':c,'cid[]':c,'stay':1,mg.t:'1'}); mg.req(P,{'task':'booking.confirm','id':c,'cid[]':c,'stay':1,mg.t:'1'}); t('back to confirmed',q(c,'status')=='confirmed',q(c,'status'))
finally: sql(clean)
print('CARD %d/%d'%(n[1],n[0]))
