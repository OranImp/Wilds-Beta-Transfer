# Wilds Beta Transfer - GNU GPL-3.0 (see LICENSE)
from pathlib import Path
import re,json,struct,os,sys,subprocess,hashlib,datetime,tempfile,winreg
from collections import Counter, defaultdict, deque
from functools import lru_cache
base=Path(__file__).resolve().parent
if str(base) not in sys.path:sys.path.insert(0,str(base))
import save_codec as sc
if not __debug__: raise RuntimeError('需要开启数据校验')
items,access,gear=json.loads((base/'ids.json').read_text())
gear=set(map(tuple,gear))
def u(b,i):return struct.unpack_from('<I',b,i)[0]
@lru_cache(None)
def h(n):return sc.murmur3_32(n.encode())
def sub(buf,d,k):
 s,e,t=d[h(k)];return obj(buf,s+8)[1]

def obj(b,i,depth=0):
 n=u(b,i);cid=u(b,i+4);i+=8
 assert n<1000,(n,i)
 fields={}
 for j in range(n):
  k=u(b,i);t=u(b,i+4);start=i;i+=8
  assert t in range(18) or t==4294967295,(i,t,j,hex(k),hex(cid))
  i=skip(b,i,t)
  if depth==0:fields[k]=(start,i,t)
 return i,fields
def skip(b,i,t):
 if t==17:return obj(b,i,1)[0]
 if t==4294967295:
  et,es,n,flag=struct.unpack_from('<4I',b,i);i+=16
  assert n<5000000 and es<=256,(i,et,es,n,flag)
  if et in (17,15):
   if u(b,i)==0xffeeffee:i+=4+4*n
   for j in range(n):i=skip(b,i,et)
  else:
   if es in (8,16):i=(i+es-1)&-es
   i+=es*n
 else:
  size=u(b,i);i+=4
  if t==15:size*=2
  elif size in (8,16):i=(i+size-1)&-size
  assert size<1000000,(i,t,size)
  i+=size
 return (i+3)&-4

def eq(buf,d):
 s,e,t=sub(buf,d,'_Equip')[h('_EquipBox')]
 pos=s+24
 out=[]
 for i in range(u(buf,s+16)):
  pos,m=obj(buf,pos)
  out.append((i,*[u(buf,m[h(n)][0]+12) for n in ['Category_Gender','FreeVal0','FreeVal1','FreeVal2']],m))
 assert pos==e
 return out

def source_counts(rows,empty,title):
 counts={};repeats=0
 for k,n,_ in rows:
  if k==empty or n==0:continue
  if not 0<n<=9999:raise ValueError(f'正式版{title}编号 {k} 数量异常 ({n})，已停止。')
  if k in counts:repeats+=1
  counts[k]=max(n,counts.get(k,0))
 return counts,repeats

# Ascendance Beta app.MissionIDList.ID, indexed from bit zero.
UPGRADE_MISSIONS={'002170':21,'010115':73}

def upgrade_flags(b,y):
 mission=sub(b,y,'_Mission')
 s,e,t=mission[h('_MissionClearFlag')]
 # Two fields: 47 uint32 words followed by the logical bit count.
 if (t!=17 or e-s!=244 or
     struct.unpack_from('<8I',b,s+8)!=(2,0x1ca59446,0x861ab707,0xffffffff,8,4,47,0) or
     struct.unpack_from('<4I',b,e-16)!=(0xb8190ec9,7,4,1504)):
  raise ValueError('Beta 任务完成标记结构不兼容，已停止。')
 flags=bytearray(b[s:e])
 missing=[]
 for code,bit in UPGRADE_MISSIONS.items():
  pos=40+bit//8
  mask=1<<(bit%8)
  if not flags[pos]&mask:
   flags[pos]|=mask
   missing.append(code)
 return s,flags,missing

def worn_indices(buf,role):
 equip=sub(buf,role,'_Equip')
 start,end,kind=sub(buf,equip,'_EquipIndex')[h('Index')]
 if (kind!=0xffffffff or struct.unpack_from('<4I',buf,start+8)!=(7,4,15,0)
     or end-start!=24+15*4):
  raise ValueError('当前装备索引结构不兼容。')
 return start+24,struct.unpack_from('<15i',buf,start+24)

