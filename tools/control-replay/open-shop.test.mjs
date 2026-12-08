// Offline contract for a proposed openShop action. Synthetic recognizer and input.
import test from 'node:test'
import assert from 'node:assert/strict'

function openShop({capture, send, now, target}) {
  const validate = frame => {
    if (frame?.target !== target) return 'target-changed'
    const age = now() - frame.capturedAt
    if (!Number.isFinite(age) || age < 0 || age > 500) return 'stale-frame'
  }
  const before = capture()
  const problem = validate(before)
  if (problem) return problem
  if (before.scene === 'shop' && before.shelf === true) return 'already-open'
  if (before.scene !== 'rest-board' || before.shelf !== false) return 'wrong-scene'
  const sentAt = now()
  send({type:'openShop'})
  const after = capture()
  const failure = validate(after)
  if (failure) return failure
  if (after.capturedAt <= sentAt || after.seq <= before.seq) return 'old-confirmation'
  return after.scene === 'shop' && after.shelf === true ? 'verified' : 'shelf-unconfirmed'
}

const board = {target:'fixture', capturedAt:990, seq:1, scene:'rest-board', shelf:false}
const shop = {...board, capturedAt:1010, seq:2, scene:'shop', shelf:true}
for (const [label, frames, result, count] of [
  ['opens once and confirms shelf', [board,shop], 'verified',1],
  ['stale board', [{...board,capturedAt:200}], 'stale-frame',0],
  ['combat', [{...board,scene:'combat'}], 'wrong-scene',0],
  ['shelf unreadable', [{...board,shelf:null}], 'wrong-scene',0],
  ['already open', [{...shop,capturedAt:995}], 'already-open',0],
  ['reused frame', [board,board], 'old-confirmation',1],
  ['capture predates dispatch', [board,{...shop,capturedAt:998}], 'old-confirmation',1],
  ['target changed', [board,{...shop,target:'other'}], 'target-changed',1],
  ['no shelf appeared', [board,{...shop,shelf:false}], 'shelf-unconfirmed',1],
]) test(label, () => {
  const sent = []
  let index = 0
  const actual = openShop({capture:()=>frames[index++], now:()=>index === 1 ? 1000 : 1020,
    send:a=>sent.push(a), target:'fixture'})
  assert.equal(actual,result)
  assert.deepEqual(sent,count ? [{type:'openShop'}] : [])
  assert.equal(index,frames.length)
})
