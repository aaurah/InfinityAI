import {recoverMessageAddress} from './wallet-deps/node_modules/viem/_esm/index.js';
let raw='';for await(const c of process.stdin)raw+=c;
const {message,signature,address}=JSON.parse(raw);
try{console.log((await recoverMessageAddress({message,signature})).toLowerCase()===address.toLowerCase()?'OK':'NO')}catch{console.log('NO')}