def plan_worn(source,rows,destinations):
 if source[0]<0:
  raise ValueError('来源角色没有主武器。')
 planned=[]
 for part,index in enumerate(source[:8]):
  if index==-1:
   planned.append(-1)
   continue
  if not 0<=index<len(rows) or index not in destinations:
   raise ValueError(f'第 {part+1} 个穿戴部位无法完整迁移，已取消。可选择保留 Beta 穿戴。')
  _,cat,_,piece,_,_=rows[index]
  if part in (0,7):
   valid=cat==13
  elif part==6:
   valid=cat==21
  else:
   valid=cat in (0,1) and piece==part-1
  target=destinations[index]
  if not valid or not 0<=target<4999 or target in planned:
   raise ValueError('穿戴部位或目标装备索引异常，已取消。')
  planned.append(target)
 return tuple(planned)

def clean_gem_index(cat,weapon,rb_rows,read_val):
 for *_,m in (r for r in rb_rows if r[1]==cat and (cat!=13 or r[2]==weapon)):
  gems=read_val(m,'EquipmentGemIndex')
  if len(gems)==30 and all(g<=0 for g in struct.unpack('<15h',gems)):
   return gems
 if cat in (0,1) or (cat==13 and weapon==0):
  return struct.pack('<15h',*([-1]*13+[0,0]))
 return b'\x00'*30

def remap_kinsect(src_fv3,ra,destinations,default_kinsect):
 if 0<=src_fv3<len(ra) and ra[src_fv3][1]==37 and src_fv3 in destinations:
  return destinations[src_fv3]
 return default_kinsect

