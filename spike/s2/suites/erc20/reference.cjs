const fs = require('node:fs')
const solc = require(process.env.SOLC_JS)
if (!solc.version().startsWith('0.8.30+commit.73712a01')) throw Error(solc.version())
const source = fs.readFileSync(process.argv[2], 'utf8')
const opts = {language:'Solidity',sources:{'Reference.sol':{content:source}},settings:{
  evmVersion:'cancun',optimizer:{enabled:true,runs:200},outputSelection:{'*':{'*':['abi','evm.bytecode.object']}},
}}
const result = JSON.parse(solc.compile(JSON.stringify(opts),{import:p => ({contents:fs.readFileSync(p,'utf8')})}))
for (const e of result.errors || []) if (e.severity === 'error') throw Error(e.formattedMessage)
const c = result.contracts['Reference.sol'].ReferenceToken
console.log(JSON.stringify({abi:c.abi,bytecode:'0x'+c.evm.bytecode.object}))
