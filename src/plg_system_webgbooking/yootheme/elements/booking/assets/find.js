/* WebG Booking 0.40.0: the search field of the lists of cards (services, providers). The cards are already in the page: nothing is asked to the
   server. A card stays if every word written is in its words (data-wgb-find), without looking at capitals and accents.
   0.40.2: a word of one to three letters must be the start of a word ("oto" finds "otorino", not "botox"); from four letters on, any part. */
(function(){
  'use strict';
  if(window.__wgbFind)return;window.__wgbFind=1;   /* the customizer writes the tag again at each render: one copy is enough */
  function norm(s){s=String(s||'').toLowerCase();try{s=s.normalize('NFD').replace(/[\u0300-\u036f]/g,'');}catch(e){}return s.replace(/[^a-z0-9]+/g,' ').trim();}
  function bind(box){
    if(box.__wgbFind)return;box.__wgbFind=true;
    var input=box.querySelector('[data-wgb-find-input]'),none=box.querySelector('[data-wgb-find-none]'),root=box.parentNode;
    if(!input||!root)return;
    var cards=Array.prototype.slice.call(root.querySelectorAll('[data-wgb-find]'));
    var words=cards.map(function(c){return ' '+norm(c.getAttribute('data-wgb-find'))+' ';});
    function run(){
      var q=norm(input.value).split(' ').filter(Boolean),shown=0;
      cards.forEach(function(c,i){var ok=q.every(function(w){return words[i].indexOf(w.length<4?' '+w:w)!==-1;});c.hidden=!ok;if(ok)shown++;});
      if(none)none.hidden=shown>0||!q.length;
    }
    input.addEventListener('input',run);
    if(input.value)run();
  }
  function boot(){Array.prototype.forEach.call(document.querySelectorAll('[data-wgb-find-box]'),bind);}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
  if(window.MutationObserver){new MutationObserver(boot).observe(document.documentElement,{childList:true,subtree:true});}
})();