def merge(a,x,b,y,sid,eb,wear=False):
 ra=eq(a,x);rb=eq(b,y)
 assert len(ra)==2400 and len(rb)==10000
 skips=Counter()
 q=bytearray(b);allowed=set()
 def put(i,v):
  assert 0<=i<len(b)-len(v)
  q[i:i+len(v)]=v
  allowed.update(range(i,i+len(v)))
 start,flags,missing=upgrade_flags(b,y)
 for code in missing:
  pos=40+UPGRADE_MISSIONS[code]//8
  put(start+pos,flags[pos:pos+1])
 def part(buf,t,k):
  i,j,_=sub(buf,t,'_Equip' if k=='_AccessoryBox' else '_Item')[h(k)]
  assert u(buf,i+8)==17 and j-i==24+40*u(buf,i+16)
  return [(u(buf,o+20),u(buf,o+36),o) for o in range(i+24,j,40)]
 stats={};records=[]
 for box,empty in [('_BoxItem',0),('_AccessoryBox',4294967295)]:
  src=part(a,x,box);dst=part(b,y,box)
  old={k:(n,o) for k,n,o in dst if k!=empty}
  if len(old)!=sum(k!=empty for k,n,o in dst):raise ValueError('目标箱有重复编号，已停止。')
  free=iter([o for k,n,o in dst if k==empty and n==0])
  updated={k:n for k,(n,o) in old.items()}
  seen,repeats=source_counts(src,empty,'道具箱' if box=='_BoxItem' else '装饰品箱')
  skips[box+'_repeat']=repeats
  newcount=0;increased=0
  for k,n in seen.items():
   if k not in (items if box=='_BoxItem' else access):skips[box]+=1;continue
   if k in old:
    oldnum,o=old[k]
    if n<=oldnum:continue
    increased+=1
   else:
    o=next(free,None)
    if o is None:skips['full']+=1;continue
    newcount+=1
    put(o+20,struct.pack('<I',k))
   put(o+36,struct.pack('<H',n));updated[k]=n
   if box=='_BoxItem':
    bs,be,_=sub(b,y,'_Item')[h('_ItemFoundFlag')]
    assert k<u(b,be-4)
    pos=bs+40+k//8
    put(pos,bytes([q[pos]|(1<<(k%8))]))
  actual=part(q,y,box)
  assert {k:n for k,n,i in actual if k!=empty}==updated
  assert all((k==empty or k==k2 and n<=n2) for (k,n,_),(k2,n2,_) in zip(dst,actual))

  stats[box]=(len(seen),len(old),newcount,increased,len(updated))

 def field(buf,m,k):
  s,e,t=m[h(k)]
  if t==4294967295:return s+24,u(buf,s+12)*u(buf,s+16)
  size=u(buf,s+8);return (s+12+size-1)&-size,size
 def val(buf,m,k):
  i,n=field(buf,m,k);return buf[i:i+n]
 def bug(buf,m):return int.from_bytes(val(buf,m,'FreeVal3'),'little',signed=True)
 basic=['Category_Gender','FreeVal0','FreeVal1','FreeVal2','BonusByCreating','BonusByGrinding','GrindingNum','BowgunCustomizeId','EquipmentAccessoryIdArray','FreeVal3','FreeVal4','FreeVal5']
 def entry(m):return int.from_bytes(val(b,m,'EntryNum'),'little')
 serial=max(entry(m) for *_,m in rb)
 free=iter([row for row in rb if row[1]==141 and entry(row[-1])==0 and row[0]<4999])
 def signature(buf,m):
  glaive=val(buf,m,'Category_Gender')[0]==13 and int.from_bytes(val(buf,m,'FreeVal0'),'little')==10
  return tuple(b'' if glaive and k=='FreeVal3' else bytes(val(buf,m,k)[:{'BowgunCustomizeId':8,'EquipmentAccessoryIdArray':6}.get(k)]) for k in basic)
 stock=defaultdict(deque)
 for index,cat,_,_,_,fields in rb:
  if cat!=141:stock[signature(b,fields)].append(index)
 destinations={};glaive_targets={};repaired={}
 beta_kinsect=next((r[0] for r in rb if r[1]==37),None)
 ordered=[row for row in ra if row[1]==37]+[row for row in ra if row[1] not in (141,37)]
 default_kinsect=beta_kinsect
 phase_other=False
 for ii,cat,v,w,z,m in ordered:
  if cat!=37 and not phase_other:
   phase_other=True
   default_kinsect=beta_kinsect if beta_kinsect is not None else next((dest for _,dest,c in records if c==37),None)
  if (cat,v,w) not in gear or any(dec!=-1 and dec not in access for dec in struct.unpack('<3h',val(a,m,'EquipmentAccessoryIdArray'))):
   skips['gear']+=1;continue
  sig=signature(a,m)
  if stock.get(sig):
   destinations[ii]=stock[sig].popleft()
   skips['duplicate']+=1;continue
  target_kinsect=None
  if cat==13 and v==10:
   src_fv3=bug(a,m)
   target_kinsect=remap_kinsect(src_fv3,ra,destinations,default_kinsect)
   if target_kinsect is None:skips['gear']+=1;continue
  row=next(free,None)
  if row is None:skips['full']+=1;continue
  dest,*_,mm=row
  for k in basic:
   s,n=field(b,mm,k);value=val(a,m,k)
   assert len(value)==n or k in ['EquipmentAccessoryIdArray','BowgunCustomizeId'] and len(value)<n
   put(s,value)
  if target_kinsect is not None:
   put(field(b,mm,'FreeVal3')[0],struct.pack('<i',target_kinsect))
   glaive_targets[dest]=target_kinsect
  serial+=1
  put(field(b,mm,'EntryNum')[0],struct.pack('<I',serial))
  if cat in (0,1,13,37):
   gem_s,gem_n=field(b,mm,'EquipmentGemIndex')
   gems=clean_gem_index(cat,v,rb,lambda rm,k:val(b,rm,k))
   assert len(gems)==gem_n
   put(gem_s,gems)
  destinations[ii]=dest
  records.append((ii,dest,cat))

 if default_kinsect is None:
  default_kinsect=beta_kinsect if beta_kinsect is not None else next((dest for _,dest,c in records if c==37),None)
 for ii,cat,v,w,z,m in rb:
  if cat==13 and v==10:
   cur_fv3=bug(b,m)
   if not (0<=cur_fv3<len(rb) and rb[cur_fv3][1]==37):
    if default_kinsect is None:raise ValueError('Beta 装备箱缺少猎虫，无法修复操虫棍索引。')
    put(field(b,m,'FreeVal3')[0],struct.pack('<i',default_kinsect))
    repaired[ii]=default_kinsect
    skips['repaired_glaives']+=1

 def plan_glaives(hands):
  # Match both hands before assigning fallbacks. Never rebind an existing Beta weapon.
  if not hands:return destinations,{}
  candidates=defaultdict(list)
  for j,cat,v,*_ in rb:
   if j<4999 and (cat,v)==(13,10):candidates[signature(b,rb[j][-1])].append(j)
  for src,dst in destinations.items():
   if ra[src][1:3]==(13,10) and rb[dst][1]==141:
    candidates[signature(a,ra[src][-1])].append(dst)
  chosen={};expected={}
  for exact in (True,False):
   for label,src in hands:
    if src in chosen or src not in destinations:continue
    wanted=remap_kinsect(bug(a,ra[src][-1]),ra,destinations,None)
    for dst in candidates[signature(a,ra[src][-1])]:
     if dst in expected:continue
     bound=bug(q,rb[dst][-1])
     if exact and bound!=wanted:continue
     chosen[src]=dst
     expected[dst]=bound
     if not exact:
      action='保留 Beta 原有绑定' if rb[dst][1]!=141 and dst not in repaired else '已选用替代猎虫'
      print(f'提示：{label}操虫棍未匹配到原猎虫，{action}。请进入游戏后自行更换猎虫。')
     break
  return {**destinations,**chosen},expected

 if wear:
  _,source_indices=worn_indices(a,x)
  index_offset,original=worn_indices(b,y)
  hands=[(label,source_indices[i]) for i,label in ((0,'主武器'),(7,'副武器'))
         if 0<=source_indices[i]<len(ra) and ra[source_indices[i]][1:3]==(13,10)]
  if hands and default_kinsect is None:
   print('没有可用猎虫，已改为仅合并库存并保留 Beta 当前穿戴。请进入游戏后自行换装。')
   wear=False
 if wear:
  wear_map,expected_bugs=plan_glaives(hands)
  planned=plan_worn(source_indices,ra,wear_map)
  put(index_offset,struct.pack('<8i',*planned))
  print('将同步主副武器、五件防具和护石，保留 Beta 增幅装备和预设。')

 def verify(raw):
  p= sc.unpack_save(raw,sid)
  assert p==q and len(p)==len(b)
  if wear:
   assert worn_indices(p,y)==(index_offset,planned+original[8:])
  assert obj(p,4)==(eb,y)
  assert p[eb:]==b[eb:]
  for k,(s,e,t) in y.items():
   if k==h('_Mission'):
    stop=start+len(flags)
    assert s<=start<stop<=e
    assert p[s:e]==b[s:start]+flags+b[stop:e]
   elif k not in [h('_Equip'),h('_Item')]:assert p[s:e]==b[s:e]
  for k,changed in [('_Equip',['_EquipBox','_AccessoryBox']),('_Item',['_BoxItem','_ItemFoundFlag'])]:
   a1=sub(b,y,k);a2=sub(p,y,k)
   assert a1==a2
   for code,(s,e,t) in a1.items():
    if wear and k=='_Equip' and code==h('_EquipIndex'):
     assert p[s:index_offset]==b[s:index_offset] and p[index_offset+32:e]==b[index_offset+32:e]
    elif code not in map(h,changed):assert p[s:e]==b[s:e]
  rc=eq(p,y);modified={j:i for i,j,cat in records}
  if wear:
   for dst,index in expected_bugs.items():
    assert bug(p,rc[dst][-1])==index and 0<=index<len(rc) and rc[index][1]==37
   for src,dst in zip(source_indices,planned):
    if dst!=-1:assert signature(a,ra[src][-1])==signature(p,rc[dst][-1])
  for j,cat,v,w,z,m in rc:
   if j not in modified:
    s=min(i[0] for i in m.values());e=max(i[1] for i in m.values())
    if j in repaired:
     fs,fn=field(p,m,'FreeVal3')
     assert fn==4 and int.from_bytes(p[fs:fs+fn],'little',signed=True)==repaired[j]
     assert p[s:fs]==b[s:fs] and p[fs+fn:e]==b[fs+fn:e]
    else:
     assert p[s:e]==b[s:e]
   else:
    src=ra[modified[j]][-1]
    for k in basic:
     if j in glaive_targets and k=='FreeVal3':
      assert int.from_bytes(val(p,m,k),'little',signed=True)==glaive_targets[j]
     else:
      assert val(p,m,k).startswith(val(a,src,k))
   if cat==13 and v==10:
    fv3=int.from_bytes(val(p,m,'FreeVal3'),'little',signed=True)
    assert 0<=fv3<len(rc) and rc[fv3][1]==37
  assert sum(row[1]!=141 for row in rc)==sum(row[1]!=141 for row in rb)+len(modified)

 if q==b:return None,stats,records,skips,missing
 raw=sc.pack_save(bytes(q),sid)
 verify(raw)
 return raw,stats,records,skips,missing
