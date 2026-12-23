"""14.0.1: the storage screen's rules (StorageSweep) on a desktop JVM, on a tree shaped like the Thor's.

Owner, 2026-12-07, with a storage report of 0.13.100 (59 GB, removable 0): "I tried to recover
some storage but its blocked ... it requires a full scan every time I want to remove something,
remove it, it only removes part of it, then repeat the process for several minutes. Please make
it more intuitive where I can select multiple blocks after a singular scan and remove the old
data."

The report named the fault that blocked every scan: errno 13 at
m2/runtime-6e58e908458ad4fd/rootfs/opt/coh-navigation, a mount point folder without its owner's
permissions. And the guest report of the same day counted what no cleanup offered: 51 session
server folders, 45 zone trees, 20 unpacked server programs, 11 server data copies.

The file system here is a table in memory with the same faults: a folder that opens only after
its permissions are given back, one that never opens, a file that cannot be removed, a sealed
parent, hard links shared with something kept, and a link pointing at the saved game.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'

HOST = r'''
package io.github.russianranger.cohclientinteractive;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
public final class StorageSweepHost {
  static void need(boolean value,String what){if(!value)throw new AssertionError(what);}
  static String parent(String path){int i=path.lastIndexOf('/');return i<0?"":path.substring(0,i);}
  static final class Node {
    StorageSweep.Kind kind;long inode,links=1,size,modified;byte[] bytes;String target;
    Node(StorageSweep.Kind kind,long inode,long size,long modified){this.kind=kind;this.inode=inode;this.size=size;this.modified=modified;}
  }
  static final class Fs implements StorageSweep.Fs {
    final TreeMap<String,Node> files=new TreeMap<>();long inode=100,clock=1796355000000L,step=3;
    /** Folders that cannot be listed until open() (true: open() works). Files that cannot be removed. Folders whose members cannot be removed until open(). */
    final Map<String,Boolean> denied=new HashMap<>();final Set<String> stuck=new HashSet<>(),sealed=new HashSet<>(),opened=new LinkedHashSet<>();
    final Map<String,Integer> lists=new HashMap<>(),stats=new HashMap<>();final List<String> deleted=new ArrayList<>();
    Fs(){dir("",1);}
    Node dir(String path,long modified){Node known=files.get(path);if(known!=null)return known;if(!path.isEmpty())dir(parent(path),modified);Node n=new Node(StorageSweep.Kind.DIRECTORY,inode++,4096,modified);files.put(path,n);return n;}
    Node file(String path,long size,long modified){dir(parent(path),modified);Node n=new Node(StorageSweep.Kind.FILE,inode++,size,modified);files.put(path,n);return n;}
    Node text(String path,String value,long modified){Node n=file(path,value.length(),modified);n.bytes=value.getBytes(StandardCharsets.UTF_8);return n;}
    void link(String path,String target){Node n=file(path,target.length(),1);n.kind=StorageSweep.Kind.SYMLINK;n.target=target;n.size=0;}
    void hard(String source,String path){dir(parent(path),1);Node n=files.get(source);n.links++;files.put(path,n);}
    @Override public StorageSweep.Entry stat(String path){stats.merge(path,1,Integer::sum);Node n=files.get(path);return n==null?null:new StorageSweep.Entry(n.kind,7,n.inode,n.links,n.size,n.kind==StorageSweep.Kind.SYMLINK?0:(n.size+4095)/4096*4096,n.modified);}
    @Override public List<String> list(String path)throws IOException{
      Node n=files.get(path);if(n==null||n.kind!=StorageSweep.Kind.DIRECTORY)throw new IOException("Not a folder");
      if(denied.containsKey(path))throw new IOException("Cannot open the folder (no permission, or it is gone)");
      lists.merge(path,1,Integer::sum);List<String> names=new ArrayList<>();
      for(String name:files.keySet())if(!name.isEmpty()&&parent(name).equals(path))names.add(name.substring(path.isEmpty()?0:path.length()+1));
      return names;
    }
    @Override public byte[] read(String path,int limit){Node n=files.get(path);return n==null||n.kind!=StorageSweep.Kind.FILE||n.bytes==null||n.bytes.length>limit?null:n.bytes.clone();}
    @Override public boolean open(String path){
      opened.add(path);sealed.remove(path);
      if(Boolean.TRUE.equals(denied.get(path))){denied.remove(path);return true;}
      return !denied.containsKey(path);
    }
    @Override public void delete(String path,boolean directory)throws IOException{
      Node n=files.get(path);if(n==null)return;
      if(stuck.contains(path)||sealed.contains(parent(path)))throw new IOException("Cannot remove: Permission denied (13)");
      if(n.kind==StorageSweep.Kind.DIRECTORY){for(String name:files.keySet())if(parent(name).equals(path)&&!name.isEmpty())throw new IOException("Cannot remove: Directory not empty (39)");}
      else n.links--;
      files.remove(path);deleted.add(path);
    }
    @Override public long now(){return clock+=step;}
    boolean has(String path){return files.containsKey(path);}
    int under(String prefix){int n=0;for(String name:files.keySet())if(name.equals(prefix)||name.startsWith(prefix+"/"))n++;return n;}
  }
  static final String CUR="50e9ac1bf13d6e69",SHA=CUR+"215fb1069c40cc2246f2331cdb7d854e9c72a905a1882fae",OLD1="6e58e908458ad4fd",OLD2="e44cd019f7b51666";
  static final String D="client/state/diagnostic";
  static String sid(int n){return String.format("%032x",0xabc000+n);}
  static String key24(int n){return String.format("%024x",0x9000+n);}
  /** A session's own folders: its server folder with programs and logs, a zone tree, the client's two folders, a GPU probe, its screenshots. */
  static void session(Fs fs,int n,long time){
    String s=sid(n);
    fs.file(D+"/local-login-server-"+s+"/MapServer.exe",7489536,time);fs.file(D+"/local-login-server-"+s+"/logs/db.log",40000,time);
    fs.file(D+"/local-login-server-"+s+"-zones/tools/collision.bin",3000000,time);
    fs.file(D+"/armport-client-"+s+"/armport_stdio.txt",120000,time);fs.file(D+"/armport-native-"+s+"/realpath.bin",9000,time);
    fs.file(D+"/gpu-profile-"+s+"-1/probe.json",900,time);
    fs.file("client/state/client-evidence-"+s+"/client-final.ppm",1440015,time);
    fs.files.get(D+"/local-login-server-"+s).modified=time;
  }
  static Fs thor(){
    Fs fs=new Fs();
    // Runtimes: the current one, and two older ones. Every rootfs has the navigation maps' mount point without permissions.
    for(String id:new String[]{CUR,OLD1,OLD2}){
      String r="m2/runtime-"+id;
      fs.text(r+"/ready.json","{\"manifest_sha256\":\""+id+"\"}",10);fs.file(r+"/rootfs/usr/bin/python3",5000000,10);fs.file(r+"/wine/bin/wine",9000000,10);
      fs.dir(r+"/rootfs/opt/coh-navigation",10);fs.denied.put(r+"/rootfs/opt/coh-navigation",Boolean.TRUE);
    }
    // A pack object shared by hard links with the current runtime, an older one and the pack store: removing the old runtime frees none of it.
    fs.file("asset-packs/objects/aa",800000000,5);fs.hard("asset-packs/objects/aa","m2/runtime-"+CUR+"/assets/pack.zip");fs.hard("asset-packs/objects/aa","m2/runtime-"+OLD1+"/assets/pack.zip");
    // A file with two names inside one old runtime: all of it goes with that runtime.
    fs.file("m2/runtime-"+OLD1+"/wine/lib/a.dll",2000000,10);fs.hard("m2/runtime-"+OLD1+"/wine/lib/a.dll","m2/runtime-"+OLD1+"/wine/lib/b.dll");
    // One folder of the second old runtime never opens, and one file in it cannot be removed.
    fs.file("m2/runtime-"+OLD2+"/pg/locked/x",1000,10);fs.denied.put("m2/runtime-"+OLD2+"/pg/locked",Boolean.FALSE);
    fs.file("m2/downloads/database environment-"+String.join("",Collections.nCopies(64,"0"))+".tar.gz",353710639,3);
    fs.file("m2/downloads/Windows runtime-"+String.join("",Collections.nCopies(64,"1"))+".tar.gz",318095727,3);
    fs.file("m2/downloads/notes.txt",10,3);
    // Reports: five runs; the pointer names the oldest, which therefore stays with the newest three.
    String[] runs={"1795237637074-231cfca88a66","1795281910793-4c05134bff15","1795918480023-750050aeb757","1796245033805-f891e730fcde","1796325867163-3d3e958f7944"};
    for(String run:runs)fs.file("client/reports/"+run+"/coh-character-reopen-"+run+".zip",14000000,4);
    fs.text("client/latest-report.txt","/data/user/0/app/files/client/reports/"+runs[0]+"/coh-character-reopen-"+runs[0]+".zip\n",4);
    // The saved game, Wine, the client's caches: never offered.
    fs.file(D+"/android-local-login/pgdata/base/1",50000000,9);fs.text(D+"/android-local-login/profile.json","{}",9);
    fs.file(D+"/wine/drive_c/windows/system32/a.dll",3000000,9);fs.file(D+"/client-work-"+key24(1)+"/data/x",1000,9);
    fs.file(D+"/run.lock",0,9);fs.text(D+"/zone-request-options.json","{}",9);fs.file(D+"/physx-cooked/a.bin",600000,9);
    fs.file(D+"/shared-server-data-"+key24(7)+"/data/defs/x",100,9);fs.text(D+"/shared-server-data-"+key24(7)+".json","{}",9);
    // The graphics check's Wine folders (14.0.20): 900 is the one its record names; 901 and 902 are what restarts of the device
    // left; 903 was made by the newest session and is not named yet; 904 belongs to a record that names nothing here.
    fs.file(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(900)+"/system.reg",4000000,9);
    fs.text(D+"/gpu-probe-prefix-"+key24(2)+".json","{\"format\": 1, \"policy\": \"x\", \"prefix\": \"gpu-probe-prefix-"+key24(2)+"-"+sid(900)+"\", \"state\": \"closed\"}",9);
    fs.file(D+"/gpu-probe-prefix-"+key24(2)+".lock",0,9);
    for(int n=901;n<=902;n++){String p=D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(n);fs.file(p+"/system.reg",4000000,9);fs.file(p+"/drive_c/windows/system32/a.dll",970000000,9);fs.link(p+"/dosdevices/z:","/");fs.files.get(p).modified=9;}
    fs.file(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(903)+"/system.reg",4000000,6000000);fs.files.get(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(903)).modified=6000000;
    fs.file(D+"/gpu-probe-prefix-"+key24(3)+"-"+sid(904)+"/system.reg",4000000,9);
    // Six sessions, the sixth the newest.
    for(int n=1;n<=6;n++)session(fs,n,1000000L*n);
    // Server data copies. new: used by the newest session. lent: an older one whose data is in session 3's zone folder.
    // stale: last used by session 1. stranded: lent to session 2 and never returned, last written then. unread: a marker too large to read.
    String closed="{\"owner\": null, \"status\": \"closed\"}";
    fs.file(D+"/character-server-data-"+key24(11)+"/data/server/bin/a.bin",700000000,6000000);fs.text(D+"/character-server-data-"+key24(11)+"/cache.json",closed,6000000);
    fs.text(D+"/character-server-data-"+key24(11)+".json","{\"format\": 1, \"generation\": \"character-server-data-"+key24(11)+"\", \"key\": \""+key24(11)+"\"}",6000000);
    fs.text(D+"/character-server-data-"+key24(12)+"/cache.json","{\"owner\": {\"session_id\": \""+sid(3)+"\", \"target\": \"/state/diagnostic/local-login-server-"+sid(3)+"-zones/data\"}, \"status\": \"checked_out\"}",5990000);
    fs.file(D+"/local-login-server-"+sid(3)+"-zones/data/server/bin/b.bin",900000000,3000000);
    fs.file(D+"/character-server-data-"+key24(13)+"/data/server/bin/c.bin",1100000000,1000000);fs.text(D+"/character-server-data-"+key24(13)+"/cache.json",closed,1000000);
    fs.text(D+"/character-server-data-"+key24(13)+".json","{\"format\": 1, \"generation\": \"character-server-data-"+key24(13)+"\", \"key\": \""+key24(13)+"\"}",1000000);
    fs.text(D+"/character-server-data-"+key24(14)+"-"+sid(2)+"/cache.json","{\"owner\": {\"session_id\": \""+sid(2)+"\", \"target\": \"/state/diagnostic/local-login-server-"+sid(2)+"-zones/data\"}, \"status\": \"checked_out\"}",2000000);
    fs.file(D+"/local-login-server-"+sid(2)+"-zones/data/server/bin/d.bin",1300000000,2000000);
    fs.file(D+"/character-server-data-"+key24(15)+"/data/x",5000,1000000);fs.file(D+"/character-server-data-"+key24(15)+"/cache.json",20000000,1000000);
    // A pointer to a copy that is not there, and one renamed as invalid by a session.
    fs.text(D+"/character-server-data-"+key24(16)+".json","{\"format\": 1, \"generation\": \"character-server-data-"+key24(16)+"\", \"key\": \""+key24(16)+"\"}",1000000);
    // Server programs unpacked for three app versions, and one interrupted unpacking.
    for(int n=1;n<=3;n++){String p=D+"/character-map-payload-"+String.format("%016x",n);fs.file(p+"/MapServer.exe",7489536,2000000L*n);fs.files.get(p).modified=2000000L*n;}
    fs.file(D+"/character-map-pending-"+String.format("%016x",9)+"/MapServer.exe",100,1);
    // A link in an old session's folder that points at the saved game: only the link may go.
    fs.link(D+"/local-login-server-"+sid(1)+"/saved","../android-local-login");
    fs.file("client-import/generation-1/data/a.pigg",2977730517L,2);fs.file("navigation-packs/objects/bb",1025772390,2);
    return fs;
  }
  static StorageSweep.Plan scan(Fs fs)throws IOException{return StorageSweep.scan(fs,SHA,null);}
  static Set<String> roots(StorageSweep.Plan plan,String id){StorageSweep.Item item=plan.item(id);return item==null?null:new TreeSet<>(item.roots);}
  static Set<String> set(String... values){return new TreeSet<>(Arrays.asList(values));}
  static long page(long size){return (size+4095)/4096*4096;}
  public static void main(String[] args)throws Exception{
    Fs fs=thor();
    switch(args[0]){
    case "scan":{
      StorageSweep.Plan plan=scan(fs);
      List<String> ids=new ArrayList<>();for(StorageSweep.Item item:plan.items)ids.add(item.id);
      need(ids.equals(Arrays.asList("runtime:runtime-"+OLD1,"runtime:runtime-"+OLD2,"downloads","reports","sessions","server-data","graphics-check","server-programs")),"items "+ids);
      // 14.0.20: the graphics check's folders that its record does not name and no recent session made; never the named one.
      need(roots(plan,"graphics-check").equals(set(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(901),D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(902),D+"/gpu-probe-prefix-"+key24(3)+"-"+sid(904))),"graphics check "+roots(plan,"graphics-check"));
      need(plan.item("graphics-check").title.equals("Graphics check folders no longer used (3)")&&plan.item("graphics-check").suggested,plan.item("graphics-check").title);
      need(plan.item("graphics-check").bytes>2*page(970000000L)&&plan.item("graphics-check").bytes<2*page(970000000L)+3*page(4000000)+40*4096,"graphics check bytes "+plan.item("graphics-check").bytes);
      // The folder that stopped every scan is opened and read; the scan goes on past one that never opens and says so.
      need(fs.opened.contains("m2/runtime-"+OLD1+"/rootfs/opt/coh-navigation")&&fs.opened.contains("m2/runtime-"+CUR+"/rootfs/opt/coh-navigation"),"mount points opened "+fs.opened);
      need(plan.notes.size()==1&&plan.notes.get(0).startsWith("Could not read m2/runtime-"+OLD2+"/pg/locked"),"notes "+plan.notes);
      // One walk: no folder is listed more than twice (once to find what may go, once to measure), and most once.
      int twice=0;for(Map.Entry<String,Integer> e:fs.lists.entrySet()){need(e.getValue()<=2,"listed "+e.getValue()+" times: "+e.getKey());if(e.getValue()==2)twice++;}
      need(twice<=6,"folders listed twice: "+twice);
      need(roots(plan,"runtime:runtime-"+OLD1).equals(set("m2/runtime-"+OLD1))&&plan.currentRuntime.equals("runtime-"+CUR),"runtime roots");
      need(plan.item("runtime:runtime-"+CUR)==null,"the current runtime is never an item");
      need(roots(plan,"downloads").size()==2&&!plan.item("downloads").suggested,"downloads");
      // Reports: the newest three and the one the pointer names stay.
      need(roots(plan,"reports").equals(set("client/reports/1795281910793-4c05134bff15")),"reports "+roots(plan,"reports"));
      need(plan.item("reports").title.equals("Older session reports (1)"),plan.item("reports").title);
      // Sessions: 5 and 6 are the newest two; 3 holds data a kept copy lent out; 2 holds data a stale copy lent out and goes with that copy.
      Set<String> sessions=new TreeSet<>();
      for(int n:new int[]{1,4}){String s=sid(n);sessions.addAll(Arrays.asList(D+"/local-login-server-"+s,D+"/local-login-server-"+s+"-zones",D+"/armport-client-"+s,D+"/armport-native-"+s,D+"/gpu-profile-"+s+"-1"));}
      for(int n:new int[]{1,2,3,4})sessions.add("client/state/client-evidence-"+sid(n));
      need(roots(plan,"sessions").equals(sessions),"sessions "+roots(plan,"sessions"));
      Set<String> data=set(D+"/character-server-data-"+key24(13),D+"/character-server-data-"+key24(13)+".json",D+"/character-server-data-"+key24(14)+"-"+sid(2),
          D+"/character-server-data-"+key24(16)+".json");
      String s2=sid(2);data.addAll(Arrays.asList(D+"/local-login-server-"+s2,D+"/local-login-server-"+s2+"-zones",D+"/armport-client-"+s2,D+"/armport-native-"+s2,D+"/gpu-profile-"+s2+"-1"));
      need(roots(plan,"server-data").equals(data),"server data "+roots(plan,"server-data"));
      need(plan.item("server-data").title.equals("Server data copies no recent session used (2)"),plan.item("server-data").title);
      need(roots(plan,"server-programs").equals(set(D+"/character-map-payload-0000000000000001",D+"/character-map-payload-0000000000000002",D+"/character-map-pending-0000000000000009")),"programs "+roots(plan,"server-programs"));
      // Sizes: what removing the item alone frees. The pack object shared with the pack store is not in the old runtime's figure; its own two-name file is, once.
      long old1=page(46)+page(5000000)+page(9000000)+page(2000000);
      long folders=plan.item("runtime:runtime-"+OLD1).bytes-old1;
      need(folders>0&&folders%4096==0&&folders<=12*4096,"old runtime bytes "+plan.item("runtime:runtime-"+OLD1).bytes);
      need(plan.item("server-data").bytes>page(1100000000L)+page(1300000000L)&&plan.item("server-data").bytes<page(1100000000L)+page(1300000000L)+12000000,"server data bytes "+plan.item("server-data").bytes);
      need(plan.item("sessions").suggested&&plan.item("server-data").suggested&&plan.item("server-programs").suggested&&plan.item("reports").suggested,"suggested");
      need(plan.kept.containsKey("Saved game (your heroes)")&&plan.kept.get("Saved game (your heroes)")>=page(50000000),"kept "+plan.kept);
      need(plan.kept.get("Of all that, can be removed")==plan.removableBytes(),"removable");
      // Everything is counted but the one file inside the folder that never opens.
      need(plan.totalBytes>plan.removableBytes()&&plan.entries==fs.files.size()-1,"entries "+plan.entries+" of "+fs.files.size());
      // The largest kept folders of the session area are in the report, for the next question about what is big.
      need(plan.largestKept.keySet().iterator().next().equals("local-login-server-"+sid(3)+"-zones"),"largest kept "+plan.largestKept);
      String json=plan.toJson();need(json.startsWith("{\"format\":2,\"scope\":\"app_private_storage_sweep\"")&&json.contains("\"largest_kept_session_area\""),"json");
      need(StorageSweep.summary(plan).contains("can be removed: tick what should go"),StorageSweep.summary(plan));
      break;}
    case "remove":{
      StorageSweep.Plan plan=scan(fs);
      Map<String,Integer> listsBefore=new HashMap<>(fs.lists);
      int saved=fs.under(D+"/android-local-login"),current=fs.under("m2/runtime-"+CUR),imported=fs.under("client-import"),packs=fs.under("asset-packs")+fs.under("navigation-packs");
      long expected=plan.item("sessions").bytes+plan.item("server-data").bytes+plan.item("server-programs").bytes+plan.item("runtime:runtime-"+OLD1).bytes+plan.item("reports").bytes;
      StorageSweep.Result result=StorageSweep.remove(fs,plan,StorageSweep.ids("sessions","server-data","server-programs","runtime:runtime-"+OLD1,"reports"),SHA,null);
      need(result.failures.isEmpty()&&!result.cancelled,"failures "+result.failures);
      need(result.removedItems.equals(Arrays.asList("runtime:runtime-"+OLD1,"reports","sessions","server-data","server-programs")),"removed "+result.removedItems);
      for(StorageSweep.Item item:plan.items)if(result.removedItems.contains(item.id))for(String root:item.roots)need(fs.under(root)==0,"still there: "+root);
      // Removed whole, in one go, and what it freed is what the scan said.
      need(result.removedBytes==expected,"freed "+result.removedBytes+" expected "+expected);
      // Nothing else was touched: the saved game, the current runtime, imported data, packs, the newest sessions, the kept copies and what they lent.
      need(fs.under(D+"/android-local-login")==saved&&fs.under("m2/runtime-"+CUR)==current&&fs.under("client-import")==imported&&fs.under("asset-packs")+fs.under("navigation-packs")==packs,"kept areas changed");
      for(int n:new int[]{5,6,3})need(fs.has(D+"/local-login-server-"+sid(n)+"/MapServer.exe"),"session "+n+" lost");
      need(fs.has(D+"/local-login-server-"+sid(3)+"-zones/data/server/bin/b.bin")&&fs.has(D+"/character-server-data-"+key24(11)+"/data/server/bin/a.bin")&&fs.has(D+"/character-server-data-"+key24(11)+".json")
          &&fs.has(D+"/character-server-data-"+key24(12)+"/cache.json")&&fs.has(D+"/character-server-data-"+key24(15)+"/data/x")&&fs.has(D+"/character-map-payload-0000000000000003/MapServer.exe"),"a kept copy or program is gone");
      need(fs.has(D+"/wine/drive_c/windows/system32/a.dll")&&fs.has(D+"/run.lock")&&fs.has("m2/downloads/notes.txt")&&fs.has("client/reports/1795237637074-231cfca88a66")&&fs.has("client/latest-report.txt"),"something outside the items is gone");
      // The link to the saved game went as a link.
      need(fs.deleted.contains(D+"/local-login-server-"+sid(1)+"/saved")&&fs.has(D+"/android-local-login/pgdata/base/1"),"link");
      // No scan before or after: no folder outside what was removed was listed again.
      for(Map.Entry<String,Integer> e:fs.lists.entrySet()){
        boolean inside=false;for(StorageSweep.Item item:plan.items)for(String root:item.roots)if(e.getKey().equals(root)||e.getKey().startsWith(root+"/"))inside=true;
        need(inside||e.getValue().equals(listsBefore.get(e.getKey())),"listed again: "+e.getKey());
      }
      // The plan that is left: the same scan, less what is gone.
      List<String> left=new ArrayList<>();for(StorageSweep.Item item:result.plan.items)left.add(item.id);
      need(left.equals(Arrays.asList("runtime:runtime-"+OLD2,"downloads","graphics-check")),"left "+left);
      need(result.plan.totalBytes==plan.totalBytes-result.removedBytes&&!result.plan.id.equals(plan.id),"plan after");
      need(StorageSweep.summary(result).startsWith("Removed ")&&!StorageSweep.summary(result).contains("could not"),StorageSweep.summary(result));
      // The pack object lost one name and is still in the store and the current runtime.
      need(fs.has("asset-packs/objects/aa")&&fs.has("m2/runtime-"+CUR+"/assets/pack.zip")&&fs.files.get("asset-packs/objects/aa").links==2,"pack links");
      break;}
    case "partial":{
      // One folder never opens, one file cannot be removed: the rest of everything ticked still goes, and both are named.
      String stuck=D+"/local-login-server-"+sid(4)+"/logs/db.log";fs.stuck.add(stuck);
      StorageSweep.Plan plan=scan(fs);
      StorageSweep.Result result=StorageSweep.remove(fs,plan,StorageSweep.ids("sessions","runtime:runtime-"+OLD2,"server-programs"),SHA,null);
      need(result.removedItems.equals(Arrays.asList("server-programs")),"removed "+result.removedItems);
      need(result.failures.size()==2&&result.failures.get(0).startsWith("m2/runtime-"+OLD2+"/pg/locked: ")&&result.failures.get(1).startsWith(stuck+": Cannot remove"),"failures "+result.failures);
      need(fs.has(stuck)&&fs.has(D+"/local-login-server-"+sid(4)+"/logs")&&fs.has(D+"/local-login-server-"+sid(4))&&!fs.has(D+"/local-login-server-"+sid(4)+"/MapServer.exe"),"what stays is the file and its parents only");
      need(!fs.has(D+"/local-login-server-"+sid(1))&&!fs.has("client/state/client-evidence-"+sid(1))&&!fs.has("m2/runtime-"+OLD2+"/wine")&&fs.has("m2/runtime-"+OLD2+"/pg/locked/x"),"the rest went");
      // What stayed is still offered, as one entry each, and nothing else of the item is.
      need(roots(result.plan,"sessions").equals(set(D+"/local-login-server-"+sid(4)))&&roots(result.plan,"runtime:runtime-"+OLD2).equals(set("m2/runtime-"+OLD2)),"left roots "+roots(result.plan,"sessions"));
      need(result.plan.item("sessions").title.endsWith("(partly removed)")&&!result.plan.item("sessions").suggested,"partly removed");
      need(StorageSweep.summary(result).contains("2 could not be removed"),StorageSweep.summary(result));
      // Once the file can be removed, the same plan finishes the job without a scan.
      fs.stuck.clear();
      StorageSweep.Result again=StorageSweep.remove(fs,result.plan,StorageSweep.ids("sessions"),SHA,null);
      need(again.failures.isEmpty()&&again.removedItems.equals(Arrays.asList("sessions"))&&!fs.has(D+"/local-login-server-"+sid(4)),"second pass "+again.failures);
      break;}
    case "graphics":{
      // 14.0.20. Removing the item takes the unnamed folders whole (the link named z: goes, not what it points at) and nothing else.
      StorageSweep.Plan plan=scan(fs);
      int saved=fs.under(D+"/android-local-login");
      StorageSweep.Result result=StorageSweep.remove(fs,plan,StorageSweep.ids("graphics-check"),SHA,null);
      need(result.failures.isEmpty()&&result.removedItems.equals(Arrays.asList("graphics-check"))&&result.removedBytes==plan.item("graphics-check").bytes,"removed "+result.failures);
      for(int n:new int[]{901,902})need(fs.under(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(n))==0,"still there "+n);
      need(fs.under(D+"/gpu-probe-prefix-"+key24(3)+"-"+sid(904))==0,"still there 904");
      need(fs.has(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(900)+"/system.reg")&&fs.has(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(903)+"/system.reg")
          &&fs.has(D+"/gpu-probe-prefix-"+key24(2)+".json")&&fs.has(D+"/gpu-probe-prefix-"+key24(2)+".lock")&&fs.under(D+"/android-local-login")==saved,"something kept was removed");
      need(scan(fs).item("graphics-check")==null,"offered again");
      // A record that cannot be read, or that names nothing: no folder of the check is offered at all.
      for(String broken:new String[]{"not a record","{\"prefix\": \"gpu-probe-prefix-short\"}"}){
        Fs other=thor();other.text(D+"/gpu-probe-prefix-"+key24(3)+".json",broken,9);
        need(scan(other).item("graphics-check")==null,"offered beside an unreadable record: "+broken);
      }
      Fs large=thor();large.file(D+"/gpu-probe-prefix-"+key24(2)+".json",5000,9);
      need(scan(large).item("graphics-check")==null,"offered beside a record too large to read");
      // Fewer than three sessions: nothing is called unused yet.
      Fs small=new Fs();small.text("m2/runtime-"+CUR+"/ready.json","{}",1);session(small,1,1000000);session(small,2,2000000);
      small.file(D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(901)+"/system.reg",4000000,9);
      need(scan(small).items.isEmpty(),"offered from a small install");
      break;}
    case "sealed":{
      // A sealed server data folder (mode 0500 on the device): its members go once the owner may write to it again.
      String folder=D+"/character-server-data-"+key24(13)+"/data/server/bin";fs.sealed.add(folder);
      StorageSweep.Plan plan=scan(fs);
      StorageSweep.Result result=StorageSweep.remove(fs,plan,StorageSweep.ids("server-data"),SHA,null);
      need(result.failures.isEmpty()&&fs.opened.contains(folder)&&!fs.has(D+"/character-server-data-"+key24(13)),"sealed "+result.failures);
      break;}
    case "changed":{
      StorageSweep.Plan plan=scan(fs);
      // After the scan: a session folder is replaced by another of the same name, the runtime offered becomes the current one,
      // and a plan is handed in whose item names the saved game.
      String swapped=D+"/local-login-server-"+sid(1);
      for(String name:new ArrayList<>(fs.files.keySet()))if(name.equals(swapped)||name.startsWith(swapped+"/"))fs.files.remove(name);
      fs.file(swapped+"/new-session.txt",10,7000000);
      String becameCurrent=OLD1+"215fb1069c40cc2246f2331cdb7d854e9c72a905a1882fae";
      StorageSweep.Result result=StorageSweep.remove(fs,plan,StorageSweep.ids("sessions","runtime:runtime-"+OLD1),becameCurrent,null);
      need(fs.has(swapped+"/new-session.txt")&&fs.has("m2/runtime-"+OLD1+"/ready.json"),"a changed folder or the current runtime was removed");
      boolean sawChanged=false,sawCurrent=false;
      for(String failure:result.failures){if(failure.startsWith(swapped+": changed since the scan"))sawChanged=true;if(failure.startsWith("m2/runtime-"+OLD1+": not something this version removes"))sawCurrent=true;}
      need(sawChanged&&sawCurrent&&result.failures.size()==2,"failures "+result.failures);
      need(!fs.has(D+"/local-login-server-"+sid(4)),"the unchanged folders of the item still went");
      // Without a known current runtime no runtime goes at all.
      Fs other=thor();StorageSweep.Plan unknown=StorageSweep.scan(other,"",null);
      need(unknown.item("runtime:runtime-"+OLD1)==null&&unknown.item("runtime:runtime-"+CUR)==null&&unknown.notes.get(0).startsWith("The current runtime is not known"),"unknown runtime "+unknown.notes);
      StorageSweep.Result none=StorageSweep.remove(other,scan(other),StorageSweep.ids("runtime:runtime-"+OLD1),null,null);
      need(other.has("m2/runtime-"+OLD1+"/ready.json")&&none.failures.size()==1,"removed a runtime without knowing the current one");
      break;}
    case "allowed":{
      String cur="runtime-"+CUR;
      String[][] yes={{"sessions",D+"/local-login-server-"+sid(1)},{"sessions",D+"/local-login-server-"+sid(1)+"-zones"},{"sessions",D+"/local-login-server-"+sid(1)+"-atlas-park"},
          {"sessions",D+"/armport-client-"+sid(1)},{"sessions",D+"/gpu-profile-"+sid(1)+"-4"},{"sessions","client/state/client-evidence-"+sid(1)},
          {"server-data",D+"/character-server-data-"+key24(1)},{"server-data",D+"/character-server-data-"+key24(1)+"-"+sid(1)},{"server-data",D+"/character-server-data-"+key24(1)+".json"},
          {"server-data",D+"/local-login-server-"+sid(1)+"-zones"},{"server-programs",D+"/character-map-payload-00000000000000aa"},
          {"graphics-check",D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(901)},
          {"runtime:runtime-"+OLD1,"m2/runtime-"+OLD1},{"reports","client/reports/1795281910793-4c05134bff15"},
          {"downloads","m2/downloads/Windows runtime-"+String.join("",Collections.nCopies(64,"1"))+".tar.gz"}};
      for(String[] row:yes)need(StorageSweep.allowed(row[0],row[1],cur),"refused "+row[0]+" "+row[1]);
      String[][] no={{"sessions",D+"/android-local-login"},{"sessions",D+"/android-local-login.other-hero"},{"sessions",D+"/wine"},{"sessions",D},{"sessions","client/state"},{"sessions",""},
          {"sessions",D+"/local-login-server-"+sid(1)+"/logs"},{"sessions",D+"/local-login-server-"+sid(1)+"/../android-local-login"},{"sessions",D+"/client-work-"+key24(1)},
          {"sessions",D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(900)},{"sessions",D+"/shared-server-data-"+key24(7)},{"sessions","client-import/local-login-server-"+sid(1)},
          {"sessions",D+"/local-login-server-"+sid(1).toUpperCase(Locale.ROOT)},{"sessions",D+"/gpu-profile-"+sid(1)+"-5"},
          {"server-data",D+"/android-local-login"},{"server-data",D+"/shared-server-data-"+key24(7)+".json"},{"server-data",D+"/character-server-data-"+key24(1)+"/data"},
          {"server-programs",D+"/local-login-payloads-0000000000000001"},{"server-programs",D+"/character-map-payload-00000000000000aa/MapServer.exe"},
          {"runtime:runtime-"+CUR,"m2/runtime-"+CUR},{"runtime:runtime-"+OLD1,"m2/runtime-"+OLD2},{"runtime:runtime-"+OLD1,"m2/runtime-"+OLD1+"/rootfs"},{"runtime:runtime-"+OLD1,"asset-packs/runtime-"+OLD1},
          {"reports","client/reports"},{"reports","client/latest-report.txt"},{"downloads","m2/downloads"},{"downloads","m2/downloads/notes.txt"},
          {"graphics-check",D+"/gpu-probe-prefix-"+key24(2)+".json"},{"graphics-check",D+"/gpu-probe-prefix-"+key24(2)+".lock"},{"graphics-check",D+"/wine"},
          {"graphics-check",D+"/gpu-probe-prefix-"+key24(2)+"-"+sid(901)+"/drive_c"},{"graphics-check",D+"/gpu-profile-"+sid(1)+"-1"},{"graphics-check","client/state/gpu-probe-prefix-"+key24(2)+"-"+sid(901)},
          {"saved-game",D+"/android-local-login"},{"everything",""},{"reports","/data/client/reports/1795281910793-4c05134bff15"}};
      for(String[] row:no)need(!StorageSweep.allowed(row[0],row[1],cur),"allowed "+row[0]+" "+row[1]);
      need(!StorageSweep.allowed("runtime:runtime-"+OLD1,"m2/runtime-"+OLD1,null),"a runtime without a known current one");
      break;}
    case "cancel":{
      StorageSweep.Plan plan=scan(fs);
      fs.step=400;                 // the work is asked about once a second of the file system's clock
      final int[] calls={0};
      StorageSweep.Result result=StorageSweep.remove(fs,plan,StorageSweep.ids("reports","sessions","server-programs"),SHA,(phase,entries,path)->{if(++calls[0]>=2)throw new InterruptedIOException("stop");});
      need(result.cancelled&&result.removedEntries>0&&!result.plan.items.isEmpty(),"cancelled "+result.cancelled+" "+result.removedEntries);
      need(result.plan.item("server-programs")!=null&&roots(result.plan,"server-programs").size()==3&&fs.has(D+"/character-map-payload-0000000000000001/MapServer.exe"),"what was not reached stays offered and untouched");
      need(StorageSweep.summary(result).startsWith("Stopped. Removed "),StorageSweep.summary(result));
      // A scan can be stopped the same way.
      try{StorageSweep.scan(thor(),SHA,(phase,entries,path)->{throw new InterruptedIOException("stop");});throw new AssertionError("scan went on");}catch(InterruptedIOException expected){}
      break;}
    case "few":{
      // Fewer than three sessions: no server data copy is called unused, and both sessions' folders stay.
      Fs small=new Fs();small.text("m2/runtime-"+CUR+"/ready.json","{}",1);
      session(small,1,1000000);session(small,2,2000000);
      small.file(D+"/character-server-data-"+key24(13)+"/data/a",100,5);small.text(D+"/character-server-data-"+key24(13)+"/cache.json","{\"owner\": null, \"status\": \"closed\"}",5);
      small.file(D+"/character-map-payload-0000000000000001/MapServer.exe",10,5);
      StorageSweep.Plan plan=scan(small);
      need(plan.items.isEmpty()&&StorageSweep.summary(plan).contains("Nothing to remove"),"items "+plan.items.size());
      // An app that has never been set up: nothing to walk into, nothing offered, no error.
      Fs empty=new Fs();need(scan(empty).items.isEmpty(),"empty");
      break;}
    case "size":
      need(StorageSweep.size(0).equals("0 B")&&StorageSweep.size(1023).equals("1023 B")&&StorageSweep.size(1536).equals("1.5 KB")&&StorageSweep.size(11284103168L).equals("10.5 GB")
          &&StorageSweep.size(59115620864L).equals("55.1 GB")&&StorageSweep.size(402016768).equals("383 MB"),StorageSweep.size(59115620864L));
      break;
    default:throw new AssertionError("unknown scenario");
    }
  }
}
'''


class StorageSweepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix='coh-storage-sweep-')
        cls.path = Path(cls.folder.name)
        host = cls.path / 'StorageSweepHost.java'
        host.write_text(HOST)
        done = subprocess.run(['javac', '--release', '8', '-Xlint:-options', '-d', str(cls.path), str(JAVA / 'StorageSweep.java'), str(host)],
                              capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-3000:]

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def scenario(self, name):
        done = subprocess.run(['java', '-cp', str(self.path), 'io.github.russianranger.cohclientinteractive.StorageSweepHost', name],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2500:])

    def test_one_scan_lists_what_can_go_and_reads_past_a_folder_without_permissions(self): self.scenario('scan')
    def test_several_ticked_items_are_removed_whole_without_another_scan(self): self.scenario('remove')
    def test_what_cannot_be_removed_is_named_and_the_rest_still_goes(self): self.scenario('partial')
    def test_a_sealed_folder_is_opened_for_its_owner_and_removed(self): self.scenario('sealed')
    def test_a_folder_changed_since_the_scan_and_the_current_runtime_are_refused(self): self.scenario('changed')
    def test_only_the_exact_names_the_scan_offers_can_ever_be_removed(self): self.scenario('allowed')
    def test_stop_ends_a_removal_and_a_scan_between_two_files(self): self.scenario('cancel')
    def test_nothing_is_offered_from_a_small_or_empty_install(self): self.scenario('few')
    def test_sizes_read_as_the_old_screen_showed_them(self): self.scenario('size')
    def test_graphics_check_folders_its_record_no_longer_names_are_offered_and_the_named_one_never(self): self.scenario('graphics')

    def test_the_android_adapter_and_the_screen_use_these_rules(self):
        adapter = (JAVA / 'StorageSweepFiles.java').read_text()
        # One lstat per entry, never through a link; a folder of ours gets its owner's bits back; removal is unlink or rmdir.
        self.assertIn('s = Os.lstat(path(relative));', adapter)
        self.assertIn('Os.chmod(path(relative), 0700);', adapter)
        self.assertIn('Os.remove(path(relative));', adapter)
        self.assertNotIn('getCanonical', adapter.split('root = filesDirectory.getCanonicalFile();')[1])
        for part in ('".."', "'\\0'"):
            self.assertIn(part, adapter)
        activity = (JAVA / 'ClientActivity.java').read_text()
        self.assertIn('final StorageSweep.Plan plan=service.sweepPlan();', activity)
        self.assertIn('.setAction(ClientService.STORAGE_SWEEP_REMOVE).putExtra("sweep_plan",plan.id).putExtra("sweep_items",ticked.toArray(new String[0]))', activity)
        self.assertIn('request(ClientService.STORAGE_SWEEP);', activity)
        # The old screen's two actions are no longer reachable from the menu.
        self.assertNotIn('ClientService.STORAGE_CLEAN', activity)
        self.assertNotIn('request(ClientService.STORAGE_SCAN)', activity)
        self.assertIn('storage=button("Storage: see and remove old data",this::showStorage);', activity)
        service = (JAVA / 'ClientService.java').read_text()
        self.assertIn('StorageSweep.remove(fs,reviewed,chosen,currentManifestSha(),progress)', service)
        self.assertIn('plan=StorageSweep.scan(fs,currentManifestSha(),progress)', service)
        builder = (ROOT / 'armport/app/build_thor_apk.py').read_text()
        for name in ('StorageSweep.java', 'StorageSweepFiles.java'):
            self.assertIn("cohclientinteractive/" + name + "'", builder)


if __name__ == '__main__':
    unittest.main()
