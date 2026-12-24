import os
# the card of a provider: every part saved as it is changes nothing, the menu on the left, roles, old addresses
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'t_v380_acl.py'),encoding='utf-8').read(); exec(src[:src.index("t('asset parent is the component'")])
from html.parser import HTMLParser
class Fm(HTMLParser):
    def __init__(s): super().__init__(); s.f=[]; s.c=None; s.sel=None; s.ta=None
    def handle_starttag(s,g,a):
        a=dict(a)
        if g=='form': s.c={'action':a.get('action',''),'d':[]}; s.f.append(s.c)
        if s.c is None: return
        nm=a.get('name')
        if g=='input' and nm and 'disabled' not in a:
            ty=a.get('type','text')
            if ty in('checkbox','radio'):
                if 'checked' in a: s.c['d'].append((nm,a.get('value','on')))
            elif ty not in('submit','button','image','file'): s.c['d'].append((nm,a.get('value','') or ''))
        elif g=='select' and nm and 'disabled' not in a: s.sel=[nm,None]
        elif g=='option' and s.sel and ('selected' in a or s.sel[1] is None): s.sel[1]=a.get('value','')
        elif g=='textarea' and nm: s.ta=[nm,'']
    def handle_startendtag(s,g,a): s.handle_starttag(g,a)
    def handle_data(s,x):
        if s.ta: s.ta[1]+=x
    def handle_endtag(s,g):
        if g=='select' and s.sel: s.c['d'].append((s.sel[0],s.sel[1] or '')); s.sel=None
        if g=='textarea' and s.ta: s.c['d'].append(tuple(s.ta)); s.ta=None
        if g=='form': s.c=None
def form(h,act):
    p=Fm(); p.feed(h); return next((f for f in p.f if ('action',act) in f['d']),None)
import html as H
def send(s,f): return s.op.open(urllib.request.Request(urllib.parse.urljoin(B,H.unescape(f['action'])),data=urllib.parse.urlencode(f['d']).encode()),timeout=60).read().decode('utf-8','replace')
def active(h):
    return [re.sub(r'<[^>]+>|\s+',' ',x).strip() for x in re.findall(r'<a class="[^"]*mm-active[^"]*"[^>]*>(.*?)</a>',h,re.S)]
su=U['t_super']; D={x:sql(x) for x in ()}
state=lambda i:[sql("select * from jp_webgbooking_operators where id=%d"%i),sql("select service_id,operator_id,duration,buffer_before,buffer_after,price_amount,price_currency,visible from jp_webgbooking_service_operator where operator_id=%d order by 1"%i),sql("select weekday,start_min,end_min,location_id,valid_from,valid_to from jp_webgbooking_schedules where operator_id=%d order by 1,2"%i)]
cols=sql("select group_concat(column_name) from information_schema.columns where table_schema='joomla' and table_name='jp_webgbooking_operators'").strip().split(','); gc=[c for c in cols if 'google' in c or c.startswith('gcal') or 'calendar' in c]; print(gc)
keep={c:sql("select ifnull(hex(%s),'-') from jp_webgbooking_operators where id=2"%c).strip() for c in gc}
loc=sql('select ifnull(location_id,0) from jp_webgbooking_operators where id=2').strip(); sql('update jp_webgbooking_operators set location_id=1 where id=2')   # none = the first place: the form shows it, and then saves it
strip=lambda st:[re.sub(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d','',x) for x in st]
try:
    for c in gc:
        ty=sql("select data_type from information_schema.columns where table_schema='joomla' and table_name='jp_webgbooking_operators' and column_name='%s'"%c).strip()
        if ty in('varchar','text','mediumtext'): sql("update jp_webgbooking_operators set %s='%s' where id=2"%(c,'["a@example.invalid","b@example.invalid"]' if 'read' in c or 'busy' in c else 'a@example.invalid'))
    for view,part,act in (('operators','','operator.save'),('operators','calendar','operator.save'),('services','','services.save'),('schedule','','schedule.save')):
        u=V(view,('&layout=edit&id=2'+('&part='+part if part else '')) if view=='operators' else '&operator=2'); h=su.req(u)[1]
        f=form(h,act); t('form '+view+part,f is not None,u); t('menu '+view+part,'Fornitori' in active(h),active(h)); t('no raw keys '+view+part,not re.search(r'>\s*(COM|PLG)_[A-Z_]+',h))
        if f:
            a=strip(state(2)); r=send(su,f); z=strip(state(2)); t('saved as it is '+view+part,a==z,[(x[:200],y[:200]) for x,y in zip(a,z) if x!=y]); t('stays on the card '+view+part,'Giulia Rossi' in r and 'wgb-prov-tabs' in r)
    # a new one, and its next step
    f=form(su.req(V('operators','&layout=edit&id=0'))[1],'operator.save'); f['d']=[(k,'Prova Fornitore' if k=='jform[title]' else v) for k,v in f['d']]; r=send(su,f); i=sql("select id from jp_webgbooking_operators where title='Prova Fornitore'").strip(); t('new one',i.isdigit() and 'Prova Fornitore' in r and 'wgb-prov-tabs' in r); 
    h=su.req(V('operators','&layout=edit&id=0'))[1]; t('no colour chosen: none stored',sql("select ifnull(color,'-') from jp_webgbooking_operators where title='Prova Fornitore'").strip()=='-'); t('a new one has only the details','wgb-prov-tabs' not in h)
    f=form(su.req(V('operators','&layout=edit&id=0'))[1],'operator.save'); send(su,f); t('without a name: not made',sql("select count(*) from jp_webgbooking_operators where title=''").strip()=='0')
    # special days, from the card and in general
    h=su.req(V('exceptions','&operator=2'))[1]; t('special days on the card','wgb-prov-tabs' in h and 'Giulia Rossi' in h)
    h=su.req(V('operators','&layout=edit&id=2&part=access'))[1]; t('permissions: the name the script of Joomla needs','id="jform_title" value="Dott.ssa Giulia Rossi"' in h)
    # menu everywhere
    for v,n_ in (('agenda','Agenda'),('places','Sedi'),('operators','Fornitori'),('exceptions','Giorni speciali')): h=su.req(V(v))[1]; t('menu '+v,n_ in active(h),(active(h),re.findall('>([^<>]*Sed[^<>]*)<',h)[:4]))
    for v,n_ in (('bookings','Prenotazioni'),('booking&id=161','Prenotazioni'),('eventtypes','Tipi di evento'),('google','Google')): h=su.req(P+'&view='+v)[1]; t('menu '+v,n_ in active(h),active(h))
    # roles: the doctor only has himself, nobody else
    for u in ('t_med','t_nil'):
        for v,e in (('operators','&layout=edit&id=3'),('services','&operator=3'),('schedule','&operator=3'),('exceptions','&operator=3')):
            c,h=U[u].req(V(v,e)); t(u+' '+v+' of another','Luca Bianchi' not in h,c)
finally:
    sql('update jp_webgbooking_operators set location_id=nullif(%s,0) where id=2'%loc)
    for c,v in keep.items(): sql("update jp_webgbooking_operators set %s=%s where id=2"%(c,'null' if v=='-' else "x'%s'"%v if v else "''"))
    sql("delete from jp_webgbooking_operators where title='Prova Fornitore'")
print('PROV %d/%d'%(n[1],n[0]))
