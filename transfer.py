# Wilds Beta Transfer - GNU GPL-3.0 (see LICENSE)
from pathlib import Path
import re,json,struct,os,sys,subprocess,hashlib,datetime,tempfile,winreg
from collections import Counter, defaultdict, deque
from functools import lru_cache
base=Path(__file__).resolve().parent
if str(base) not in sys.path:sys.path.insert(0,str(base))
import save_codec as sc
import appearance_map as am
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

def realign_rsz(buf,start,end,str_replacements):
 out=bytearray(buf[:start])
 def pad(align):
  r=(-len(out))&(align-1)
  if r:out.extend(b'\x00'*r)
 def emit_obj(i):
  n=u(buf,i)
  out.extend(buf[i:i+8]);i+=8
  for _ in range(n):
   fs=i
   _,t=struct.unpack_from('<2I',buf,i)
   out.extend(buf[i:i+8]);i+=8
   i=emit_val(i,t,fs)
   pad(4);i=(i+3)&-4
  return i
 def emit_val(i,t,fs=None):
  if t==17:return emit_obj(i)
  if t==4294967295:
   et,es,cnt,_=struct.unpack_from('<4I',buf,i)
   out.extend(buf[i:i+16]);i+=16
   if et in (17,15):
    if cnt>0 and i+4<=end and u(buf,i)==0xffeeffee:
     hdr=4+4*cnt
     out.extend(buf[i:i+hdr]);i+=hdr
    for _ in range(cnt):
     i=emit_val(i,et,None)
     pad(4);i=(i+3)&-4
   else:
    if es in (8,16):
     i=(i+es-1)&-es
     pad(es)
    nbytes=es*cnt
    out.extend(buf[i:i+nbytes]);i+=nbytes
  elif t==15:
   cc=u(buf,i);old_end=i+4+2*cc
   if fs in str_replacements:
    txt=str_replacements[fs]
    out.extend(struct.pack('<I',len(txt)))
    out.extend(txt.encode('utf-16le'))
   else:
    out.extend(buf[i:old_end])
   i=old_end
  else:
   size=u(buf,i)
   out.extend(buf[i:i+4]);i+=4
   if size in (8,16):
    i=(i+size-1)&-size
    pad(size)
   out.extend(buf[i:i+size]);i+=size
  return i
 pos=emit_obj(start)
 assert pos==end,(pos,end)
 new_eb=len(out)
 out.extend(buf[end:])
 return bytes(out),new_eb

RETAIL_OUTER_ARMOR_STRIDE=am.RETAIL_SERIES_MAX*am.PARTS
BETA_OUTER_ARMOR_STRIDE=am.BETA_SERIES_MAX*am.PARTS
OUTER_WEAPON_FIELDS=('_LongSword','_ShortSword','_TwinSword','_Tachi','_Hammer','_Whistle','_Lance','_GunLance','_SlashAxe','_ChargeAxe','_Rod','_Bow','_HeavyBowgun','_LightBowgun')
# Beta armorseriesdata.user.3 `_IsOneSet == 1` (series 207 = Demon Prayer Beads α).
ONE_SET_ARMOR_SERIES=frozenset({207})
# Beta armorseriesdata_mr.user.3 MR series indices (`Enums_Internal.hpp` AppID 3065170).
BETA_MR_ARMOR_SERIES=frozenset({383,384,385,386,387})
# Beta outerarmordata.user.3 layered-only / paid DLC armor (series, part) pairs with ch03 models in Beta PAK:
# 137 花妖猩α, 138 公会王牌α, 155 公会骑士, 156 龙人族之耳, 157 兵之甲冑, 158 剑豪独眼罩,
# 159 鬼角假发, 172 贵族, 174 萌芽头冠, 176 霹雳舞猫, 178 毛茸茸兽耳, 180 毛茸茸兽尾, 182 宇宙机装
OUTER_ARMOR_EXTRA=frozenset({
 (137,0),
 (138,1),(138,2),(138,3),(138,4),
 (155,0),(155,1),(155,2),(155,3),(155,4),
 (156,0),
 (157,0),(157,1),(157,2),(157,3),(157,4),
 (158,0),
 (159,0),
 (172,0),(172,1),(172,2),(172,3),(172,4),
 (174,0),
 (176,0),(176,1),(176,2),(176,4),
 (178,0),
 (180,3),
 (182,0),(182,1),(182,2),(182,3),(182,4),
})

def valid_outer_armor(series,part,valid_gear=gear):
 return (0,series,part) in valid_gear or (1,series,part) in valid_gear or (series,part) in OUTER_ARMOR_EXTRA

def mandrake_decode(buf,off):
 v,m=struct.unpack_from('<2q',buf,off)
 return v//m if m>0 and v>=0 and v%m==0 else None

def remap_outer_armor_bit(bit,valid_gear):
 if bit<0:return None
 gender,series,part=am.split(bit,am.RETAIL_SERIES_MAX)
 if gender not in (0,1) or not (0<=series<am.BETA_SERIES_MAX):return None
 if valid_outer_armor(series,part,valid_gear):
  return am.join(gender,series,part,am.BETA_SERIES_MAX)
 return None

def read_rsz_str(buf,field_tuple):
 s=field_tuple[0];cc=u(buf,s+8)
 return buf[s+12:s+12+2*cc].decode('utf-16le')

def iter_obj_array(buf,parent,key):
 s,e,t=parent[key]
 assert t==4294967295 and u(buf,s+8)==17
 pos=s+24
 for idx in range(u(buf,s+16)):
  pe,d=obj(buf,pos)
  yield idx,pos,pe,d
  pos=pe
 assert pos==e

def field_payload(buf,s,t):
 if t==4294967295:
  et,es,cnt,_=struct.unpack_from('<4I',buf,s+8)
  off=s+24
  if es in (8,16) and et not in (17,15):off=(off+es-1)&-es
  return off,es*cnt
 size=u(buf,s+8)
 if t==15:size*=2
 off=(s+12+size-1)&-size if t!=15 and size in (8,16) else s+12
 return off,size

def same_rsz_field(b1,f1,b2,f2):
 s1,e1,t=f1;s2,e2,t2=f2
 if t!=t2:return False
 if (s1&15)==(s2&15) and e1-s1==e2-s2:
  return b1[s1:e1]==b2[s2:e2]
 if t==17:
  d1=obj(b1,s1+8)[1];d2=obj(b2,s2+8)[1]
  if b1[s1:s1+16]!=b2[s2:s2+16] or list(d1)!=list(d2):return False
  return all(same_rsz_field(b1,d1[k],b2,d2[k]) for k in d1)
 if t==4294967295:
  if b1[s1:s1+24]!=b2[s2:s2+24]:return False
  et,_,cnt,_=struct.unpack_from('<4I',b1,s1+8)
  if et==17:
   p1=s1+24;p2=s2+24
   if cnt>0 and u(b1,p1)==0xffeeffee:
    hdr=4+4*cnt
    if b1[p1:p1+hdr]!=b2[p2:p2+hdr]:return False
    p1+=hdr;p2+=hdr
   for _ in range(cnt):
    pe1,d1=obj(b1,p1);pe2,d2=obj(b2,p2)
    if b1[p1:p1+8]!=b2[p2:p2+8] or list(d1)!=list(d2):return False
    if not all(same_rsz_field(b1,d1[k],b2,d2[k]) for k in d1):return False
    p1,p2=pe1,pe2
   return p1==e1 and p2==e2
  if et==15:
   p1=s1+24;p2=s2+24
   if cnt>0 and u(b1,p1)==0xffeeffee:
    hdr=4+4*cnt
    if b1[p1:p1+hdr]!=b2[p2:p2+hdr]:return False
    p1+=hdr;p2+=hdr
   for _ in range(cnt):
    c1=u(b1,p1);c2=u(b2,p2)
    if c1!=c2 or b1[p1+4:p1+4+2*c1]!=b2[p2+4:p2+4+2*c2]:return False
    p1=(p1+4+2*c1+3)&-4;p2=(p2+4+2*c2+3)&-4
   return True
 off1,n1=field_payload(b1,s1,t);off2,n2=field_payload(b2,s2,t)
 return b1[s1:s1+12]==b2[s2:s2+12] and n1==n2 and b1[off1:off1+n1]==b2[off2:off2+n2]

