from pathlib import Path
import json,struct,os,sys,subprocess,hashlib,shutil,datetime,types,tempfile,winreg
from collections import Counter
from functools import lru_cache
base=Path(__file__).resolve().parent
if not __debug__: raise RuntimeError('需要开启数据校验')
items,access,gear=json.loads((base/'ids.json').read_text())
gear=set(map(tuple,gear))
proxy=''
def ask_proxy():
 from urllib.parse import urlsplit
 print('仅下载缺少的组件时会联网。代理地址只用于本次运行，不会保存。')
 while True:
  raw=input('是否使用代理？直接回车默认直连，或输入代理地址（如 http://127.0.0.1:8080） > ').strip()
  if not raw:return ''
  try:
   address=raw if '://' in raw else 'http://'+raw
   p=urlsplit(address)
   if p.scheme in ('http','https','socks5','socks5h') and p.hostname and p.port and p.username is None and p.path in ('','/') and not p.query and not p.fragment and not any(x.isspace() for x in address):
    return address
  except ValueError:pass
  print('请输入主机和端口，支持 HTTP、HTTPS、SOCKS5、SOCKS5H。请勿填写账号密码。')
def net_args():
 return ['--proxy',proxy,'--noproxy','' if proxy else '*']
def load_core():
 path=base/'mhwilds_core.py'
 if not path.exists():
  print('需要从 GitHub 获取 Suoline/wilds_hr 的存档组件。不会上传存档。')
  print('本次下载使用自定义代理。' if proxy else '本次下载采用直连。')
  if input('输入 Y 下载组件，其他键退出 > ').strip().upper()!='Y':raise SystemExit()
  url='https://raw.githubusercontent.com/Suoline/wilds_hr/40b730f9cffcd082fe7a9d5d5d4dfd01c7800eed/mhwilds_core.py'
  curl=Path(os.environ['SystemRoot'])/'System32/curl.exe'
  r=subprocess.run([str(curl),'-q','-fsS',*net_args(),'--max-time','30','--ssl-revoke-best-effort',url],stdout=subprocess.PIPE)
  if r.returncode:raise RuntimeError('下载失败。可重新启动更改代理选项，或按说明手动放入组件。')
  data=r.stdout
 else:data=path.read_bytes()
 if hashlib.sha256(data).hexdigest()!='93bb7b7ed9b1ce14eaabbe765c5ea3c22a448ae13b11466327d2f4deacd29263':raise RuntimeError('组件校验失败，请按说明核对文件。')
 if not path.exists():path.write_bytes(data)
 module=types.ModuleType('savecore')
 exec(compile(data,'mhwilds_core.py','exec'),module.__dict__)
 return module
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

