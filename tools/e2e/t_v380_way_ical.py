import os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl.py'),encoding='utf-8').read(); src=src[:src.index("t('asset parent is the component'")]
exec(src)
import html as H
su=U['t_super']; ORD=lambda v:P+'&task=pack.submit&pack=studio&view='+v
h=su.req(V('agenda','&layout=new&date=2027-01-19&operator=1'))[1]
o=[(v,H.unescape(x)) for v,x in re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)</option>',h) if v.startswith('20|')]; print(o)
t('three ways in the form',len(o)==3 and 'Google Meet' in o[0][1] and 'Studio Torino' in o[1][1],o)
def new(svc,d,tm,op='0'): 
    a=int(sql('select max(id) from jp_webgbooking_bookings')); r=su.req(ORD('agenda'),{'action':'booking.create','service':svc,'operator':op,'date':d,'time':tm,'name':'Prova Luogo','email':'prova.luogo@example.invalid','phone':'','notes':'','internal':'',su.t:'1'}); b=int(sql('select max(id) from jp_webgbooking_bookings')); return (b if b>a else 0),r[1]
tor=o[1][0]
i,h=new(tor,'2027-01-19','10:00'); t('Torino on a Tuesday refused',i==0)
i,h=new('20|p:0000000000','2027-01-18','10:00'); t('a place that is not there refused',i==0 and 'Scegli come o dove' in H.unescape(h),i)
i,h=new(tor,'2027-01-18','10:00'); t('Torino on a Monday booked',i>0,re.findall(r'alert[^>]*>([^<]{4,200})',h))
row=sql("select concat(location,' ',avail_cfg) from jp_webgbooking_bookings where id=%d"%i); t('in person with the place',row.startswith('place') and 'Via Prova 1' in row,row)
h=H.unescape(su.req(V('agenda','&layout=booking&id=%d'%i))[1]); t('the box says where','Via Prova 1, Torino' in h)
m,h2=new(o[0][0],'2027-01-19','15:00'); t('Meet still booked',m>0 and sql('select location from jp_webgbooking_bookings where id=%d'%m)=='meet'); h=H.unescape(su.req(V('agenda','&layout=booking&id=%d'%m))[1]); t('the box says Google Meet','Google Meet' in h)
h=su.req(V('agenda','&layout=new&from=%d'%i))[1]; t('book again: same service chosen',re.search(r'<option value="20\|[^"]*" selected',h))
op=int(sql('select operator_id from jp_webgbooking_bookings where id=%d'%i)); print('operatore',op)
# calendar on the phone, with the page cache of Joomla on
SITE='http://127.0.0.1:8092/'
sql("update jp_extensions set enabled=1 where element='cache' and folder='system'")
try:
    def link(u,x,on=True): 
        r=U[u].req(ORD('operators'),{'action':'operator.ical','id':x,'do':'on' if on else 'off','names':'1',U[u].t:'1'}); m=re.search(r'(http[^"\s<]*studioical[^"\s<]*)',H.unescape(r[1])); return r[0],(m[1] if m else '')
    c,u1=link('t_super',op); t('link made',c==200 and u1,c)
    def get(u):
        try: r=urllib.request.urlopen(u,timeout=60); return r.status,r.headers.get('Content-Type'),r.read().decode('utf-8')
        except urllib.error.HTTPError as e: return e.code,e.headers.get('Content-Type'),e.read().decode('utf-8','replace')
    a=get(u1); get(u1); t('calendar',a[0]==200 and 'text/calendar' in a[1] and a[2].startswith('BEGIN:VCALENDAR') and a[2].endswith('END:VCALENDAR\r\n'),(a[0],a[1],a[2][:80])); f=a[2].replace('\r\n ',''); t('place in the calendar','LOCATION:Studio Torino\\, Via Prova 1\\, Torino' in f)
    ev=[e for e in f.split('BEGIN:VEVENT') if '20270119T140000Z' in e]; t('Meet has no place',ev and 'LOCATION' not in ev[0],ev[:1])
    c,u2=link('t_super',op); t('old link stops at once, cache on',get(u1)[0]==404,get(u1)[0]); t('new one works',get(u2)[0]==200)
    link('t_super',op,False); t('taken away = 404, cache on',get(u2)[0]==404,get(u2)[0])
