import os
# the actions log of Joomla: who did what to a booking
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_api.py'),encoding='utf-8').read(); exec(src[:src.index("at=lambda j")])
at=lambda j:[d['attributes'] for d in j.get('data',[])]
su=U['t_super']; mg=U['t_mgr']; ORD=lambda v:P+'&task=pack.submit&pack=studio&view='+v
start=int(sql('select ifnull(max(id),0) from jp_action_logs'))
def logs(i,x=''): return [l.split('\t') for l in sql("select message_language_key,user_id,message,extension from jp_action_logs where id>%d and extension like 'com_webgbooking%%' and item_id=%d %s order by id"%(start,i,x)).splitlines()]
def last(i): r=logs(i); return r[-1] if r else ['','','','']
uid=lambda u:sql("select id from jp_users where username='%s'"%u)
c,j=api('t_super','services'); sid=[int(d['id']) for d in j['data'] if d['attributes']['slug']=='consulenza'][0]
sl=at(api('t_super','slots?filter[service]=%d&filter[from]=2027-01-10&filter[to]=2027-01-20&filter[way]=meet'%sid)[1]); d1,d2=sl[0]['date'],sl[1]['date']; T=sl[0]['times']; T2=sl[1]['times']
NM='Zeno Riservato'; EM='zeno.riservato@example.invalid'; TEL='3339998887'
def new(s,d,tm):
    a=int(sql('select max(id) from jp_webgbooking_bookings')); s.req(ORD('agenda'),{'action':'booking.create','service':'%d|meet'%sid,'operator':'0','date':d,'time':tm,'name':NM,'email':EM,'phone':TEL,'notes':'nota segreta','internal':'interna segreta',s.t:'1'}); b=int(sql('select max(id) from jp_webgbooking_bookings')); return b if b>a else 0