def merge(a,x,b,y,sid,eb):
 ra=eq(a,x);rb=eq(b,y)
 assert len(ra)==2400 and len(rb)==10000
 skips=Counter()
 q=bytearray(b);allowed=set()
 def put(i,v):
  assert 0<=i<len(b)-len(v)
  q[i:i+len(v)]=v
  allowed.update(range(i,i+len(v)))
 def part(buf,t,k):
  i,j,_=sub(buf,t,'_Equip' if k=='_AccessoryBox' else '_Item')[h(k)]
  assert u(buf,i+8)==17 and j-i==24+40*u(buf,i+16)
  return [(u(buf,o+20),u(buf,o+36),o) for o in range(i+24,j,40)]
 stats={};records=[]
 for box,empty in [('_BoxItem',0),('_AccessoryBox',4294967295)]:
  src=part(a,x,box);dst=part(b,y,box)
  old={k:(n,o) for k,n,o in dst if k!=empty}
  free=iter([o for k,n,o in dst if k==empty and n==0])
  updated={k:n for k,(n,o) in old.items()}
  seen=set();newcount=0;increased=0
  for k,n,_ in src:
   if k==empty or n==0:continue
   assert 0<n<=9999 and k not in seen,(k,n)
   seen.add(k)
   if k not in (items if box=='_BoxItem' else access):skips[box]+=1;continue
   if k in old:
    oldnum,o=old[k]
    if n<=oldnum:continue
    increased+=1
   else:
    o=next(free);newcount+=1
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
 basic=['Category_Gender','FreeVal0','FreeVal1','FreeVal2','BonusByCreating','BonusByGrinding','GrindingNum','BowgunCustomizeId','EquipmentAccessoryIdArray','FreeVal3','FreeVal4','FreeVal5']
 def entry(m):return int.from_bytes(val(b,m,'EntryNum'),'little')
 serial=max(entry(m) for *_,m in rb)
 free=iter([row for row in rb if row[1]==141 and entry(row[-1])==0 and row[0]<4999])
 def signature(buf,m):
  return tuple(bytes(val(buf,m,k)[:{'BowgunCustomizeId':8,'EquipmentAccessoryIdArray':6}.get(k)]) for k in basic)
 stock=Counter(signature(b,m) for _,cat,_,_,_,m in rb if cat!=141)
 for ii,cat,v,w,z,m in ra:
  if cat==141:continue
  if (cat,v,w) not in gear or any(dec!=-1 and dec not in access for dec in struct.unpack('<3h',val(a,m,'EquipmentAccessoryIdArray'))):
   skips['gear']+=1;continue
  sig=signature(a,m)
  if stock[sig]:
   stock[sig]-=1;skips['duplicate']+=1;continue
  dest,*_,mm=next(free)
  for k in basic:
   s,n=field(b,mm,k);value=val(a,m,k)
   assert len(value)==n or k in ['EquipmentAccessoryIdArray','BowgunCustomizeId'] and len(value)<n
   put(s,value)
  serial+=1
  put(field(b,mm,'EntryNum')[0],struct.pack('<I',serial))
  if cat in [0,1,13,37]:
   template=next((r[-1] for r in rb if r[1]==cat and (cat!=13 or r[2]==v)),None)
   if template is None:raise ValueError('缺少 Beta 装备模板')
   put(field(b,mm,'EquipmentGemIndex')[0],val(b,template,'EquipmentGemIndex'))
  records.append((ii,dest,cat))

 def verify(raw):
  p= sc.unpack_save(raw,sid)
  assert p==q and len(p)==len(b)
  assert obj(p,4)==(eb,y)
  assert p[eb:]==b[eb:]
  for k,(s,e,t) in y.items():
   if k not in [h('_Equip'),h('_Item')]:assert p[s:e]==b[s:e]
  for k,changed in [('_Equip',['_EquipBox','_AccessoryBox']),('_Item',['_BoxItem','_ItemFoundFlag'])]:
   a1=sub(b,y,k);a2=sub(p,y,k)
   assert a1==a2
   for code,(s,e,t) in a1.items():
    if code not in map(h,changed):assert p[s:e]==b[s:e]
  rc=eq(p,y);modified={j:i for i,j,cat in records}
  for j,cat,v,w,z,m in rc:
   if j not in modified:
    s=min(i[0] for i in m.values());e=max(i[1] for i in m.values())
    assert p[s:e]==b[s:e]
   else:
    src=ra[modified[j]][-1]
    for k in basic:assert val(p,m,k).startswith(val(a,src,k))
  assert sum(row[1]!=141 for row in rc)==sum(row[1]!=141 for row in rb)+len(modified)

 if q==b:return None,stats,records,skips
 raw=sc.pack_save(bytes(q),sid)
 verify(raw)
 return raw,stats,records,skips
def choose(label,seq):
 if not seq:raise ValueError(label+'没有可选项。请先在两个版本创建角色，保存并退出。')
 print('\n'+label)
 for i,(title,_) in enumerate(seq,1):print(f'  {i}. {title}')
 n=input('输入序号，回车退出 > ').strip()
 if not n:raise SystemExit()
 if not n.isdigit() or not 1<=int(n)<=len(seq):raise ValueError('序号无效')
 return seq[int(n)-1][1]
def closed():
 exe=Path(os.environ['SystemRoot'])/'System32/tasklist.exe'
 found=subprocess.check_output([str(exe),'/FI','IMAGENAME eq MonsterHunterWilds.exe','/FO','CSV','/NH'])
 if b'monsterhunterwilds.exe' in found.lower():raise RuntimeError('请先彻底退出游戏。')
def snapshot(ret,beta):
 return {(k,p.name):p.read_bytes() for k,d in [('Retail',ret),('Beta',beta)] for p in d.glob('*.bin')}
def apply(ret,beta,target,raw,old,backup):
 closed()
 assert target.parent==beta and not target.is_symlink() and old==snapshot(ret,beta)
 backup.mkdir(parents=True,exist_ok=False)
 for (k,n),v in old.items():
  f=backup/k/n;f.parent.mkdir(exist_ok=True);f.write_bytes(v)
  assert f.read_bytes()==v
 (backup/'info.json').write_text(json.dumps(dict(target=target.name,hashes={k+'/'+n:hashlib.sha256(v).hexdigest() for (k,n),v in old.items()})),encoding='utf8')
 print('备份已核对',backup)
 def atomic(data,prior):
  with tempfile.NamedTemporaryFile(dir=beta,delete=False) as tmp:
   tmp.write(data);tmp.flush();os.fsync(tmp.fileno())
  t=Path(tmp.name)
  try:
   assert t.read_bytes()==data
   closed()
   assert snapshot(ret,beta)==prior
   os.replace(t,target)
  finally:t.unlink(missing_ok=True)
 atomic(raw,old)
 expected=old.copy();expected['Beta',target.name]=raw
 if snapshot(ret,beta)!=expected:
  if target.read_bytes()==raw:atomic(old['Beta',target.name],snapshot(ret,beta))
  raise RuntimeError('回读异常，请检查备份。')
 print('已写入并回读核对',target.name)
