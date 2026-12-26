import os
# who has no email: booked by the staff with the phone alone, never written to, and nothing on the screen or in the log that says he was; and the free times of a new booking
import html as H
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_quick.py'),encoding='utf-8').read(); exec(src[:src.index("mine=lambda")]); grp={u:int(sql("select group_id from jp_user_usergroup_map m join jp_users x on x.id=m.user_id where username='%s'"%u)) for u in U}
NM='Prova Senzamail'; md=U['t_med']; nl=U['t_nil']
clean="delete from jp_webgbooking_bookings where customer_name like '%s%%'"%NM; sql(clean)
txt=lambda h:H.unescape(re.sub(r'<[^>]+>',' ',re.sub(r'<script(?! type="application/json).*?</script>','',h,flags=re.S)))
def said(h): return ' '.join(json.dumps(json.loads(x).get('joomla.messages',''),ensure_ascii=False) for x in re.findall(r'<script type="application/json" class="joomla-script-options[^"]*">(.*?)</script>',h,re.S))+txt(h)
slots=lambda s,**k:json.loads(s.req(P,dict({'task':'booking.slots','from':'2027-01-11','days':14,s.t:'1'},**k))[1])
newest=lambda:int(sql("select ifnull(max(id),0) from jp_webgbooking_bookings where customer_name like '%s%%'"%NM))
try:
    h=mg.req(V('agenda','&layout=new&date=2027-01-12'))[1]; f=h.split('wgb-ag-form')[1].split('</form>')[0]
    em=re.search(r'<input[^>]*name="email"[^>]*>',f)[0]; t('email not required','required' not in em); t('free times in the form','data-wgb-free' in f and 'data-slots=' in f)
    svc=H.unescape(re.search(r'<option value="([^"]+)"',f.split('name="service"')[1])[1]); sid=svc.split('|')[0]
    a=slots(mg,service=svc,operator=0); t('times: whoever is free',a.get('ok') and len(a['days'])>3,str(a)[:200])
    one=[int(x) for x in sql("select id from jp_webgbooking_operators where state=1").split()]; per={o:slots(mg,service=svc,operator=o) for o in one}
    uni={}
    for o in per:
        for d_,v in (per[o].get('days') or {}).items(): uni.setdefault(d_,set()).update(v)
    t('times: the sum of the persons',{k:sorted(v) for k,v in uni.items() if v}==a['days'],(len(uni),len(a['days'])))
    c,x=md.req(P,{'task':'booking.slots','service':svc,'from':'2027-01-11',md.t:'1'}); t('may not create: no times','"days"' not in x,(c,x[:100]))
    r=store(su,'com_webgbooking','core.create',grp['t_med'],'1'); t('medico may create, for this test',r.get('data'),r)
    m0=slots(md,service=svc,operator=0); m2=slots(md,service=svc,operator=2); t('role of one operator: his times only',m0.get('ok') and m0['days']==m2['days']==per[2]['days'],(str(m0)[:150],str(m2)[:150]))
    oth=[o for o in one if o!=2 and per[o].get('days')][0]; x=slots(md,service=svc,operator=oth); t('role: not of another',not x.get('days'),str(x)[:200])
    c,x=nl.req(P,{'task':'booking.slots','service':svc,'from':'2027-01-11',nl.t:'1'}); t('no role: no times','"days"' not in x,x[:100])
    c,x=mg.req(P,{'task':'booking.slots','service':svc,'from':'2027-01-11'}); t('no token: no times','"days"' not in x,x[:100])
    for k in ({'service':'999999'},{'service':svc,'from':'2027-02-31'}): x=slots(mg,**k); t('nothing for %s'%k,not x.get('days'),str(x)[:150])
    day=sorted(per[2]['days'])[1]; hrs=per[2]['days'][day]; hr=hrs[0]
    def mk(s=mg,**k): return s.req(ORD('agenda'),dict({'action':'booking.create','service':svc,'operator':2,'date':day,'time':hr,'name':NM,'email':'','phone':'','notes':'','internal':'','notify':'1',s.t:'1'},**k))[1]
    n0=newest(); h=mk(); t('nothing to reach him: refused',newest()==n0 and 'almeno un recapito' in said(h),said(h)[:300]); t('what was typed is kept','value="%s"'%NM in h)
    h=mk(phone='12'); t('phone too short: refused',newest()==n0 and 'almeno un recapito' in said(h))
    h=mk(email='mario@',phone='+39 333 1112223'); t('email badly written: refused',newest()==n0 and 'almeno un recapito' not in said(h))
    ck=lambda h:'checked' in re.search(r'<input[^>]*name="notify"[^>]*>',h.split('wgb-ag-form')[1])[0]
    h=mk(); y=ck(h); h=mg.req(ORD('agenda'),{'action':'booking.create','service':svc,'operator':2,'date':day,'time':hr,'name':NM,'email':'x@','phone':'',mg.t:'1'})[1]; t('do not tell: kept after a refusal',y and not ck(h))
    h=mk(phone='12'); t('no email and a refusal: the choice to write is not lost',ck(h) or 'disabled' in re.search(r'<input[^>]*name="notify"[^>]*>',h.split('wgb-ag-form')[1])[0]); h=mg.req(ORD('agenda'),{'action':'booking.create','service':svc,'operator':2,'date':day,'time':hr,'name':NM,'email':'','phone':'12',mg.t:'1'})[1]; t('the same without the box, as the browser sends it',ck(h))
    h=mk(phone='+39 333 1112223'); i=newest(); t('booked with the phone',i>n0 and q(i,'customer_email')=='' and q(i,'status')=='confirmed' and json.loads(q(i,'cust_cfg'))['on'] is False,said(h)[:300])
    t('no longer free',hr not in slots(mg,service=svc,operator=2)['days'].get(day,[]))
    h=pan(mg,i) if 'pan' in globals() else mg.req(V('agenda','&layout=booking&id=%d'%i))[1]
    t('panel: no promise','name="notify" value="1"' not in h and 'name="tell"' not in h and 'mailto:"' not in h and 'avvisalo tu' in h)
    h=mg.req(P+'&view=booking&id=%d'%i)[1]; t('card: no promise','name="notify" value="1"' not in h and 'name="tell"' not in h and 'mailto:"' not in h and 'Fatal' not in h)
    t('list: no empty address','mailto:"' not in mg.req(P+'&view=bookings&filter[search]='+NM.replace(' ','%20'))[1])
    mv=[x for x in slots(mg,service=svc,operator=2)['days'][day]][-1]; h=mg.req(ORD('agenda'),{'action':'booking.move','id':i,'date':day,'time':mv,'notify':'1','ctx':'',mg.t:'1'})[1]; t('moved',q(i,'booking_time')==mv,said(h)[:200])
    mk_=lambda i:(re.search(r'name="mark" value="(\w+)"',mg.req(P+'&view=booking&id=%d'%i)[1]) or [0,''])[1]
    def ed(i,resend=0,**k): return said(mg.req(P,dict({'task':'booking.save','id':i,'mark':mk_(i),'resend':resend,mg.t:'1'},**{'booking[%s]'%a:b for a,b in k.items()}))[1])
    x=ed(i,customer_phone=''); t('the last contact stays',q(i,'customer_phone')!='' and ('almeno un recapito' in x or 'numero di telefono valido' in x),x[:200])   # a phone call has a rule of its own
    x=ed(i,resend=1,notes='uno'); t('no confirmation without an address','serve un indirizzo email' in x,x[:200])
    ed(i,customer_email=EM); t('email added',q(i,'customer_email')==EM); x=ed(i,customer_email=''); t('email taken away, there is the phone',q(i,'customer_email')=='' and 'apri Modifica dati e manda' not in x,x[:200])
    h=mg.req(ORD('agenda'),{'action':'booking.cancel','id':i,'confirm':'1','ctx':'',mg.t:'1'})[1]; t('panel: cancelled, said as it is',q(i,'status')=='cancelled' and 'non è stato avvisato: avvisalo tu' in said(h) and 'come hai scelto' not in said(h),said(h)[:300])
    t('log: nobody chose not to tell',last(i)[0].endswith('LOG_CANCELLED_STAFF'),last(i))
    def raw(d_,st): return int(sql("insert into jp_webgbooking_bookings (customer_name,customer_email,customer_phone,booking_date,booking_time,start_utc,end_utc,duration_min,status,service_id,operator_id,event_name,location,created,reminder_cfg,cust_cfg) select '%s','','+39 333 1112223','%s','14:00','%s 13:00:00','%s 13:30:00',30,'%s',service_id,2,event_name,location,utc_timestamp(),'{\"on\":true,\"times\":[20160]}','{\"on\":true}' from jp_webgbooking_bookings where id=%d; select last_insert_id()"%(NM,d_,d_,d_,st,i)))
    j=raw('2027-02-15','pending'); x=said(mg.req(P,{'task':'booking.confirmnotify','id':j,'cid[]':j,mg.t:'1'})[1]); t('confirmed, said as it is',q(j,'status')=='confirmed' and 'avvisalo tu' in x,x[:300])
    x=said(mg.req(P,{'task':'booking.cancel','id':j,'cid[]':j,'stay':1,mg.t:'1'})[1]); t('card: cancelled, said as it is',q(j,'status')=='cancelled' and 'non è stato avvisato: avvisalo tu' in x and 'come hai scelto' not in x,x[:300])
    N={'service':int(sid),'operator':2,'date':day,'time':hr,'way':svc.partition('|')[2],'name':NM,'phone':'+39 333 1112223'}
    c,x=api('t_mgr','bookings','POST',{**N,'phone':''}); t('api: nothing to reach him',c==400,(c,x)); c,x=api('t_mgr','bookings','POST',{**N,'notify':True}); t('api: with the phone',c==201 and at(x)[0]['email']=='' if isinstance(x.get('data'),list) else c==201 and x['data']['attributes'].get('email')=='',(c,str(x)[:300]))
    if sink:
        soon=sql("select date_add(curdate(),interval 3 day)"); k1,k2,k3,k4=raw('2027-02-16','pending'),raw('2027-02-17','confirmed'),raw('2027-02-18','confirmed'),raw(soon,'confirmed')
        r=subprocess.run([HERE+'/php/php.exe','-c',HERE+'/php/php.ini','-d','SMTP=127.0.0.1','-d','smtp_port=25','-d','sendmail_from=sito@example.invalid',os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_nomail_try.php'),'%d:confirm'%k1,'%d:cancel'%k2,'%d:attendees'%k3,'%d:mails'%k3,'%d:remind'%k4],capture_output=True,text=True,encoding='utf-8')
        o=[json.loads(l) for l in r.stdout.splitlines() if l[:1] in '{[']; t('engine ran',len(o)==5,(r.stdout[-600:],r.stderr[-600:]))
        t('confirm: none',o[0]=={'status':'ok','mail':'none'},o[0]); t('cancel: no email',o[1]['nomail'] and not o[1]['quiet'] and o[1]['mail'] is False,o[1]); t('google: nobody invited',o[2]==[],o[2])
        w=' '.join(o[3]); t('staff mail: no hole, no lie','()' not in w and 'mailto:"' not in w and 'cliente è stato avvisato' not in w and '333 1112223' in w,re.findall(r'.{60}(?:\(\)|è stato avvisato).{20}',w)[:4])
        t('reminder: not sent, not marked, not failed',q(k4,'reminders_sent') in('','[]') and o[4]['failed']==0,(o[4],q(k4,'reminders_sent'))); t('nobody without address was written to',all(a.strip() and '<>' not in a for a,_ in got),[a for a,_ in got])
finally:
    store(su,'com_webgbooking','core.create',grp['t_med'],''); sql(clean)
    if sink: sink.shutdown()
print('NOMAIL %d/%d'%(n[1],n[0]))
