self.addEventListener('push', event => {
 const {title,body,tag}=event.data.json();
 event.waitUntil(self.registration.showNotification(title,{body,tag}));
});
self.addEventListener('notificationclick', event => {
 event.notification.close();
 event.waitUntil((async()=>{
  const tabs=await self.clients.matchAll({type:'window',includeUncontrolled:true});
  for(const tab of tabs) if(tab.url.startsWith(self.registration.scope)){
   tab.postMessage('reload');
   return tab.focus();
  }
  return self.clients.openWindow(self.registration.scope);
 })());
});
