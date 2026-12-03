import chai, { expect } from 'chai'
import { readFileSync } from 'fs'
import { solidity, deployContract } from 'ethereum-waffle'
import { keccak256, id } from 'ethers/utils'
import { wallet, other } from './shared/tenet-provider'
import FeeStub from '../build/FeeStub.json'
import ProbeAsset from '../build/ProbeAsset.json'
import FlashReceiver from '../build/FlashReceiver.json'

chai.use(solidity)
describe('Tenet pair observations', () => {
  it('stores two different replies; callback observes the lock, old reserves and original calldata', async () => {
    const fee = await deployContract(wallet, FeeStub)
    const a = await deployContract(wallet, ProbeAsset)
    const b = await deployContract(wallet, ProbeAsset)
    const callback = await deployContract(wallet, FlashReceiver, [a.address])
    const artifact = JSON.parse(readFileSync(process.env.TENET_ARTIFACT!, 'utf8'))
    const p = await deployContract(wallet, artifact, [fee.address, a.address, b.address])
    await a.report(p.address, 20000)
    await b.report(p.address, 30000)
    await expect(p.sync()).to.emit(p, 'Sync').withArgs(20000, 30000)
    const trailingSync = id('sync()').slice(0, 10) + '001122'
    await expect(wallet.sendTransaction({ to: p.address, data: trailingSync }))
      .to.emit(p, 'Sync').withArgs(20000, 30000)
    let reserves = await p.getReserves()
    expect(reserves[0]).to.eq(20000)
    expect(reserves[1]).to.eq(30000)
    await a.report(callback.address, 1)
    const data = '0x12003456'
    await expect(p.swap(100, 0, callback.address, data)).to.emit(p, 'Swap')
      .withArgs(wallet.address, 101, 0, 100, 0, callback.address)
    expect(await callback.observedSender()).to.eq(wallet.address)
    expect(await callback.observedData()).to.eq(keccak256(data))
    expect(await callback.observedReserve()).to.eq(20000)
    reserves = await p.getReserves()
    expect(reserves[0]).to.eq(20001)
    expect(reserves[1]).to.eq(30000)
    await a.report(p.address, 20018)
    await a.setReply(1)
    await p.skim(other.address)
    expect(await a.balanceOf(other.address)).to.eq(17)
    await a.report(p.address, 20009)
    await a.setReply(2)
    await expect(p.skim(other.address)).to.be.revertedWith('UniswapV2: TRANSFER_FAILED')
    expect(await a.balanceOf(p.address)).to.eq(20009)
    // The pinned 0.5.16 decoder rejects sub-word replies.
    await a.setReply(4)
    await expect(p.skim(other.address)).to.be.reverted
    expect(await a.balanceOf(p.address)).to.eq(20009)
    await a.setReply(3)
    await p.skim(other.address)
    expect(await a.balanceOf(p.address)).to.eq(20001)
  })
})
