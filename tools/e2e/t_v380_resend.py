import os

# the confirmation sent again by the staff: three times in 24 hours for one booking, the ones that did not go out do not count, and a line in the log without the address
import html as H,time
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_quick.py'),encoding='utf-8').read(); exec(src[:src.index("mine=lambda")])
NM='Prova Reinvio'; clean="delete from jp_webgbooking_bookings where customer_name='%s'"%NM; sql(clean)
txt=lambda h:H.unescape(re.sub(r'<[^>]+>',' ',re.sub(r'<script(?! type="application/json).*?</script>','',h,flags=re.S)))
def said(h): return ' '.join(json.dumps(json.loads(x).get('joomla.messages',''),ensure_ascii=False) for x in re.findall(r'<script type="application/json" class="joomla-script-options[^"]*">(.*?)</script>',h,re.S))+txt(h)
def mk(d): i=bk(d); sql("update jp_webgbooking_bookings set customer_name='%s' where id=%d"%(NM,i)); return i
def run(*ops): return subprocess.Popen([HERE+'/php/php.exe','-c',HERE+'/php/php.ini','-d','SMTP=127.0.0.1','-d','smtp_port=25','-d','sendmail_from=sito@example.invalid',os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_nomail_try.php'),*ops],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
def out(p): o,e=p.communicate(timeout=100); return [json.loads(l) for l in o.decode('utf-8').splitlines() if l[:1] in '{['] or [e.decode('utf-8','replace')[-400:]]
lines=lambda i,k='RESENT':int(sql("select count(*) from jp_action_logs where id>%d and item_id=%d and message_language_key like '%%LOG_%s\\_%%'"%(start,i,k)))
def ed(i,resend=1,**k):
    m=re.search(r'name="mark" value="(\w+)"',mg.req(P+'&view=booking&id=%d'%i)[1])
    return mg.req(P,dict({'task':'booking.save','id':i,'mark':m[1] if m else '','resend':resend,mg.t:'1'},**{'booking[%s]'%a:b for a,b in k.items()}))[1]
try:
    a,b,c,d=mk('2027-02-02'),mk('2027-02-03'),mk('2027-02-04'),mk('2027-02-05')
    t('pretend mail server',sink is not None)
    o=out(run(*['%d:resend'%a]*4)); t('three go out, the fourth does not',[x.get('mail') for x in o[:3]]==[True]*3 and o[3]['status']=='limit',o)
    t('three emails left',sum(EM in x for x,_ in got)==3,[x for x,_ in got]); t('three instants kept',len(q(a,'resends').split(','))==3); t('three lines in the log',lines(a)==3,lines(a))
    m=sql("select message from jp_action_logs where id>%d and item_id=%d order by id desc limit 1"%(start,a)); t('log: never the address',EM not in m,m)
    x=said(ed(a,customer_name=NM,notes='cambio con limite')); t('panel: said why and when',"togli la spunta all'invio" in x.replace('\u2019',"'").replace('\\u0027',"'") and '%1' not in x,x[:300]); t('panel: nothing half saved',q(a,'notes')!='cambio con limite')
    h=mg.req(P+'&view=booking&id=%d'%a)[1]; t('panel: in the history of the card','ha mandato di nuovo' in txt(h) and 'RESENT' not in txt(h))
    ed(a,resend=0,notes='senza invio'); t('without the email it is saved',q(a,'notes')=='senza invio')
    co,j=api('t_mgr','bookings/%d'%a,'PATCH',{'resend':True}); t('api: 429',co==429,(co,j)); 
    sql("update jp_webgbooking_bookings set resends='%d,%d,%d' where id=%d"%(time.time()-86460,time.time()-300,time.time()-200,a)); o=out(run('%d:resend'%a)); t('a day later there is room',o[0].get('mail') is True and len(q(a,'resends').split(','))==3,(o,q(a,'resends')))
    x=said(ed(b)); t('mail of the site off: it did not go out, not counted, no line',q(b,'resends')=='' and lines(b)==0,(q(b,'resends'),lines(b))); t('and it says so','COM_WEBGBOOKING' not in x and 'PLG_SYSTEM_WEBG' not in x,re.findall(r'.{80}(?:COM_WEBGBOOKING|PLG_SYSTEM).{80}',x)[:3])
    sql("update jp_webgbooking_bookings set resends='%d,%d' where id=%d"%(time.time()-60,time.time()-50,c)); g0=len(got); ps=[run('%d:resend'%c) for _ in range(4)]; r=[out(p)[0] for p in ps]
    t('four together with one place left: one goes',sum(1 for x in r if isinstance(x,dict) and x.get('mail') is True)==1 and len(got)-g0==1 and len(q(c,'resends').split(','))==3,(r,len(got)-g0,q(c,'resends')))
    for bad in ('x','99999999999,99999999999,99999999999'):
        sql("update jp_webgbooking_bookings set resends='%s' where id=%d"%(bad,d)); o=out(run('%d:resend'%d)); t('column written badly: no error (%s)'%bad[:6],isinstance(o[0],dict) and o[0].get('status') in('ok','limit'),o)
    co,j=api('t_med','bookings/%d'%d,'PATCH',{'resend':True}); t('who may not change it may not send it',co in(403,404) or int(q(d,'operator_id'))==2,(co,j))
    full='%d,%d,%d'%(time.time()-400,time.time()-300,time.time()-200); sql("update jp_webgbooking_bookings set status='pending',resends='%s' where id=%d"%(full,b)); g0=len(got)
    x=said(mg.req(P,{'task':'booking.confirmnotify','id':b,'cid[]':b,mg.t:'1'})[1]); t('confirm and tell counts too: stopped and said','Non confermata' in x and '%1' not in x and q(b,'status')=='pending' and len(got)==g0,x[:300])
    x=said(mg.req(P+'&task=pack.submit&pack=studio&view=agenda',{'action':'booking.outcome','id':b,'to':'confirm',mg.t:'1'})[1]); t('the same from the calendar','Non confermata' in x and q(b,'status')=='pending',x[:300])
    co,j=api('t_mgr','bookings/%d'%b,'PATCH',{'status':'confirmed','notify':True}); t('the same from the api: 429',co==429 and q(b,'status')=='pending',(co,j))
    co,j=api('t_mgr','bookings/%d'%b,'PATCH',{'status':'confirmed'}); t('confirmed without telling: always',co==200 and q(b,'status')=='confirmed' and len(got)==g0,(co,j))
    t('no resends in the api','resends' not in json.dumps(api('t_mgr','bookings/%d'%a)[1]))
finally:
    sql(clean)
    if sink: sink.shutdown()
print('RESEND %d/%d'%(n[1],n[0]))
