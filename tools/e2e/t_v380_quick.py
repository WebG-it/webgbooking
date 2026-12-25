import os
# fewer clicks in the agenda, a click on an empty hour, and a cancellation the customer is not told about (panel, card, API): what leaves by email and what the log says
import html as H,socketserver
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_api.py'),encoding='utf-8').read(); exec(src[:src.index("at=lambda j")])
su=U['t_super']; mg=U['t_mgr']; ORD=lambda v:P+'&task=pack.submit&pack=studio&view='+v; EM='wgbquiet@example.invalid'
start=int(sql('select ifnull(max(id),0) from jp_action_logs'))
def last(i): r=[l.split('\t') for l in sql("select message_language_key,user_id,message from jp_action_logs where id>%d and extension='com_webgbooking.booking' and item_id=%d order by id"%(start,i)).splitlines()]; return r[-1] if r else ['','','']
q=lambda i,f:sql("select ifnull(%s,'') from jp_webgbooking_bookings where id=%d"%(f,i))
def bk(day,st='confirmed'): return int(sql("insert into jp_webgbooking_bookings (customer_name,customer_email,customer_phone,booking_date,booking_time,start_utc,end_utc,duration_min,status,service_id,operator_id,event_name,location,created) select 'Prova Quieta','%s','000','%s','10:00','%s 09:00:00','%s 09:45:00',45,'%s',1,2,title,'phone',now() from jp_webgbooking_eventtypes where id=1; select last_insert_id()"%(EM,day,day,day,st)) or 0)
got=[]
class Sink(socketserver.StreamRequestHandler):
    def handle(s):
        w=lambda x:s.wfile.write((x+'\r\n').encode()); w('220 sink'); to=[]
        for l in s.rfile:
            c=l.decode('latin1').strip(); u=c.upper()
            if u.startswith('RCPT'): to.append(c.lower())
            if u.startswith('DATA'):
                w('354 go'); body=[]
                for x in s.rfile:
                    if x.strip()==b'.': break
                    body.append(x.decode('latin1'))
                got.append((' '.join(to),''.join(body))); to=[]; w('250 ok'); continue
            if u.startswith('QUIT'): w('221 bye'); return
            w('250 ok')
