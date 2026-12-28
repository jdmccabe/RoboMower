import test from 'node:test'
import assert from 'node:assert/strict'
import {createOwnerSession} from '../src/ownerSession.ts'
import type {Workspace} from '../src/types'

const w={mode:'live',snapshot:{source:'cloud',mower:{id:'a'}}} as Workspace
const good={...w,commands:[{kind:'SetNativeOperatorSetting',id:'one',status:'accepted',owner_auth:{status:'verified',logout_verified:true}}]} as Workspace
const deliver={id:'two',operation:'wifi_delivery',status:'verified',delivery:'wifi_uploaded'}
function setup(){
  const s=createOwnerSession()
  s.sync(w)
  assert.equal(s.begin(w,'setting','one','0342',false),'0342')
  assert.equal(s.status(w),'pending')
  assert.throws(()=>s.begin(w,'setting','new','',false))
  s.setting(good,'one')
  return s
}
test('one verified tab PIN across actions and asynchronous Wi-Fi proof',()=>{
  const s=setup()
  assert.equal(s.begin(w,'wifi','two','',false),'0342')
  s.delivery(w,[{...deliver,status:'running'}])
  s.delivery(w,[{...deliver,id:'other'}])
  assert.equal(s.status(w),'pending')
  s.delivery(w,[deliver])
  assert.equal(s.begin(w,'setting','three','',false),'0342')
  s.failed('three')
  assert.equal(s.status(w),'empty')
})
test('tab, account, role and mower changes invalidate the session',()=>{
  for(const next of [{...w,access_role:'phone'},{...w,mode:'demo'},{...w,connection:{connected_at:'new'}},
    {...w,snapshot:{...w.snapshot,mower:{id:'b'}}}]){
    const s=setup()
    s.sync(next as Workspace);s.sync(w)
    assert.equal(s.status(w),'empty')
  }
  const s=setup()
  assert.equal(createOwnerSession().status(w),'empty')
  s.begin(w,'wifi','two','',false);s.forget();s.delivery(w,[deliver])
  assert.equal(s.status(w),'empty')
})
test('no new PIN retained on cache hits, rejected login, uncertain delivery or explicit disk save',()=>{
  for(const job of [{...deliver,delivery:'already_cached'},{...deliver,status:'uncertain'},deliver]){
    const s=setup()
    s.begin(w,'wifi','two','2480',job===deliver)
    s.delivery(w,[job])
    assert.equal(s.status(w),'empty')
  }
  const s=setup()
  s.begin(w,'setting','one','',false)
  s.setting({...good,commands:[{...good.commands![0],status:'rejected'}]},'one')
  assert.equal(s.status(w),'empty')
})
