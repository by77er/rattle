const art = {
limits:['Permission checks · local fixtures',['Eight clauses','Two clauses','Seven clauses'],i=>{
 const rows=['Holding::new','Then::new','Budget::full','deadline','next_tick','detached']
 return [rows.map((n,j)=>{const lost=i===1&&j!==2, written=i===0||(i===2&&j!==2)
 return '<div class="line"><b>'+n+'</b><span style="color:'+(lost?'#b33619':'#17534a')+'">'+(lost?'× Open goal':written?'✓ Written':i===1?'No error listed':'✓ Inferred')+'</span></div>'}).join(''),
 ['All six callers check. Two further promises, Holding::cancel and Budget::ask, remain written in every variant.','Five callers have open permission goals. The failed core run alone cannot certify Budget::full.','The controlled seven-clause run confirms Budget::full can omit its clause. The other five tested omissions each fail independently.'][i]]
}],
silent:['One more observation · recorded result',['Original','Add silent call'],i=>[
 flow(i?['Silent','Silent','Trace']:['Silent','Trace'],i?1:-1)+
 line('Bound required',i+2)+line('Native _write sites','1')+line('Standard error','R'),
 i?'The original policy of two fails. The executable still matches the original byte for byte.':'The policy of two passes. One observation returns its input silently.']],
clock:['Two clocks · routing model',['Instance identity','Nearest Clock'],i=>[
 '<svg viewBox="0 0 530 165" role="img" aria-label="Three requests routed to their clock">'+[0,1,2].map((j)=>{
 let x=85+180*j,end=j===1&&!i?394:136
 return '<path d="M'+x+' 40 C'+x+' 87 '+end+' 74 '+end+' 126" fill="none" stroke="'+(j===1?'#bf3a1c':'#142e30')+'" stroke-width="2"/>'+label(x,24,j===1?'audit':'sim')+'<circle cx="'+x+'" cy="40" r="4" fill="#142e30"/><circle cx="'+end+'" cy="126" r="4" fill="#142e30"/>'
 }).join('')+label(136,155,'sim = 42')+label(394,155,'audit = 91')+'</svg>'+line('Answer',i?'42, 42, 42':'42, 91, 42'),
 i?'The inner clock intercepted the audit operation. The result has the right type and the wrong meaning.':'The outer context must supply audit.millis. Two simulated reads remain visible in the history.']],
order:['Nested clauses · trace model',['Body returns','First clause','Second clause'],i=>[
 '<div class="line">Deep handling</div>'+flow(['fd 3 · 0','fd 1 · 0','fd 2 · 1'].slice(0,i+1),i)+
 '<div class="line">Flat reversal</div>'+flow(['fd 3 · 0','fd 2 · 0','fd 1 · 1'].slice(0,i+1),i),
 ['Both runs write zero on descriptor 3. The body returns zero.','A should receive zero first. A flat list incorrectly gives it to B. Both flip the bit.','Both runs return zero. The order and payloads of the clause writes disagree.'][i]]],
slot:['One installed callback · lifecycle model',['Ready','Cancel','Discard','Duplicate','No return'],i=>{
 let actions=[['Pending','Take','Call','Ready'],['Pending','Release'],['Take','Drop','Ready'],['Take','Call','Call','Ready'],['Take','Call','Wait']][i]
 return [flow(actions,i===3?2:actions.length-1)+line('Dispatches',actions.filter(a=>a==='Call').length)+line('Slot','Empty'),
 ['Valid. One credit moved through the local and was spent at dispatch.','Valid if cleanup is proved. No Ready result was promised.','Rejected at Ready. Zero calls meet the upper bound but fail the required dispatch.','Rejected on the second call. A copy of the callback has no second credit.','A safe unfinished prefix. The credit is spent even though the callback has not returned.'][i]]
}],
passes:['Compiler study · proposed checks',['Resolve','Infer','Borrow','Lower','Verify'],i=>[
 '<div style="margin:26px 0;display:flex;gap:5px">'+Array.from({length:5},(_,j)=>'<div style="height:6px;flex:1;background:'+(j===i?'#bf3a1c':j<i?'#142e30':'#bdcbc6')+'"></div>').join('')+'</div><h3 style="margin:20px 0">'+['Identify the operation','Collect dependencies','Follow the live loans','Preserve pending work','Check the intended claim'][i]+'</h3>',
 ['Resolve the trait slot, substitutions and capability. A qualified call to the same method still counts.','Use selected calls, moves and implicit drops. Show which destructor widened the allowance.','Inspect both resume and cancel edges. An exclusive loan cannot be acquired twice during re-entry.','Generate a typed state for each site and a distinct ownership right for each live activation.','Require a proof at the independently constructed proposition. A proof for a larger budget must fail.'][i]]]
}
function label(x,y,t){return '<text x="'+x+'" y="'+y+'" text-anchor="middle" fill="#142e30" font-family="monospace" font-size="19">'+t+'</text>'}
function flow(a,k){return '<div class="flow">'+a.map((v,j)=>'<span class="'+(j===k?'accent':'')+'">'+v+'</span>').join(' → ')+'</div>'}
function line(a,b){return '<div class="line">'+a+'<strong>'+b+'</strong></div>'}
for(const [key,[name,labels,render]] of Object.entries(art)){
 const figure=document.getElementById('model-'+key)
 figure.innerHTML='<figcaption>'+name+'</figcaption><div class="tabs">'+labels.map(l=>'<button type="button">'+l+'</button>').join('')+'</div><div class="stage"></div><output aria-live="polite"></output>'
 const buttons=[...figure.querySelectorAll('button')]
 function select(index){
 buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)))
 const [html,result]=render(index)
 figure.querySelector('.stage').innerHTML=html
 figure.querySelector('output').textContent=result
 }
 buttons.forEach((b,i)=>b.onclick=()=>select(i));select(key==='limits'||key==='order'?2:0)
}
const links=[...document.querySelectorAll('nav a')]
function update(){
 let active=0
 links.forEach((a,i)=>{if(document.querySelector(a.hash).getBoundingClientRect().top<innerHeight*.32)active=i})
 links.forEach((a,i)=>a.classList.toggle('on',i===active))
 document.getElementById('progress').style.width=(100*scrollY/Math.max(1,document.documentElement.scrollHeight-innerHeight))+'%'
}
addEventListener('scroll',update,{passive:true});update()
document.getElementById('print').onclick=()=>window.print()
