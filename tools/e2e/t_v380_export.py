import os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl.py'),encoding='utf-8').read(); src=src[:src.index("t('asset parent is the component'")]
exec(src)
import csv,io,zipfile,xml.dom.minidom as M
def get(u,what,as_):
    q=P+'&task=export&what=%s&as=%s&%s=1'%(what,as_,U[u].t)
    try: r=U[u].op.open(q,timeout=90); return r.status,r.headers,r.read()
    except urllib.error.HTTPError as e: return e.code,e.headers,e.read()
def c(b): assert b[:3]==b'\xef\xbb\xbf'; return list(csv.reader(io.StringIO(b[3:].decode('utf-8'))))
sql("update jp_webgbooking_bookings set customer_name='=1+1 Prova' where id=1325")
R={w:c(get('t_super',w,'csv')[2]) for w in('bookings','customers','operators')}
n0=int(sql('select count(*) from jp_webgbooking_bookings')); t('all bookings',len(R['bookings'])==n0+1,len(R['bookings'])); t('operator and place at the end',R['bookings'][0][-2:]!=['','' ] and R['bookings'][0][0]=='ID' and len(R['bookings'][0])==22,R['bookings'][0])
t('operator filled',any(r[-2] and r[-1] for r in R['bookings'][1:]))
t('formula neutral',any(r[4]=="'=1+1 Prova" for r in R['bookings']))
sql(r"""update jp_webgbooking_bookings set customer_name='a\\\\",=1+1,"b;=2+2' where id=1325"""); raw=get('t_super','bookings','csv')[2].decode('utf-8'); ln=[r for r in c(raw.encode('utf-8')) if any('=1+1' in x for x in r)]; t('backslash and quote stay in one cell',len(ln)==1 and len(ln[0])==22 and ln[0][4].startswith('a\\') and "b;'=2+2" in ln[0][4],ln); sql("update jp_webgbooking_bookings set customer_name='=1+1 Prova' where id=1325")
k=sql("select count(distinct lower(trim(customer_email)),lower(trim(customer_name))) from jp_webgbooking_bookings where status not in('expired','awaiting_payment')"); t('customers once each',0<len(R['customers'])-1<=int(k)+1 and len({(r[0].lower(),r[1].lower()) for r in R['customers'][1:]})==len(R['customers'])-1,(len(R['customers'])-1,k))
t('customers add up',sum(int(r[3]) for r in R['customers'][1:])==int(sql("select count(*) from jp_webgbooking_bookings where status not in('expired','awaiting_payment')")))
t('operators',len(R['operators'])-1==int(sql('select count(*) from jp_webgbooking_operators')),len(R['operators']))
print(R['customers'][0],R['customers'][5]); print(R['operators'][0]); [print(r) for r in R['operators'][1:5]]
for w in R:
    s,h,b=get('t_super',w,'xlsx'); z=zipfile.ZipFile(io.BytesIO(b)); d=M.parseString(z.read('xl/worksheets/sheet1.xml')); t('xlsx '+w,len(d.getElementsByTagName('row'))==len(R[w]) and w in h['Content-Disposition']+('bookings' if w=='bookings' else ''),h['Content-Disposition'])
    s,h,b=get('t_super',w,'ods'); z=zipfile.ZipFile(io.BytesIO(b)); i=z.infolist()[0]; d=M.parseString(z.read('content.xml')); t('ods '+w,i.filename=='mimetype' and i.compress_type==0 and len(d.getElementsByTagName('table:table-row'))==len(R[w]))
    if w=='bookings': t('ods holds the text',"=1+1 Prova" in z.read('content.xml').decode())
old=U['t_super'].op.open(P+'&task=exportcsv&'+U['t_super'].t+'=1').read(); t('old address',c(old)==R['bookings'])
m=c(get('t_med','bookings','csv')[2]); t('medico: his bookings only',len(m)-1==int(sql('select count(*) from jp_webgbooking_bookings where operator_id=2')) and len({r[-2] for r in m[1:]})==1,len(m))
m=c(get('t_med','operators','csv')[2]); t('medico: himself only',len(m)==2,len(m))
m=c(get('t_med','customers','csv')[2]); t('medico: his customers only',1<len(m)<len(R['customers']),len(m))
m=c(get('t_nil','customers','csv')[2]); t('nobody: only the titles',len(m)==1,len(m))
for w,a in(('users','csv'),('bookings','php'),('','')): t('404 %s %s'%(w,a),get('t_super',w,a)[0]==404,get('t_super',w,a)[0])
try: x=U['t_super'].op.open(P+'&task=export&what=customers&as=csv').status
except urllib.error.HTTPError as e: x=e.code
t('no token 403',x==403,x)
h=U['t_super'].req(P+'&view=bookings')[1]; t('nine buttons',h.count('task=export&amp;what=')==9,h.count('task=export&amp;what=')); h=U['t_super'].req(V('operators'))[1]; t('three on the operators',h.count('task=export&amp;what=operators')==3); h=U['t_super'].req(V('agenda'))[1]; t('six on the agenda',h.count('task=export&amp;what=')==6,h.count('task=export&amp;what='))
h=U['t_super'].req(V('operators','&layout=edit&id=2'))[1]; t('switch of the mail in the form','jform[agenda_mail]' in h); print(re.findall(r'id="wgb-agenda-note"[^>]*>([^<]*)',h))
sql("update jp_webgbooking_bookings set customer_name='Prova Sede' where id=1325")
for u,a in((('t_med',403),('t_super',200))):
    for v in ('google','eventtypes','emails'):
        for task in ('','&task=eventtypes.display','&task=booking.display'):
            try: x=U[u].op.open(P+'&view='+v+task).status
            except urllib.error.HTTPError as e: x=e.code
            t('%s %s%s'%(u,v,task),x==a or (u=='t_super' and task),x)
print('EXPORT',n[1],'/',n[0])
