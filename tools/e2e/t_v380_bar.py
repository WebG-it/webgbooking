import os
# the bar at the top of the forms (Save, Save & Close, Close), the export icon, and the agenda: what does not move and why, another person from the quick panel
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl.py'),encoding='utf-8').read(); exec(src[:src.index("t('asset parent is the component'")])
mg,md=U['t_mgr'],U['t_med']; ORD=lambda v:P+'&task=pack.submit&pack=studio&view='+v
E=lambda h:re.findall(r'<button type="submit" form="adminForm" name="after" value="(\w+)"',h); IN='wgbbar@example.invalid'
clean="delete from jp_webgbooking_bookings where customer_email='%s'; delete from jp_webgbooking_exceptions where note like 'provabarra%%'"%IN
sql(clean)
def bk(op,day,st='confirmed',svc=1): return int(sql("insert into jp_webgbooking_bookings (customer_name,customer_email,customer_phone,booking_date,booking_time,start_utc,end_utc,duration_min,status,service_id,operator_id,event_name,location,created) select 'Prova Barra','%s','000','%s','10:00','%s 09:00:00','%s 09:45:00',45,'%s',%d,%d,title,'phone',now() from jp_webgbooking_eventtypes where id=%d; select last_insert_id()"%(IN,day,day,day,st,svc,op,svc)) or 0)
q=lambda i,f:sql("select ifnull(%s,'') from jp_webgbooking_bookings where id=%d"%(f,i))
try:
    for v,e in {'operators':'&layout=edit&id=2','services':'&operator=2','schedule':'&operator=2','places':'&layout=edit&id=1','exceptions':'&layout=edit&id=0'}.items():
        c,h=mg.req(V(v,e)); t('bar '+v,c==200 and E(h)==['stay','close'] and 'button-cancel' in h and h.count('id="adminForm"')==1,(c,E(h)))
        t('no save at the bottom '+v,'BTN_SAVE' not in h and not re.search(r'<button type="submit" class="btn btn-primary">\s*(Salva|Save)\s*<',h))
    h=mg.req(V('operators'))[1]; t('list: export as an icon','wgb-export' in h and h.count('what=operators&amp;as=')==3 and 'wgb-export-operators' not in h,h.count('what=operators'))
    h=mg.req(V('agenda'))[1]; t('agenda: export as an icon',h.count('what=bookings&amp;as=')==3 and h.count('what=customers&amp;as=')==3 and '#subhead-container { position: static' in h)
    h=md.req(V('schedule','&operator=2'))[1]; m=re.search(r'<a href="([^"]+)" class="button-cancel',h); t('medico: save is there, close goes to the agenda, not to a 403',E(h)==['stay','close'] and m and 'view=agenda' in m[1],m and m[1])
    # save stays, save & close leaves
    f=lambda a,i,n:{'action':'exception.save','id':i,'after':a,'jform[scope]':'site','jform[date_from]':'2027-08-16','jform[date_to]':'2027-08-16','jform[whole_day]':'1','jform[kind]':'closed','jform[note]':n,mg.t:'1'}
    h=mg.req(ORD('exceptions'),f('stay',0,'provabarra 1'))[1]; i=int(sql("select ifnull(max(id),0) from jp_webgbooking_exceptions where note='provabarra 1'")); t('save: created, stays',i>0 and 'name="id" value="%d"'%i in h and 'provabarra 1' in h)
    t('delete in the bar','form="wgbDelete"' in h and 'id="wgbDelete"' in h)
    h=mg.req(ORD('exceptions'),f('close',i,'provabarra 2'))[1]; t('save & close: saved, list',sql("select note from jp_webgbooking_exceptions where id=%d"%i)=='provabarra 2' and 'id="adminForm"' not in h)
    h=mg.req(ORD('exceptions'),dict(f('close',i,'provabarra 3'),**{'jform[date_from]':'x'}))[1]; t('refused: stays on the form even with close','id="adminForm"' in h and sql("select note from jp_webgbooking_exceptions where id=%d"%i)=='provabarra 2')
    mg.req(ORD('exceptions'),{'action':'exception.delete','id':i,mg.t:'1'}); t('deleted',sql("select count(*) from jp_webgbooking_exceptions where id=%d"%i)=='0')
    # the agenda
    a,d=bk(2,'2027-01-12'),bk(2,'2027-01-13','completed'); assert a and d
    h=mg.req(V('agenda','&mode=week&date=2027-01-12'))[1]
    chip=lambda i:(re.search(r'<a class="wgb-chip[^>]*id=%d&[^>]*>'%i,h) or [''])[0]
    t('confirmed: moves',' data-movable="1"' in chip(a) and 'data-operator="2"' in chip(a),chip(a)); t('completed: says why','data-stay="state"' in chip(d) and 'data-movable' not in chip(d) and re.search(r'data-state="\w+"',chip(d)),chip(d))
    t('names take a drop',re.search(r'data-drop data-op="2"',h) and all('data-%s="'%x in h for x in('give','cannot','stay-state','stay-right')) and 'PLG_WEBGBOOKING' not in re.sub(r'<script.*?</script>','',h,flags=re.S))
    p=mg.req(V('agenda','&layout=booking&id=%d'%a))[1]; s=(re.search(r'<select class="form-select" name="operator">(.*?)</select>',p,re.S) or ['',''])[1]; ops=[int(x) for x in re.findall(r'value="(\d+)"',s)]
    want=[int(x) for x in sql("select o.id from jp_webgbooking_service_operator s join jp_webgbooking_operators o on o.id=s.operator_id where s.service_id=1 and o.state=1").split()]
    t('who can take it',sorted(ops)==sorted(want) and 'value="2" selected' in s,(ops,want))
    other=[x for x in ops if x!=2][0]; no=[int(x) for x in sql("select id from jp_webgbooking_operators where state=1").split() if int(x) not in ops][0]
    mv=lambda s,i,dd,tm,op:s.req(ORD('agenda'),{'action':'booking.move','id':i,'date':dd,'time':tm,'operator':op,'ctx':'',s.t:'1'})
    mv(mg,a,'2027-01-12','10:00',no); t('not his service: refused',q(a,'operator_id')=='2')
    mv(md,a,'2027-01-12','10:00',other); t('medico cannot give it away',q(a,'operator_id')=='2')
    free=json.loads(mg.req(P,{'task':'booking.slots','id':a,'from':'2027-01-11','days':7,'operator':other,mg.t:'1'})[1])['days']; day,tm=[(x,y) for x in sorted(free) for y in free[x] if (x,y)!=('2027-01-12','10:00')][0]
    mv(mg,a,day,tm,other); t('another person and another time',(q(a,'operator_id'),q(a,'booking_date'),q(a,'booking_time'))==(str(other),day,tm),(day,tm))
    mv(mg,d,'2027-01-14','10:00',2); t('completed: refused',q(d,'booking_date')=='2027-01-13')
finally: sql(clean)
print('BAR %d/%d'%(n[1],n[0]))
