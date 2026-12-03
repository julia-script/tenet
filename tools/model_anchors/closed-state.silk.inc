
// Serialize the original closed state into a postorder DAG of constructor data.
// A node is a kernel label or a pair of preceding nodes. De Bruijn variables and
// non-data heads are refused. Pointers into the mutable kernel arena never escape.
effect fn anchorData(book:&Book,c:&mut Core,term:usize,memo:&mut List<usize>,out:&mut Bytes,count:&mut usize,fuel:&mut usize) -> usize
  ! CheckError | OutOfMemoryError ? &mut Allocator {
  let head=run Model.head(&mut c.*,term,&mut fuel.*)
  if head<memo.length() && memo.get(head)!=K.NONE {return memo.get(head)}
  let node=c.nodes.get(head)
  if node.op==K.TUP {
    let first=run anchorData(book,&mut c.*,node.a,&mut memo.*,&mut out.*,&mut count.*,&mut fuel.*)
    let second=run anchorData(book,&mut c.*,node.b,&mut memo.*,&mut out.*,&mut count.*,&mut fuel.*)
    if count.*!=0 {run out.append(b",")}
    run out.append(b"[")
    run number(&mut out.*,first)
    run out.append(b",")
    run number(&mut out.*,second)
    run out.append(b"]")
  } else if node.op==K.LAB {
    if count.*!=0 {run out.append(b",")}
    run out.append(b"\"")
    run out.append(book.names.asSlice()[node.a].asSlice())
    run out.append(b"\"")
  } else {fail CheckError.Mismatch}
  let index=count.*
  count.*=count.*+1
  let capacity=memo.length()
  if head>=capacity {run memo.appendRepeated(K.NONE,head-capacity+1)}
  memo.set(head,index)
  return index
}
effect fn anchorClosed(book:&Book,c:&mut Core,state:usize) -> () ! CheckError | OutOfMemoryError ? &mut Allocator {
  let mut nodes=run Bytes.copy(b"TENET_CLOSED [")
  let mut memo=List<usize>.make()
  let mut count:usize=0
  let mut fuel:usize=100000000
  drop run anchorData(book,&mut c.*,state,&mut memo,&mut nodes,&mut count,&mut fuel)
  run nodes.append(b"]\n")
  drop run Effect.result(AnchorConsole.write(nodes.asSlice(),false))
}
