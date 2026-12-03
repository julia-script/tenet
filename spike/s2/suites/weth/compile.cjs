// Run in the patched ds-weth checkout. SOLC_JS names solc@0.4.26.
const fs = require('node:fs')
const solc = require(process.env.SOLC_JS)
if (!solc.version().startsWith('0.4.26+commit.4563c3fc')) throw Error(solc.version())
const paths = {
  'src/weth9.t.sol': 'src/weth9.t.sol',
  'src/weth9.sol': 'src/weth9.sol',
  'src/weth.sol': 'src/weth.sol',
  'ds-test/test.sol': 'lib/ds-test/src/test.sol',
  'erc20/erc20.sol': 'lib/erc20/src/erc20.sol',
}
const sources = Object.fromEntries(Object.entries(paths).map(([key,p]) => [key, {content:fs.readFileSync(p,'utf8')}]))
const input = {language:'Solidity',sources,settings:{optimizer:{enabled:true,runs:200},outputSelection:{'*':{'*':['abi','evm.bytecode.object']}}}}
const result = JSON.parse(solc.compileStandardWrapper(JSON.stringify(input)))
for (const e of result.errors || []) if (e.severity === 'error') throw Error(e.formattedMessage)
for (const [file,name] of [['src/weth9.t.sol','WETH9Test'],['src/weth9.sol','WETH9_']]) {
  const contract=result.contracts[file][name]
  fs.writeFileSync(name+'.json', JSON.stringify({abi:contract.abi,bytecode:'0x'+contract.evm.bytecode.object}))
}
