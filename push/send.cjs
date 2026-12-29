const fs = require('node:fs');
const webpush = require('web-push');
function message(feed, test) {
  if (test) return {title:'Wohnungsradar Zürich',body:'Browser-Push funktioniert.',tag:'radar-test'};
  const unique = new Map();
  for (const r of feed.items) {
    if (r.swapShare || !(r.rooms>=5 && r.area>=120) || !(r.price>0 && r.price<=4000) || /\bbefristet/i.test(r.note)) continue;
    const street = r.address.split(',')[0].toLowerCase().replace('str.','strasse');
    const key = r.flatId || (/[a-z] \d/.test(street) ? [street,r.area,r.rooms,r.price].join('|') : r.url);
    const prior=unique.get(key);
    if (!prior || r.first < prior.first || (r.first===prior.first && r.netRent)) unique.set(key,r);
  }
  const fresh = [...unique.values()].filter(r=>r.first===feed.updated);
  const projects=(feed.projects||[]).filter(p=>p.alertAt===feed.updated&&!p.closed&&!p.stale);
  if (!fresh.length) {
    if (!projects.length) return null;
    return {title:projects.length===1?'Neuer Projekthinweis in Zürich':projects.length+' Projekthinweise in Zürich',
      body:projects[0].name+' · '+projects[0].when+' · Mietbedingungen prüfen',
      tag:'radar-'+feed.updated};
  }
  const f=fresh[0];
  return {
    title: fresh.length===1?'Neue Wohnung in Zürich':fresh.length+' neue Wohnungen in Zürich',
    body:f.address+' · '+f.rooms+' Zimmer · '+f.area+' m² · CHF '+f.price+(projects.length?' · Projekthinweise: '+projects.length:''),
    tag:'radar-'+feed.updated
  };
}
async function main(){
  const secret=process.env.WEB_PUSH;
  if (!secret) return console.log('Push noch nicht eingerichtet.');
  const test=process.env.PUSH_TEST==='true';
  const feed=JSON.parse(fs.readFileSync('docs/flats.json','utf8'));
  const msg=message(feed,test);
  if(!msg) return console.log('Keine neuen Treffer.');
  const {subscription,publicKey,privateKey}=JSON.parse(Buffer.from(secret.trim(),'base64url').toString());
  const u=new URL(subscription.endpoint);
  if(u.protocol!=='https:' || u.username || u.password || u.port ||
    !/^(fcm\.googleapis\.com|(?:[a-z0-9-]+\.)*push\.services\.mozilla\.com|(?:[a-z0-9-]+\.)*push\.apple\.com|(?:[a-z0-9-]+\.)*notify\.windows\.com)$/.test(u.hostname)) throw Error();
  await webpush.sendNotification(subscription,JSON.stringify(msg),{
    TTL:21600,timeout:20000,vapidDetails:{subject:'https://github.com/kebohn/flat-search',publicKey,privateKey}
  });
  console.log('Vom Push-Dienst angenommen.');
}
if(require.main===module) main().catch(e=>{
 console.error('Push fehlgeschlagen. Bitte WEB_PUSH prüfen oder neu einrichten.',Number(e.statusCode)||'');
 process.exitCode=1;
});
module.exports=message;
