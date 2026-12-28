(function(){
  if(window.__wgbBooted)return;window.__wgbBooted=1;
  function startToday(){var d=new Date();d.setHours(0,0,0,0);return d;}
  function sameDay(a,b){return a&&b&&a.getFullYear()==b.getFullYear()&&a.getMonth()==b.getMonth()&&a.getDate()==b.getDate();}
  function fmtFull(d,loc){try{return d.toLocaleDateString(loc,{weekday:'long',day:'numeric',month:'long'});}catch(e){return (d.getMonth()+1)+'/'+d.getDate();}}
  function monthLabel(d,loc){try{return d.toLocaleDateString(loc,{month:'long',year:'numeric'});}catch(e){return (d.getMonth()+1)+' '+d.getFullYear();}}
  function weekdays(loc){var b=new Date(2024,0,1),a=[];for(var i=0;i<7;i++){var d=new Date(b);d.setDate(b.getDate()+i);try{a.push(d.toLocaleDateString(loc,{weekday:'short'}));}catch(e){a.push(['Mo','Tu','We','Th','Fr','Sa','Su'][i]);}}return a;}
  /* ---- time zones: the server works in the SITE zone; the visitor sees (and books) in the zone chosen under the calendar ---- */
  var fmtCache={},wgbSeq=0;
  function tzOk(z){try{if(!z||typeof z!=='string')return false;new Intl.DateTimeFormat('en',{timeZone:z});return true;}catch(e){return false;}}
  function tzFmt(z){return fmtCache[z]||(fmtCache[z]=new Intl.DateTimeFormat('en-US',{timeZone:z,hourCycle:'h23',year:'numeric',month:'numeric',day:'numeric',hour:'numeric',minute:'numeric',second:'numeric'}));}
  function tzParts(ms,z){var p=tzFmt(z).formatToParts(new Date(ms)),o={};for(var i=0;i<p.length;i++){if(p[i].type!=='literal')o[p[i].type]=+p[i].value;}if(o.hour===24)o.hour=0;return o;}
  function tzOff(ms,z){var p=tzParts(ms,z);return Date.UTC(p.year,p.month-1,p.day,p.hour,p.minute,p.second)-Math.floor(ms/1000)*1000;}
  /* the instant (ms) of a wall-clock time in a zone, right across a change of the clock */
  function wallMs(y,mo,d,h,mi,z){var g=Date.UTC(y,mo-1,d,h,mi,0),o1=tzOff(g,z),r=g-o1,o2=tzOff(r,z);if(o2!==o1)r=g-o2;return r;}
  function pad2x(n){return (n<10?'0':'')+n;}
  /* the best-known city of each zone: it stands for its group in the menu (so "Eastern" is New York, not Detroit); also the list when the browser cannot give all the zones */
  var TZ_LIST=['Pacific/Honolulu','America/Anchorage','America/Los_Angeles','America/Phoenix','America/Denver','America/Chicago','America/Mexico_City','America/New_York','America/Toronto','America/Bogota','America/Lima','America/Caracas','America/Halifax','America/Santiago','America/Sao_Paulo','America/Argentina/Buenos_Aires','America/St_Johns','Atlantic/Reykjavik','Atlantic/Azores','Europe/London','Europe/Dublin','Europe/Lisbon','Europe/Paris','Europe/Rome','Europe/Berlin','Europe/Madrid','Europe/Athens','Europe/Helsinki','Europe/Istanbul','Europe/Moscow','Africa/Casablanca','Africa/Lagos','Africa/Cairo','Africa/Johannesburg','Africa/Nairobi','Asia/Jerusalem','Asia/Riyadh','Asia/Tehran','Asia/Dubai','Asia/Karachi','Asia/Kolkata','Asia/Dhaka','Asia/Bangkok','Asia/Jakarta','Asia/Shanghai','Asia/Hong_Kong','Asia/Singapore','Asia/Manila','Asia/Tokyo','Asia/Seoul','Australia/Perth','Australia/Adelaide','Australia/Sydney','Pacific/Auckland','UTC'];
  /* options of the zone menu: "<long name> (<current time there>)", one per distinct (name, clock rules); the zone in use is always the one that stands for its group */
  function tzOptions(loc,first){
    var ids=[];try{if(typeof Intl.supportedValuesOf==='function')ids=Intl.supportedValuesOf('timeZone');}catch(e){}
    if(!ids||!ids.length)ids=TZ_LIST.slice();
    var pri=[];for(var i=0;i<first.length;i++){if(first[i]&&tzOk(first[i])&&pri.indexOf(first[i])<0)pri.push(first[i]);}
    var cur=TZ_LIST.filter(function(z){return pri.indexOf(z)<0;}),all=pri.concat(cur).concat(ids.filter(function(z){return pri.indexOf(z)<0&&cur.indexOf(z)<0;})),now=Date.now(),seen={},out=[];
    for(var j=0;j<all.length;j++){var z=all[j];if(!tzOk(z))continue;
      var nm='';try{var pp=new Intl.DateTimeFormat(loc,{timeZone:z,timeZoneName:'long'}).formatToParts(new Date(now));for(var k=0;k<pp.length;k++){if(pp[k].type==='timeZoneName')nm=pp[k].value;}}catch(e){}
      if(!nm)nm=z.replace(/_/g,' ');
      var offs=[0,90,180,270].map(function(dd){return tzOff(now+dd*86400000,z)/60000;}),key=nm+'|'+offs.join('|');
      if(seen[key])continue;seen[key]=1;
      var tp=tzParts(now,z);out.push({id:z,name:nm,off:offs[0],t:pad2x(tp.hour)+':'+pad2x(tp.minute)});}
    out.sort(function(a,b){return a.off-b.off||(a.name<b.name?-1:a.name>b.name?1:0);});
    return out;
  }
  function esc(s){var e=document.createElement('span');e.textContent=(s==null?'':s);return e.innerHTML.replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
  function emailOk(v){return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v);}
  function render(root){
    var cfg={};try{cfg=JSON.parse(root.getAttribute('data-wgb')||'{}');}catch(e){}
    var L=cfg.labels||{},loc=cfg.locale||'en',cols=cfg.cols||3;
    var slotBtn='uk-button uk-button-'+(cfg.slotStyle||'default')+(cfg.slotSize?' '+cfg.slotSize:'');
    var mount=root.querySelector('.wgb-mount')||root;
    if(cfg.unavailable){mount.innerHTML='<div class="uk-alert uk-alert-warning" role="alert" uk-alert>'+esc(cfg.unavailable)+'</div>';return;}
    if(cfg.priceInvalid){mount.innerHTML='<div class="uk-alert uk-alert-danger" role="alert" uk-alert>'+esc(L.priceInvalid||'')+'</div>';return;}
    mount.setAttribute('role','region');mount.setAttribute('aria-live','polite');mount.setAttribute('aria-atomic','false');
    var st={view:startToday(),tz:'',date:null,time:null,form:{name:'',email:'',phone:'',notes:'',privacy:false,loc:'meet'},errs:{},auto:!!cfg.openFirst,first:null,none:false,notice:'',step:'cal',op:(cfg.operator?parseInt(cfg.operator,10)||0:0),pl:(cfg.place?parseInt(cfg.place,10)||0:0)};
    var places=(cfg.mode!=='reschedule'&&cfg.places)||[],askPl=!!(cfg.askPlace&&places.length>1);
    function curPl(){for(var i=0;i<places.length;i++){if(st.pl>0&&parseInt(places[i].id,10)===st.pl)return places[i];}return null;}
    /* who works at the chosen place; nobody else is worth asking for */
    function opsHere(){var l=cfg.operators||[],p=curPl();return p&&p.ops?l.filter(function(o){return p.ops.map(Number).indexOf(parseInt(o.id,10))>=0;}):l;}
    /* after the place: the person, unless there is only one there */
    function afterPlace(){
      st.step='cal';if(cfg.operator)return;st.op=0;
      if(cfg.askOp&&cfg.mode!=='reschedule'){var l=opsHere();if(l.length===1)st.op=parseInt(l[0].id,10)||0;else if(l.length)st.step='operator';}
    }
    if(askPl&&!st.pl)st.step='place';else afterPlace();
    var ways=(cfg.mode!=='reschedule'&&cfg.ways&&cfg.ways.length)?cfg.ways:[];st.way=ways.length?ways[0].k:'';
    function curWay(){for(var i=0;i<ways.length;i++){if(ways[i].k===st.way)return ways[i];}return null;}
    /* how to meet, before the calendar: a place can have its own days and hours */
    function wayMenu(){
      if(ways.length<2)return '';
      return '<fieldset class="uk-fieldset uk-margin-small-bottom wgb-ways"><legend class="uk-text-meta uk-text-bold">'+esc(L.locChoice||'')+'</legend>'+ways.map(function(w){return '<label class="uk-display-block uk-margin-small-top"><input class="uk-radio wgb-f-way" type="radio" name="'+wgbId+'-way" value="'+esc(w.k)+'"'+(w.k===st.way?' checked':'')+'> '+esc(w.l)+(w.s?' <span class="uk-text-meta">'+esc(w.s)+'</span>':'')+'</label>';}).join('')+'</fieldset>';
    }
    function opQ(){return (st.op>0?'&operator='+st.op:'')+(st.pl>0?'&place='+st.pl:'')+(st.way?'&way='+encodeURIComponent(st.way):'');}
    function opLine(o){var t=esc(o.title||'');if(o.dur){t+=' · '+o.dur+' '+esc(L.minShort||'min');}if(o.ptext){t+=' · '+esc(o.ptext);}return t;}
    function curOp(){var l=cfg.operators||[];if(!(st.op>0))return null;for(var i=0;i<l.length;i++){if(parseInt(l[i].id,10)===st.op)return l[i];}return null;}
    function payTxt(){if(cfg.mode==='reschedule'){return cfg.price?cfg.price.text:'';}var o=curOp();if(o){return o.ptext||'';}if(cfg.operators&&cfg.operators.length&&cfg.anyPrice!==undefined){return cfg.anyPrice||'';}return cfg.price?cfg.price.text:'';}
    function durTxt(){var o=curOp();return (o&&o.dur)?o.dur:(cfg.duration||0);}
    function plSummary(){var p=curPl();if(!askPl||!p)return '';return '<button type="button" class="wgb-opsum uk-text-meta uk-margin-small-bottom" data-act="backpl" aria-label="'+esc((L.changePlace||'')+': '+p.title)+'"><span uk-icon="icon:chevron-left;ratio:0.8"></span> <b>'+esc(p.title)+'</b></button>';}
    function opSummary(){if(!cfg.askOp||cfg.mode==='reschedule'||!cfg.operators||!cfg.operators.length)return '';var o=curOp();if(o&&opsHere().length===1)return '<div class="uk-text-meta uk-margin-small-bottom"><b>'+opLine(o)+'</b></div>';return '<button type="button" class="wgb-opsum uk-text-meta uk-margin-small-bottom" data-act="backop" aria-label="'+esc(L.changeOperator||'')+'"><span uk-icon="icon:chevron-left;ratio:0.8"></span> <b>'+(o?opLine(o):esc(L.anyOperator||''))+'</b></button>';}
    var siteTz=(cfg.siteTz&&tzOk(cfg.siteTz))?cfg.siteTz:'',wgbId='wgb-tz-'+(++wgbSeq);
    var brTz='';try{brTz=Intl.DateTimeFormat().resolvedOptions().timeZone||'';}catch(e){}
    st.tz=siteTz?(tzOk(brTz)?brTz:siteTz):'';
    function conv(){return !!(siteTz&&st.tz&&st.tz!==siteTz);}
    function todayLabel(){if(!st.tz)return startToday();var p=tzParts(Date.now(),st.tz);return new Date(p.year,p.month-1,p.day);}
    if(st.tz)st.view=todayLabel();
    st.slotMap=st.slotMap||{};
    /* what the server needs to book: the date and time in the SITE zone (its zone), the instant, and the visitor's zone */
    function curSel(){var k=isoDate(st.date)+' '+st.time;if(conv()&&st.slotMap[k])return st.slotMap[k];var hm=(st.time||'').split(':'),ymd=isoDate(st.date).split('-');return {sd:isoDate(st.date),st:st.time||'',ms:siteTz?wallMs(+ymd[0],+ymd[1],+ymd[2],+hm[0],+hm[1],siteTz):0};}
    function convertDays(days){var out={};for(var sd in days){if(!Object.prototype.hasOwnProperty.call(days,sd))continue;var ts=days[sd],ymd=sd.split('-');if(!ts||!ts.length)continue;for(var i=0;i<ts.length;i++){var hm=String(ts[i]).split(':'),ms=wallMs(+ymd[0],+ymd[1],+ymd[2],+hm[0],+hm[1],siteTz),p=tzParts(ms,st.tz),vk=p.year+'-'+pad2x(p.month)+'-'+pad2x(p.day),vt=pad2x(p.hour)+':'+pad2x(p.minute);(out[vk]=out[vk]||[]).push(vt);st.slotMap[vk+' '+vt]={sd:sd,st:String(ts[i]),ms:ms};}}for(var k in out){if(Object.prototype.hasOwnProperty.call(out,k))out[k].sort();}return out;}
    function tzMenu(){
      if(!siteTz||!st.tz)return '';
      if(!st.tzOptsFor||st.tzOptsFor!==st.tz){st.tzOpts=tzOptions(loc,[st.tz,siteTz,brTz]);st.tzOptsFor=st.tz;}   /* ~400 zones to name: once per zone chosen, not at every redraw */
      var opts=st.tzOpts,cur=st.tz;
      return '<div class="wgb-tz uk-margin-small-top"><label class="uk-text-meta uk-display-block" for="'+wgbId+'">'+esc(L.tzLabel||'')+'</label><select id="'+wgbId+'" class="uk-select uk-form-small wgb-tz-sel">'+opts.map(function(o){return '<option value="'+esc(o.id)+'"'+(o.id===cur?' selected':'')+'>'+esc(o.name+' ('+o.t+')')+'</option>';}).join('')+'</select></div>';
    }
    function avail(d){return !!(st.monthDays&&st.monthDays[isoDate(d)]);}
    function genTimes(d){var ws=(cfg.workStart||'09:00').split(':'),we=(cfg.workEnd||'18:00').split(':');var s=(+ws[0])*60+(+ws[1]),e=(+we[0])*60+(+we[1]),iv=cfg.interval||30,dur=cfg.duration||iv;var out=[],now=new Date(),notice=(cfg.minNotice||0)*3600000;for(var m=s;m+dur<=e;m+=iv){var hh=Math.floor(m/60),mm=m%60;var dt=new Date(d);dt.setHours(hh,mm,0,0);if(dt-now<notice)continue;out.push((hh<10?'0':'')+hh+':'+(mm<10?'0':'')+mm);}return out;}
    function clientMonth(y,m){var o={},t=startToday(),max=new Date(t);max.setDate(max.getDate()+(cfg.window||30));var wd=(cfg.workDays&&cfg.workDays.length)?cfg.workDays:[1,2,3,4,5];var dim=new Date(y,m+1,0).getDate();for(var dd=1;dd<=dim;dd++){var dt=new Date(y,m,dd);if(dt<t||dt>max||wd.indexOf(dt.getDay())===-1)continue;var s=genTimes(dt);if(s.length)o[isoDate(dt)]=s;}return o;}
    /* moving an appointment: the times are the ones of that appointment (its person, its place); its key travels in the body */
    function monthAsk(url,from,to){
      var o={headers:{'X-Requested-With':'XMLHttpRequest'},credentials:'same-origin'};
      if(cfg.mode==='reschedule'&&cfg.token){var fd=new FormData();fd.append('action','month');fd.append('from',from);fd.append('to',to);fd.append('token',cfg.token);o.method='POST';o.body=fd;return fetch(url+'&action=month',o);}
      return fetch(url+'&action=month&from='+from+'&to='+to+(cfg.ev?'&ev='+encodeURIComponent(cfg.ev):'')+opQ(),o);
    }
    function ensureMonth(){var key=st.view.getFullYear()+'-'+st.view.getMonth()+'|'+st.tz+'|'+st.way+'|'+st.op+'|'+st.pl;if(st.monthKey===key||st.monthLoading===key||st.monthErr===key)return;st.calErr=null;st.monthLoading=key;st.monthDays={};var y=st.view.getFullYear(),m=st.view.getMonth(),url=cfg.ajaxUrl||'';var from=isoDate(new Date(y,m,1-(conv()?2:0))),to=isoDate(new Date(y,m+1,conv()?2:0));if(!url){st.monthDays=clientMonth(y,m);st.monthKey=key;st.monthLoading=null;monthReady();return;}monthAsk(url,from,to).then(function(r){return r.json();}).then(function(res){if(st.monthLoading!==key)return;if(res&&res.unavailable){st.monthDays={};st.calErr=res.message||L.calUnavailable||'';st.monthErr=key;st.monthLoading=null;draw();return;}st.monthDays=(res&&res.days&&typeof res.days==='object')?(conv()?convertDays(res.days):res.days):{};st.monthKey=key;st.monthLoading=null;monthReady();draw();}).catch(function(){if(st.monthLoading!==key)return;st.auto=false;st.monthDays=clientMonth(y,m);st.monthKey=key;st.monthLoading=null;draw();});}
    function effLoc(){if(st.way)return st.way.indexOf('p:')===0?'place':st.way;return cfg.location==='phone'||cfg.location==='place'?cfg.location:(cfg.location==='choice'?(st.form.loc==='phone'?'phone':'meet'):'meet');}
    function phoneOk(v){return /^[+()\d\s.\-\/]{6,60}$/.test(v)&&((v.match(/\d/g)||[]).length>=6);}
    function locLabel(){var l=effLoc(),w=curWay();if(w)return w.l+(w.s?', '+w.s:'');return l==='phone'?(L.locPhone||''):(l==='place'?((curPl()||{}).label||L.locPlace||''):(L.locMeet||''));}
    function pad2(n){return (n<10?'0':'')+n;}
    function isoDate(d){return d.getFullYear()+'-'+pad2(d.getMonth()+1)+'-'+pad2(d.getDate());}
    function errBox(msg){return '<div class="uk-alert uk-alert-danger" role="alert" uk-alert>'+esc(msg)+'</div><button type="button" class="uk-button uk-button-default uk-button-small uk-margin-small-top" data-act="retry">'+esc(L.back)+'</button>';}
    /* the thank-you after a booking: the server's own sentence, then what was booked (all of it is already in this page: nothing is asked of the server again) */
    function tzName(z,ms){try{var p=new Intl.DateTimeFormat(loc,{timeZone:z,timeZoneName:'long'}).formatToParts(new Date(ms||Date.now())),i;for(i=0;i<p.length;i++){if(p[i].type==='timeZoneName')return p[i].value;}}catch(e){}return '';}
    function addMin(hhmm,m){var a=(hhmm||'').split(':'),t=((+a[0]||0)*60+(+a[1]||0)+m)%1440;return pad2x(Math.floor(t/60))+':'+pad2x(t%60);}
    /* the chosen day (long) and "start - end (zone name)" in the zone the visitor is looking at */
    function chosenWhen(){
      var sel=curSel(),dur=+cfg.duration||0,day='';try{day=st.date.toLocaleDateString(loc,{weekday:'long',day:'numeric',month:'long',year:'numeric'});}catch(e){day=fmtFull(st.date,loc);}
      var end='';if(dur>0){if(st.tz&&sel.ms){var pe=tzParts(sel.ms+dur*60000,st.tz);end=pad2x(pe.hour)+':'+pad2x(pe.minute);}else{end=addMin(st.time,dur);}}
      var zn=st.tz?tzName(st.tz,sel.ms):'';
      return {day:day,when:st.time+(end?' - '+end:'')+(zn?' ('+zn+')':'')};
    }
    /* reschedule: what the appointment is now, and what it becomes if the visitor confirms */
    function changeBox(){
      if(!st.date||!st.time||!L.rsTo)return '';
      var c=chosenWhen();
      return '<div class="wgb-recap wgb-change"><ul class="wgb-recap-l">'
        +(cfg.rsFromTxt?'<li><span uk-icon="icon:history;ratio:0.9"></span><span><span class="wgb-rc-k">'+esc(L.rsFrom||'')+'</span> '+esc(cfg.rsFromTxt)+'</span></li>':'')
        +'<li><span uk-icon="icon:calendar;ratio:0.9"></span><span><span class="wgb-rc-k">'+esc(L.rsTo)+'</span> <b>'+esc(c.day+', '+c.when)+'</b></span></li></ul></div>';
    }
    function doneHtml(res){
      var dur=+cfg.duration||0,pend=!!(res&&res.pending),h='<div class="wgb-done"><div class="uk-alert uk-alert-success" role="alert" uk-alert>'+esc((res&&res.message)||L.done)+'</div>';
      if(!st.date||!st.time||!L.rcConfirmed){return h+linksHtml(res)+'</div>';}
      var cw=chosenWhen(),day=cw.day,when=cw.when;
      var where=effLoc()==='phone'?(st.form.phone&&L.rcCall?L.rcCall.replace('%s',function(){return st.form.phone;}):L.locPhone):locLabel();
      var rows=[['calendar',day],['clock',when]];
      if(dur>0)rows.push(['future',dur+' '+(L.minShort||'min')]);
      rows.push([effLoc()==='phone'?'receiver':(effLoc()==='place'?'location':'video-camera'),where]);
      if(st.form.email&&L.rcMail)rows.push(['mail',(pend&&L.rcMailWait?L.rcMailWait:L.rcMail).replace('%s',function(){return st.form.email;})]);
      h+='<div class="wgb-recap"><div class="wgb-recap-h"><span class="wgb-recap-t">'+esc(cfg.title||'')+'</span><span class="wgb-recap-st '+(pend?'wgb-st-wait':'wgb-st-ok')+'">'+esc(pend?L.rcPending:L.rcConfirmed)+'</span></div><ul class="wgb-recap-l">';
      for(var i=0;i<rows.length;i++){h+='<li><span uk-icon="icon:'+rows[i][0]+';ratio:0.9"></span><span>'+esc(rows[i][1])+'</span></li>';}
      return h+'</ul>'+linksHtml(res)+'</div></div>';
    }
    /* after the booking: into the calendar of who booked, and the page to move it or cancel it */
    function linksHtml(res){
      var l=res&&res.links,h='';if(!l)return '';
      var btn=function(u,t,x){return '<a class="uk-button uk-button-default uk-button-small" href="'+esc(u)+'"'+x+'>'+esc(t)+'</a>';};
      if(l.google||l.ics)h+='<div class="wgb-acts"><span class="wgb-acts-k">'+esc(L.addCal||'')+'</span>'+(l.google?btn(l.google,'Google',' target="_blank" rel="noopener noreferrer"'):'')+(l.ics?btn(l.ics,L.addIcs||'iCal',''):'')+'</div>';
      if(l.manage)h+='<div class="wgb-acts"><span class="wgb-acts-k">'+esc(L.changeMind||'')+'</span>'+btn(l.manage+'#reschedule',L.doMove||'',' rel="nofollow"')+btn(l.manage+'#cancel',L.doCancel||'',' rel="nofollow"')+'</div>';
      if(l.policy)h+='<p class="uk-text-meta uk-margin-small-top">'+esc(l.policy)+'</p>';
      return h;
    }
    function top(){try{if(mount.getBoundingClientRect().top<0)mount.scrollIntoView({block:'start'});}catch(e){}}
    /* the server says no: a wrong field goes back to the form, a time taken in the meantime goes back to the calendar with what was written kept */
    function refused(res){
      var m=(res&&res.message)||L.bookErr;
      if(res&&res.field&&cfg.mode!=='reschedule'){st.errs={};st.errs[res.field]=m;st.step='form';st.focus='err';draw();return;}
      if(res&&res.slot&&st.date){st.time=null;st.step='cal';st.notice=m;st.first=null;st.monthKey=null;st.slotMap={};st.view=new Date(st.date.getFullYear(),st.date.getMonth(),1);if(cfg.openFirst)st.refresh=true;else st.date=null;st.focus='notice';draw();return;}
      mount.innerHTML=errBox(m);
    }
    function submit(){
      mount.innerHTML='<div class="uk-text-center uk-padding-small" role="status"><span uk-spinner></span> '+esc(L.sending||'')+'</div>';
      var url=cfg.ajaxUrl||'';
      fetch(url+'&action=token',{headers:{'X-Requested-With':'XMLHttpRequest'},credentials:'same-origin'})
        .then(function(r){return r.json();})
        .then(function(tk){
          var fd=new FormData();fd.append('action','book');if(tk&&tk.token)fd.append(tk.token,'1');
          var sel=curSel();if(st.op>0)fd.append('operator',String(st.op));if(st.pl>0)fd.append('place',String(st.pl));if(st.way)fd.append('way',st.way);fd.append('date',sel.sd);fd.append('time',sel.st);if(sel.ms)fd.append('ts',String(Math.floor(sel.ms/1000)));if(st.tz)fd.append('tz',st.tz);
          fd.append('name',st.form.name);fd.append('email',st.form.email);
          fd.append('phone',st.form.phone);fd.append('notes',st.form.notes);fd.append('guest',st.form.guest||'');
          fd.append('location',effLoc());fd.append('privacy',st.form.privacy?'1':'0');fd.append('website',st.form.website||'');fd.append('newsletter',st.form.news?'1':'0');fd.append('form',cfg.form||'');
          var cu=st.form.custom||{};for(var k in cu){if(Object.prototype.hasOwnProperty.call(cu,k))fd.append('custom['+k+']',cu[k]);}
          return fetch(url+'&action=book',{method:'POST',body:fd,headers:{'X-Requested-With':'XMLHttpRequest'},credentials:'same-origin'});
        })
        .then(function(r){return r.json();})
        .then(function(res){
          if(res&&res.ok&&res.redirect){try{window.dataLayer=window.dataLayer||[];window.dataLayer.push({event:'wgb_checkout_started'});}catch(e){}mount.innerHTML='<div class="uk-text-center uk-padding-small" role="status"><span uk-spinner></span> '+esc(L.payRedirecting||'')+'</div>';window.location.href=res.redirect;return;}
          if(res&&res.ok){var rc=doneHtml(res);track();mount.innerHTML=rc;top();goThanks();}
          else refused(res);
        })
        .catch(function(){mount.innerHTML=errBox(L.bookErr);});
    }
    function goThanks(){if(!cfg.redirectUrl||cfg.mode==='reschedule')return;setTimeout(function(){try{window.location.href=cfg.redirectUrl;}catch(e){}},400);}
    function track(ev){try{var name=ev||cfg.analyticsEvent||'wgb_booking_completed';window.dataLayer=window.dataLayer||[];window.dataLayer.push({event:name});if(typeof window.gtag==='function'){window.gtag('event',name);}}catch(e){}}
    function submitReschedule(){
      mount.innerHTML='<div class="uk-text-center uk-padding-small" role="status"><span uk-spinner></span> '+esc(L.loading||L.sending||'')+'</div>';
      var url=cfg.ajaxUrl||'';var fd=new FormData();fd.append('action','reschedule');fd.append('token',cfg.token||'');var sel=curSel();fd.append('date',sel.sd);fd.append('time',sel.st);if(sel.ms)fd.append('ts',String(Math.floor(sel.ms/1000)));if(st.tz)fd.append('tz',st.tz);
      fetch(url+'&action=reschedule',{method:'POST',body:fd,headers:{'X-Requested-With':'XMLHttpRequest'},credentials:'same-origin'})
        .then(function(r){return r.json();})
        .then(function(res){if(res&&res.ok){track('wgb_reschedule');var hd=document.getElementById('wgb-m-date'),ht=document.getElementById('wgb-m-time');if(hd&&res.date)hd.textContent=res.date;if(ht&&res.time)ht.textContent=res.time;var hw=document.getElementById('wgb-m-where');if(hw&&res.where)hw.textContent=res.where;mount.innerHTML='<div class="uk-alert uk-alert-success" role="alert" uk-alert>'+esc(res.message||L.rsOk||'')+'</div>'+linksHtml(res);top();}else refused(res);})
        .catch(function(){mount.innerHTML=errBox(L.bookErr);});
    }
    function monthGrid(v){var y=v.getFullYear(),m=v.getMonth();var fday=(new Date(y,m,1).getDay()+6)%7;var dim=new Date(y,m+1,0).getDate();var c=[];for(var i=0;i<fday;i++)c.push(null);for(var d=1;d<=dim;d++)c.push(new Date(y,m,d));return c;}
    function summary(){
      var h='<button type="button" class="wgb-summary uk-text-meta uk-margin-small-bottom" data-act="back" aria-label="'+esc(L.back)+'"><span uk-icon="icon:chevron-left;ratio:0.8"></span> ';
      h+='<b>'+esc(fmtFull(st.date,loc))+'</b>'+(st.time?(' · <b>'+esc(st.time)+'</b>'):'')+(curOp()?' · '+esc(curOp().title||''):'')+'</button>';
      return h;
    }
    function cfHtml(){
      var defs=cfg.customFields||[];if(!defs.length)return '';
      var cv=st.form.custom||{};
      return defs.map(function(f){
        var v=cv[f.name]==null?'':cv[f.name];var L1=lab(f.name,f.label,f.required),E1=bad(f.name),A1=att(f.name,f.required);var star=f.required?' <span class="wgb-req">*</span>':'';
        if(f.type==='textarea')return '<div class="uk-margin-small">'+L1+'<textarea class="uk-textarea wgb-cf" data-cf="'+esc(f.name)+'" rows="3"'+A1+'>'+esc(v)+'</textarea>'+E1+'</div>';
        if(f.type==='select'){var opts='<option value="">'+esc(L.choose||f.label)+'</option>'+(f.options||[]).map(function(o){return '<option'+(o===v?' selected':'')+' value="'+esc(o)+'">'+esc(o)+'</option>';}).join('');return '<div class="uk-margin-small">'+L1+'<select class="uk-select wgb-cf" data-cf="'+esc(f.name)+'"'+A1+'>'+opts+'</select>'+E1+'</div>';}
        if(f.type==='checkbox')return '<label class="uk-margin-small uk-display-block"><input class="uk-checkbox wgb-cf" data-cf="'+esc(f.name)+'" type="checkbox"'+(v==='1'||v===true?' checked':'')+A1+'> '+esc(f.label)+star+'</label>'+E1;
        var itype=(f.type==='email'||f.type==='tel'||f.type==='number')?f.type:'text';
        return '<div class="uk-margin-small">'+L1+'<input class="uk-input wgb-cf" data-cf="'+esc(f.name)+'" type="'+itype+'"'+A1+' value="'+esc(v)+'">'+E1+'</div>';
      }).join('');
    }
    /* open on the first day with a free time: the months are read one after the other until the last day that can be booked */
    function lastDay(){var t=todayLabel();t.setDate(t.getDate()+(cfg.window||30)+(conv()?1:0));return t;}
    function resetPick(){st.monthKey=null;st.monthLoading=null;st.monthErr=null;st.date=null;st.time=null;st.slotMap={};st.first=null;st.none=false;st.notice='';if(cfg.openFirst){st.auto=true;st.view=todayLabel();}}
    function pickDay(k){st.date=new Date(k+'T00:00:00');st.time=null;st.daySlots=(st.monthDays&&st.monthDays[k])?st.monthDays[k]:[];}
    /* the link of the button "first opening" names a day and a time (site zone): if it is still free the page goes straight to the details */
    var want=null;
    if(cfg.mode!=='reschedule'&&!window.__wgbWant){
      want=/^#wgb=(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})$/.exec(location.hash||'');
      if(want){window.__wgbWant=1;if(st.step==='operator'&&cfg.anyOk!==false){st.op=0;st.step='cal';}if(ways.length>1||(st.step!=='cal'&&st.step!=='place')){want=null;}else st.view=new Date(+want[1].slice(0,4),+want[1].slice(5,7)-1,1);}
    }
    /* the time of that link waits for the place: then it is taken if it is free there */
    function wantHere(){
      if(!want)return;
      if(st.step==='operator'&&cfg.anyOk!==false){st.op=0;st.step='cal';}
      if(st.step!=='cal'){want=null;return;}
      st.view=new Date(+want[1].slice(0,4),+want[1].slice(5,7)-1,1);
    }
    function takeWanted(){
      var w=want,k,t;want=null;if(!w)return false;k=w[1];t=w[2];
      if(conv()){for(var s in st.slotMap){if(st.slotMap[s].sd===k&&st.slotMap[s].st===t){var p=s.split(' ');k=p[0];t=p[1];break;}}}
      if(st.monthDays&&st.monthDays[k]&&st.monthDays[k].indexOf(t)>=0){st.auto=false;st.first={k:k,t:t};pickDay(k);st.view=new Date(st.date.getFullYear(),st.date.getMonth(),1);goTime(t);return true;}
      st.view=todayLabel();return false;
    }
    function monthReady(){
      if(want){if(takeWanted())return;if(st.view.getMonth()!==+(st.monthKey||'').split('|')[0].split('-')[1]||st.view.getFullYear()!==+(st.monthKey||'').split('-')[0])return;}
      if(st.refresh&&st.date){st.refresh=false;st.daySlots=(st.monthDays&&st.monthDays[isoDate(st.date)])||[];}
      if(!cfg.openFirst||!st.auto)return;
      var pre=isoDate(st.view).slice(0,8),ks=Object.keys(st.monthDays||{}).filter(function(k){return k.indexOf(pre)===0&&st.monthDays[k]&&st.monthDays[k].length;}).sort();
      if(ks.length){st.auto=false;st.first={k:ks[0],t:st.monthDays[ks[0]][0]};pickDay(ks[0]);return;}
      var nx=new Date(st.view.getFullYear(),st.view.getMonth()+1,1);
      if(nx<=lastDay()){st.view=nx;return;}
      st.auto=false;st.none=true;st.view=todayLabel();
    }
    function dayShort(k,m){var d=new Date(k+'T00:00:00');try{return d.toLocaleDateString(loc,{weekday:'long',day:'numeric',month:m||'long'});}catch(e){return fmtFull(d,loc);}}
    function callUs(){if(!cfg.phone||!L.callUs)return '';var a='<a href="tel:'+esc(String(cfg.phone).replace(/[^\d+]/g,''))+'">'+esc(cfg.phone)+'</a>';return ' '+esc(L.callUs).replace('%s',function(){return a;});}
    function timeLine(){return esc(L.stepTime)+(durTxt()?' · '+durTxt()+' '+esc(L.minShort||'min'):'')+(cfg.location&&(st.way||cfg.location!=='choice')?' · '+esc(locLabel()):'')+(payTxt()?' · '+esc(payTxt()):'');}
    function slotGrid(){
      var sl=st.daySlots||[];
      if(!sl.length)return '<div class="uk-alert uk-alert-warning" role="status" uk-alert>'+esc(L.noSlots)+'</div>';
      /* never more columns than the chosen ones, fewer where there is no room */
      var g=cfg.openFirst?'repeat(auto-fill,minmax(max(72px,calc((100% - '+((cols-1)*6)+'px)/'+cols+')),1fr))':'repeat('+cols+',1fr)';
      return '<div style="display:grid;grid-template-columns:'+g+';gap:6px">'+sl.map(function(t){return '<button type="button" class="'+slotBtn+' wgb-slot" data-time="'+esc(t)+'">'+esc(t)+'</button>';}).join('')+'</div>';
    }
    /* the form says which answer is wrong, next to it: key => message, in the order of the page */
    function fid(k){return wgbId+'-'+k;}
    function att(k,req){var bad=st.errs[k];return ' id="'+fid(k)+'" data-k="'+esc(k)+'"'+(req?' aria-required="true"':'')+(bad?' aria-invalid="true" aria-describedby="'+fid(k)+'-e"':'');}
    function lab(k,t,req){return '<label class="wgb-lab" for="'+fid(k)+'">'+esc(t)+(req?' <span class="wgb-req" aria-hidden="true">*</span>':'')+'</label>';}
    function bad(k){return st.errs[k]?'<div class="wgb-err" id="'+fid(k)+'-e">'+esc(st.errs[k])+'</div>':'';}
    function check(){
      var f=st.form,e={},cv=f.custom||{};
      if(!f.name)e.name=L.errName;
      if(!f.email)e.email=L.errEmail;else if(!emailOk(f.email))e.email=L.errEmailBad;
      if(effLoc()==='phone'&&!phoneOk(f.phone))e.phone=L.phoneReq;
      if(cfg.allowGuest&&f.guest&&!emailOk(f.guest))e.guest=L.errGuest;
      (cfg.customFields||[]).forEach(function(d){if(!d.required)return;var v=cv[d.name];if(d.type==='checkbox'?v!=='1':!v)e[d.name]=d.type==='checkbox'?L.errTick:L.errAnswer;});
      if(!f.privacy)e.privacy=L.errPrivacy;
      return e;
    }
    function hasErr(){return Object.keys(st.errs).length>0;}
    function draw(){
      var h=[];
      if(st.notice&&st.step==='cal')h.push('<div class="uk-alert uk-alert-warning wgb-notice" role="alert" tabindex="-1" uk-alert>'+esc(st.notice)+'</div>');
      if(st.step==='place'){
        h.push('<div class="uk-margin-small" role="group" aria-label="'+esc(L.stepPlace||'')+'"><div class="uk-text-meta uk-text-bold uk-margin-small-bottom">'+esc(L.stepPlace||'')+'</div>'+places.map(function(p){return '<button type="button" class="uk-button uk-button-default uk-width-1-1 uk-margin-small-bottom wgb-place" data-pl="'+(parseInt(p.id,10)||0)+'"><b>'+esc(p.title)+'</b>'+(p.address?'<span class="wgb-place-a">'+esc(p.address)+'</span>':'')+'</button>';}).join('')+'</div>');
      } else if(st.step==='operator'){
        h.push(plSummary());
        h.push('<div class="uk-margin-small" role="group" aria-label="'+esc(L.stepOperator||'')+'">'+(cfg.anyOk===false?'':'<button type="button" class="uk-button uk-button-default uk-width-1-1 uk-margin-small-bottom" data-op="0">'+esc(L.anyOperator||'')+(cfg.anyPrice?' · '+esc(cfg.anyPrice):'')+'</button>')+opsHere().map(function(o){return '<button type="button" class="uk-button uk-button-default uk-width-1-1 uk-margin-small-bottom" data-op="'+(parseInt(o.id,10)||0)+'">'+opLine(o)+'</button>';}).join('')+'</div>');
      } else if(st.step==='cal'){
        ensureMonth();
        h.push(plSummary());
        h.push(opSummary());
        h.push(wayMenu());
        if(st.none)h.push('<div class="uk-alert uk-alert-warning" role="status" uk-alert>'+esc((L.noneFree||'').replace('%d',cfg.window||30))+callUs()+'</div>');
        if(st.first&&L.firstFree)h.push('<button type="button" class="uk-button uk-button-'+(cfg.btnStyle||'primary')+' uk-width-1-1 wgb-first" data-act="first">'+esc(L.firstFree).replace('%1$s',function(){return esc(dayShort(st.first.k));}).replace('%2$s',function(){return esc(st.first.t);})+'</button>');
        if(cfg.openFirst)h.push('<div class="wgb-two"><div class="wgb-two-cal">');
        h.push('<div class="wgb-cal-nav"><button class="uk-icon-button" uk-icon="chevron-left" type="button" data-act="prev" aria-label="'+esc(L.prevMonth)+'"></button><strong>'+esc(monthLabel(st.view,loc))+'</strong><button class="uk-icon-button" uk-icon="chevron-right" type="button" data-act="next" aria-label="'+esc(L.nextMonth)+'"></button></div>');
        if(st.monthLoading){h.push('<div class="uk-text-center uk-padding" role="status"><span uk-spinner></span> <span class="wgb-sr">'+esc(L.loading||'')+'</span></div>');}
        else if(st.calErr){
          h.push('<div class="uk-alert uk-alert-warning" role="alert" uk-alert>'+esc(st.calErr)+'</div><button type="button" class="uk-button uk-button-default uk-button-small" data-act="retrycal">'+esc(L.back||'')+'</button>');
        }
        else{
          h.push('<div class="wgb-cal-head">'+weekdays(loc).map(function(w){return '<span>'+esc(w)+'</span>';}).join('')+'</div>');
          var cells=monthGrid(st.view).map(function(d){
            if(!d)return '<span class="wgb-cell wgb-blank"></span>';
            var ok=avail(d),sel=sameDay(d,st.date),cls='wgb-cell'+(sameDay(d,todayLabel())?' wgb-today':'');
            if(sel){cls+=' wgb-active';}else if(ok){cls+=' wgb-avail';}
            return '<button type="button" class="'+cls+'" data-date="'+isoDate(d)+'" aria-label="'+esc(fmtFull(d,loc))+'"'+(sel?' aria-pressed="true"':'')+(ok?'':' disabled')+'>'+d.getDate()+'</button>';
          });
          h.push('<div class="wgb-cal-grid">'+cells.join('')+'</div>');
          if(!cfg.openFirst)h.push(tzMenu());
        }
        if(cfg.openFirst){
          h.push('</div>');
          if(st.date&&!st.calErr&&!st.refresh)h.push('<div class="wgb-two-slots"><div class="wgb-day">'+esc(dayShort(isoDate(st.date)))+'</div><div class="uk-text-meta uk-margin-small-bottom">'+timeLine()+'</div>'+slotGrid()+'</div>');
          h.push('</div>');
          if(!st.monthLoading&&!st.calErr)h.push(tzMenu());
        }
      } else if(st.step==='time'){
        h.push(summary());
        h.push('<div class="uk-text-meta uk-text-bold uk-margin-small-bottom">'+timeLine()+'</div>');
        if(st.loadingBusy){h.push('<div class="uk-text-center uk-padding-small"><span uk-spinner></span></div>');}
        else h.push(slotGrid());
        h.push(tzMenu());
      } else if(st.step==='form'){
        h.push(summary());
        h.push('<div class="uk-text-meta uk-text-bold uk-margin-small-bottom">'+esc(L.stepDetails)+'</div>');
        if(hasErr())h.push('<div class="uk-alert uk-alert-danger wgb-fix" role="alert" uk-alert>'+esc(L.fixFields||L.required)+'</div>');
        h.push('<div class="uk-margin-small">'+lab('name',L.fName,true)+'<input class="uk-input wgb-f-name" type="text" autocomplete="name" required'+att('name',true)+' value="'+esc(st.form.name)+'">'+bad('name')+'</div>');
        h.push('<div class="uk-margin-small">'+lab('email',L.fEmail,true)+'<input class="uk-input wgb-f-email" type="email" autocomplete="email" required'+att('email',true)+' value="'+esc(st.form.email)+'">'+bad('email')+'</div>');
        if(cfg.location==='choice'&&!st.way){
          h.push('<fieldset class="uk-fieldset uk-margin-small"><legend class="uk-text-meta uk-text-bold uk-margin-small-bottom">'+esc(L.locChoice||'')+'</legend>'
            +'<label class="uk-display-block"><input class="uk-radio wgb-f-loc" type="radio" name="wgb-loc" value="meet"'+(st.form.loc!=='phone'?' checked':'')+'> '+esc(L.locMeet||'')+'</label>'
            +'<label class="uk-display-block"><input class="uk-radio wgb-f-loc" type="radio" name="wgb-loc" value="phone"'+(st.form.loc==='phone'?' checked':'')+'> '+esc(L.locPhone||'')+'</label></fieldset>');
        }
        var needPhone=effLoc()==='phone',phLbl=needPhone?(L.fPhoneNeeded||L.fPhone):L.fPhone;
        h.push('<div class="uk-margin-small">'+lab('phone',phLbl,needPhone)+'<input class="uk-input wgb-f-phone" type="tel" autocomplete="tel"'+(needPhone?' required':'')+att('phone',needPhone)+' value="'+esc(st.form.phone)+'">'+bad('phone')+(needPhone&&L.phoneHint?'<div class="uk-text-meta uk-margin-small-top wgb-phone-hint">'+esc(L.phoneHint)+'</div>':'')+'</div>');
        if(cfg.allowGuest)h.push('<div class="uk-margin-small">'+lab('guest',L.fGuest,false)+'<input class="uk-input wgb-f-guest" type="email" autocomplete="off"'+att('guest')+' value="'+esc(st.form.guest||'')+'">'+bad('guest')+'</div>');
        h.push('<div class="uk-margin-small">'+lab('notes',L.fNotes,false)+'<textarea class="uk-textarea wgb-f-notes" rows="3"'+att('notes')+'>'+esc(st.form.notes)+'</textarea></div>');
        h.push(cfHtml());
        if(cfg.showNewsletter)h.push('<label class="uk-margin-small uk-display-block"><input class="uk-checkbox wgb-f-news" type="checkbox"'+(st.form.news?' checked':'')+'> '+esc(L.fNewsletter)+'</label>');
        h.push('<label class="uk-margin-small uk-display-block"><input class="uk-checkbox wgb-f-privacy" type="checkbox"'+att('privacy',true)+(st.form.privacy?' checked':'')+'> '+(L.privacyHtml||esc(L.privacy))+' <span class="wgb-req">*</span></label>'+bad('privacy'));
        h.push('<input type="text" class="wgb-f-website" name="website" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute!important;left:-9999px;top:-9999px;height:1px;width:1px;opacity:0">');
        var enote=(effLoc()==='phone'&&L.emailNotePhone)?L.emailNotePhone:((effLoc()==='place'&&L.emailNotePlace)?L.emailNotePlace:L.emailNote);if(enote)h.push('<div class="uk-text-meta uk-margin-small-top">'+esc(enote)+'</div>');
        if(payTxt()&&L.payNote)h.push('<div class="uk-text-meta uk-margin-small-top">'+esc(L.payNote.replace('%d',cfg.hold||(cfg.price&&cfg.price.hold)||30))+'</div>');
        var pol=cfg.policy?(payTxt()?cfg.policy.paid:cfg.policy.free):'';if(pol)h.push('<div class="uk-text-meta uk-margin-small-top wgb-policy">'+esc(pol)+'</div>');
        h.push('<button type="button" class="uk-button uk-button-'+(cfg.btnStyle||'primary')+' uk-width-1-1 uk-margin-small-top" data-act="book">'+esc(payTxt()&&L.payNow?L.payNow.replace('%s',payTxt()):L.bookNow)+'</button>');
      } else if(st.step==='confirm'){
        h.push(summary());
        h.push(changeBox());
        h.push('<div class="uk-text-meta uk-margin-small-bottom uk-margin-small-top">'+esc(L.rsIntro||'')+'</div>');
        h.push('<button type="button" class="uk-button uk-button-'+(cfg.btnStyle||'primary')+' uk-width-1-1 uk-margin-small-top" data-act="rebook">'+esc(L.rsConfirm||'')+'</button>');
      } else {
        h.push('<div class="uk-alert uk-alert-success" uk-alert>'+esc(L.done)+'</div>');
      }
      mount.innerHTML=h.join('');
      // a long day in the narrow column would take a second line and move the times below it: the month in short
      var dl=mount.querySelector('.wgb-two .wgb-day');if(dl&&dl.offsetHeight>30)dl.textContent=dayShort(isoDate(st.date),'short');
      focusAfter();
    }
    function focusAfter(){
      if(!st.focus)return;var f=st.focus;st.focus=null;var el=null;
      if(f==='prev'||f==='next')el=mount.querySelector('[data-act="'+f+'"]');
      else if(f==='err')el=mount.querySelector('[aria-invalid="true"]');
      else if(f==='notice')el=mount.querySelector('.wgb-notice');
      else if(f==='form')el=mount.querySelector('.wgb-f-name');
      else if(f==='time')el=mount.querySelector('.wgb-slot')||mount.querySelector('.wgb-active')||mount.querySelector('.wgb-summary');
      else if(f==='back')el=mount.querySelector('.wgb-summary')||mount.querySelector('[data-act="prev"]')||mount.querySelector('.wgb-avail');
      else if(f==='ops')el=mount.querySelector('[data-op]');
      else if(f==='pls')el=mount.querySelector('[data-pl]');
       else if(f==='confirm')el=mount.querySelector('[data-act="rebook"]')||mount.querySelector('.wgb-summary');
      if(!el)el=mount.querySelector('.wgb-summary')||mount.querySelector('button:not([disabled])');
      if(el&&el.focus){try{el.focus();}catch(e){}}
    }
    function readForm(){var q=function(c){var n=mount.querySelector('.'+c);return n?n.value:'';};var custom={};Array.prototype.forEach.call(mount.querySelectorAll('.wgb-cf'),function(n){var k=n.getAttribute('data-cf');if(!k)return;custom[k]=(n.type==='checkbox')?(n.checked?'1':'0'):(n.value||'').trim();});st.form={name:q('wgb-f-name').trim(),email:q('wgb-f-email').trim(),phone:q('wgb-f-phone').trim(),guest:q('wgb-f-guest').trim(),notes:q('wgb-f-notes').trim(),website:q('wgb-f-website'),news:!!(mount.querySelector('.wgb-f-news')||{}).checked,privacy:!!(mount.querySelector('.wgb-f-privacy')||{}).checked,custom:custom,loc:(function(){var r=mount.querySelector('.wgb-f-loc:checked');return r?r.value:(st.form.loc||'meet');})()};}
    function goTime(t){st.time=t;st.errs={};st.notice='';if(cfg.mode==='reschedule'){st.step='confirm';st.focus='confirm';}else{st.step='form';st.focus='form';}}
    mount.addEventListener('click',function(e){
      var t=e.target.closest('[data-act],[data-date],[data-time],[data-op],[data-pl]');if(!t)return;
      if(t.hasAttribute('data-pl')){st.pl=parseInt(t.getAttribute('data-pl'),10)||0;resetPick();afterPlace();wantHere();st.focus=st.step==='operator'?'ops':'next';draw();return;}
      if(t.hasAttribute('data-op')){st.op=parseInt(t.getAttribute('data-op'),10)||0;resetPick();st.step='cal';st.focus='next';draw();return;}
      if(t.hasAttribute('data-date')){st.auto=false;st.notice='';pickDay(t.getAttribute('data-date'));if(!cfg.openFirst)st.step='time';st.focus='time';}
      else if(t.hasAttribute('data-time')){goTime(t.getAttribute('data-time'));}
      else{var a=t.getAttribute('data-act');
        if(a==='first'&&st.first){st.date=new Date(st.first.k+'T00:00:00');goTime(st.first.t);}
        else if(a==='prev'){st.auto=false;st.view=new Date(st.view.getFullYear(),st.view.getMonth()-1,1);st.focus='prev';}
        else if(a==='next'){st.auto=false;st.view=new Date(st.view.getFullYear(),st.view.getMonth()+1,1);st.focus='next';}
        else if(a==='backpl'){resetPick();st.errs={};st.pl=0;if(!cfg.operator)st.op=0;st.step='place';st.focus='pls';}
        else if(a==='backop'){resetPick();st.errs={};st.step='operator';st.focus='ops';}
         else if(a==='back'){if(st.step==='form'||st.step==='confirm'){if(st.step==='form')readForm();st.time=null;st.step=cfg.openFirst?'cal':'time';}else{st.date=null;st.step='cal';}st.focus=cfg.openFirst?'time':'back';}
        else if(a==='book'){readForm();st.errs=check();if(hasErr()){st.focus='err';}else{submit();return;}}
        else if(a==='rebook'){submitReschedule();return;}
        else if(a==='retry'){st.errs={};if(cfg.mode==='reschedule'){st.step='confirm';st.focus='confirm';}else{st.step='form';st.focus='form';}}
        else if(a==='retrycal'){st.monthErr=null;st.calErr=null;st.monthKey=null;}
      }
      draw();
    });
    mount.addEventListener('change',function(e){var w=e.target;if(w&&w.classList&&w.classList.contains('wgb-f-way')){st.way=w.value;resetPick();draw();var w2=mount.querySelector('.wgb-f-way:checked');if(w2&&w2.focus)w2.focus();return;}var t=e.target;if(t&&t.classList&&t.classList.contains('wgb-tz-sel')){st.tz=tzOk(t.value)?t.value:st.tz;resetPick();st.step='cal';st.view=todayLabel();st.focus=null;draw();var s2=mount.querySelector('.wgb-tz-sel');if(s2&&s2.focus){try{s2.focus();}catch(x){}}return;}var t=e.target;if(t&&t.classList&&t.classList.contains('wgb-f-loc')&&st.step==='form'){readForm();st.form.loc=t.value==='phone'?'phone':'meet';delete st.errs.phone;draw();}});
    /* a wrong answer that becomes right loses its message at once, without redrawing the form under the fingers */
    function mend(e){
      var t=e.target,k=t&&t.getAttribute?t.getAttribute('data-k'):'';if(!k||!st.errs[k]||st.step!=='form')return;
      readForm();if(check()[k])return;
      delete st.errs[k];t.removeAttribute('aria-invalid');t.removeAttribute('aria-describedby');
      var m=document.getElementById(fid(k)+'-e');if(m)m.parentNode.removeChild(m);
      if(!hasErr()){var a=mount.querySelector('.wgb-fix');if(a)a.parentNode.removeChild(a);}
    }
    mount.addEventListener('input',mend);mount.addEventListener('change',mend);
    draw();
  }
  function initOne(root){
    if(root.__wgbReady)return;root.__wgbReady=true;
    if(!root.querySelector('.wgb-mount')){var m=document.createElement('div');m.className='wgb-mount';root.appendChild(m);}
    render(root);
  }
  function initAll(ctx){var c=ctx||document;if(!c.querySelectorAll)return;Array.prototype.forEach.call(c.querySelectorAll('[data-wgb]'),initOne);}
  if(document.readyState!=='loading')initAll();else document.addEventListener('DOMContentLoaded',function(){initAll();});
  if(window.MutationObserver){new MutationObserver(function(muts){for(var i=0;i<muts.length;i++){var an=muts[i].addedNodes||[];for(var j=0;j<an.length;j++){var n=an[j];if(n&&n.nodeType===1){if(n.matches&&n.matches('[data-wgb]'))initOne(n);initAll(n);}}}}).observe(document.documentElement,{childList:true,subtree:true});}
})();