def choose(label,seq,*,character=False):
 if not seq:raise ValueError(label+'没有可选项。请先在两个版本创建角色，保存并退出。')
 print('\n'+label)
 for i,(title,_) in enumerate(seq,1):print(f'  {i}. {title}')
 if character:
  while True:
   n=input('输入角色序号，Q 退出 > ').strip()
   if n.upper()=='Q':raise SystemExit()
   if n:break
 else:
  n=input('输入序号，回车退出 > ').strip()
  if not n:raise SystemExit()
 if not n.isdigit() or not 1<=int(n)<=len(seq):raise ValueError('序号无效')
 return seq[int(n)-1][1]
def closed():
 exe=Path(os.environ['SystemRoot'])/'System32/tasklist.exe'
 found=subprocess.check_output([str(exe),'/FI','IMAGENAME eq MonsterHunterWilds.exe','/FO','CSV','/NH'])
 if b'monsterhunterwilds.exe' in found.lower():raise RuntimeError('请先彻底退出游戏。')
VERSIONS={'Retail':'正式版','Beta':'Beta'}
def checked_path(p):
 for part in (p,*p.parents):
  if part.is_symlink() or getattr(part,'is_junction',lambda:False)():
   raise ValueError('路径包含链接或联接，请使用实际存档目录。')
 return p

