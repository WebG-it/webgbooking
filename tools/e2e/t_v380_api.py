import os
import html as H
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl.py'),encoding='utf-8').read(); src=src[:src.index("r=store(su,'com_webgbooking.operators.3'")] if False else src[:src.index("t('asset parent is the component'")]
exec(src)
one=int(sql("select id from jp_webgbooking_bookings where customer_name='Sergio Costa' limit 1"))
F='http://127.0.0.1:8092/index.php'; A='http://127.0.0.1:8092/api/index.php/v1/webgbooking/'
grp={u:int(sql("select group_id from jp_user_usergroup_map m join jp_users x on x.id=m.user_id where username='%s'"%u)) for u in U}
sql("update jp_extensions set enabled=1 where element='webgbooking' and folder='webservices'")
old='{}'
sql("update jp_extensions set params='%s' where element='token' and folder='user'"%json.dumps({'allowedUserGroups':[8]+sorted(set(grp.values()))}))
for u in ('t_mgr','t_seg','t_med','t_nil'):
    r=store(su,'root.1','core.login.api',grp[u],'1'); t('login api '+u,r.get('data'),r)
    r=store(su,'com_webgbooking','core.api',grp[u],'1'); t('core.api '+u,r.get('data'),r)
r=store(su,'root.1','core.login.api',grp['t_esc'],'1')      # may enter the API, not this component
for u in ('t_seg','t_med','t_nil','t_esc'):
    r=store(su,'root.1','core.login.site',grp[u],'1'); t('login site '+u,r.get('data'),r)
def token(u):
    s=S(); _,h=s.req(F+'?option=com_users&view=login')
    s.req(F,{'username':u,'password':PW,'option':'com_users','task':'user.login','return':'',tok(h):'1'})
    E_=F+'?option=com_users&view=profile&layout=edit'
    _,h=s.req(E_)
    g=lambda k:H.unescape((re.search(r'<input[^>]*name="jform\[%s\]"[^>]*value="([^"]*)"'%re.escape(k),h) or re.search(r'<input[^>]*value="([^"]*)"[^>]*name="jform\[%s\]"'%re.escape(k),h) or [0,''])[1])
    s.req(F+'?option=com_users',{'jform[id]':g('id'),'jform[name]':g('name') or u,'jform[username]':u,'jform[email1]':g('email1'),'jform[joomlatoken][enabled]':'1','option':'com_users','task':'profile.save',tok(h):'1'})
    _,h=s.req(E_); m=re.search(r'<input[^>]*id="jform_joomlatoken_token"[^>]*>',h) or re.search(r'<input[^>]*name="jform\[joomlatoken\]\[token\]"[^>]*>',h)
    v=re.search(r'value="([^"]+)"',m.group(0)) if m else None
    return H.unescape(v.group(1)) if v else ''
K={u:token(u) for u in U}
for u in K: t('token '+u,len(K[u])>40)
def api(u,path,method='GET',js=None):
    h={'Accept':'application/vnd.api+json'}
    if u: h['Authorization']='Bearer '+K[u]
    b=None
    if js is not None: b=js if isinstance(js,bytes) else json.dumps(js).encode(); h['Content-Type']='application/json'
    try: r=urllib.request.urlopen(urllib.request.Request(A+path,data=b,headers=h,method=method),timeout=60); c,x=r.status,r.read()
    except urllib.error.HTTPError as e: c,x=e.code,e.read()
    try: return c,json.loads(x)
    except Exception: return c,{'raw':x[:300]}
at=lambda j:[d['attributes'] for d in j.get('data',[])]
ALL=['bookings','services','operators','places','slots?filter[service]=1&filter[from]=2027-01-01&filter[to]=2027-01-15','report?filter[from]=2026-12-01&filter[to]=2027-01-31']
for p in ALL: c,j=api(None,p); t('no token '+p,c==401,(c,j))
for p in ALL: c,j=api('t_esc',p); t('no core.api '+p,c==403,(c,j))
for p in ALL: c,j=api('t_nil',p); t('no scope '+p,c==403,(c,j))
for p in ALL: c,j=api('t_super',p); t('super '+p,c==200 and len(j['data'])>0,(c,str(j)[:300]))
c,j=api('t_super','bookings?page[limit]=5&filter[from]=2027-01-04&filter[to]=2027-01-04'); a=at(j)
t('limit',len(a)==5 and j['meta']['total']>5,j.get('meta')); t('only the day',all(x['date']=='2027-01-04' for x in a))
raw=json.dumps(j); t('no secret field',not any(k in raw for k in ('manage_token','ip_hash','hook_cfg','stripe','pending_ctx','cust_cfg','staff_to')))
c,j=api('t_super','bookings?personal=0&page[limit]=200'); t('no personal',not any(k in json.dumps(j) for k in ('"name"','@','"phone"')))
c,j=api('t_super','bookings?page[limit]=9999'); t('cap',len(j['data'])==200)
c,j=api('t_med','bookings?page[limit]=200'); t('medico only his',{x['operator_id'] for x in at(j)}=={2},{x['operator_id'] for x in at(j)})
c,j=api('t_med','operators'); t('medico operators',[x['title'] for x in at(j)] and len(j['data'])==1,j)
c,j=api('t_med','report?filter[from]=2026-12-01&filter[to]=2027-01-31&filter[by]=operator'); t('medico report',[d['id'] for d in j['data']]==['2'],j)
t('medico other 404',api('t_med','bookings/%d'%one)[0]==404); t('medico patch other 404',api('t_med','bookings/%d'%one,'PATCH',{'status':'cancelled'})[0]==404)
for by in ('day','month','service','operator','place','status','origin','way'):
    c,j=api('t_super','report?filter[from]=2026-12-01&filter[to]=2027-01-31&filter[by]='+by); n0=int(sql("select count(*) from jp_webgbooking_bookings where booking_date between '2026-12-01' and '2027-01-31' and status not in('expired','awaiting_payment')")); t('report '+by,c==200 and j['meta']['total']==n0,(c,j.get('meta'),n0))