def copy_struct_preserve_ver(src_buf,src_dict,dst_buf,dst_dict,put,skip_keys=()):
 for k,(ds,de,dt) in dst_dict.items():
  if k in skip_keys or k not in src_dict or dt in (9,15):continue
  ss,se,st=src_dict[k]
  if st!=dt:continue
  if dt==17:
   copy_struct_preserve_ver(src_buf,obj(src_buf,ss+8)[1],dst_buf,obj(dst_buf,ds+8)[1],put)
  elif dt==4294967295:
   et,es,cnt,_=struct.unpack_from('<4I',dst_buf,ds+8)
   if src_buf[ss+8:ss+24]!=dst_buf[ds+8:ds+24]:continue
   if et==17:
    sp=ss+24;dp=ds+24
    for _ in range(cnt):
     spe,sd=obj(src_buf,sp);dpe,dd=obj(dst_buf,dp)
     copy_struct_preserve_ver(src_buf,sd,dst_buf,dd,put)
     sp,dp=spe,dpe
   elif et!=15:
    soff,sn=field_payload(src_buf,ss,st);doff,dn=field_payload(dst_buf,ds,dt)
    assert sn==dn
    if src_buf[soff:soff+sn]!=dst_buf[doff:doff+dn]:put(doff,src_buf[soff:soff+sn])
  else:
   soff,sn=field_payload(src_buf,ss,st);doff,dn=field_payload(dst_buf,ds,dt)
   if sn==dn and src_buf[soff:soff+sn]!=dst_buf[doff:doff+dn]:
    put(doff,src_buf[soff:soff+sn])

def read_bitset(buf,parent,key):
 sf=sub(buf,parent,key) if isinstance(key,str) else obj(buf,parent[key][0]+8)[1]
 arr_s=sf[0x861ab707][0]
 cnt=u(buf,arr_s+16)
 max_elem=u(buf,sf[0xb8190ec9][0]+12)
 return arr_s+24,cnt*4,max_elem

