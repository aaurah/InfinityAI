'use strict';
const crypto=require('node:crypto'),fs=require('node:fs');
try{
 const d=JSON.parse(fs.readFileSync(0,'utf8'));
 const key=crypto.createPublicKey({key:d.jwk,format:'jwk'});
 const ok=key.asymmetricKeyType==='rsa'&&crypto.verify('RSA-SHA256',Buffer.from(d.signed,'ascii'),{key,padding:crypto.constants.RSA_PKCS1_PADDING},Buffer.from(d.signature,'base64url'));
 process.exitCode=ok?0:1;
}catch{process.exitCode=1}
