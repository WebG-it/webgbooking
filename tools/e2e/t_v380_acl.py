# Needs a local Joomla 6 with the demo data at 127.0.0.1:8092; WGB_LOCAL_DIR = the folder with php/ and mdb/ next to it.
import os,re,json,base64,subprocess,urllib.parse,urllib.request,urllib.error,http.cookiejar,threading
from concurrent.futures import ThreadPoolExecutor
B='http://127.0.0.1:8092/administrator/index.php'; HERE=os.environ.get('WGB_LOCAL_DIR',os.path.dirname(os.path.abspath(__file__)))
PW='Acl-'+os.urandom(9).hex()
r=subprocess.run([HERE+'/php/php.exe','-c',HERE+'/php/php.ini',os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl_setup.php')],env={**os.environ,'ACL_PW':PW},capture_output=True,text=True); print(r.stdout[-400:],r.stderr[-400:])
G=json.loads(r.stdout.strip().splitlines()[-1])
def sql(q):
    return subprocess.run([HERE+'/mdb/mariadb-11.4.14-winx64/bin/mariadb.exe','--no-defaults','--skip-ssl','--default-character-set=utf8mb4','-h127.0.0.1','-P3399','-uroot','joomla','-Ne',q],capture_output=True,text=True,encoding='utf-8').stdout.strip()
class S:
    def __init__(s): s.cj=http.cookiejar.CookieJar(); s.op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(s.cj))
    def req(s,url,data=None,js=None):
        h={}; b=None
        if js is not None: b=json.dumps(js).encode(); h['Content-Type']='application/json'
        elif data is not None: b=urllib.parse.urlencode(data).encode()
        try: r=s.op.open(urllib.request.Request(url,data=b,headers=h),timeout=90); return r.status,r.read().decode('utf-8','replace')
        except urllib.error.HTTPError as e: return e.code,e.read().decode('utf-8','replace')
def tok(h):
    m=re.search(r'"csrf\.token":"([0-9a-f]{32})"',h) or re.search(r'name="([0-9a-f]{32})" value="1"',h); return m.group(1) if m else ''
def login(u):
    s=S(); _,h=s.req(B); d={'username':u,'passwd':PW,'option':'com_login','task':'login','return':base64.b64encode(b'index.php').decode(),tok(h):'1'}
    _,h=s.req(B,d); s.t=tok(s.req(B+'?option=com_webgbooking&view=bookings')[1]) ; return s
n=[0,0]
def t(name,c,x=''):
    n[0]+=1
    if c:n[1]+=1
    else:print('FAIL',name,str(x)[:300])
P=B+'?option=com_webgbooking'; V=lambda v,e='':P+'&task=pack.display&pack=studio&view='+v+e
sql("update jp_webgbooking_bookings set status='confirmed' where customer_name in ('Rita Longo','Carlo Gallo','Sergio Costa')")
W='&mode=week&date=2026-12-28'
U={u:login(u) for u in ['t_super','t_mgr','t_seg','t_med','t_nil','t_esc']}
for u,s in U.items(): t('login '+u,s.t!='' )
def store(s,comp,act,g,v): return json.loads(s.req(B+'?option=com_config&task=application.store&format=json&'+s.t+'=1',js={'comp':comp,'action':act,'rule':str(g),'value':v,'title':'Dott.ssa Giulia Rossi'})[1])
su=U['t_super']
for a in ['webgbooking.agenda.view','webgbooking.booking.edit','webgbooking.schedule.own']:
    r=store(su,'com_webgbooking.operators.2',a,G['wgb Medico'],'1'); t('store '+a,r.get('data'),r)
r=store(su,'com_webgbooking.operators.3','webgbooking.agenda.view',G['wgb Escluso'],'0'); t('store deny',r.get('data'),r)
r=store(U['t_med'],'com_webgbooking.operators.1','webgbooking.agenda.view',G['wgb Medico'],'1'); t('medico cannot give himself',not r.get('data'),r)
r=store(U['t_mgr'],'com_webgbooking.operators.1','webgbooking.agenda.view',G['wgb Medico'],'1'); t('manager without core.admin cannot',not r.get('data'),r)
t('asset parent is the component',sql("select p.name from jp_assets a join jp_assets p on p.id=a.parent_id where a.name='com_webgbooking.operators.2'")=='com_webgbooking')
ids={k:int(v) for v,k in (l.split('\t') for l in sql("select id,customer_name from jp_webgbooking_bookings").splitlines())}
one,two,three=ids['Sergio Costa'],ids['Rita Longo'],ids['Paolo Neri']   # operators 1, 2, 3
def names(u): h=U[u].req(P+'&view=bookings&limit=0&list[limit]=0')[1]; return [x in h for x in ('Sergio Costa','Rita Longo','Paolo Neri')]
for u,w in {'t_super':[1,1,1],'t_mgr':[1,1,1],'t_seg':[1,1,1],'t_med':[0,1,0],'t_nil':[0,0,0],'t_esc':[1,1,0]}.items(): t('list '+u,names(u)==[bool(x) for x in w],names(u))
for u,w in {'t_super':200,'t_mgr':200,'t_seg':200,'t_med':200,'t_nil':403,'t_esc':200}.items(): c,h=U[u].req(V('agenda')); t('agenda '+u,c==w,c)
h=U['t_med'].req(V('agenda',W+'&operator=0'))[1]; t('medico agenda: only his','Rita Longo' in h and 'Sergio Costa' not in h and 'Paolo Neri' not in h)
t('medico: other operator 403',U['t_med'].req(V('agenda','&operator=1'))[0]==403)
h=U['t_med'].req(V('agenda','&layout=booking&id=%d'%one))[1]; t('medico: other booking not found','Sergio Costa' not in h)
for v,w in {'operators':403,'services':200,'schedule&operator=2':200,'schedule&operator=1':403,'exceptions':200}.items():
    c=U['t_med'].req(V(*(v.split('&',1)[0],'&'+v.split('&',1)[1]) if '&' in v else (v,)))[0]; t('medico screen '+v,c==w,c)
for v,w in {'operators':403,'schedule':403,'services':403,'exceptions':403}.items(): c=U['t_seg'].req(V(v))[0]; t('segreteria screen '+v,c==w,c)
for v in ['operators','schedule','services','exceptions']: c=U['t_mgr'].req(V(v))[0]; t('manager screen '+v,c==200,c)
h=U['t_super'].req(V('operators','&layout=edit&id=2&part=access'))[1]; t('super sees permissions','wgb-operator-permissions' in h and 'webgbooking.agenda.view' in h)
t('new operator: no field','wgb-operator-permissions' not in U['t_super'].req(V('operators','&layout=edit'))[1])
h=U['t_mgr'].req(V('operators','&layout=edit&id=2&part=access'))[1]; t('manager does not see permissions','wgb-operator-permissions' not in h)
t('roles screen gone',U['t_super'].req(V('roles'))[0]!=200 or 'ROLE_' not in U['t_super'].req(V('roles'))[1])
# actions of the core list
def act(u,task,i): return U[u].req(P,{'task':'booking.'+task,'cid[]':i,U[u].t:'1'})
st=lambda i:sql('select status from jp_webgbooking_bookings where id=%d'%i)
act('t_med','complete',one); t('medico cannot change another',st(one)=='confirmed',st(one))
act('t_med','complete',two); t('medico changes his',st(two)=='completed',st(two))
c,_=act('t_nil','complete',one); t('nil 403',c==403 and st(one)=='confirmed',c)
act('t_esc','complete',three); t('escluso cannot change 3',st(three)=='confirmed',st(three))
act('t_seg','complete',one); t('segreteria changes',st(one)=='completed',st(one))
c,_=act('t_seg','delete',one); t('segreteria cannot delete',c==403 and st(one)!='',c)
c,_=U['t_med'].req(P+'&task=pack.submit&pack=studio&view=agenda',{'action':'booking.note','id':one,'internal':'HACK',U['t_med'].t:'1'}); t('medico note on other',sql("select count(*) from jp_webgbooking_bookings where internal_notes='HACK'")=='0')
c,_=U['t_med'].req(P+'&task=pack.submit&pack=studio&view=operators',{'action':'operator.save','id':2,'jform[id]':2,'jform[title]':'HACK',U['t_med'].t:'1'}); t('medico cannot save operators',sql("select count(*) from jp_webgbooking_operators where title='HACK'")=='0' and c==403,c)
# medico must not reach event types / options
for v in ['eventtypes','emails','config']:
    c,h=U['t_med'].req(P+'&view='+v); print('info medico view',v,c,len(h))
sql("update jp_webgbooking_bookings set status='confirmed' where id in (%d,%d)"%(one,two))
m=U['t_med'].req(V('agenda'))[1]; print('menu medico', sorted(set(re.findall(r'pack=studio&amp;view=(\w+)',m))))
print('ACL %d/%d'%(n[1],n[0]))
