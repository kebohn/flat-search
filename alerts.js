(() => {
 const find=id=>document.getElementById(id);
 const dialog=find('setup'), status=find('pushStatus');
 let code='',reg;
 const encode=bytes=>btoa(String.fromCharCode(...new Uint8Array(bytes))).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
 const update=async()=>{
  const active=await reg.pushManager.getSubscription();
  find('stopPush').hidden=!active;
  find('enablePush').textContent=active?'Neu einrichten':'Push aktivieren';
  find('bell').textContent=active?'Push verwalten':'Push einrichten';
  if(active) status.textContent='Dieser Browser ist registriert. Für Hintergrund-Push muss WEB_PUSH in GitHub gespeichert sein.';
 };
 find('bell').onclick=()=>dialog.showModal();
 find('closePush').onclick=()=>dialog.close();
 dialog.onclose=()=>{code='';find('keyStep').hidden=true};
 if(!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window && window.isSecureContext)){
  status.textContent='Dieser Browser unterstützt hier kein Web Push. Öffne die App in Chrome oder Firefox.';
  return;
 }
 navigator.serviceWorker.addEventListener('message',e=>{if(e.data==='reload')load()});
 navigator.serviceWorker.register('./sw.js').then(()=>navigator.serviceWorker.ready).then(async r=>{
  reg=r;await update();find('enablePush').disabled=false;
 }).catch(()=>status.textContent='Dienst nicht verfügbar. Bitte Seite neu laden.');
 find('enablePush').onclick=async()=>{
  find('enablePush').disabled=true;
  try{
   if(await Notification.requestPermission()!=='granted'){
    status.textContent='Bitte Benachrichtigungen für diese Seite in den Browsereinstellungen erlauben.';return;
   }
   const old=await reg.pushManager.getSubscription();
   if(old && !confirm('Bisheriges Abo ersetzen? Danach WEB_PUSH in GitHub aktualisieren.'))return;
   const pair=await crypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},true,['sign','verify']);
   const raw=await crypto.subtle.exportKey('raw',pair.publicKey);
   const key=await crypto.subtle.exportKey('jwk',pair.privateKey);
   if(old)await old.unsubscribe();
   const sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:raw});
   code=encode(new TextEncoder().encode(JSON.stringify({subscription:sub.toJSON(),publicKey:encode(raw),privateKey:key.d})));
   await update();
   find('keyStep').hidden=false;
   status.textContent='Noch ein Schritt für Push bei geschlossener App. Speichere den Code jetzt als GitHub Secret.';
   await reg.showNotification('Wohnungsradar Zürich',{body:'Lokaler Test erfolgreich. Bitte die Einrichtung abschliessen.',tag:'radar-local'});
  }catch{status.textContent='Einrichtung nicht abgeschlossen. Bitte Browserberechtigungen prüfen und erneut versuchen.'}
  finally{find('enablePush').disabled=false}
 };
 find('copyPush').onclick=async()=>{
   try{await navigator.clipboard.writeText(code);status.textContent='Code kopiert. In GitHub als WEB_PUSH speichern.'}
   catch{status.textContent='Bitte Zugriff auf die Zwischenablage erlauben.'}
 };
 find('stopPush').onclick=async()=>{
  const sub=await reg.pushManager.getSubscription();
  if(sub)await sub.unsubscribe();
  code='';find('keyStep').hidden=true;
  await update();status.textContent='Deaktiviert. Entferne auch WEB_PUSH aus den GitHub Secrets.';
 };
})();
