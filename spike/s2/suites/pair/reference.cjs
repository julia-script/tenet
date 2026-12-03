// Compile the pinned Solidity pair with only the S2 direct-deployment constructor.
const fs = require('node:fs')
const path = require('node:path')
const solc = require(path.resolve('node_modules/solc'))
if (!solc.version().startsWith('0.5.16+commit.9c3226ce')) throw Error(solc.version())
const original = fs.readFileSync('contracts/UniswapV2Pair.sol','utf8')
const old = 'constructor() public {\n        factory = msg.sender;\n    }'
if (!original.includes(old)) throw Error('pinned pair constructor changed')
const contents = original.replace(old, 'constructor(address f, address t0, address t1) public { factory=f; token0=t0; token1=t1; }')
const sources = {'contracts/UniswapV2Pair.sol':{content:contents},
  'contracts/test/ERC20.sol':{content:fs.readFileSync('contracts/test/ERC20.sol','utf8')},
  'FeeStub.sol':{content:fs.readFileSync(process.argv[2],'utf8')},
  'Probe.sol':{content:fs.readFileSync(process.argv[3],'utf8')}}
const config={language:'Solidity',sources,settings:{evmVersion:'istanbul',optimizer:{enabled:true,runs:999999},outputSelection:{'*':{'*':['abi','evm.bytecode.object']}}}}
const result=JSON.parse(solc.compile(JSON.stringify(config),{import:p=>({contents:fs.readFileSync(p,'utf8')})}))
for (const e of result.errors || []) if (e.severity === 'error') throw Error(e.formattedMessage)
fs.mkdirSync('build',{recursive:true})
for (const [file,name] of [['contracts/UniswapV2Pair.sol','UniswapV2Pair'],['contracts/test/ERC20.sol','ERC20'],['FeeStub.sol','FeeStub'],['Probe.sol','ProbeAsset'],['Probe.sol','FlashReceiver']]) {
  const c=result.contracts[file][name]
  fs.writeFileSync('build/'+name+'.json',JSON.stringify({abi:c.abi,bytecode:'0x'+c.evm.bytecode.object}))
}
