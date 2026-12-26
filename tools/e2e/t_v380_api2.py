# 0.38.0 (local). The rest of the web services: management of the bookings, services, analysis, monitoring and what Studio answers, route by route and role by role.
# Same setup as t_v380_api.py (users and permissions of t_v380_acl.py, tokens). Everything it makes is taken away at the end. Studio must be installed.
# Parts (all of them if none is named): roles, bookings, services, analysis, studio, off.   python t_v380_api2.py roles bookings
import os,sys
src2=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_api.py'),encoding='utf-8').read(); exec(src2[:src2.index("ALL=['bookings'")])
n[:]=[0,0]; PARTS=sys.argv[1:]; part=lambda p:not PARTS or p in PARTS
L0=int(sql("select coalesce(max(id),0) from jp_action_logs")); jid=lambda j:int((j.get('data') or {}).get('id',0)); one_=lambda j:(j.get('data') or {}).get('attributes',{})
def code(name,want,u,path,method='GET',js=None):
    c,j=api(u,path,method,js); t('%s %s %s: %s'%(name,u,method,path[:70]),c==want,(c,str(j)[:260])); return j
R='filter[from]=2026-12-01&filter[to]=2027-01-31'; ST='packs/studio/'; O=ST+'operators'; E1=ST+'exceptions'
mine=int(sql("select id from jp_webgbooking_bookings where operator_id=2 and status='confirmed' and booking_date>curdate() order by booking_date limit 1"))
svc=int(sql("select id from jp_webgbooking_eventtypes where state=1 order by id limit 1"))
e1={'scope':'operator','operator_id':2,'date_from':'2028-03-01','date_to':'2028-03-02','kind':'closed','note':'prova'}
if part('roles'):
    # who gets in: route => the answer for no token, no core.api, no scope, medico (operator 2), segreteria (bookings only), manager, super
    who=[None,'t_esc','t_nil','t_med','t_seg','t_mgr','t_super']
    M=[('GET','overview',None,[401,403,403,200,200,200,200]),('GET','people?filter[search]=ross',None,[401,403,403,200,200,200,200]),('GET','bookings/%d/history'%mine,None,[401,403,403,200,200,200,200]),
     ('GET','bookings/%d/slots?filter[from]=2027-01-10&filter[days]=7'%mine,None,[401,403,403,200,200,200,200]),('GET','report?filter[by]=weekday&'+R,None,[401,403,403,200,200,200,200]),
     ('GET','services/%d'%svc,None,[401,403,403,403,403,200,200]),('POST','services',{},[401,403,403,403,403,400,400]),('PATCH','services/%d'%svc,{},[401,403,403,403,403,400,400]),('DELETE','services/999999',None,[401,403,403,403,403,404,404]),
     ('GET','status',None,[401,403,403,403,403,403,200]),('POST','status/retry',None,[401,403,403,403,403,403,200]),('GET','activity',None,[401,403,403,403,403,403,200]),
     ('GET',O,None,[401,403,403,403,403,200,200]),('GET',O+'/2',None,[401,403,403,403,403,200,200]),('POST',O,{},[401,403,403,403,403,400,400]),('PATCH',O+'/2',{'x':1},[401,403,403,403,403,400,400]),
     ('GET',O+'/2/schedule',None,[401,403,403,200,403,200,200]),('PATCH',O+'/2/schedule',{},[401,403,403,400,403,400,400]),('GET',O+'/1/schedule',None,[401,403,403,403,403,200,200]),('PATCH',O+'/1/schedule',{},[401,403,403,403,403,400,400]),
     ('GET',O+'/2/services',None,[401,403,403,200,403,200,200]),('PATCH',O+'/2/services',{},[401,403,403,403,403,400,400]),
     ('GET',ST+'places',None,[401,403,403,403,403,200,200]),('GET',ST+'places/1',None,[401,403,403,403,403,200,200]),('PATCH',ST+'places/1',{'x':1},[401,403,403,403,403,400,400]),('POST',ST+'places',{},[401,403,403,403,403,400,400]),
     ('GET',E1,None,[401,403,403,200,403,200,200]),('GET',E1+'/999999',None,[401,403,403,404,403,404,404]),('POST',E1,{},[401,403,403,400,403,400,400]),('PATCH',E1+'/999999',{},[401,403,403,404,403,404,404]),('DELETE',E1+'/999999',None,[401,403,403,404,403,404,404])]
    for m,p,b,w in M:
        for u,x in zip(who,w): code('role',x,u,p,m,b)
    # permission on the bookings but not to enter the component: nothing, as in the panel
    r=store(su,'com_webgbooking','core.manage',grp['t_med'],'0')
    for p in ('bookings','bookings/%d'%mine,'people?filter[search]=ross','overview','report?'+R,'services','operators','slots?filter[service]=%d&filter[from]=2027-01-10&filter[to]=2027-01-12'%svc,O+'/2/schedule'): code('no core.manage',403,'t_med',p)
    code('no core.manage',403,'t_med','bookings/%d'%mine,'PATCH',{'internal_notes':'HACK'}); store(su,'com_webgbooking','core.manage',grp['t_med'],'1'); code('core.manage back',200,'t_med','bookings/%d'%mine)