def valid_name(k,n):
 pattern={'Retail':r'data(?:00-1|[0-9]{3}Slot)\.bin','Beta':r'SS4_data(?:00-1|[0-9]{3}Slot)\.bin'}
 return k in pattern and re.fullmatch(pattern[k],n) is not None

def snapshot(ret,beta):
 files={}
 for k,d in [('Retail',ret),('Beta',beta)]:
  checked_path(d)
  if not d.exists():continue
  for p in d.iterdir():
   if valid_name(k,p.name):
    files[k,p.name]=checked_path(p).read_bytes()
 return files

def digest(data):
 return hashlib.sha256(data).hexdigest()

def check_live(ret,beta,expected):
 closed()
 if snapshot(ret,beta)!=expected:
  raise RuntimeError('存档在操作期间发生变化，请等待云同步结束后重新操作。')

def backup_files(folder,files,reason):
 checked_path(folder)
 if not files:raise ValueError('没有可备份的存档。')
 folder.mkdir(parents=True,exist_ok=False)
 hashes={}
 for (k,n),data in sorted(files.items()):
  if not valid_name(k,n):raise ValueError('存档文件名异常。')
  f=folder/k/n
  f.parent.mkdir(exist_ok=True)
  write_new(f,data)
  hashes[k+'/'+n]=digest(data)
 info=dict(version=3,account=folder.parent.name,reason=reason,hashes=hashes)
 # Publish the manifest only after every file has been checked.
 tmp=folder/'info.tmp'
 write_new(tmp,json.dumps(info,ensure_ascii=False,indent=2).encode('utf8'))
 tmp.rename(folder/'info.json')
 print('已备份并核对',len(files),'个文件',folder)

def write_new(path,data):
 with path.open('xb') as stream:
  stream.write(data)
  stream.flush()
  os.fsync(stream.fileno())
 if path.read_bytes()!=data:raise OSError('文件回读校验失败')

def metadata(folder):
 info=json.loads(checked_path(folder/'info.json').read_text(encoding='utf8'))
 if 'version' in info:
  if info['version']!=3 or info['account']!=folder.parent.name or info['reason'] not in ['手动','合并前','回档前']:
   raise ValueError('备份版本或账号不匹配。')
 else:
  if info.get('target') not in ['SS4_data002Slot.bin','SS4_data003Slot.bin','SS4_data004Slot.bin']:
   raise ValueError('无法识别的旧备份。')
  info['reason']='旧版'
 hashes=info['hashes']
 if not isinstance(hashes,dict) or not hashes:raise ValueError('备份清单为空。')
 for key,value in hashes.items():
  k,sep,n=key.partition('/')
  if not sep or not valid_name(k,n) or not re.fullmatch('[a-f0-9]{64}',value):
   raise ValueError('备份清单异常。')
 return info

def load_files(folder,keys):
 hashes=metadata(folder)['hashes']
 out={}
 for k,n in keys:
  if not valid_name(k,n):raise ValueError('非法文件名。')
  raw=checked_path(folder/k/n).read_bytes()
  if digest(raw)!=hashes[k+'/'+n] or raw[:4]!=b'DSSS':
   raise ValueError('备份损坏或格式异常：'+n)
  out[k,n]=raw
 return out