def or_bitset(src_buf,src_off,src_max,dst_q,dst_off,dst_max,put):
 limit=min(src_max,dst_max)
 added=0
 for bit in range(limit):
  if (src_buf[src_off+bit//8]>>(bit%8))&1:
   idx=dst_off+bit//8;mask=1<<(bit%8)
   if not dst_q[idx]&mask:
    put(idx,bytes([dst_q[idx]|mask]))
    added+=1
 return added

def sanitize_outer_armor_5parts(buf,struct_dict,valid_gear,one_set_series=ONE_SET_ARMOR_SERIES):
 arr=struct_dict[0xe4e90083]
 raw=[]
 for part,_,_,el in iter_obj_array(buf,{0xe4e90083:arr},0xe4e90083):
  ser=struct.unpack_from('<i',buf,el[0xa56fd06b][0]+12)[0]
  gen=struct.unpack_from('<i',buf,el[0x99affde8][0]+12)[0]
  raw.append((ser,gen))
 if len(raw)!=5:raise ValueError('外观防具部位数异常，已停止迁移。')
 out=[];cleared=set();has_one_set=False
 for part,(ser,gen) in enumerate(raw):
  if ser in one_set_series and gen!=-1:has_one_set=True
  if gen==-1 or ser==0:
   out.append((0,-1))
  elif gen in (0,1) and valid_outer_armor(ser,part,valid_gear):
   out.append((ser,gen))
  else:
   out.append((0,-1));cleared.add(part)
 if has_one_set:
  s0,g0=out[0]
  if not (s0 in one_set_series and g0 in (0,1) and all(p==(s0,g0) for p in out)):
   out=[(0,-1)]*len(out)
   cleared=set(range(len(out)))
 return out,cleared

def sanitize_outer_weapons_14(buf,field_tuple,valid_gear):
 s,_,t=field_tuple
 assert t==4294967295 and struct.unpack_from('<3I',buf,s+8)==(5,2,14)
 vals=struct.unpack_from('<14h',buf,s+24)
 out=[];cleared=0
 for wtype,wid in enumerate(vals):
  if wid==-1 or (13,wtype,wid) in valid_gear:out.append(wid)
  else:out.append(-1);cleared+=1
 return tuple(out),cleared

def sanitize_appearance_equip_index(idxs,valid_gear):
 out=list(idxs)
 for wt_pos,wid_pos in ((0,1),(2,3)):
  wid=out[wid_pos];wt=out[wt_pos]
  if wid!=-1 and not (0<=wt<14 and (13,wt,wid) in valid_gear):
   out[wid_pos]=-1
 return tuple(out)

def clear_pigment_apply_bits(dst_q,pigment_dict,cleared_parts,put):
 if not cleared_parts:return
 for fn in ('_IsApplyA','_IsApplyB'):
  kh=h(fn)
  if kh not in pigment_dict:continue
  off,ln,mx=read_bitset(dst_q,pigment_dict,kh)
  limit=min(mx,ln*8)
  for part in cleared_parts:
   if 0<=part<limit:
    idx=off+part//8;mask=1<<(part%8)
    if dst_q[idx]&mask:put(idx,bytes([dst_q[idx]&~mask]))

def clear_charm_equipped(buf,parent_d,put):
 kh=h('_CharmEquipped')
 if kh not in parent_d:return False
 ce=obj(buf,parent_d[kh][0]+8)[1]
 changed=False
 for fn in ('MainCharm','SubCharm'):
  fh=h(fn)
  if fh in ce:
   off=ce[fh][0]+12
   if struct.unpack_from('<i',buf,off)[0]!=-1:
    put(off,struct.pack('<i',-1))
    changed=True
 return changed

def apply_outer_armor_5parts(dst_buf,dst_dict,parts,put):
 arr=dst_dict[0xe4e90083]
 for part,_,_,el in iter_obj_array(dst_buf,{0xe4e90083:arr},0xe4e90083):
  ser,gen=parts[part]
  put(el[0xa56fd06b][0]+12,struct.pack('<i',ser))
  put(el[0x99affde8][0]+12,struct.pack('<i',gen))

def clean_pouch_tuples(buf,arr_field,valid_items):
 out=[]
 for _,_,_,el in iter_obj_array(buf,{0:arr_field},0):
  iid=u(buf,el[0xddf90b11][0]+12)
  num=u(buf,el[0x620075e0][0]+12)
  if iid==0 or num==0 or iid not in valid_items:out.append((0,0))
  else:out.append((iid,num))
 return out

def write_pouch_tuples(dst_buf,arr_field,tuples,put):
 for idx,_,_,el in iter_obj_array(dst_buf,{0:arr_field},0):
  iid,num=tuples[idx]
  put(el[0xddf90b11][0]+12,struct.pack('<I',iid))
  put(el[0x620075e0][0]+12,struct.pack('<I',num))

def merge(a,x,b,y,sid,eb,wear=False,sync_all=False):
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
 str_replacements={}
 touched_top=set()
 touched_equip={h('_EquipBox'),h('_AccessoryBox')}
 touched_item={h('_BoxItem'),h('_ItemFoundFlag')}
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

 if h('_BasicData') in x and h('_BasicData') in y:
  bdr=sub(a,x,'_BasicData');bdb=sub(b,y,'_BasicData')
  for kh,label in ((0xc72b4068,'zenny'),(h('Point'),'point')):
   if kh in bdr and kh in bdb:
    off_r=(bdr[kh][0]+12+15)&-16;off_b=(bdb[kh][0]+12+15)&-16
    rv=mandrake_decode(a,off_r);bv=mandrake_decode(b,off_b)
    if rv is not None and bv is not None and rv>bv:
     bet_m=struct.unpack_from('<2q',b,off_b)[1]
     put(off_b,struct.pack('<2q',rv*bet_m,bet_m))
     skips[label+'_from']=bv;skips[label+'_to']=rv
     touched_top.add(h('_BasicData'))

 eq_r=sub(a,x,'_Equip');eq_b=sub(b,y,'_Equip')
 if h('_ArtianPartsBox') in eq_r and h('_ArtianPartsBox') in eq_b:
  art_keys=(h('Type_FixedId'),h('Performance_FixedId'),h('Rare_FixedId'),h('Bonus_FixedId'))
  def art_key(buf,el):return tuple(u(buf,el[k][0]+12) for k in art_keys)
  art_stock={};art_free=[]
  for idx,_,_,el in iter_obj_array(b,eq_b,h('_ArtianPartsBox')):
   num=u(b,el[h('Num')][0]+12)
   if num>0:art_stock[art_key(b,el)]=(idx,num,el)
   else:art_free.append((idx,el))
  art_iter=iter(art_free)
  for _,_,_,el in iter_obj_array(a,eq_r,h('_ArtianPartsBox')):
   num=u(a,el[h('Num')][0]+12)
   if num==0:continue
   ak=art_key(a,el)
   if ak in art_stock:
    _,old_num,bel=art_stock[ak]
    if num>old_num:
     put(bel[h('Num')][0]+12,struct.pack('<I',num))
     art_stock[ak]=(_,num,bel)
     skips['artian_inc']+=1
     touched_equip.add(h('_ArtianPartsBox'))
   else:
    slot_free=next(art_iter,None)
    if slot_free is None:skips['full']+=1;continue
    dst_idx,bel=slot_free
    copy_struct_preserve_ver(a,el,b,bel,put)
    art_stock[ak]=(dst_idx,num,bel)
    skips['artian_new']+=1
    touched_equip.add(h('_ArtianPartsBox'))

 if h('_ArtianCreateCount') in eq_r and h('_ArtianCreateCount') in eq_b:
  sr,er,tr_t=eq_r[h('_ArtianCreateCount')];sb_,eb_,tb_t=eq_b[h('_ArtianCreateCount')]
  if tr_t==tb_t==4294967295 and er-sr==eb_-sb_ and a[sr+8:sr+24]==b[sb_+8:sb_+24]:
   cnt=u(b,sb_+16);changed_ac=False
   for idx in range(cnt):
    rv=u(a,sr+24+idx*4);bv=u(b,sb_+24+idx*4)
    if rv>bv:put(sb_+24+idx*4,struct.pack('<I',rv));changed_ac=True
   if changed_ac:touched_equip.add(h('_ArtianCreateCount'))

 if h('_OuterArmorFlags') in eq_b:
  boa_off,boa_len,boa_max=read_bitset(b,eq_b,'_OuterArmorFlags')
  blimit=min(boa_max,boa_len*8)
  oa_cleaned=0
  for bbit in sorted(am.bits_of(b[boa_off:boa_off+boa_len],boa_max)):
   g,s,_p=am.split(bbit,am.BETA_SERIES_MAX)
   if g not in (0,1) or (s>=am.RETAIL_SERIES_MAX and s not in BETA_MR_ARMOR_SERIES):
    idx=boa_off+bbit//8;mask=1<<(bbit%8)
    put(idx,bytes([q[idx]&~mask]))
    oa_cleaned+=1
  if oa_cleaned:
   skips['outer_armor_cleaned']=oa_cleaned
   touched_equip.add(h('_OuterArmorFlags'))
  if h('_OuterArmorFlags') in eq_r:
   roa_off,roa_len,roa_max=read_bitset(a,eq_r,'_OuterArmorFlags')
   rbits=am.bits_of(a[roa_off:roa_off+roa_len],roa_max)
   mapped=am.remap_bits(rbits,am.RETAIL_SERIES_MAX,am.BETA_SERIES_MAX,blimit,valid=lambda _g,s,p:valid_outer_armor(s,p,gear))
   oa_added=0
   for bbit in sorted(mapped):
    idx=boa_off+bbit//8;mask=1<<(bbit%8)
    if not q[idx]&mask:
     put(idx,bytes([q[idx]|mask]))
     oa_added+=1
   if oa_added:
    skips['outer_armor_bits']=oa_added
    touched_equip.add(h('_OuterArmorFlags'))

 if h('_OuterWeaponFlagParam') in eq_b:
  bwp=sub(b,eq_b,'_OuterWeaponFlagParam')
  rwp=sub(a,eq_r,'_OuterWeaponFlagParam') if h('_OuterWeaponFlagParam') in eq_r else {}
  ow_added=0;ow_cleaned=0
  for wtype,wfn in enumerate(OUTER_WEAPON_FIELDS):
   wk=h(wfn)
   if wk in bwp and bwp[wk][2]==17:
    boff,blen,bmax=read_bitset(b,bwp,wk)
    blimit=min(bmax,blen*8)
    for bit in sorted(am.bits_of(b[boff:boff+blen],bmax)):
     if not (0<=bit<blimit and (13,wtype,bit) in gear):
      idx=boff+bit//8;mask=1<<(bit%8)
      put(idx,bytes([q[idx]&~mask]))
      ow_cleaned+=1
    if wk in rwp and rwp[wk][2]==17:
     roff,rlen,rmax=read_bitset(a,rwp,wk)
     for bit in sorted(am.bits_of(a[roff:roff+rlen],rmax)):
      if not (0<=bit<blimit and (13,wtype,bit) in gear):
       skips['outer_weapon_skip']+=1;continue
      idx=boff+bit//8;mask=1<<(bit%8)
      if not q[idx]&mask:
       put(idx,bytes([q[idx]|mask]))
       ow_added+=1
  if ow_cleaned:skips['outer_weapon_cleaned']=ow_cleaned
  if ow_added:skips['outer_weapon_bits']=ow_added
  if ow_cleaned or ow_added:touched_equip.add(h('_OuterWeaponFlagParam'))

 if clear_charm_equipped(q,eq_b,put):
  skips['charm_cleaned']+=1
  touched_equip.add(h('_CharmEquipped'))
 if h('_AppearanceMySet') in eq_b:
  for _,_,_,el in iter_obj_array(b,eq_b,h('_AppearanceMySet')):
   if clear_charm_equipped(q,el,put):
    skips['charm_cleaned']+=1
    touched_equip.add(h('_AppearanceMySet'))

 if h('_EquipMySet') in eq_r and h('_EquipMySet') in eq_b:
  em_keys=set();em_free=[];gauntlet_tpl=None
  for idx,_,_,el in iter_obj_array(b,eq_b,h('_EquipMySet')):
   mp=obj(b,el[h('_MysetParam')][0]+8)[1]
   is_empty=struct.unpack_from('<H',b,mp[h('IsEmpty')][0]+12)[0]
   ei=obj(b,mp[h('_EquipIndex')][0]+8)[1]
   idxs=struct.unpack_from('<15i',b,ei[h('Index')][0]+24)
   if is_empty==0:
    em_keys.add((read_rsz_str(b,mp[h('MysetName')]),idxs[:8]))
    if gauntlet_tpl is None and idxs[10]==4999:
     works=list(iter_obj_array(b,el,h('_MysetEquipWork')))
     if not struct.unpack_from('<H',b,works[10][3][h('IsNone')][0]+12)[0]:
      gauntlet_tpl=works[10][3]
   else:
    em_free.append(el)
  em_iter=iter(em_free)
  scalar_work=('FreeVal0','FreeVal1','Category','IsNone','GenderType','InsectId','InsectEquipId')
  for _,_,_,el in iter_obj_array(a,eq_r,h('_EquipMySet')):
   mp=obj(a,el[h('_MysetParam')][0]+8)[1]
   if struct.unpack_from('<H',a,mp[h('IsEmpty')][0]+12)[0]!=0:continue
   ei=obj(a,mp[h('_EquipIndex')][0]+8)[1]
   src_idxs=struct.unpack_from('<15i',a,ei[h('Index')][0]+24)
   remapped=[];bad=False
   for p_idx in range(8):
    si=src_idxs[p_idx]
    if si==-1:remapped.append(-1);continue
    if si not in destinations or not 0<=destinations[si]<4999:bad=True;break
    remapped.append(destinations[si])
   rworks=list(iter_obj_array(a,el,h('_MysetEquipWork')))
   fixed_insects={}
   if not bad:
    for p_idx in range(8):
     _,_,_,rw=rworks[p_idx]
     ac_s,ac_e,ac_t=rw[h('EquipmentAccessoryIdArray')]
     ac_cnt=u(a,ac_s+16)
     acs=struct.unpack_from(f'<{ac_cnt}h',a,ac_s+24)
     if any(dec!=-1 and dec not in access for dec in acs):bad=True;break
     if p_idx in (0,7) and not struct.unpack_from('<H',a,rw[h('IsNone')][0]+12)[0]:
      if a[rw[h('Category')][0]+12]==1 and u(a,rw[h('FreeVal0')][0]+12)==10:
       ieq=struct.unpack_from('<h',a,rw[h('InsectEquipId')][0]+12)[0]
       new_ieq=remap_kinsect(ieq,ra,destinations,default_kinsect)
       if new_ieq is None:bad=True;break
       fixed_insects[p_idx]=new_ieq
   if bad:skips['equip_myset_skip']+=1;continue
   name=read_rsz_str(a,mp[h('MysetName')])
   sig_key=(name,tuple(remapped))
   if sig_key in em_keys:continue
   bel=next(em_iter,None)
   if bel is None:skips['full']+=1;break
   bmp=obj(b,bel[h('_MysetParam')][0]+8)[1]
   bei=obj(b,bmp[h('_EquipIndex')][0]+8)[1]
   full_idxs=tuple(remapped)+(-1,-1,4999 if gauntlet_tpl else -1,-1,-1,-1,-1)
   put(bei[h('Index')][0]+24,struct.pack('<15i',*full_idxs))
   put(bmp[h('IsEmpty')][0]+12,b'\x00\x00')
   if name!=read_rsz_str(b,bmp[h('MysetName')]):
    str_replacements[bmp[h('MysetName')][0]]=name
   bworks=list(iter_obj_array(b,bel,h('_MysetEquipWork')))
   for p_idx in range(8):
    _,_,_,rw=rworks[p_idx];_,_,_,bw=bworks[p_idx]
    for fn in scalar_work:
     if fn=='InsectEquipId' and p_idx in fixed_insects:
      put(bw[h(fn)][0]+12,struct.pack('<h',fixed_insects[p_idx]))
     else:
      soff,sn=field_payload(a,rw[h(fn)][0],rw[h(fn)][2]);doff,dn=field_payload(b,bw[h(fn)][0],bw[h(fn)][2])
      assert sn==dn
      put(doff,a[soff:soff+sn])
    for afn in ('EquipmentAccessoryIdArray','BowgunCustomizeId'):
     soff,sn=field_payload(a,rw[h(afn)][0],rw[h(afn)][2]);doff,dn=field_payload(b,bw[h(afn)][0],bw[h(afn)][2])
     put(doff,a[soff:soff+min(sn,dn)])
   if gauntlet_tpl:
    copy_struct_preserve_ver(b,gauntlet_tpl,b,bworks[10][3],put)
   copy_struct_preserve_ver(a,obj(a,el[h('_ArmorPigment')][0]+8)[1],b,obj(b,bel[h('_ArmorPigment')][0]+8)[1],put)
   em_keys.add(sig_key)
   skips['equip_myset']+=1
   touched_equip.add(h('_EquipMySet'))

 def struct_sig(buf,d,allowed_keys=None):
  out=[]
  for k,(s,e,t) in d.items():
   if (allowed_keys is not None and k not in allowed_keys) or t in (9,15):continue
   if t==17:out.append((k,struct_sig(buf,obj(buf,s+8)[1])))
   elif t==4294967295:
    et,es,cnt,_=struct.unpack_from('<4I',buf,s+8)
    if et==17:
     elems=[];p=s+24
     for _ in range(cnt):pe,ed=obj(buf,p);elems.append(struct_sig(buf,ed));p=pe
     out.append((k,tuple(elems)))
    elif et!=15:
     off,n=field_payload(buf,s,t);out.append((k,bytes(buf[off:off+n])))
   else:
    off,n=field_payload(buf,s,t);out.append((k,bytes(buf[off:off+n])))
  return tuple(out)

 if h('_AppearanceMySet') in eq_r and h('_AppearanceMySet') in eq_b:
  # Preserve Beta _CharmEquipped (Beta charm.user.3 has 0 entries) and *_MR weapon flags.
  app_shared=(0xfb56d596,h('_ArmorPigment'),h('_EquipVisible'),0x6724876a,0x922bf6b3,0x42f2cfe1,0xe28ddbf5,0x159260c8)
  app_other=tuple(k for k in app_shared if k not in (0xfb56d596,h('_ArmorPigment'),h('_EquipVisible')))
  def app_pigment_sig(buf,pig_d,cleared):
   ca_s=pig_d[h('ColorA')][0];cb_s=pig_d[h('ColorB')][0]
   _,ca_n=field_payload(buf,ca_s,4294967295);_,cb_n=field_payload(buf,cb_s,4294967295)
   ap_bits=[]
   for fn in ('_IsApplyA','_IsApplyB'):
    off,ln,mx=read_bitset(buf,pig_d,fn)
    ap_bits.append(tuple(i for i in sorted(am.bits_of(buf[off:off+ln],mx)) if i not in cleared))
   return (bytes(buf[ca_s+24:ca_s+24+ca_n]),bytes(buf[cb_s+24:cb_s+24+cb_n]),tuple(ap_bits))
  def app_sig(buf,el):
   mp=obj(buf,el[h('_MysetParam')][0]+8)[1]
   outer=obj(buf,el[0xfb56d596][0]+8)[1]
   ei=obj(buf,mp[h('_EquipIndex')][0]+8)[1]
   raw_had_armor=any(struct.unpack_from('<i',buf,pel[0x99affde8][0]+12)[0]!=-1 and struct.unpack_from('<i',buf,pel[0xa56fd06b][0]+12)[0]!=0 for _,_,_,pel in iter_obj_array(buf,outer,0xe4e90083))
   san_parts,cleared=sanitize_outer_armor_5parts(buf,outer,gear)
   all_armor_cleared=raw_had_armor and bool(cleared) and all(p==(0,-1) for p in san_parts)
   raw_eidx=struct.unpack_from('<15i',buf,ei[h('Index')][0]+24)
   san_eidx=sanitize_appearance_equip_index(raw_eidx,gear)
   pig=obj(buf,el[h('_ArmorPigment')][0]+8)[1]
   vis_sig=None if all(p==(0,-1) for p in san_parts) else struct_sig(buf,el,(h('_EquipVisible'),))
   return (read_rsz_str(buf,mp[h('MysetName')]),tuple(san_parts),san_eidx,app_pigment_sig(buf,pig,cleared),vis_sig,struct_sig(buf,el,app_other)),san_parts,cleared,san_eidx,raw_eidx!=san_eidx,all_armor_cleared
  am_keys=set();am_free=[]
  for _,_,_,el in iter_obj_array(b,eq_b,h('_AppearanceMySet')):
   mp=obj(b,el[h('_MysetParam')][0]+8)[1]
   if struct.unpack_from('<H',b,mp[h('IsEmpty')][0]+12)[0]==0:am_keys.add(app_sig(b,el)[0])
   else:am_free.append(el)
  am_iter=iter(am_free)
  for _,_,_,el in iter_obj_array(a,eq_r,h('_AppearanceMySet')):
   mp=obj(a,el[h('_MysetParam')][0]+8)[1]
   if struct.unpack_from('<H',a,mp[h('IsEmpty')][0]+12)[0]!=0:continue
   sig_key,san_parts,cleared,san_eidx,weapon_removed,all_armor_cleared=app_sig(a,el)
   if (cleared or weapon_removed) and all(p==(0,-1) for p in san_parts) and san_eidx[1]==-1 and san_eidx[3]==-1:
    skips['appearance_myset_skip']+=1;continue
   if sig_key in am_keys:continue
   bel=next(am_iter,None)
   if bel is None:skips['full']+=1;break
   copy_struct_preserve_ver(a,el,b,bel,put,skip_keys=tuple(k for k in bel if k not in app_shared or (all_armor_cleared and k==h('_EquipVisible'))))
   b_outer=obj(b,bel[0xfb56d596][0]+8)[1]
   apply_outer_armor_5parts(b,b_outer,san_parts,put)
   clear_pigment_apply_bits(q,obj(b,bel[h('_ArmorPigment')][0]+8)[1],cleared,put)
   bmp=obj(b,bel[h('_MysetParam')][0]+8)[1]
   bei=obj(b,bmp[h('_EquipIndex')][0]+8)[1]
   put(bei[h('Index')][0]+24,struct.pack('<15i',*san_eidx))
   put(bmp[h('IsEmpty')][0]+12,b'\x00\x00')
   if sig_key[0]!=read_rsz_str(b,bmp[h('MysetName')]):
    str_replacements[bmp[h('MysetName')][0]]=sig_key[0]
   am_keys.add(sig_key)
   skips['appearance_myset']+=1
   touched_equip.add(h('_AppearanceMySet'))

 if h('_ItemMySet') in x and h('_ItemMySet') in y:
  im_r=sub(a,x,'_ItemMySet');im_b=sub(b,y,'_ItemMySet')
  if h('_Data') in im_r and h('_Data') in im_b:
   def im_sig(buf,el):
    return (read_rsz_str(buf,el[h('Name')]),tuple(clean_pouch_tuples(buf,el[h('_PouchItem')],items)))
   im_keys=set();im_free=[]
   for _,_,_,el in iter_obj_array(b,im_b,h('_Data')):
    nm=read_rsz_str(b,el[h('Name')])
    if nm:im_keys.add(im_sig(b,el))
    else:im_free.append(el)
   im_iter=iter(im_free)
   for _,_,_,el in iter_obj_array(a,im_r,h('_Data')):
    sig_key=im_sig(a,el)
    if not sig_key[0] or sig_key in im_keys:continue
    bel=next(im_iter,None)
    if bel is None:skips['full']+=1;break
    write_pouch_tuples(b,bel[h('_PouchItem')],clean_pouch_tuples(a,el[h('_PouchItem')],items),put)
    copy_struct_preserve_ver(a,obj(a,el[h('_FixItemVisibleFlag')][0]+8)[1],b,obj(b,bel[h('_FixItemVisibleFlag')][0]+8)[1],put)
    str_replacements[bel[h('Name')][0]]=sig_key[0]
    im_keys.add(sig_key)
    skips['item_myset']+=1
    touched_top.add(h('_ItemMySet'))

 if h('_CustomShortcutMySet') in x and h('_CustomShortcutMySet') in y:
  cs_r=sub(a,x,'_CustomShortcutMySet');cs_b=sub(b,y,'_CustomShortcutMySet')
  if h('_Datas') in cs_r and h('_Datas') in cs_b:
   cs_keys=set();cs_free=[]
   cs_shared=(h('_Items'),h('_Symbol'))
   def cs_sig(buf,el):return (read_rsz_str(buf,el[h('Name')]),struct_sig(buf,el,cs_shared))
   for _,_,_,el in iter_obj_array(b,cs_b,h('_Datas')):
    if read_rsz_str(b,el[h('Name')]):cs_keys.add(cs_sig(b,el))
    else:cs_free.append(el)
   cs_iter=iter(cs_free)
   for _,_,_,el in iter_obj_array(a,cs_r,h('_Datas')):
    sig_key=cs_sig(a,el)
    if not read_rsz_str(a,el[h('Name')]) or sig_key in cs_keys:continue
    bel=next(cs_iter,None)
    if bel is None:skips['full']+=1;break
    copy_struct_preserve_ver(a,el,b,bel,put,skip_keys=tuple(k for k in bel if k not in cs_shared))
    str_replacements[bel[h('Name')][0]]=sig_key[0]
    cs_keys.add(sig_key)
    skips['shortcut_myset']+=1
    touched_top.add(h('_CustomShortcutMySet'))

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

 effective_wear=wear or sync_all
 if effective_wear:
  _,source_indices=worn_indices(a,x)
  index_offset,original=worn_indices(b,y)
  hands=[(label,source_indices[i]) for i,label in ((0,'主武器'),(7,'副武器'))
         if 0<=source_indices[i]<len(ra) and ra[source_indices[i]][1:3]==(13,10)]
  if hands and default_kinsect is None:
   print('没有可用猎虫，已改为仅合并库存并保留 Beta 当前穿戴。请进入游戏后自行换装。')
   effective_wear=False
 if effective_wear:
  wear_map,expected_bugs=plan_glaives(hands)
  planned=plan_worn(source_indices,ra,wear_map)
  put(index_offset,struct.pack('<8i',*planned))
  touched_equip.add(h('_EquipIndex'))
  print('将同步主副武器、五件防具和护石，保留 Beta 增幅装备和随从装备。')

 if sync_all:
  cleared_cur_armor=set();all_cur_armor_cleared=False
  for efk in ('_OuterArmorCurrent','OuterMainWeaponCurrent','OuterReserveWeaponCurrent','_ArmorPigment','_EquipVisible'):
   kh=h(efk)
   if kh in eq_r and kh in eq_b:
    pre_q=bytes(q[eq_b[kh][0]:eq_b[kh][1]])
    if efk=='_OuterArmorCurrent':
     r_oac=obj(a,eq_r[kh][0]+8)[1];b_oac=obj(b,eq_b[kh][0]+8)[1]
     copy_struct_preserve_ver(a,r_oac,b,b_oac,put,skip_keys=(0xe4e90083,))
     raw_had_armor=any(struct.unpack_from('<i',a,pel[0x99affde8][0]+12)[0]!=-1 and struct.unpack_from('<i',a,pel[0xa56fd06b][0]+12)[0]!=0 for _,_,_,pel in iter_obj_array(a,r_oac,0xe4e90083))
     san_parts,cleared_cur_armor=sanitize_outer_armor_5parts(a,r_oac,gear)
     apply_outer_armor_5parts(b,b_oac,san_parts,put)
     if cleared_cur_armor:skips['outer_armor_current_cleared']+=len(cleared_cur_armor)
     all_cur_armor_cleared=raw_had_armor and bool(cleared_cur_armor) and all(p==(0,-1) for p in san_parts)
    elif efk in ('OuterMainWeaponCurrent','OuterReserveWeaponCurrent'):
     san_w,w_cleared=sanitize_outer_weapons_14(a,eq_r[kh],gear)
     s_b,_,t_b=eq_b[kh]
     assert t_b==4294967295 and struct.unpack_from('<3I',b,s_b+8)==(5,2,14)
     packed_w=struct.pack('<14h',*san_w)
     if packed_w!=b[s_b+24:s_b+24+28]:put(s_b+24,packed_w)
     if w_cleared:skips['outer_weapon_current_cleared']+=w_cleared
    elif efk=='_ArmorPigment':
     copy_struct_preserve_ver(a,{kh:eq_r[kh]},b,{kh:eq_b[kh]},put)
     clear_pigment_apply_bits(q,obj(b,eq_b[kh][0]+8)[1],cleared_cur_armor,put)
    elif efk=='_EquipVisible':
     if not all_cur_armor_cleared:
      copy_struct_preserve_ver(a,{kh:eq_r[kh]},b,{kh:eq_b[kh]},put)
    if bytes(q[eq_b[kh][0]:eq_b[kh][1]])!=pre_q:touched_equip.add(kh)
  if h('_Item') in x and h('_Item') in y:
   it_r=sub(a,x,'_Item');it_b=sub(b,y,'_Item')
   for itfk in ('_PouchItem','_PouchShell','ShellOrder','BowBottleOrder','_FixItemVisibleFlag','_ShortcutPallet'):
    kh=h(itfk)
    if kh in it_r and kh in it_b:
     pre_q=bytes(q[it_b[kh][0]:it_b[kh][1]])
     if itfk=='_PouchItem':
      write_pouch_tuples(b,it_b[kh],clean_pouch_tuples(a,it_r[kh],items),put)
     else:
      copy_struct_preserve_ver(a,{kh:it_r[kh]},b,{kh:it_b[kh]},put)
     if bytes(q[it_b[kh][0]:it_b[kh][1]])!=pre_q:touched_item.add(kh)
  for tfk in ('_ItemRecipe','_StartMenu'):
   kh=h(tfk)
   if kh in x and kh in y:
    pre_q=bytes(q[y[kh][0]:y[kh][1]])
    copy_struct_preserve_ver(a,{kh:x[kh]},b,{kh:y[kh]},put)
    if bytes(q[y[kh][0]:y[kh][1]])!=pre_q:touched_top.add(kh)
  skips['sync_all_applied']=1

 final_plain,new_eb=realign_rsz(bytes(q),4,eb,str_replacements) if str_replacements else (bytes(q),eb)

 def verify(raw):
  p=sc.unpack_save(raw,sid)
  assert p==final_plain
  parsed_eb,y2=obj(p,4)
  assert parsed_eb==new_eb and p[new_eb:]==b[eb:]
  if effective_wear:
   _,p_worn=worn_indices(p,y2)
   assert p_worn==planned+original[8:]
  for k,(s1,e1,t1) in y.items():
   s2,e2,t2=y2[k]
   assert t1==t2
   if k==h('_Mission'):
    stop=start+len(flags)
    assert s1<=start<stop<=e1
    m1=sub(b,y,'_Mission');m2=sub(p,y2,'_Mission')
    assert list(m1)==list(m2)
    for mk in m1:
     if mk==h('_MissionClearFlag'):
      assert p[m2[mk][0]:m2[mk][1]]==flags
     else:
      assert same_rsz_field(b,m1[mk],p,m2[mk])
   elif k not in (touched_top|{h('_Equip'),h('_Item')}):
    assert same_rsz_field(b,(s1,e1,t1),p,(s2,e2,t2))
  for name,touched in [('_Equip',touched_equip),('_Item',touched_item)]:
   a1=sub(b,y,name);a2=sub(p,y2,name)
   assert list(a1)==list(a2)
   for code,(s1,e1,ct) in a1.items():
    s2,e2,_=a2[code]
    if code==h('_EquipIndex') and effective_wear:
     rel=index_offset-s1
     assert p[s2:s2+rel]==b[s1:index_offset] and p[s2+rel+32:e2]==b[index_offset+32:e1]
    elif code not in touched:
     assert same_rsz_field(b,a1[code],p,a2[code])
  rc=eq(p,y2);modified={j:i for i,j,cat in records}
  if effective_wear:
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
     bs=min(i[0] for i in rb[j][-1].values());be=max(i[1] for i in rb[j][-1].values())
     bfs=field(b,rb[j][-1],'FreeVal3')[0]-bs
     assert p[s:fs]==b[bs:bs+bfs] and p[fs+fn:e]==b[bs+bfs+fn:be]
    else:
     bs=min(i[0] for i in rb[j][-1].values());be=max(i[1] for i in rb[j][-1].values())
     assert p[s:e]==b[bs:be]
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

 if final_plain==b:return None,stats,records,skips,missing
 raw=sc.pack_save(final_plain,sid)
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
def user_label(name,path):
 """给用户列表加一行说明，避免把「选择账号」误读成「选择覆盖方向」。"""
 if name=='gse':return f'{name}  （Steam 模拟层托管：Beta 存档在此）'
 return name
def closed():
 exe=Path(os.environ['SystemRoot'])/'System32/tasklist.exe'
 found=subprocess.check_output([str(exe),'/FI','IMAGENAME eq MonsterHunterWilds.exe','/FO','CSV','/NH'])
 if b'monsterhunterwilds.exe' in found.lower():raise RuntimeError('请先彻底退出游戏。')
VERSIONS={'Retail':'正式版','Beta':'Beta'}
def checked_path(p):
 for part in (p,*p.parents):
  if part.is_symlink() or getattr(part,'is_junction',lambda:False)():
   try:target=os.readlink(part).removeprefix('\\\\?\\')
   except OSError:target=None
   hint=f' -> {target}' if target else ''
   raise ValueError(f'路径包含链接或联接：{part}{hint}，请使用实际目录。')
 return p

def gse_save_root():
 """返回 GSE 模拟层托管目录；不存在返回 None。"""
 try:base_dir=Path(os.environ['APPDATA'])/'GSE Saves'
 except KeyError:return None
 return base_dir if base_dir.is_dir() else None

def find_gse_users(action,backups):
 """把 GSE 布局包装成上游期望的 (user_name, user_path) 形态。"""
 root=gse_save_root()
 if root is None:return []
 beta=beta_save_dir(root)
 ret=retail_save_dir(root)
 if action in ('1','4') and not any((beta/f'SS4_data00{j}Slot.bin').is_file() for j in (2,3,4)):return []
 if action=='2' and not any((backups/'gse').glob('*/info.json')):return []
 if action=='3' and not (ret.is_dir() or beta.is_dir()):return []
 return [('gse',root)]

def gse_layout(user):
 """判断目录是否为 GSE 模拟层托管根（含 3065170 / 2246340 子目录）。"""
 if user is None:return False
 if user.name.lower()!='gse saves':return False
 return (user/'3065170').is_dir() or (user/'2246340').is_dir()

def steam_install_dirs():
 """枚举本机 Steam 安装目录，用于在 GSE 布局下定位正式版存档。"""
 out=[]
 try:out.append(Path(winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam'),'SteamPath')[0]))
 except OSError:pass
 for guess in (r'C:\Program Files (x86)\Steam',r'C:\Program Files\Steam'):
  p=Path(guess)
  if p.is_dir():out.append(p)
 seen=set();uniq=[]
 for p in out:
  key=str(p).lower()
  if key in seen:continue
  seen.add(key);uniq.append(p)
 return uniq

def beta_save_dir(user):
 """Beta 存档目录：GSE 布局取 3065170，Steam 布局取 userdata/<id>/3065170。"""
 if gse_layout(user):return user/'3065170'/'remote'/'win64_save'
 return user/'3065170/remote/win64_save'

def retail_save_dir(user):
 """正式版存档目录。

 GSE 布局下 GSE Saves 里通常没有 2246340（正式版由真 Steam 托管），
 因此回落到本机 Steam userdata 中任意账号的 2246340 目录。
 """
 if not gse_layout(user):return user/'2246340/remote/win64_save'
 own=user/'2246340'/'remote'/'win64_save'
 if own.is_dir():return own
 for steam in steam_install_dirs():
  ud=steam/'userdata'
  if not ud.is_dir():continue
  for acct in sorted(ud.glob('*')):
   cand=acct/'2246340'/'remote'/'win64_save'
   if cand.is_dir() and any(cand.glob('*.bin')):return cand
 return own

def identity_candidates(user):
 """给出所有可尝试的 SteamID64 候选，用于试解反推。

 不信任任何单一配置：GSE 的 settings 与 Steam userdata 账号名都可能
 与存档实际加密身份不符（实测两者确实不同），所以全部作为候选。
 """
 out=[]
 def push(value):
  if isinstance(value,int) and value>0 and value not in out:out.append(value)
 if gse_layout(user):
  conf=user/'settings'/'configs.user.ini'
  try:
   for line in conf.read_text(encoding='utf8').splitlines():
    key,sep,value=line.partition('=')
    if sep and key.strip().lower()=='account_steamid' and value.strip().isdigit():
     push(int(value.strip()))
  except OSError:pass
 for steam in steam_install_dirs():
  ud=steam/'userdata'
  if not ud.is_dir():continue
  for acct in sorted(ud.glob('*')):
   if acct.name.isascii() and acct.name.isdigit():
    push(int(acct.name)+76561197960265728)
 if not gse_layout(user) and user.name.isascii() and user.name.isdigit():
  push(int(user.name)+76561197960265728)
 return out

def resolve_steamid(samples,candidates):
 """逐个候选 SteamID64 试解，返回第一个通过 CityHash64 校验的。"""
 raw=None
 for data in samples:
  if data and data[:4]==b'DSSS':raw=data;break
 if raw is None:raise ValueError('没有可用于判定账号的存档文件。')
 tried=set()
 for sid in candidates:
  if sid in tried:continue
  tried.add(sid)
  try:sc.unpack_save(raw,sid)
  except Exception:continue
  return sid
 return None

def resolve_dir_root(path,label=None):
 p=Path(path).absolute()
 if not any(part.is_symlink() or getattr(part,'is_junction',lambda:False)() for part in (p,*p.parents)):
  return p
 try:resolved=p.resolve(strict=True)
 except OSError as exc:raise ValueError(f'路径包含无法解析的链接或联接：{p}') from exc
 if not resolved.is_dir():raise ValueError(f'链接目标不是有效目录：{p} -> {resolved}')
 checked_path(resolved)
 if label and resolved!=p:
  print(f'提示：检测到{label}为链接/联接，已自动使用实际目录 {resolved}')
 return resolved

def valid_name(k,n):
 pattern={'Retail':r'data(?:00-1|[0-9]{3}Slot)\.bin','Beta':r'SS4_data(?:00-1|[0-9]{3}Slot)\.bin'}
 return k in pattern and re.fullmatch(pattern[k],n) is not None

def snapshot(ret,beta):
 files={}
 for k,d in [('Retail',ret),('Beta',beta)]:
  if d is None:continue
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
 ret=retail_save_dir(user);beta=beta_save_dir(user)
 account='gse' if gse_layout(user) else user.name
 if action in ('1','4'):print('正在读取本地存档，请稍候。看到输入提示后再操作，无需重复按回车。',flush=True)
 old=snapshot(ret,beta)
 home=backups/account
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
 candidates=identity_candidates(user)
 beta_samples=[old[('Beta',f'SS4_data00{j}Slot.bin')] for j in (2,3,4) if ('Beta',f'SS4_data00{j}Slot.bin') in old]
 # 正式版与 Beta 可能由不同账号加密（GSE 模拟层 vs 真 Steam），分别反推。
 sid_retail=resolve_steamid([source],candidates)
 sid_beta=resolve_steamid(beta_samples,candidates) if beta_samples else sid_retail
 if sid_retail is None:
  raise ValueError('无法确定正式版存档对应的 Steam 账号，已停止。请确认存档与账号一致。')
 if sid_beta is None:
  raise ValueError('无法确定 Beta 存档对应的 Steam 账号，已停止。请确认存档与账号一致。')
 if sid_retail!=sid_beta:
  print('提示：正式版与 Beta 存档由不同账号加密，已分别处理。')
 try:
  a=sc.unpack_save(source,sid_retail)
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
  p=sc.unpack_save(old['Beta',filename],sid_beta)
  if u(p,4)!=211:raise ValueError('不兼容的 Beta 存档')
  if not u(p,24):continue
  end,n,d=slot(p,4,211)
  if n:choices.append((f'{filename}  {n}',(filename,p,end,d)))
 n,b,end,y=choose('选择接收装备和道具的 Beta 角色',choices,character=True)
 choice=input('回车保留 Beta 穿戴，输入 WEAR 同步穿戴，输入 ALL 同步穿戴+当前外观+随身道具与快捷轮盘 > ').strip().upper()
 if choice not in ('','WEAR','ALL'):
  print('未选择有效模式，已取消。')
  return
 print('正在合并副本并回读验证，请等待预览结果，不要按回车。',flush=True)
 raw,stats,rec,sk,missing=merge(a,x,b,y,sid_beta,end,wear=choice in ('WEAR','ALL'),sync_all=choice=='ALL')
 print('将补齐装备强化任务完成标记：'+'、'.join(missing) if missing else '装备强化任务完成标记 002170、010115 均已开启。')
 if sk['repaired_glaives']:print(f"已自动修复 {sk['repaired_glaives']} 把现有 Beta 操虫棍的异常猎虫索引。")
 print('新增装备',len(rec),'件，跳过相同装备',sk['duplicate'],'件，无法匹配',sk['gear'],'件')
 for k,title in [('_BoxItem','道具'),('_AccessoryBox','装饰品')]:
  print(title,'新增',stats[k][2],'种，数量提高',stats[k][3],'种，跳过',sk[k],'种')
  if sk[k+'_repeat']:print('正式版',title,'重复记录',sk[k+'_repeat'],'条，同编号按最高数量合并，不累加。')
 if sk['artian_new'] or sk['artian_inc']:print('机械武器零件 新增',sk['artian_new'],'种，数量提高',sk['artian_inc'],'种')
 if 'zenny_to' in sk:print('资金提升',sk['zenny_from'],'→',sk['zenny_to'])
 if 'point_to' in sk:print('公会点数提升',sk['point_from'],'→',sk['point_to'])
 if sk['outer_armor_bits'] or sk['outer_weapon_bits'] or sk['outer_weapon_skip']:
  msg=f"外观解锁 防具 +{sk['outer_armor_bits']} 项，武器 +{sk['outer_weapon_bits']} 项"
  if sk['outer_weapon_skip']:msg+=f"（跳过不兼容武器外观 {sk['outer_weapon_skip']} 项）"
  print(msg)
 if sk['outer_armor_cleaned'] or sk['outer_weapon_cleaned']:
  print(f"已清理 Beta 原存档不兼容外观解锁位：防具 {sk['outer_armor_cleaned']} 项，武器 {sk['outer_weapon_cleaned']} 项。")
 if sk['charm_cleaned']:
  print(f"已清理 Beta 原存档残留的无效饰物绑定 {sk['charm_cleaned']} 处。")
 if any(sk[k] for k in ('equip_myset','appearance_myset','item_myset','shortcut_myset')) or sk['equip_myset_skip'] or sk['appearance_myset_skip']:
  print(f"个人组合新增 装备 {sk['equip_myset']}，外观 {sk['appearance_myset']}，道具 {sk['item_myset']}，快捷轮盘 {sk['shortcut_myset']}")
  if sk['equip_myset_skip']:print('个人组合跳过',sk['equip_myset_skip'],'组（含 Beta 未开放装备或装饰品）。')
  if sk['appearance_myset_skip']:print('外观个人组合跳过',sk['appearance_myset_skip'],'组（仅含 Beta 未开放外观）。')
 if sk['sync_all_applied']:
  print('已同步猎人当前外观装备/染色/可见性、随身道具与快捷轮盘（保留 Beta 随从与饰物状态）。')
  if sk['outer_weapon_current_cleared'] or sk['outer_armor_current_cleared']:
   print(f"已清理 Beta 不兼容的当前外观部件：防具 {sk['outer_armor_current_cleared']} 个，武器 {sk['outer_weapon_current_cleared']} 项。")
 if sk['full']:print('可用槽位不足，跳过',sk['full'],'条记录。')
 if raw is None:print('无需更新。');return
 print('联机提示：有玩家反馈移植后出现“未到开放时间”，完全退出并重启游戏后可以进入。原因尚未确认。若仍无法进入或加入任务后掉线，建议先备份当前进度，再用选项 2 恢复合并前的 Beta 角色存档。')
 print('写入目标',beta/n,'\n重复物品取较高数量。Beta 游戏内兼容性未验证。')
 if input('输入 APPLY 写入，直接回车取消 > ').strip()=='APPLY':
  if external and external_bytes(checked_path(external))!=source:raise RuntimeError('来源存档已变化，请重新预览。')
  replace_files(ret,beta,old,{('Beta',n):raw},save,'合并前')
 else:print('已取消，存档未改动。')
def find_users(userdata,action,backups,only_user=None):
 candidates=[only_user] if only_user is not None else sorted(userdata.glob('*'))
 users=[]
 for user in candidates:
  if not user.is_dir():continue
  if gse_layout(user):
   ret=user/'2246340'/'remote'/'win64_save'
   beta=user/'3065170'/'remote'/'win64_save'
   if action in ('1','4') and not any((beta/f'SS4_data00{j}Slot.bin').is_file() for j in (2,3,4)):continue
   if action=='2' and not any((backups/'gse').glob('*/info.json')):continue
   if action=='3' and not (ret.is_dir() or beta.is_dir()):continue
   users.append(('gse',user))
   continue
  if not user.name.isascii() or not user.name.isdigit():continue
  ret=user/'2246340/remote/win64_save'
  beta=user/'3065170/remote/win64_save'
  if action in ('1','4') and not any((beta/f'SS4_data00{j}Slot.bin').is_file() for j in (2,3,4)):continue
  if action=='2' and not any((backups/user.name).glob('*/info.json')):continue
  if action=='3' and not (ret.is_dir() or beta.is_dir()):continue
  users.append((user.name,user))
 return users

def locate_steam_dir(raw_text):
 text=raw_text.strip().strip('"').strip("'")
 if not text:raise ValueError('路径为空。')
 p=Path(text).absolute()
 if not p.exists():raise ValueError(f'路径不存在：{p}')
 if p.is_file():p=p.parent
 for cur in (p,*p.parents):
  if cur.name in ('3065170','2246340') and cur.parent.name.isascii() and cur.parent.name.isdigit():
   ud=resolve_dir_root(cur.parent.parent,'Steam userdata 目录')
   return ud,ud/cur.parent.name
 if p.name.isascii() and p.name.isdigit() and ((p/'3065170').is_dir() or (p/'2246340').is_dir() or p.parent.name.lower()=='userdata'):
  ud=resolve_dir_root(p.parent,'Steam userdata 目录')
  return ud,ud/p.name
 if (p/'userdata').is_dir():
  st=resolve_dir_root(p,'Steam 目录')
  ud=resolve_dir_root(st/'userdata','Steam userdata 目录')
  return ud,None
 if p.name.lower()=='userdata' or any(c.is_dir() and c.name.isascii() and c.name.isdigit() and ((c/'3065170').is_dir() or (c/'2246340').is_dir()) for c in p.iterdir()):
  ud=resolve_dir_root(p,'Steam userdata 目录')
  return ud,None
 if p.name.lower()=='gse saves' or (p.name.isascii() and p.name.isdigit() and p.name in ('3065170','2246340') and p.parent.name.lower()=='gse saves') or any(c.is_dir() and c.name in ('3065170','2246340') for c in p.iterdir()):
  root=resolve_dir_root(p if p.name.lower()=='gse saves' else (p.parent if p.name.isascii() and p.name.isdigit() else p),'GSE Saves 目录')
  return root,root/'gse'
 raise ValueError('未在该路径下找到 Steam 的 userdata、GSE Saves 或 3065170 存档目录，请拖入 Steam 目录、userdata 目录、GSE Saves 目录或 Beta 存档目录。')

def main():
 print('荒野  ·  Steam 正式版 → Ascendance Beta  |  实验版 0.6.4-beta.1')
 print('请先退出游戏并等待 Steam 云同步完成。')
 closed()
 print('1 自动查找并预览合并    2 回档    3 立即备份')
 action=input('4 导入本地或 Steam 云存档文件（无需安装正式版）    回车退出 > ').strip()
 if action not in ('1','2','3','4'):return
 try:auto_steam=Path(winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam'),'SteamPath')[0])
 except OSError:auto_steam=Path(r'C:\Program Files (x86)\Steam')
 backups=resolve_dir_root(Path(os.environ['LOCALAPPDATA']),'LocalAppData 目录')/'WildsBetaTransfer'/'Backups'
 users=[]
 # GSE 模拟层是离线套件实际读写的存档位置，优先于 Steam userdata。
 # 两者可能同时存在同名 SS4_*.bin 但内容不同，顺序颠倒会写错存档。
 try:
  users=find_gse_users(action,backups)
  if users:print(f'使用 Steam 模拟层（GSE Saves）托管目录：{users[0][1]}')
 except (ValueError,OSError) as exc:
  print('查找 GSE 模拟层目录失败：',exc)
 if not users:
  try:
   if (auto_steam/'userdata').is_dir():
    st=resolve_dir_root(auto_steam,'Steam 目录')
    ud=resolve_dir_root(st/'userdata','Steam userdata 目录')
    users=find_users(ud,action,backups)
  except ValueError as exc:
   print('自动查找 Steam 目录失败：',exc)
 if not users:
  print(f'未在 GSE 模拟层目录与默认 Steam 目录（{auto_steam}）下找到可用存档。')
  while not users:
   raw=input('请手动输入或拖入 Steam 目录、userdata 目录、GSE Saves 目录或 Beta 存档目录（回车退出） > ').strip()
   if not raw:return
   try:
    ud,only_user=locate_steam_dir(raw)
    users=find_users(ud,action,backups,only_user=only_user)
    if not users:
     print('该目录下账号没有可回档的备份记录。' if action=='2' else '该目录下未找到所需存档（请确认已创建并保存 Beta 角色，或核对目录是否正确）。')
   except (ValueError,OSError) as exc:
    print(exc)
 user=choose('选择要操作的存档账号（合并方向固定为：正式版 → Beta，正式版只读）',[(user_label(n,p),p) for n,p in users])
 run(user,action,backups)
if __name__=='__main__':
 try:main()
 except (KeyboardInterrupt,EOFError):print('已取消')
 except Exception as e:print('操作未完成。请检查版本、存档和权限。',type(e).__name__,str(e)[:300]);sys.exit(1)