try:
    b=new(mg,d1,T[0]); l=last(b); t('panel create',b and l[0]=='COM_WEBGBOOKING_LOG_CREATED_STAFF' and l[1]==uid('t_mgr') and l[3]=='com_webgbooking.booking',l)
    mg.req(ORD('agenda'),{'action':'booking.move','id':b,'date':d2,'time':T2[1],'ctx':'',mg.t:'1'}); l=last(b); m=json.loads(l[2].replace('\\\\','\\') or '{}'); t('panel move',l[0].endswith('MOVED_STAFF') and m.get('before','').endswith(T[0]) and T2[1] in m.get('what',''),l)
    n0=len(logs(b)); mg.req(ORD('agenda'),{'action':'booking.move','id':b,'date':d2,'time':T2[1],'ctx':'',mg.t:'1'}); t('same time: no line',len(logs(b))==n0)
    U['t_med'].req(ORD('agenda'),{'action':'booking.cancel','id':b,'confirm':'1','ctx':'',U['t_nil'].t:'1'}); t('refused: no line',len(logs(b))==n0)
    mg.req(P,{'task':'booking.complete','cid[]':b,mg.t:'1'}); l=last(b); t('status',l[0].endswith('STATUS_STAFF') and 'STATUS_COMPLETED' in l[2],l)
    t('among the extensions of the log, once',sql("select count(*) from jp_action_logs_extensions where extension='com_webgbooking'")=='1')
    note=lambda x:mg.req(ORD('agenda'),{'action':'booking.note','id':b,'internal':x,'ctx':'',mg.t:'1'}); n0=len(logs(b)); note('testo segreta'); l=last(b); t('note',l[0].endswith('NOTE_STAFF') and 'segreta' not in l[2],l); note('testo segreta'); t('same note: no line',len(logs(b))==n0+1)
    sql("update jp_extensions set enabled=0 where element='webgbooking' and folder='system'")
    try: su.req(P,{'task':'booking.noshow','cid[]':b,su.t:'1'}); st=sql('select status from jp_webgbooking_bookings where id=%d'%b); l=last(b)
    finally: sql("update jp_extensions set enabled=1 where element='webgbooking' and folder='system'")
    t('plugin off: written all the same',st=='no-show' and 'STATUS_NOSHOW' in l[2],(st,l)); mg.req(P,{'task':'booking.complete','cid[]':b,mg.t:'1'})
    k=new(su,d1,T[2]); su.req(ORD('agenda'),{'action':'booking.cancel','id':k,'confirm':'1','ctx':'',su.t:'1'}); l=last(k); t('panel cancel',l[0].endswith('CANCELLED_STAFF') and l[1]==uid('t_super'),l); t('cancel = one line',len(logs(k))==2,logs(k))
    # API
    c,j=api('t_mgr','bookings','POST',{'service':sid,'date':d1,'time':T[3],'way':'meet','name':NM,'email':EM}); a=int(j['data']['id']) if c==201 else 0; l=last(a); t('api create',a and l[0].endswith('CREATED_STAFF') and 'VIA_API' in l[2] and l[1]==uid('t_mgr'),(c,l))
    api('t_mgr','bookings/%d'%a,'PATCH',{'internal_notes':'altra segreta'}); l=last(a); t('api note',l[0].endswith('NOTE_STAFF') and 'VIA_API' in l[2] and 'segreta' not in l[2],l)
    api('t_mgr','bookings/%d'%a,'PATCH',{'status':'no-show'}); l=last(a); t('api status','STATUS_NOSHOW' in l[2] and 'VIA_API' in l[2],l)
    api('t_mgr','bookings/%d'%a,'PATCH',{'status':'cancelled'}); l=last(a); t('api cancel',l[0].endswith('CANCELLED_STAFF') and 'VIA_API' in l[2],l)
    # the customer, from the site
    AJ=F+'?option=com_ajax&group=system&plugin=webgbooking&format=json'; g=S(); cfg=None
    for u in ('http://127.0.0.1:8092/prenota/consulenza','http://127.0.0.1:8092/index.php/prenota/consulenza',F+'?option=com_webgbooking&view=event&slug=consulenza'):
        c,h=g.req(u); m=re.search(r'data-wgb="([^"]+)"',h)
        if m: cfg=json.loads(H.unescape(m[1])); break
    t('page of the site',cfg is not None,c)
    tk=json.loads(g.req(AJ+'&action=token')[1])['token']; c,h=g.req(AJ+'&action=book',{'action':'book',tk:'1','date':d2,'time':T2[4],'name':NM,'email':'sito.'+EM,'phone':TEL,'notes':'nota segreta','guest':'','privacy':'1','website':'','newsletter':'0','form':cfg['form'],'way':'meet','location':'meet'})
    w=int(sql("select max(id) from jp_webgbooking_bookings")); l=last(w); t('site book',json.loads(h).get('ok') and l[0].endswith('CREATED_CUSTOMER') and l[1]=='0',(h[:200],l))
    mt=sql('select manage_token from jp_webgbooking_bookings where id=%d'%w); c,h=g.req(AJ+'&action=reschedule',{'action':'reschedule','token':mt,'date':d2,'time':T2[6]}); l=last(w); t('site move',l[0].endswith('MOVED_CUSTOMER') and l[1]=='0',(h[:200],l))
    g.req(AJ.replace('format=json','format=html')+'&action=cancel',{'token':mt}); l=last(w); t('site cancel',l[0].endswith('CANCELLED_CUSTOMER') and l[1]=='0',l)
    # a customer signed in to the site (IP logging on): neither the name nor the address
    sql("update jp_extensions set params=json_set(if(params='','{}',params),'$.ip_logging',1) where element='com_actionlogs'")
    gr=sql("select group_id from jp_user_usergroup_map where user_id=%s"%uid('t_nil'))
    try:
        sql("update jp_user_usergroup_map set group_id=2 where user_id=%s"%uid('t_nil'))   # for once a customer: no access to the component
        for who,kept in (('t_nil',False),('t_mgr',True)):
            v=S(); _,h=v.req(F+'?option=com_users&view=login'); v.req(F,{'username':who,'password':PW,'option':'com_users','task':'user.login','return':'',tok(h):'1'})
            tk=json.loads(v.req(AJ+'&action=token')[1])['token']; c,h=v.req(AJ+'&action=book',{'action':'book',tk:'1','date':d1,'time':T[9 if kept else 10],'name':NM,'email':who+'.'+EM,'phone':TEL,'notes':'','guest':'','privacy':'1','website':'','newsletter':'0','form':cfg['form'],'way':'meet','location':'meet'})
            y=int(sql('select max(id) from jp_webgbooking_bookings')); l=last(y); ip=sql('select ip_address from jp_action_logs where item_id=%d order by id desc limit 1'%y)
            t('signed in '+who,json.loads(h).get('ok') and l[0].endswith('CREATED_CUSTOMER') and ((l[1]==uid(who) and ip=='127.0.0.1') if kept else (l[1]=='0' and who not in l[2] and ip=='COM_ACTIONLOGS_DISABLED')),(h[:150],l,ip))
    finally:
        sql("update jp_user_usergroup_map set group_id=%s where user_id=%s"%(gr,uid('t_nil')))
        sql("update jp_extensions set params=json_remove(params,'$.ip_logging') where element='com_actionlogs'")
    # nobody: an unpaid hold runs out while the manager browses
    e=new(su,d1,T[5]); sql("update jp_webgbooking_bookings set status='awaiting_payment',payment_status='pending',amount_cents=1000,currency='eur',hold_until='2026-01-01 00:00:00' where id=%d"%e)
    su.req(P+'&view=bookings'); g.req(AJ+'&action=month&from=%s&to=%s'%(d1,d2)); st=sql('select status from jp_webgbooking_bookings where id=%d'%e); l=last(e); print('scaduta:',st,l)
    if st=='expired': t('automatic has no author',l[0].endswith('STATUS_AUTO') and l[1]=='0' and '"username":""' in l[2],l)
    # shown
    h=H.unescape(re.sub(r'<[^>]+>',' ',(su.req(P+'&view=booking&id=%d'%b)[1].split('id="wgb-bk-log"')+[''])[1].split('</section>')[0])); print(re.sub(r'\s+',' ',h)); t('card of the booking','t_mgr ha inserito dal pannello la prenotazione n. %d'%b in h and 'Presentato' in h and '{' not in h and 'COM_' not in h)
    h=su.req(B+'?option=com_actionlogs&view=actionlogs&list[limit]=100')[1]; tx=re.sub(r'\s+',' ',H.unescape(re.sub(r'<[^>]+>',' ',h))); t('native screen','t_mgr ha spostato dal pannello la prenotazione n. %d'%b in tx and 'Chi ha prenotato ha annullato dal sito la prenotazione n. %d'%w in tx and 'COM_WEBGBOOKING_LOG' not in tx,tx[-600:]); t('link to the card','view=booking&amp;id=%d'%b in h or 'view=booking&id=%d'%b in h)
    t('no scope: no card',"wgb-bk-log" not in U['t_nil'].req(P+'&view=booking&id=%d'%b)[1])
    # delete
    su.req(P,{'task':'booking.delete','cid[]':b,su.t:'1'}); l=last(b); t('deleted',sql('select count(*) from jp_webgbooking_bookings where id=%d'%b)=='0' and l[0].endswith('DELETED_STAFF') and l[1]==uid('t_super') and 'link' not in l[2],l)
    raw=sql("select message from jp_action_logs where id>%d and extension like 'com_webgbooking%%'"%start); t('no personal data',raw and not any(x in raw for x in ('Zeno','Riservato','example.invalid',TEL,'segreta',mt)))
    # off
    old=sql("select params from jp_extensions where element='com_webgbooking'"); sql("update jp_extensions set params=json_set(params,'$.activity_log',0) where element='com_webgbooking'")
    try: q=new(su,d1,T[7]); t('off: booked, no line',q>0 and logs(q)==[],logs(q))
    finally: sql("update jp_extensions set params=json_remove(params,'$.activity_log') where element='com_webgbooking'")
    t('options field','activity_log' in su.req(B+'?option=com_config&view=component&component=com_webgbooking')[1])
    # the log breaks: the booking does not
    sql('rename table jp_action_logs to jp_action_logs_x')
    try: z=new(su,d1,T[8]) if len(T)>8 else new(su,d2,T2[8]); 
    finally: sql('rename table jp_action_logs_x to jp_action_logs')
    t('no table: the booking is made anyway',z>0)
finally: sql("delete from jp_webgbooking_bookings where customer_name='%s'"%NM)
print('TOT %d/%d'%(n[1],n[0]))