def stage(path,data):
 checked_path(path)
 path.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(dir=path.parent,suffix='.tmp')
 t=Path(tmp)
 try:
  with os.fdopen(fd,'wb') as file:
   file.write(data)
   file.flush()
   os.fsync(file.fileno())
  if t.read_bytes()!=data:raise OSError('临时文件校验失败。')
  return t
 except BaseException:
  t.unlink(missing_ok=True)
  raise

def replace_files(ret,beta,old,updates,save,reason):
 check_live(ret,beta,old)
 dirs={'Retail':ret,'Beta':beta}
 if any(not valid_name(k,n) for k,n in updates):raise ValueError('目标文件异常。')
 changed={key:value for key,value in updates.items() if old.get(key)!=value}
 if not changed:
  print('当前存档已与备份相同，无需写入。')
  return
 if old:backup_files(save,old,reason)
 else:print('当前账号没有存档，只会补回缺少的文件。')
 expected=old.copy()
 staged={};done=[]
 try:
  for (k,n),data in changed.items():
   staged[k,n]=stage(dirs[k]/n,data)
  for (k,n),t in staged.items():
   check_live(ret,beta,expected)
   target=checked_path(dirs[k]/n)
   os.replace(t,target)
   done.append((k,n))
   expected[k,n]=changed[k,n]
  if snapshot(ret,beta)!=expected:raise OSError('写入后回读不一致。')
 except BaseException as exc:
  failures=[]
  for k,n in reversed(done):
   try:
    closed()
    target=checked_path(dirs[k]/n)
    if target.read_bytes()!=changed[k,n]:raise RuntimeError('外部修改')
    if (k,n) in old:
     tmp=stage(target,old[k,n])
     try:os.replace(tmp,target)
     finally:tmp.unlink(missing_ok=True)
     if target.read_bytes()!=old[k,n]:raise OSError('还原校验失败')
    else:target.unlink()
   except Exception:failures.append(n)
  if failures:raise RuntimeError(f'以下文件未自动还原 {failures}，请关闭游戏并检查备份 {save}') from exc
  raise
 finally:
  for t in staged.values():t.unlink(missing_ok=True)
 print('写入及回读核对成功',', '.join(n for k,n in changed))

def manage(action,home,save,ret,beta,old):
 if action=='3':
  if not old:raise ValueError('未找到可备份的存档。')
  check_live(ret,beta,old)
  backup_files(save,old,'手动')
  check_live(ret,beta,old)
  return
 options=[]
 for p in sorted(checked_path(home).glob('*/info.json'),reverse=True):
  try:
   info=metadata(p.parent)
   names=list(info['hashes'])
   counts='  '.join(f'{v} {sum(n.startswith(k+"/") for n in names)} 个' for k,v in VERSIONS.items())
   options.append((f'{p.parent.name}  {info["reason"]}  {counts}',p.parent))
  except (OSError,ValueError,KeyError,TypeError,AttributeError):
   print('已跳过异常备份',p.parent.name)
 if not options:raise ValueError('该账号没有可用备份。')
 folder=choose('选择回档时间  '+str(home),options)
 info=metadata(folder)
 keys=[tuple(key.split('/')) for key in sorted(info['hashes'])]
 choices=[]
 for k,v in VERSIONS.items():
  version=[pair for pair in keys if pair[0]==k]
  if not version:continue
  if len(version)>1:choices.append((v+' · 该版本备份中的全部文件',version))
  for pair in version:
   label='系统数据' if '00-1' in pair[1] else ('正式版角色集合' if k=='Retail' else '角色文件')
   choices.append((v+' · '+pair[1]+'  '+label,[pair]))
 selected=choose('选择回档范围，其他文件不变',choices)
 updates=load_files(folder,selected)
 for key,data in updates.items():
  print(VERSIONS[key[0]],key[1],('补回' if key not in old else '相同' if old[key]==data else '覆盖'))
 if all(old.get(k)==v for k,v in updates.items()):
  print('当前存档与所选备份相同。');return
 print('将先备份当前文件。回档会撤销对应文件自备份以来的进度。')
 if selected[0][0]=='Retail':print('注意：正式版一个角色集合文件可能包含多个角色。')
 if input('输入 RESTORE 确认回档，回车取消 > ').strip()=='RESTORE':
  replace_files(ret,beta,old,updates,save,'回档前')
 else:print('已取消，未写入存档。')