def slot(p,i,count):
 if u(p,i)!=count or u(p,i+4)!=0xd32f821c:raise ValueError('角色版本不兼容，已停止。')
 end,d=obj(p,i)
 if not u(p,d[h('Active')][0]+12):return end,None,d
 s,e,t=sub(p,d,'_BasicData')[h('CharName')]
 return end,p[s+12:s+12+2*u(p,s+8)].decode('utf-16le').rstrip('\0'),d
def run(user,action,backups):
 global sc
 sid=int(user.name)+76561197960265728
 ret=user/'2246340/remote/win64_save';beta=user/'3065170/remote/win64_save'
 old=snapshot(ret,beta)
 home=backups/user.name
 save=home/datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
 if action=='2':
  folder=choose('选择要恢复的备份',[(p.parent.name,p.parent) for p in sorted(home.glob('*/info.json'),reverse=True)])
  info=json.loads((folder/'info.json').read_text(encoding='utf8'))
  n=info['target']
  assert ('Beta',n) in old and n in ['SS4_data00'+str(j)+'Slot.bin' for j in (2,3,4)]
  raw=(folder/'Beta'/n).read_bytes()
  assert hashlib.sha256(raw).hexdigest()==info['hashes']['Beta/'+n]
  print('仅回退',n,'，当前版本也会先备份。')
  if input('输入 RESTORE 确认 > ').strip()=='RESTORE':apply(ret,beta,beta/n,raw,old,save)
  return
 sc=load_core()
 print('正在读取正式版角色，请稍候…')
 a=sc.unpack_save(old['Retail','data001Slot.bin'],sid)
 assert u(a,28)==3 and u(a,12)==h('_Data')
 i=36;choices=[]
 for j in range(3):
  i,n,d=slot(a,i,118)
  if n:choices.append((f'正式版 {j+1} 号角色  {n}',d))
 x=choose('选择来源',choices)
 choices=[]
 for j in (2,3,4):
  filename=f'SS4_data00{j}Slot.bin'
  if ('Beta',filename) not in old:continue
  p=sc.unpack_save(old['Beta',filename],sid)
  if u(p,4)!=211:raise ValueError('不兼容的 Beta 存档')
  if not u(p,24):continue
  end,n,d=slot(p,4,211)
  if n:choices.append((f'{filename}  {n}',(filename,p,end,d)))
 n,b,end,y=choose('选择接收装备和道具的 Beta 角色',choices)
 print('正在合并副本并回读验证…')
 raw,stats,rec,sk=merge(a,x,b,y,sid,end)
 print('新增装备',len(rec),'件，跳过相同装备',sk['duplicate'],'件，无法匹配',sk['gear'],'件')
 for k,title in [('_BoxItem','道具'),('_AccessoryBox','装饰品')]:
  print(title,'新增',stats[k][2],'种，数量提高',stats[k][3],'种，跳过',sk[k],'种')
 if raw is None:print('无需更新。');return
 print('写入目标',beta/n,'\n重复物品取较高数量。Beta 游戏内兼容性未验证。')
 if input('输入 APPLY 写入，直接回车取消 > ').strip()=='APPLY':apply(ret,beta,beta/n,raw,old,save)
 else:print('已取消，存档未改动。')
def main():
 print('荒野  ·  Steam 正式版 → Ascendance Beta  |  实验版 0.2')
 global proxy
 proxy=ask_proxy()
 print('请先退出游戏并等待 Steam 云同步完成。')
 closed()
 action=input('1 预览合并    2 从备份回退    回车退出 > ').strip()
 if action not in ('1','2'):return
 try:steam=Path(winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam'),'SteamPath')[0])
 except OSError:steam=Path(r'C:\Program Files (x86)\Steam')
 if not (steam/'userdata').is_dir():steam=Path(input('请输入 Steam 安装目录 > ').strip().strip('"'))
 users=[(u.name,u) for u in (steam/'userdata').glob('*') if u.name.isdigit() and (u/'3065170/remote/win64_save').is_dir() and (action=='2' or (u/'2246340/remote/win64_save/data001Slot.bin').is_file())]
 user=choose('选择 Steam 本机用户',users)
 run(user,action,Path(os.environ['LOCALAPPDATA'])/'WildsBetaTransfer'/'Backups')
if __name__=='__main__':
 try:main()
 except (KeyboardInterrupt,EOFError):print('已取消')
 except Exception as e:print('操作未完成。请检查版本、存档和权限。',type(e).__name__,str(e)[:160]);sys.exit(1)
