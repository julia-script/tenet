
// Appended to the pinned bootstrap machine in a temporary recording build.
effect fn anchorBytes(out:&mut Bytes,bytes:&[u8]) -> () ! OutOfMemoryError ? &mut Allocator {
  let digits=b"0123456789abcdef"
  run out.append(b"\"")
  let mut i:usize=0
  while i<bytes.length {
    let value=u8.toUsize(bytes[i])
    run out.append(&[digits[value/16],digits[value%16]])
    i=i+1
  }
  run out.append(b"\"")
}
effect fn anchorWord(out:&mut Bytes,word:Word) -> () ! OutOfMemoryError ? &mut Allocator {
  let mut bytes:[u8;32]=[0;32]
  let size=u8.toUsize(word.byteLength())
  let mut i:usize=0
  while i<size {bytes[size-i-1]=word.lowByte(i)
    i=i+1}
  run anchorBytes(&mut out.*,Slice.view(&bytes,0,size))
}
effect fn anchorSlots(out:&mut Bytes,slots:&[Slot]) -> () ! OutOfMemoryError ? &mut Allocator {
  run out.append(b"[")
  let mut i:usize=0
  while i<slots.length {
    if i!=0 {run out.append(b",")}
    run out.append(b"[")
    run anchorWord(&mut out.*,slots[i].key)
    run out.append(b",")
    run anchorWord(&mut out.*,slots[i].value)
    run out.append(b"]")
    i=i+1
  }
  run out.append(b"]")
}
effect fn anchorLogs(out:&mut Bytes,logs:&[Event]) -> () ! OutOfMemoryError ? &mut Allocator {
  run out.append(b"[")
  let mut i:usize=0
  while i<logs.length {
    if i!=0 {run out.append(b",")}
    run out.append(b"[")
    run anchorWord(&mut out.*,logs[i].address)
    run out.append(b",[")
    let mut j:usize=0
    while j<logs[i].topics.length() {
      if j!=0 {run out.append(b",")}
      run anchorWord(&mut out.*,logs[i].topics.get(j))
      j=j+1
    }
    run out.append(b"],")
    run anchorBytes(&mut out.*,logs[i].data.asSlice())
    run out.append(b"]")
    i=i+1
  }
  run out.append(b"]")
}
effect fn anchorCalls(out:&mut Bytes,calls:&[ExternalCall]) -> () ! OutOfMemoryError ? &mut Allocator {
  run out.append(b"[")
  let mut i:usize=0
  while i<calls.length {
    let call=&calls[i]
    if i!=0 {run out.append(b",")}
    run out.append(b"[")
    run anchorWord(&mut out.*,call.target)
    run out.append(b",")
    run anchorWord(&mut out.*,call.value)
    run out.append(b",")
    run anchorBytes(&mut out.*,call.data.asSlice())
    run out.append(if call.readOnly {b",true,"} else {b",false,"})
    run anchorWord(&mut out.*,call.balance)
    run out.append(b",")
    run anchorSlots(&mut out.*,call.storage.asSlice())
    run out.append(b",")
    run anchorSlots(&mut out.*,call.transient.asSlice())
    run out.append(b",")
    run anchorLogs(&mut out.*,call.priorLogs.asSlice())
    run out.append(if call.accepted {b",true,"} else {b",false,"})
    run anchorBytes(&mut out.*,call.output.asSlice())
    run out.append(b",")
    run anchorWord(&mut out.*,call.returnedBalance)
    run out.append(b",")
    run AnchorDecimal.number(&mut out.*,call.depth)
    run out.append(b"]")
    i=i+1
  }
  run out.append(b"]")
}
effect fn anchorReceipt(out:&mut Bytes,reverted:bool,data:&[u8],bal:Word,s:&[Slot],t:&[Slot],logs:&[Event],calls:&[ExternalCall]) -> () ! OutOfMemoryError ? &mut Allocator {
  run out.append(if reverted {b"[true,"} else {b"[false,"})
  run anchorBytes(&mut out.*,data)
  run out.append(b",")
  run anchorWord(&mut out.*,bal)
  run out.append(b",")
  run anchorSlots(&mut out.*,s)
  run out.append(b",")
  run anchorSlots(&mut out.*,t)
  run out.append(b",")
  run anchorLogs(&mut out.*,logs)
  run out.append(b",")
  run anchorCalls(&mut out.*,calls)
  run out.append(b"]")
}
pub effect fn anchorTag(source:&[u8],i:usize,variant:usize) -> () ! OutOfMemoryError ? &mut Allocator {
  let mut out=run Bytes.copy(b"TENET_SOURCE [\"")
  run out.append(source)
  run out.append(b"\",")
  run AnchorDecimal.number(&mut out,i)
  run out.append(b",")
  run AnchorDecimal.number(&mut out,variant)
  run out.append(b"]\n")
  drop run Effect.result(AnchorConsole.write(out.asSlice(),false))
}
pub effect fn anchorKeys(hashes:&[MapHash]) -> () ! OutOfMemoryError ? &mut Allocator {
  let mut out=run Bytes.copy(b"TENET_KEYS [")
  let mut i:usize=0
  while i<hashes.length {
    if i!=0 {run out.append(b",")}
    run out.append(b"[")
    run anchorWord(&mut out,hashes[i].key)
    run out.append(b",")
    run anchorWord(&mut out,hashes[i].base)
    run out.append(b",")
    run anchorWord(&mut out,hashes[i].digest)
    run out.append(b"]")
    i=i+1
  }
  run out.append(b"]\n")
  drop run Effect.result(AnchorConsole.write(out.asSlice(),false))
}
effect fn anchorReplies(out:&mut Bytes,replies:&[Reply<'_>]) -> () ! OutOfMemoryError ? &mut Allocator {
  run out.append(b"[")
  let mut i:usize=0
  while i<replies.length {
    if i!=0 {run out.append(b",")}
    run out.append(if replies[i].ok {b"[true,"} else {b"[false,"})
    run anchorBytes(&mut out.*,replies[i].data)
    run out.append(b",")
    run anchorWord(&mut out.*,replies[i].gift)
    run out.append(b"]")
    i=i+1
  }
  run out.append(b"]")
}
pub effect fn anchorSchedule(replies:&[Reply<'_>],spans:&[Script.Answer],children:&[Script.Frame]) -> () ! OutOfMemoryError ? &mut Allocator {
  let mut out=run Bytes.copy(b"TENET_SCHEDULE [")
  run anchorReplies(&mut out,replies)
  run out.append(b",[")
  let mut i:usize=0
  while i<spans.length {
    if i!=0 {run out.append(b",")}
    run AnchorDecimal.number(&mut out,u32.toUsize(spans[i].inner))
    i=i+1
  }
  run out.append(b"],[")
  i=0
  while i<children.length {
    let child=&children[i]
    if i!=0 {run out.append(b",")}
    run out.append(b"[")
    run anchorWord(&mut out,child.caller)
    run out.append(b",")
    run anchorWord(&mut out,child.value)
    run out.append(if child.readOnly {b",true,"} else {b",false,"})
    run anchorBytes(&mut out,child.calldata.asSlice())
    run out.append(b",")
    run anchorWord(&mut out,child.timestamp)
    run out.append(b",")
    run anchorWord(&mut out,child.number)
    run out.append(if child.newTransaction {b",true,"} else {b",false,"})
    run out.append(b"[")
    let mut j:usize=0
    while j<child.answers.length() {
      let a=&child.answers.asSlice()[j]
      if j!=0 {run out.append(b",")}
      run out.append(if a.ok {b"[true,"} else {b"[false,"})
      run anchorBytes(&mut out,a.data.asSlice())
      run out.append(b",")
      run anchorWord(&mut out,a.gift)
      run out.append(b",")
      run AnchorDecimal.number(&mut out,u32.toUsize(a.inner))
      run out.append(b"]")
      j=j+1
    }
    run out.append(b"]]")
    i=i+1
  }
  run out.append(b"]]\n")
  drop run Effect.result(AnchorConsole.write(out.asSlice(),false))
}
effect fn anchorInput(prefix:&[u8],code:&[u8],data:&[u8],storage:&[Slot],transient:&[Slot],ctx:&Context,replies:&[Reply<'_>]) -> Bytes ! OutOfMemoryError ? &mut Allocator {
  let mut out=run Bytes.copy(prefix)
  run anchorBytes(&mut out,code)
  run out.append(b",")
  run anchorBytes(&mut out,data)
  run out.append(b",[")
  let words=[ctx.address,ctx.caller,ctx.value,ctx.balance,ctx.timestamp,ctx.number,ctx.chain]
  let mut i:usize=0
  while i<words.length {
    if i!=0 {run out.append(b",")}
    run anchorWord(&mut out,words[i])
    i=i+1
  }
  run out.append(if ctx.readOnly {b",true],"} else {b",false],"})
  run anchorSlots(&mut out,storage)
  run out.append(b",")
  run anchorSlots(&mut out,transient)
  run out.append(b",")
  run anchorReplies(&mut out,replies)

  return move out
}
pub effect fn anchorStaticFault(code:&[u8],data:&[u8],storage:&[Slot],transient:&[Slot],ctx:&Context) -> () ! OutOfMemoryError ? &mut Allocator {
  let mut out=run anchorInput(b"TENET_STATIC_FAULT [",code,data,storage,transient,ctx,&[])
  run out.append(b"]\n")
  drop run Effect.result(AnchorConsole.write(out.asSlice(),false))
}
effect fn anchorFrame(code:&[u8],data:&[u8],storage:&[Slot],transient:&[Slot],ctx:&Context,replies:&[Reply<'_>],r:&FrameResult) -> () ! OutOfMemoryError ? &mut Allocator {
  let mut out=run anchorInput(b"TENET_FRAME [",code,data,storage,transient,ctx,replies)
  let mut i:usize=0
  run out.append(b",")
  run anchorReceipt(&mut out,r.reverted,r.data.asSlice(),r.balance,r.storage.asSlice(),r.transient.asSlice(),r.logs.asSlice(),r.calls.asSlice())
  run out.append(b",[")
  i=0
  while i<r.callbacks.length() {
    let child=&r.callbacks.asSlice()[i]
    if i!=0 {run out.append(b",")}
    run anchorReceipt(&mut out,child.reverted,child.data.asSlice(),child.balance,child.storage.asSlice(),child.transient.asSlice(),child.logs.asSlice(),child.calls.asSlice())
    i=i+1
  }
  run out.append(if r.exceptional {b"],true]\n"} else {b"],false]\n"})
  drop run Effect.result(AnchorConsole.write(out.asSlice(),false))
  run anchorKeys(r.mapHashes.asSlice())
}