def slot(p,i,count):
 if u(p,i)!=count or u(p,i+4)!=0xd32f821c:raise ValueError('角色版本不兼容，已停止。')
 end,d=obj(p,i)
 if not u(p,d[h('Active')][0]+12):return end,None,d
 s,e,t=sub(p,d,'_BasicData')[h('CharName')]
 return end,p[s+12:s+12+2*u(p,s+8)].decode('utf-16le').rstrip('\0'),d
CLOUD='https://store.steampowered.com/account/remotestorageapp/?appid=2246340'
def source_file(text):
 p=checked_path(Path(text.strip().strip('"')).absolute())
 if p.is_dir():
  matches=[]
  for folder in (p,p/'win64_save',p/'remote/win64_save',p/'Retail'):
   checked_path(folder)
   for f in folder.glob('*.bin'):
    if re.search(r'data001Slot(?: \(\d+\))?\.bin$',f.name,re.I) and 'ss4_' not in f.name.lower():
     matches.append(f)
  if len(matches)!=1:
   raise ValueError('找到多份正式版存档，请直接拖入指定文件。' if matches else '该目录未找到 data001Slot.bin，请拖入正式版角色文件。')
  p=checked_path(matches[0])
 if not p.is_file() or p.suffix.lower()!='.bin' or 'ss4_' in p.name.lower():
  raise ValueError('请拖入正式版 data001Slot.bin，不能使用 Beta 存档、网页或压缩包。')
 return p

def external_bytes(p):
 with p.open('rb') as f:
  data=f.read(32*1024*1024+1)
 if not 28<=len(data)<=32*1024*1024 or data[:4]!=b'DSSS' or not 0<int.from_bytes(data[-12:-4],'little')<=len(data):
  raise ValueError('文件不完整或格式不符，请重新下载正式版 data001Slot.bin。')
 return data

def ask_source():
 print('无需安装正式版。请使用与 Beta 同一账号的正式版 data001Slot.bin。')
 print('只有云存档？输入 C 打开 Steam 官方页面，登录后下载 win64_save 下的 data001Slot.bin，再拖入这里。')
 print(CLOUD)
 while True:
  value=input('拖入文件或所在文件夹，按回车确认；C 打开网页，直接回车取消 > ').strip()
  if not value:return None
  if value.upper()=='C':
   try:os.startfile(CLOUD)
   except OSError:print('请手动在浏览器打开上方网址。')
   continue
  try:
   path=source_file(value)
   return path,external_bytes(path)
  except (ValueError,OSError) as exc:print(exc)