for p in ("bookings?filter[from]=2027-02-31","report?filter[from]=x&filter[to]=2027-01-01","report?filter[from]=2026-12-01&filter[to]=2027-01-01&filter[by]=evil","slots","bookings?filter[from][]=1"): c,j=api('t_super',p); t('400 '+p,c==400 or ('[]' in p and c==200),(c,j))
for p in ("bookings?filter[search]=%27%20OR%201%3D1--","bookings?filter[status]=x%27)%20OR%201%3D1--"): c,j=api('t_super',p); t('inj '+p,c==200 and len(j['data'])==0,(c,str(j)[:200]))
c,j=api('t_super','services'); s=[x for x in at(j) if x['slug']=='consulenza'][0]; t('ways',len(s['ways'])==3,s); sid=int([d['id'] for d in j['data'] if d['attributes']['slug']=='consulenza'][0]); tor=s['ways'][1]['way']
sl=lambda w:at(api('t_super','slots?filter[service]=%d&filter[from]=2027-01-10&filter[to]=2027-01-20&filter[way]=%s'%(sid,w))[1])
x=sl(tor); t('slots of the place',x and all(q<='11:30' for d in x for q in d['times']),x[:2]); t('slots wider online',sum(len(d['times']) for d in sl('meet'))>sum(len(d['times']) for d in x))
t('unknown way empty',sl('p:0000000000')==[])
day,h1,h2=x[0]['date'],x[0]['times'][0],x[1]['times'][0]; day2=x[1]['date']
N={'service':sid,'date':day,'time':h1,'way':tor,'name':'Prova API','email':'prova.api@example.com'}
t('mgr create without email',api('t_mgr','bookings','POST',{**N,'email':'no'})[0]==400); t('body',api('t_mgr','bookings','POST',b'xx')[0]==400); t('list body',api('t_mgr','bookings','POST',[1])[0]==400)
t('outside hours of the place',api('t_mgr','bookings','POST',{**N,'time':'17:00'})[0]==409)
c,j=api('t_med','bookings','POST',N); t('medico cannot create for another',c in(403,409),(c,j))
c,j=api('t_mgr','bookings','POST',N); t('create 201',c==201 and 'Studio Torino' in j['data']['attributes']['where'],(c,j)); bid=int(j['data']['id']) if c==201 else 0
t('twice 409',api('t_mgr','bookings','POST',N)[0]==409)
c,j=api('t_mgr','bookings/%d'%bid,'PATCH',{'date':day2,'time':h2}); t('move',c==200 and j['data']['attributes']['date']==day2 and 'Studio Torino' in j['data']['attributes']['where'],(c,j))
t('move out of hours',api('t_mgr','bookings/%d'%bid,'PATCH',{'time':'17:00'})[0]==409); t('bad date',api('t_mgr','bookings/%d'%bid,'PATCH',{'date':'2027-13-01'})[0]==400)
t('two things',api('t_mgr','bookings/%d'%bid,'PATCH',{'time':h2,'status':'completed'})[0]==400); t('nothing',api('t_mgr','bookings/%d'%bid,'PATCH',{})[0]==400); t('bad status',api('t_mgr','bookings/%d'%bid,'PATCH',{'status':'expired'})[0]==400)
c,j=api('t_mgr','bookings/%d'%bid,'PATCH',{'internal_notes':'<b>portare</b> referto'}); t('note',c==200 and j['data']['attributes']['internal_notes']=='portare referto',(c,j))
c,j=api('t_mgr','bookings/%d'%bid,'PATCH',{'status':'no-show'}); t('no-show',c==200 and j['data']['attributes']['status']=='no-show',(c,j))
c,j=api('t_mgr','bookings/%d'%bid,'PATCH',{'status':'cancelled'}); t('cancel',c==200 and j['data']['attributes']['status']=='cancelled',(c,j))
t('cancelled stays',api('t_mgr','bookings/%d'%bid,'PATCH',{'status':'confirmed'})[0]==409); t('no delete',api('t_super','bookings/%d'%bid,'DELETE')[0] in(404,405)); t('404',api('t_super','bookings/999999')[0]==404)
sql("update jp_extensions set enabled=0 where element='webgbooking' and folder='webservices'"); t('off = not there',api('t_super','bookings')[0]==404); sql("update jp_extensions set enabled=1 where element='webgbooking' and folder='webservices'")
sql("update jp_extensions set params='%s' where element='token' and folder='user'"%(old or '{}'))
print('API',n[1],'/',n[0])