finally: sql("update jp_extensions set enabled=0 where element='cache' and folder='system'")
g=G['wgb Escluso']; r=store(su,'com_webgbooking','webgbooking.structure',g,'1'); r=store(su,'com_webgbooking','core.edit',g,'1')
try:
    c,l=link('t_esc',3); t('structure without the agenda of 3: no link',c==403 and not l,c); h=U['t_esc'].req(V('operators','&layout=edit&id=3&part=calendar')); t('and no box',h[0]==200 and 'operator.ical' not in h[1],h[0]); t('operator 2, which he sees: box there','operator.ical' in U['t_esc'].req(V('operators','&layout=edit&id=2&part=calendar'))[1])
finally: [store(su,'com_webgbooking',a,g,'') for a in ('webgbooking.structure','core.edit')]
# operator 2 has hours of her own, Monday to Friday 9-13 and 14-18; Torino receives on Monday and Wednesday, 9-12
sql("delete from jp_webgbooking_bookings where customer_name='Prova Luogo'")
sql("insert into jp_webgbooking_service_operator (service_id,operator_id) values (20,2)")
try:
    a,h=new(tor,'2027-01-19','10:00','2'); t('own hours: Torino on Tuesday refused',a==0); b,h=new(tor,'2027-01-18','15:00','2'); t('own hours: Torino on Monday afternoon refused',b==0)
    c1,h=new(tor,'2027-01-18','10:00','2'); t('own hours: Torino on Monday morning booked',c1>0)
    at=lambda i:sql("select concat(booking_date,' ',booking_time) from jp_webgbooking_bookings where id=%d"%i); mv=lambda i,d,tm:(su.req(ORD('agenda'),{'action':'booking.move','id':i,'date':d,'time':tm,'ctx':'',su.t:'1'}),at(i))[1]
    t('move by the staff: Tuesday refused',mv(c1,'2027-01-19','10:00')=='2027-01-18 10:00'); t('move by the staff: Monday afternoon refused',mv(c1,'2027-01-18','15:00')=='2027-01-18 10:00'); t('move by the staff: Monday at 10:30 done',mv(c1,'2027-01-18','10:30')=='2027-01-18 10:30',at(c1))
    AJ='http://127.0.0.1:8092/index.php?option=com_ajax&group=system&plugin=webgbooking&format=json'; g=S(); mt=sql('select manage_token from jp_webgbooking_bookings where id=%d'%c1); cm=lambda d,tm:(g.req(AJ+'&action=reschedule',{'action':'reschedule','token':mt,'date':d,'time':tm}),at(c1))[1]
    t('move by the customer: Tuesday refused',cm('2027-01-19','10:00')=='2027-01-18 10:30'); t('move by the customer: Monday afternoon refused',cm('2027-01-18','15:00')=='2027-01-18 10:30')
    pg=g.req(AJ.replace('format=json','format=html')+'&action=manage&token='+mt)[1]; q=re.search(r'data-wgb="([^"]+)"',pg); cf=json.loads(H.unescape(q[1])) if q else {}; dd=json.loads(g.req(AJ+'&action=month&from=2027-01-18&to=2027-01-24&ev='+urllib.parse.quote(cf.get('ev',''),safe=''))[1]).get('days',{}); t('hours offered to the customer: only the ones of the place',dd and all(k in('2027-01-18','2027-01-20') and all(x<'12:00' for x in v) for k,v in dd.items() if v),str(dd)[:300])
    d,h=new('20|meet','2027-01-19','10:00','2'); t('control: same Tuesday by Meet booked',d>0); d,h=new('20|meet','2027-01-18','15:00','2'); t('control: same Monday afternoon by Meet booked',d>0)
finally: sql("delete from jp_webgbooking_service_operator where service_id=20 and operator_id=2")
sql("delete from jp_webgbooking_bookings where customer_name='Prova Luogo'")
print('REV',n[1],'/',n[0])