if part('bookings'):
    # the list: pages, order, filters
    c,j=api('t_super','bookings?page[limit]=10&page[offset]=10&filter[from]=2027-01-04&list[ordering]=created&list[direction]=desc'); a=at(j); l=j.get('links',{})
    t('pages',j['meta']['total-pages']==-(-j['meta']['total']//10) and all(k in l for k in('self','first','previous','next','last')),(j.get('meta'),l)); t('order',[x['created'] for x in a]==sorted([x['created'] for x in a],reverse=True))
    nx=api('t_super',H.unescape(l['next']).split('/webgbooking/')[1])[1]; t('next page is another',not {d['id'] for d in nx['data']}&{d['id'] for d in j['data']} and nx['meta']['offset']==20,nx.get('meta'))
    c,j=api('t_super','bookings?page[offset]=999999'); t('past the end: nothing',c==200 and j['data']==[],(c,str(j)[:200]))
    for q in ('list[ordering]=manage_token','list[direction]=up','filter[updated]=ieri','filter[updated]=2027-02-31'): code('bad',400,'t_super','bookings?'+q)
    for f,v,k,ok in (('operator','2','operator_id',{2}),('service',str(svc),'service_id',{svc}),('status','cancelled,completed','status',{'cancelled','completed'})):
        c,j=api('t_super','bookings?page[limit]=200&filter[%s]=%s'%(f,v)); x={y[k] for y in at(j)}; t('filter '+f,c==200 and x and x<=ok,(c,x))
    for f in ('origin','payment','status'): c,j=api('t_super','bookings?filter[%s]='%f+urllib.parse.quote("x') or 1=1-- ")); t('inj '+f,c==200 and j['data']==[],(c,str(j)[:200]))
    c,j=api('t_super','bookings?filter[status]=attention&page[limit]=200'); t('attention',c==200 and all(x['attention'] for x in at(j)) and j['meta']['total']==one_(api('t_super','overview')[1])['attention'],j.get('meta'))
    c,j=api('t_med','overview'); t('medico counts his',one_(j)['total']<one_(api('t_super','overview')[1])['total'],j)
    c,j=api('t_med','people?filter[search]=Sergio%20Costa'); t('medico does not find the people of others',c==200 and not any('sergio costa' in x['name'].lower() for x in at(j)),str(j)[:300])
    c,j=api('t_super','people?filter[search]=Sergio%20Costa'); t('people',any(x['name']=='Sergio Costa' and x['bookings']>=1 for x in at(j)),str(j)[:300])
    for p in ('bookings/%d/slots?filter[from]=2027-01-10'%one,'bookings/%d/history'%one): code('medico, booking of another',404,'t_med',p)
    code('slots no day',400,'t_mgr','bookings/%d/slots'%mine)
    # a booking from start to end
    s0=[x for x in api('t_super','services')[1]['data'] if x['attributes']['slug']=='consulenza'][0]; w0=s0['attributes']['ways'][0]['way']
    fr=at(api('t_mgr','slots?filter[service]=%s&filter[from]=2027-01-11&filter[to]=2027-01-22&filter[way]=%s'%(s0['id'],w0))[1])[0]
    c,j=api('t_mgr','bookings','POST',{'service':int(s0['id']),'date':fr['date'],'time':fr['times'][0],'way':w0,'name':'Prova Api Due','email':'api.due@example.com'}); t('create',c==201,(c,str(j)[:300])); b=jid(j); B1='bookings/%d'%b
    for v in ('false',0,1): code('notify only true or false',400,'t_mgr',B1,'PATCH',{'status':'confirmed','notify':v})
    c,j=api('t_mgr',B1,'PATCH',{'name':'Prova Api Tre','phone':'+39 011 000','notes':'porta <i>referto</i>','internal_notes':'interna'}); x=one_(j); t('data',c==200 and x['name']=='Prova Api Tre' and x['phone']=='+39 011 000' and x['notes']=='porta referto' and x['internal_notes']=='interna',(c,str(j)[:400]))
    code('wrong email',400,'t_mgr',B1,'PATCH',{'email':'no'}); code('a list is no name',400,'t_mgr',B1,'PATCH',{'name':['x']}); code('data and state together',400,'t_mgr',B1,'PATCH',{'name':'X','status':'completed'})
    c,j=api('t_mgr',B1,'PATCH',{'resend':True}); t('resend says if it went',c==200 and 'mail' in j.get('meta',{}),(c,str(j)[-300:]))
    c,j=api('t_mgr',B1+'/slots?filter[from]=2027-01-11&filter[days]=20'); fr=[(d['date'],h) for d in at(j) for h in d['times']]; t('where it can go',c==200 and len(fr)>1 and 'operators' in j['meta'],(c,str(j)[:300]))
    code('operator that is not a number',400,'t_mgr',B1,'PATCH',{'operator':'2'}); c,j=api('t_mgr',B1,'PATCH',{'date':fr[-1][0],'time':fr[-1][1],'operator':999}); t('operator who is not there',c in(400,403,409),(c,j))
    c,j=api('t_mgr',B1,'PATCH',{'date':fr[-1][0],'time':fr[-1][1]}); t('moved where it said',c==200 and one_(j)['date']==fr[-1][0],(c,str(j)[:300]))
    c,j=api('t_mgr',B1+'/history'); x=' '.join(y['text'] for y in at(j)); t('history',c==200 and len(at(j))>=3 and 'API' in x and '<' not in x and 'Prova Api' not in x,(c,x[:400]))
    c,j=api('t_mgr',B1,'PATCH',{'status':'cancelled','notify':False}); t('cancel says of the money',c==200 and j['meta'].get('refund') is False,(c,str(j)[-200:]))
    c,j=api('t_super','activity?page[limit]=100'); a=at(j); t('activity',c==200 and any(y['booking_id']==b and y['via']=='api' for y in a) and 'Prova Api' not in json.dumps(a),(c,str(a[:3])))
    sql("delete from jp_webgbooking_bookings where id=%d"%b)
if part('services'):
    c,j=api('t_mgr','services','POST',{'title':'Prova servizio API','duration':'45','price':'49,00','avail_days':['1','3']}); t('service made',c==201 and one_(j)['duration']=='45' and one_(j)['enabled'] and one_(j)['avail_days']==[1,3],(c,str(j)[:400])); sv=jid(j); V1='services/%d'%sv
    c,j=api('t_mgr',V1,'PATCH',{'description':'Solo questa'}); x=one_(j); t('the rest stays',c==200 and x['description']=='Solo questa' and x['duration']=='45' and x['avail_days']==[1,3] and x['price']=='49,00',(c,str(j)[:400]))
    for bad in ({'title':''},{'location':'luna'},{'duration':'abc'},{'enabled':'1'},{'manage_token':'x'},{'state':0},{'title':['x']},{'avail_days':'1'},{'inperson_places':['x']},{'redirect_url':'javascript:alert(1)'}): code('refused '+str(bad),400,'t_mgr',V1,'PATCH',bad)
    c,j=api('t_mgr',V1,'PATCH',{'enabled':False}); t('off',c==200 and one_(j)['enabled'] is False,(c,str(j)[:300])); t('off in the list too',[d['attributes']['enabled'] for d in api('t_super','services')[1]['data'] if d['id']==str(sv)]==[False])
    code('medico does not delete',403,'t_med',V1,'DELETE'); code('deleted',204,'t_mgr',V1,'DELETE'); code('gone',404,'t_mgr',V1)
if part('analysis'):
    rep=lambda q,u='t_super':api(u,'report?'+R+'&'+q)
    for by in ('weekday','hour'): c,j=rep('filter[by]='+by); t('by '+by,c==200 and j['meta']['total']==sum(x['total'] for x in at(j)) and all(0<=int(d['id'])<(7 if by=='weekday' else 24) for d in j['data']),str(j)[:300])
    c,j=rep('filter[by]=operator&filter[operator]=2'); t('one operator',[d['id'] for d in j['data']]==['2']); c,j=rep('filter[by]=operator&filter[operator]=1','t_med'); t('medico: not of another',j['data']==[],j)
    c,j=rep('filter[by]=status&filter[status]=cancelled'); t('one state',at(j) and all(x['cancelled']==x['total'] and x['cancel_rate']==1 for x in at(j)),j); t('rates',all(0<=(x['absence_rate'] or 0)<=1 for x in at(rep('filter[by]=service')[1])))
    c,j=api('t_super','status'); x=one_(j); t('status',c==200 and x['version']=='0.38.0' and x['engine'] and set(x['queue'])>={'effects_retry','effects_failed','webhooks','sheet'} and x['packs'][0]['pack']=='studio',str(j)[:900])
    t('no secret in the state',not re.search(r'\bsk_|whsec|@|client_id|token|https?://',json.dumps(x)),x); print('problems',x.get('problems'))
    sql("update jp_webgbooking_eventtypes set listed=0 where id=%d"%svc); g=lambda u:[d['attributes']['slug'] for d in api(u,'services')[1]['data'] if d['id']==str(svc)]; a,x=g('t_med'),g('t_mgr'); t('slug of one not listed',a==[''] and x and x[0],(a,x)); sql("update jp_webgbooking_eventtypes set listed=1 where id=%d"%svc)

    was=sql("select fx_state from jp_webgbooking_bookings where id=%d"%mine); sql("update jp_webgbooking_bookings set fx_state='failed' where id=%d"%mine); x=one_(api('t_super','status')[1]); t('a failure is seen',x['queue']['effects_failed']>=1 and 'effects_failed' in x['problems'] and not x['ok'],x)
    sql("update jp_webgbooking_bookings set fx_state=%s where id=%d"%('null' if was=='NULL' else "'%s'"%was,mine)); code('bad range',400,'t_super','activity?filter[range]=x')
if part('studio'):
    o0=one_(api('t_mgr',O+'/2')[1]); t('operator: no calendar, no iCal','calendar' not in json.dumps(o0) and 'ical' not in json.dumps(o0) and o0.get('title'),o0)
    c,j=api('t_mgr',O,'POST',{'title':'Prova Operatore','email':'op@example.com','color':'#112233','enabled':False}); t('operator made',c==201 and one_(j)['enabled'] is False,(c,str(j)[:300])); op=jid(j); O1=O+'/%d'%op
    c,j=api('t_mgr',O1,'PATCH',{'phone':'011 22'}); x=one_(j); t('operator: the rest stays',c==200 and x['email']=='op@example.com' and x['color']=='#112233' and x['enabled'] is False and x['phone']=='011 22',(c,x))
    for bad in ({'email':'no'},{'image':'../../robots.txt'},{'color':'red'},{'enabled':0},{'place_id':999},{'google_write':'x'},{'user_id':1}): code('refused '+str(bad)[:40],400,'t_mgr',O1,'PATCH',bad)
    d0=sql("select id from jp_webgbooking_operators where is_default=1"); code('the first stays on',400,'t_mgr',O+'/'+d0,'PATCH',{'enabled':False}); code('operators are not deleted',404,'t_mgr',O1,'DELETE')
    c,j=api('t_mgr',O1+'/schedule','PATCH',{'own':True,'hours':[{'weekday':1,'start':'09:00','end':'13:00'},{'weekday':1,'start':'14:00','end':'24:00','from':'2027-01-01'}]}); x=one_(j); t('hours',c==200 and x['own'] and len(x['hours'])==2 and x['hours'][1]['end']=='24:00' and x['hours'][1]['from']=='2027-01-01',(c,str(j)[:400]))
    for bad in ({'hours':'x'},{'hours':[{'weekday':9,'start':'09:00','end':'10:00'}]},{'hours':[{'weekday':1,'start':'10:00','end':'09:00'}]},{'hours':[{'weekday':1}]},{'hours':[{'weekday':1,'start':'09:00','end':'10:00','place_id':999}]},{'own':1,'hours':[]}): code('refused '+str(bad)[:50],400,'t_mgr',O1+'/schedule','PATCH',bad)
    c,j=api('t_mgr',O+'?id=%d'%op,'POST',{'title':'Prova Altro'}); t('a number beside a new one is not a change',c==201 and jid(j)!=op,(c,j)); sql('delete from jp_webgbooking_operators where id=%d'%jid(j))
    t('refused = nothing changed',len(one_(api('t_mgr',O1+'/schedule')[1])['hours'])==2)
    c,j=api('t_mgr',O1+'/services','PATCH',{'services':[{'service_id':svc,'on':True,'duration':25,'price':'40,50'}]}); x=[y for y in one_(j).get('services',[]) if y['service_id']==svc]; t('services',c==200 and x and x[0]['on'] and x[0]['duration']==25 and x[0]['price']=='40,50',(c,str(j)[:400]))
    c,j=api('t_mgr',O1+'/services','PATCH',{'services':[{'service_id':svc,'visible':False}]}); x=[y for y in one_(j).get('services',[]) if y['service_id']==svc]; t('services: the rest stays',c==200 and x and x[0]['on'] and not x[0]['visible'] and x[0]['duration']==25,(c,str(j)[:300]))
    for bad in ({'services':[]},{'services':[{'service_id':'1'}]},{'services':[{'service_id':999999,'on':True}]},{'services':[{'service_id':svc,'duration':1000}]}): code('refused '+str(bad)[:50],400,'t_mgr',O1+'/services','PATCH',bad)
    c,j=api('t_mgr',ST+'places','POST',{'title':'Prova Sede','address':'Via Prova 1','hours':[{'weekday':w,'start':'09:00','end':'12:00'} for w in range(7)]}); t('place made, open all seven days',c==201 and len(one_(j)['hours'] or [])==7,(c,str(j)[:300])); sql('delete from jp_webgbooking_locations where id=%d'%jid(j))
    p0=one_(api('t_mgr',ST+'places/1')[1]); c,j=api('t_mgr',ST+'places/1','PATCH',{'hours':[{'weekday':2,'start':'08:00','end':'12:00'}]}); t('place hours',c==200 and one_(j)['hours']==[{'weekday':2,'start':'08:00','end':'12:00'}] and one_(j)['title']==p0['title'],(c,str(j)[:300]))
    c,j=api('t_mgr',ST+'places/1','PATCH',{k:p0[k] for k in('title','address','phone','email','hours')}); t('place back as it was',one_(j)==p0,(p0,one_(j))); code('place hours empty',400,'t_mgr',ST+'places/1','PATCH',{'hours':[]})
    c,j=api('t_med',E1,'POST',e1); t('medico: his holiday',c==201 and one_(j)['start'] is None,(c,str(j)[:300])); ex=jid(j)
    for bad in ({**e1,'operator_id':1},{**e1,'scope':'site','operator_id':None}): code('medico: not for others',403,'t_med',E1,'POST',bad)
    code('medico: not given to another',403,'t_med',E1+'/%d'%ex,'PATCH',{'operator_id':1}); c,j=api('t_med',E1+'/%d'%ex,'PATCH',{'start':'09:00','end':'11:00'}); t('part of the day',c==200 and one_(j)['start']=='09:00' and one_(j)['note']=='prova',(c,str(j)[:300]))
    c,j=api('t_mgr',E1,'POST',{'scope':'site','date_from':'2028-04-01','date_to':'2028-04-01','kind':'closed'}); ex2=jid(j); code('medico: not that of the site',404,'t_med',E1+'/%d'%ex2); code('medico: not delete it',404,'t_med',E1+'/%d'%ex2,'DELETE')
    t('nor in his list',str(ex2) not in [d['id'] for d in api('t_med',E1)[1]['data']] and str(ex2) in [d['id'] for d in api('t_mgr',E1)[1]['data']])
    code('dates upside down',400,'t_mgr',E1+'/%d'%ex2,'PATCH',{'date_to':'2028-01-01'}); code('deleted',204,'t_mgr',E1+'/%d'%ex2,'DELETE'); code('deleted',204,'t_med',E1+'/%d'%ex,'DELETE')
    for p in ('packs/none/operators',ST+'roles',ST+'ical',ST+'agenda',O+'/2/ical'): code('no such address',404,'t_super',p)
    lg=sql("select message_language_key,message from jp_action_logs where id>%d and extension='com_webgbooking.structure'"%L0); t('structure in the log, from the API',all(k in lg for k in('S_CREATED','S_CHANGED','S_DELETED')) and lg.count('LOG_VIA_API')==len(lg.splitlines()),lg[:500]); t('no contact in the log',not any(k in lg for k in('op@example.com','011 22')),lg[:500])
    for q in ('operators where id','schedules where operator_id','service_operator where operator_id'): sql("delete from jp_webgbooking_%s=%d"%(q,op))
if part('off'):
    import json as J
    cf='wgb_probe.cfg'; keep=open(cf,encoding='utf-8').read(); k=J.loads(keep); now=sql('select count(*),coalesce(max(id),0) from jp_webgbooking_operators; select count(*) from jp_webgbooking_exceptions')
    for st in ('expired','invalid',None):
        k['licence']={'studio':{**k['licence']['studio'],'state':st}} if st else {}; open(cf,'w',encoding='utf-8').write(J.dumps(k))
        try:
            for p in (O,O+'/2/schedule',O+'/2/services',ST+'places',E1): code('licence %s: read'%st,200,'t_super',p)
            for p,m,b in ((O,'POST',{'title':'X'}),(O+'/2','PATCH',{'title':'X'}),(O+'/2/schedule','PATCH',{'own':False}),(O+'/2/services','PATCH',{'services':[]}),(ST+'places','POST',{'title':'X'}),(ST+'places/1','PATCH',{'title':'X'}),(E1,'POST',e1),(E1+'/1','DELETE',None)): code('licence %s: no write'%st,403,'t_super',p,m,b)
        finally: open(cf,'w',encoding='utf-8').write(keep)
    t('licence off: nothing written',now==sql('select count(*),coalesce(max(id),0) from jp_webgbooking_operators; select count(*) from jp_webgbooking_exceptions')); code('licence back',200,'t_super',O)
    sql("update jp_extensions set enabled=0 where element='studio' and folder='webgbooking'"); code('Studio off',404,'t_super',O); code('Studio off',404,'t_super',E1,'POST',e1); code('the core goes on',200,'t_super','bookings?page[limit]=1'); sql("update jp_extensions set enabled=1 where element='studio' and folder='webgbooking'")
    sql("update jp_extensions set enabled=0 where element='webgbooking' and folder='system'"); c,j=api('t_super','status'); t('engine off',c in(200,503),(c,str(j)[:300])); c,j=api('t_super','status/retry','POST'); t('engine off: retry',c in(404,503),(c,str(j)[:300])); sql("update jp_extensions set enabled=1 where element='webgbooking' and folder='system'")
print('API2',' '.join(PARTS) or 'all',n[1],'/',n[0])
