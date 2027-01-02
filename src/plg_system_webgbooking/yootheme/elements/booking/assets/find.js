/* WebG Booking 0.40.0: the search field of the lists of cards (services, providers). The cards are already in the page: nothing is asked to the
   server. A card stays if every word written is in its words (data-wgb-find), without looking at capitals and accents.
   0.40.2: a word of one to three letters must be the start of a word ("oto" finds "otorino", not "botox"); from four letters on, any part.
   0.40.3: a list marked data-wgb-find-follow (the providers) is filtered by the field of the services; "nothing found" only when both are empty. */
(function(){
  'use strict';
  if(window.__wgbFind)return;window.__wgbFind=1;   /* the customizer writes the tag again at each render: one copy is enough */
  function norm(s){s=String(s||'').toLowerCase();try{s=s.normalize('NFD').replace(/[\u0300-\u036f]/g,'');}catch(e){}return s.replace(/[^a-z0-9]+/g,' ').trim();}
  function all(el,sel){return Array.prototype.slice.call(el.querySelectorAll(sel));}
  function wordsOf(c){var a=c.getAttribute('data-wgb-find');if(c.__wgbA!==a){c.__wgbA=a;c.__wgbW=' '+norm(a)+' ';}return c.__wgbW;}
  /* The cards are read at every run: in the customizer a list may be written again after the field was bound. */
  function run(box){
    var input=box.querySelector('[data-wgb-find-input]'),none=box.querySelector('[data-wgb-find-none]'),root=box.parentNode;
    if(!input||!root)return;
    var q=norm(input.value).split(' ').filter(Boolean),shown=0,cards=all(root,'[data-wgb-find]');
    /* 0.40.3: the search of the services takes along the lists of the page that follow it (the providers) */
    if(box.closest&&box.closest('.wgb-services')){all(document,'[data-wgb-find-follow] [data-wgb-find]').forEach(function(c){if(cards.indexOf(c)<0)cards.push(c);});}
    cards.forEach(function(c){var w=wordsOf(c),ok=q.every(function(t){return w.indexOf(t.length<4?' '+t:t)!==-1;});c.hidden=!ok;if(ok)shown++;});
    if(none)none.hidden=shown>0||!q.length;
  }
  function bind(box){
    var input=box.querySelector('[data-wgb-find-input]');
    if(!input||!box.parentNode)return;
    var fresh=!box.__wgbFind;   /* a field just written (customizer) shows again what the old one had hidden in the lists that follow */
    if(fresh){box.__wgbFind=true;input.addEventListener('input',function(){run(box);});}
    if(fresh||input.value)run(box);
  }
  function boot(){Array.prototype.forEach.call(document.querySelectorAll('[data-wgb-find-box]'),bind);}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
  if(window.MutationObserver){new MutationObserver(boot).observe(document.documentElement,{childList:true,subtree:true});}
})();