sink=None
try: sink=socketserver.ThreadingTCPServer(('127.0.0.1',25),Sink); threading.Thread(target=sink.serve_forever,daemon=True).start()
except OSError as e: print('no sink',e)
mine=lambda:len([1 for a,_ in got if EM in a])
clean="delete from jp_webgbooking_bookings where customer_email='%s'"%EM; sql(clean)
try:
    a,b,c,d,e,f=[bk('2027-01-%02d'%x) for x in(12,13,14,15,18,19)]; pan=lambda s,i:s.req(V('agenda','&layout=booking&id=%d'%i))[1]
    h=pan(mg,a); t('panel: buttons in sight',h.count('data-wgb-part=')==2 and 'name="confirm" value="1"' in h and 'type="checkbox"' not in h.split('data-wgb-detail')[1].split('wgb-d-foot')[0])
    t('two ways to cancel, two to move',all(x in h for x in('name="tell" value="1"','name="tell" value="0"','name="notify" value="1"','name="notify" value="0"','data-slots=','data-wgb-note')))
    t('no key in sight, no word of the sector left',not re.search(r'%customer|PLG_WEBGBOOKING',re.sub(r'<script.*?</script>','',h,flags=re.S)))
    r=mg.req(P,{'task':'booking.slots','id':a,'from':'2027-01-11','days':14,'operator':2,mg.t:'1'}); t('free times',json.loads(r[1]).get('ok') and json.loads(r[1])['days'],r[1][:200])
    w=mg.req(V('agenda','&mode=week&date=2027-01-12'))[1]; m=re.search(r'<a class="wgb-add"[^>]*href="([^"]*date=2027-01-13[^"]*time=10:00)"',w); n1=mg.req('http://127.0.0.1:8092'+H.unescape(m[1]))[1] if m else ''; t('empty hour: day and time in the form','value="2027-01-13"' in n1 and 'value="10:00"' in n1)
    w=mg.req(V('agenda','&mode=month&date=2027-01-12'))[1]; t('month: a way in on every day',w.count('class="wgb-add"')==w.count('wgb-month-day'),(w.count('class="wgb-add"'),w.count('wgb-month-day')))
    can=lambda s,i,**k:s.req(ORD('agenda'),dict({'action':'booking.cancel','id':i,'confirm':'1','ctx':'',s.t:'1'},**k))[1]
    n0=mine(); h=can(mg,a,tell='0'); l=last(a); t('panel, quiet',q(a,'status')=='cancelled' and l[0]=='COM_WEBGBOOKING_LOG_CANCELLED_QUIET_STAFF' and l[1]==sql("select id from jp_users where username='t_mgr'"),l); t('quiet: said','MSG_CANCELLED' not in h and 'avvisato, come hai scelto' in json.loads('"'+re.sub(r'(?<!\\)"','\\"',h[h.find('joomla.messages'):][:400])+'"') if 'joomla.messages' in h else False,h[h.find('joomla.messages'):][:300])
    can(mg,b,tell='1'); l=last(b); t('panel, told',l[0].endswith('LOG_CANCELLED_STAFF'),l)
    n0=mine(); mg.req(P,{'task':'booking.cancel','id':c,'cid[]':c,'stay':1,'tell':'0',mg.t:'1'}); t('card, quiet',q(c,'status')=='cancelled' and last(c)[0].endswith('CANCELLED_QUIET_STAFF'),(last(c),mine()))
    mg.req(P,{'task':'booking.cancel','cid[]':d,mg.t:'1'}); t('list, as before: told',last(d)[0].endswith('LOG_CANCELLED_STAFF') ,(last(d),mine()))
    n0=mine(); api('t_mgr','bookings/%d'%e,'PATCH',{'status':'cancelled','notify':False}); t('api, quiet',last(e)[0].endswith('CANCELLED_QUIET_STAFF'),last(e))
    api('t_mgr','bookings/%d'%f,'PATCH',{'status':'cancelled'}); t('api, as before: told',last(f)[0].endswith('LOG_CANCELLED_STAFF') ,(last(f),mine()))
    x=H.unescape(re.sub(r'<[^>]+>','',(mg.req(P+'&view=booking&id=%d'%a)[1].split('id="wgb-bk-log"')+[''])[1].split('</section>')[0])); t('in the history of the card','scegliendo di non avvisare chi aveva prenotato' in x and '{' not in x,x[:300])
    x=H.unescape(re.sub(r'<[^>]+>','',su.req(B+'?option=com_actionlogs&view=actionlogs')[1])); t('in the actions log of Joomla','scegliendo di non avvisare' in x)
    # what leaves by email: the site under test has the mail off, so the engine is asked in a process of its own, with the mail on and a pretend server
    if sink:
        y,z=bk('2027-01-20'),bk('2027-01-21')
        r=subprocess.run([HERE+'/php/php.exe','-c',HERE+'/php/php.ini','-d','SMTP=127.0.0.1','-d','smtp_port=25','-d','sendmail_from=sito@example.invalid',os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_mail_try.php'),'%d:0'%y],capture_output=True,text=True); k=len(got); t('quiet: nothing to the customer',mine()==0 and '"quiet":true' in r.stdout and '"mail":false' in r.stdout,(r.stdout[-300:],r.stderr[-200:],[x[0] for x in got])); st=[x for x in got if EM not in x[0]]; print('to the staff:',len(st))
        r=subprocess.run([HERE+'/php/php.exe','-c',HERE+'/php/php.ini','-d','SMTP=127.0.0.1','-d','smtp_port=25','-d','sendmail_from=sito@example.invalid',os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_mail_try.php'),'%d:1'%z],capture_output=True,text=True); t('told: one to the customer',mine()==1 and '"mail":true' in r.stdout,(r.stdout[-300:],r.stderr[-200:],[x[0] for x in got]))
        import email,email.header; sj=[str(email.header.make_header(email.header.decode_header(email.message_from_string(b)['Subject'] or ''))) for _,b in got]; print(sj)
finally:
    sql(clean)
    if sink: sink.shutdown()
print('QUICK %d/%d'%(n[1],n[0]))
