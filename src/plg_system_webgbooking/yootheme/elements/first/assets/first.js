/* the button "first opening": asks when, writes it on itself and points the link at that time (WebG Booking) */
(function(){
  if(window.__wgbFirst)return;window.__wgbFirst=1;
  function one(a){
    if(a.__wgb)return;a.__wgb=1;
    var c={};try{c=JSON.parse(a.getAttribute('data-wgb-first')||'{}');}catch(e){}
    if(!c.url)return;
    fetch(c.url+'&ev='+encodeURIComponent(c.ev||''),{credentials:'same-origin'}).then(function(r){return r.json();}).then(function(r){
      if(!r||!r.date||!r.time)return;
      var d=new Date(r.date+'T00:00:00'),day=r.date;try{day=d.toLocaleDateString(c.locale||'en',{weekday:'long',day:'numeric',month:'long'});}catch(e){}
      var h=a.offsetHeight;a.textContent=(c.text||'').replace('%1$s',function(){return day;}).replace('%2$s',function(){return r.time;});
      if(h&&a.offsetHeight>h*1.4){a.style.whiteSpace='normal';a.style.lineHeight='1.35';a.style.paddingTop=a.style.paddingBottom='.8em';}
      a.href=a.href.split('#')[0]+'#wgb='+r.date+'T'+r.time;
    }).catch(function(){});
  }
  function all(){Array.prototype.forEach.call(document.querySelectorAll('[data-wgb-first]'),one);}
  function go(){all();if(window.MutationObserver)new MutationObserver(all).observe(document.body,{childList:true,subtree:true});}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',go);else go();
})();