def run(user,action,backups):
 sid=int(user.name)+76561197960265728
 ret=user/'2246340/remote/win64_save';beta=user/'3065170/remote/win64_save'
 if action in ('1','4'):print('正在读取本地存档，请稍候。看到输入提示后再操作，无需重复按回车。',flush=True)
 old=snapshot(ret,beta)
 home=backups/user.name
 save=home/datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
 if action in ('2','3'):
  return manage(action,home,save,ret,beta,old)
 source=old.get(('Retail','data001Slot.bin'))
 external=None
 if action=='4' or source is None:
  selected=ask_source()
  if not selected:return
  external,source=selected
  print('只读来源',external)
 print('正在读取正式版角色，可能需要几秒钟。请等待角色列表出现，不要重复按回车。',flush=True)
 try:
  a=sc.unpack_save(source,sid)
  if u(a,28)!=3 or u(a,12)!=h('_Data'):raise ValueError()
 except Exception as exc:
  raise ValueError('无法读取正式版角色。请核对 Steam 账号、文件版本及完整性，使用 data001Slot.bin。') from exc
 i=36;choices=[]
 for j in range(3):
  i,n,d=slot(a,i,118)
  if n:choices.append((f'正式版 {j+1} 号角色  {n}',d))
 x=choose('选择来源',choices,character=True)
 choices=[]
 slots=[f'SS4_data00{j}Slot.bin' for j in (2,3,4) if ('Beta',f'SS4_data00{j}Slot.bin') in old]
 for index,filename in enumerate(slots,1):
  print(f'正在读取 Beta 角色存档（{index}/{len(slots)}），请稍候，无需按回车。',flush=True)
  p=sc.unpack_save(old['Beta',filename],sid)
  if u(p,4)!=211:raise ValueError('不兼容的 Beta 存档')
  if not u(p,24):continue
  end,n,d=slot(p,4,211)
  if n:choices.append((f'{filename}  {n}',(filename,p,end,d)))
 n,b,end,y=choose('选择接收装备和道具的 Beta 角色',choices,character=True)
 choice=input('回车保留 Beta 穿戴，输入 WEAR 同步正式版当前穿戴（含空位，保留增幅装备） > ').strip().upper()
 if choice not in ('','WEAR'):
  print('未选择有效模式，已取消。')
  return
 print('正在合并副本并回读验证，请等待预览结果，不要按回车。',flush=True)
 raw,stats,rec,sk,missing=merge(a,x,b,y,sid,end,wear=choice=='WEAR')
 print('将补齐装备强化任务完成标记：'+'、'.join(missing) if missing else '装备强化任务完成标记 002170、010115 均已开启。')
 if sk['repaired_glaives']:print(f"已自动修复 {sk['repaired_glaives']} 把现有 Beta 操虫棍的异常猎虫索引。")
 print('新增装备',len(rec),'件，跳过相同装备',sk['duplicate'],'件，无法匹配',sk['gear'],'件')
 for k,title in [('_BoxItem','道具'),('_AccessoryBox','装饰品')]:
  print(title,'新增',stats[k][2],'种，数量提高',stats[k][3],'种，跳过',sk[k],'种')
  if sk[k+'_repeat']:print('正式版',title,'重复记录',sk[k+'_repeat'],'条，同编号按最高数量合并，不累加。')
 if sk['full']:print('可用槽位不足，跳过',sk['full'],'条记录。')
 if raw is None:print('无需更新。');return
 print('联机提示：有玩家反馈移植后出现“未到开放时间”，完全退出并重启游戏后可以进入。原因尚未确认。若仍无法进入或加入任务后掉线，建议先备份当前进度，再用选项 2 恢复合并前的 Beta 角色存档。')
 print('写入目标',beta/n,'\n重复物品取较高数量。Beta 游戏内兼容性未验证。')
 if input('输入 APPLY 写入，直接回车取消 > ').strip()=='APPLY':
  if external and external_bytes(checked_path(external))!=source:raise RuntimeError('来源存档已变化，请重新预览。')
  replace_files(ret,beta,old,{('Beta',n):raw},save,'合并前')
 else:print('已取消，存档未改动。')
def main():
 print('荒野  ·  Steam 正式版 → Ascendance Beta  |  实验版 0.5.1')
 print('请先退出游戏并等待 Steam 云同步完成。')
 closed()
 print('1 自动查找并预览合并    2 回档    3 立即备份')
 action=input('4 导入本地或 Steam 云存档文件（无需安装正式版）    回车退出 > ').strip()
 if action not in ('1','2','3','4'):return
 try:steam=Path(winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam'),'SteamPath')[0])
 except OSError:steam=Path(r'C:\Program Files (x86)\Steam')
 if not (steam/'userdata').is_dir():steam=Path(input('请输入 Steam 安装目录 > ').strip().strip('"'))
 backups=Path(os.environ['LOCALAPPDATA'])/'WildsBetaTransfer'/'Backups'
 users=[]
 for user in sorted((steam/'userdata').glob('*')):
  if not user.is_dir() or not user.name.isascii() or not user.name.isdigit():continue
  ret=user/'2246340/remote/win64_save'
  beta=user/'3065170/remote/win64_save'
  if action in ('1','4') and not any((beta/f'SS4_data00{j}Slot.bin').is_file() for j in (2,3,4)):continue
  if action=='2' and not any((backups/user.name).glob('*/info.json')):continue
  if action=='3' and not (ret.is_dir() or beta.is_dir()):continue
  users.append((user.name,user))
 if not users:raise ValueError('没有找到可回档的账号，请检查备份目录。' if action=='2' else '未找到所需 Steam 存档，请先创建角色并保存。')
 user=choose('选择 Steam 本机用户',users)
 run(user,action,backups)
if __name__=='__main__':
 try:main()
 except (KeyboardInterrupt,EOFError):print('已取消')
 except Exception as e:print('操作未完成。请检查版本、存档和权限。',type(e).__name__,str(e)[:160]);sys.exit(1)
