"""Exercise the actual Android-free diagnostic preservation/export implementation."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT/'android/recovery/src/main/java/io/github/russianranger/cohclientinteractive/ClientReports.java'
HARNESS = r'''
package io.github.russianranger.cohclientinteractive;
import java.io.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.nio.ByteBuffer;
import java.nio.channels.*;
import java.util.*;
import java.util.zip.*;
public class ReportsHost {
 static Path root;
 static String id="1760111000000-0123456789ab";
 static byte[] png={(byte)137,80,78,71,13,10,26,10,0};
 interface Checked { void run() throws Exception; }
 static void need(boolean b){if(!b)throw new AssertionError();}
 static void fails(Checked c)throws Exception {try {c.run();throw new AssertionError("expected IOException");}catch(IOException expected){}}
 static Path run()throws Exception{return Files.createDirectories(root.resolve("client/reports/"+id));}
 static Path state()throws Exception{return Files.createDirectories(root.resolve("client/state"));}
 static Path completed(Path run)throws Exception {Path p=run.resolve("coh-character-reopen-"+run.getFileName()+".zip");try(ZipOutputStream zip=new ZipOutputStream(Files.newOutputStream(p))){zip.putNextEntry(new ZipEntry("operation.log"));zip.write(new byte[]{1,2,3});zip.closeEntry();}return p;}
 static String read(Path p)throws Exception{return new String(Files.readAllBytes(p),StandardCharsets.UTF_8);}
 static Map<String,byte[]> unzip(File f)throws IOException{
  Map<String,byte[]> result=new LinkedHashMap<>();
  try(ZipInputStream in=new ZipInputStream(new FileInputStream(f))){for(ZipEntry e;(e=in.getNextEntry())!=null;){ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] b=new byte[8192];for(int n;(n=in.read(b))!=-1;)out.write(b,0,n);result.put(e.getName(),out.toByteArray());}}
  return result;
 }
 static void checkpoint()throws Exception{
  Path run=run();ClientReports.checkpoint(run.toFile(),"{\"phase\":\"zoning\"}".getBytes(StandardCharsets.UTF_8));
  ClientReports.png(run.toFile(),"android-zoning/capture-1.png",png);
  need(read(run.resolve("checkpoint.json")).contains("zoning"));
  ClientReports.checkpoint(run.toFile(),"{\"phase\":\"save\"}".getBytes(StandardCharsets.UTF_8));need(read(run.resolve("checkpoint.json")).contains("save"));
  ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1);
  Map<String,byte[]> zip=unzip(reports.get(0));need(zip.size()==3&&Arrays.equals(zip.get("android-zoning/capture-1.png"),png));
  String manifest=new String(zip.get("recovery-manifest.json"),StandardCharsets.UTF_8);need(manifest.contains("interrupted_unverified")&&manifest.contains("\"passed\":false")&&manifest.contains("\"verified\":false"));
  need(!zip.containsKey("android-client-report.json"));
  ClientReports.recoverAll(root.toFile());need(ClientReports.reports(root.toFile(),8).size()==1);
 }
 static void preserve()throws Exception{
  Path state=state();Files.write(state.resolve("latest-report.json"),"{\"passed\":true}".getBytes(StandardCharsets.UTF_8));Files.write(state.resolve("character-zoning-request.json"),new byte[]{4});Files.write(state.resolve("report.zip"),new byte[]{1,2,3});
  Files.write(state.resolve("secret-profile.json"),"password".getBytes(StandardCharsets.UTF_8));Files.createDirectories(state.resolve("database"));
  File report=ClientReports.preservePrevious(root.toFile());Map<String,byte[]> zip=unzip(report);
  need(zip.size()==4&&zip.containsKey("previous-guest/report.zip")&&!zip.containsKey("secret-profile.json"));
  need(Files.exists(state.resolve("report.zip"))&&read(state.resolve("latest-report.json")).contains("true"));
  need(ClientReports.reports(root.toFile(),8).contains(report));
  for(int n=0;n<10;n++){ClientReports.recoverAll(root.toFile());need(report.equals(ClientReports.preservePrevious(root.toFile())));}
  need(ClientReports.reports(root.toFile(),8).size()==1);
  // Same-size content changes with restored mtime still require new preservation.
  Path raw=state.resolve("report.zip");java.nio.file.attribute.FileTime oldTime=Files.getLastModifiedTime(raw);
  Files.write(raw,new byte[]{3,2,1});Files.setLastModifiedTime(raw,oldTime);
  File changed=ClientReports.preservePrevious(root.toFile());need(!changed.equals(report));
  need(Arrays.equals(unzip(changed).get("previous-guest/report.zip"),new byte[]{3,2,1}));
  need(changed.equals(ClientReports.preservePrevious(root.toFile())));
  // Corruption of the retained archive cannot satisfy the receipt, either.
  byte[] changedArchive=Files.readAllBytes(changed.toPath());java.nio.file.attribute.FileTime zipTime=Files.getLastModifiedTime(changed.toPath());
  changedArchive[0]^=1;Files.write(changed.toPath(),changedArchive);Files.setLastModifiedTime(changed.toPath(),zipTime);
  File repaired=ClientReports.preservePrevious(root.toFile());need(!repaired.equals(changed));
  need(Arrays.equals(unzip(repaired).get("previous-guest/report.zip"),new byte[]{3,2,1}));
 }
 static void empty()throws Exception{need(ClientReports.preservePrevious(root.toFile())==null);need(ClientReports.reports(root.toFile(),8).isEmpty());ClientReports.recoverAll(root.toFile());}
 static void inventory()throws Exception{
  Path a=run();Path b=Files.createDirectories(a.getParent().resolve("1760222000000-0123456789ab"));Path old=completed(a),recent=completed(b);
  Files.write(b.resolve("support.zip.part"),new byte[]{1});Files.write(b.resolve("unrelated.zip"),new byte[]{1});
  Files.write(root.resolve("client/latest-report.txt"),"/untrusted/location.zip".getBytes(StandardCharsets.UTF_8));
  List<File> reports=ClientReports.reports(root.toFile(),1);need(reports.size()==1&&reports.get(0).toPath().equals(recent));
  need(ClientReports.reports(root.toFile(),8).size()==2&&ClientReports.reports(root.toFile(),0).isEmpty());
  fails(()->ClientReports.reports(root.toFile(),51));
 }
 static void export()throws Exception{
  Path f=completed(run());ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] original=Files.readAllBytes(f);need(ClientReports.export(root.toFile(),f.toFile(),out)==original.length);need(Arrays.equals(out.toByteArray(),original));out.write(4);need(out.size()==original.length+1);
  fails(()->ClientReports.export(root.toFile(),root.resolve("other.zip").toFile(),out));
  Path outside=Files.createTempFile("coh-recovery-outside", ".zip");try{Files.write(outside,new byte[]{9});Files.delete(f);Files.createSymbolicLink(f,outside);fails(()->ClientReports.export(root.toFile(),f.toFile(),out));need(ClientReports.reports(root.toFile(),8).isEmpty());}finally{Files.deleteIfExists(outside);}
 }
 static void stream()throws Exception{
  Path f=completed(run());byte[] data=new byte[3*1024*1024];new Random(4).nextBytes(data);Files.write(f,data);
  final long[] count={0};OutputStream output=new OutputStream(){public void write(int b){count[0]++;}public void write(byte[] b,int o,int n){need(n<=65536);count[0]+=n;}public void close(){throw new AssertionError("caller owns stream");}};
  need(ClientReports.export(root.toFile(),f.toFile(),output)==data.length&&count[0]==data.length);
 }
 static void changed()throws Exception{
  Path f=completed(run());Files.write(f,new byte[131072]);final boolean[] once={false};
  OutputStream out=new OutputStream(){public void write(int b){}public void write(byte[] b,int o,int n)throws IOException {if(!once[0]){once[0]=true;Files.write(f,new byte[]{5});}}};
  fails(()->ClientReports.export(root.toFile(),f.toFile(),out));
 }
 static void links(String kind)throws Exception{
  Path state=state(),real=root.resolve("source");Files.write(real,new byte[]{1});Path dest=state.resolve("report.zip");
  if(kind.equals("symlink"))Files.createSymbolicLink(dest,real);else if(kind.equals("hardlink"))Files.createLink(dest,real);else if(kind.equals("directory"))Files.createDirectory(dest);else{new ProcessBuilder("mkfifo",dest.toString()).start().waitFor();}
  fails(()->ClientReports.preservePrevious(root.toFile()));need(Files.exists(dest,LinkOption.NOFOLLOW_LINKS));need(ClientReports.reports(root.toFile(),8).isEmpty());
 }
 static void ancestor()throws Exception{
  Path outside=Files.createTempDirectory("coh-recovery-outside");Files.createSymbolicLink(root.resolve("client"),outside);
  try{fails(()->ClientReports.reports(root.toFile(),8));fails(()->ClientReports.preservePrevious(root.toFile()));need(!Files.exists(outside.resolve("reports")));}finally{Files.deleteIfExists(outside);}
 }
 static void pngs()throws Exception{
  Path run=run();for(String invalid:new String[]{"../outside.png","android-zoning/../../outside.png","android-unknown/capture-1.png","android-zoning/capture-0.png","android-zoning/capture-257.png","android-zoning/accepted-capture-1.png"})fails(()->ClientReports.png(run.toFile(),invalid,png));
  fails(()->ClientReports.png(run.toFile(),"android-zoning/capture-1.png",new byte[]{1}));
  byte[] huge=new byte[4*1024*1024+1];System.arraycopy(png,0,huge,0,png.length);fails(()->ClientReports.png(run.toFile(),"android-zoning/capture-1.png",huge));
  ClientReports.png(run.toFile(),"android-task/accepted-capture-1.png",png);ClientReports.png(run.toFile(),"android-task/completed-capture-2.png",png);
  Path outside=Files.createTempDirectory("coh-recovery-outside");Files.createSymbolicLink(run.resolve("android-zoning"),outside);try{fails(()->ClientReports.png(run.toFile(),"android-zoning/capture-1.png",png));need(!Files.exists(outside.resolve("capture-1.png")));}finally{Files.delete(outside);}
 }
 static void bounds()throws Exception{
  Path run=run();ClientReports.checkpoint(run.toFile(),new byte[]{1});fails(()->ClientReports.checkpoint(run.toFile(),new byte[256*1024+1]));need(Files.size(run.resolve("checkpoint.json"))==1);
  Path state=state();try(RandomAccessFile f=new RandomAccessFile(state.resolve("report.zip").toFile(),"rw")){f.setLength(260L*1024*1024+1);}
  // 14.0.16: an oversized guest ZIP no longer refuses every later Play; it is set aside and recorded, never copied.
  File kept=ClientReports.preservePrevious(root.toFile());need(Files.size(state.resolve("oversized-report.zip"))==260L*1024*1024+1&&!Files.exists(state.resolve("report.zip"))
    &&unzip(kept).containsKey("previous-guest/oversized-guest-output.json")&&unzip(kept).size()==2);
  Path report=completed(run);try(RandomAccessFile f=new RandomAccessFile(report.toFile(),"rw")){f.setLength(512L*1024*1024+1);}need(!ClientReports.reports(root.toFile(),8).contains(report.toFile()));fails(()->ClientReports.export(root.toFile(),report.toFile(),new ByteArrayOutputStream()));
 }
 static void completed()throws Exception{
  Path run=run();ClientReports.checkpoint(run.toFile(),new byte[]{1});Path report=completed(run);ClientReports.recoverAll(root.toFile());List<File> list=ClientReports.reports(root.toFile(),8);need(list.size()==1&&list.get(0).toPath().equals(report));
 }
 static void captureLimit()throws Exception{
  Path run=run();for(int n=1;n<=128;n++)ClientReports.png(run.toFile(),"android-interaction/capture-"+n+".png",png);
  fails(()->ClientReports.png(run.toFile(),"android-interaction/capture-129.png",png));
  ClientReports.png(run.toFile(),"android-interaction/capture-1.png",png);
 }
 static void injected()throws Exception{
  Path report=completed(run());final String[] key={"identity-one"};
  ClientReports.IdentityReader reader=(file)->new ClientReports.FileIdentity(1,key[0]);
  ClientReports.setIdentityReader(reader);ClientReports.setIdentityReader(reader);
  ByteArrayOutputStream out=new ByteArrayOutputStream();need(ClientReports.export(root.toFile(),report.toFile(),out)==Files.size(report));
  OutputStream changed=new OutputStream(){public void write(int b){}public void write(byte[] b,int o,int n){key[0]="identity-two";}};
  fails(()->ClientReports.export(root.toFile(),report.toFile(),changed));
 }
 static void badIdentity()throws Exception{
  Path report=completed(run());ClientReports.setIdentityReader((file)->new ClientReports.FileIdentity(2,"inode"));
  need(ClientReports.reports(root.toFile(),8).isEmpty());fails(()->ClientReports.export(root.toFile(),report.toFile(),new ByteArrayOutputStream()));
 }
 static void cancelled()throws Exception{
  Path report=completed(run());Thread.currentThread().interrupt();try{fails(()->ClientReports.export(root.toFile(),report.toFile(),new ByteArrayOutputStream()));}finally{Thread.interrupted();}need(Files.size(report)>3);
 }
 static void outputFailure()throws Exception{
  Path report=completed(run());OutputStream broken=new OutputStream(){public void write(int b)throws IOException{throw new IOException("provider closed");}};
  fails(()->ClientReports.export(root.toFile(),report.toFile(),broken));need(Files.size(report)>3);need(ClientReports.reports(root.toFile(),8).size()==1);
 }
 static void captureBytes()throws Exception{
  Path run=run(),dir=Files.createDirectories(run.resolve("android-zoning"));
  for(int n=1;n<=16;n++)try(RandomAccessFile f=new RandomAccessFile(dir.resolve("capture-"+n+".png").toFile(),"rw")){f.setLength(4*1024*1024);}
  fails(()->ClientReports.png(run.toFile(),"android-zoning/capture-17.png",png));need(!Files.exists(dir.resolve("capture-17.png")));
 }
 static void excessiveInventory()throws Exception{
  Path run=run();for(int n=0;n<2049;n++)Files.write(run.resolve("unrelated-"+n),new byte[0]);
  need(ClientReports.reports(root.toFile(),8).isEmpty());
 }
 static void checkpointLink()throws Exception{
  Path run=run(),outside=root.resolve("outside.json");Files.write(outside,new byte[]{9});Files.createSymbolicLink(run.resolve("checkpoint.json"),outside);
  fails(()->ClientReports.checkpoint(run.toFile(),new byte[]{1}));fails(()->ClientReports.recoverAll(root.toFile()));need(Files.readAllBytes(outside)[0]==9);
 }

 static byte[] failure(String reason){return ("{\"format\":1,\"status\":\"failed_report_assembly\",\"passed\":false,\"assembly_error\":\""+reason+"\"}").getBytes(StandardCharsets.UTF_8);}
 static void terminal(String reason)throws Exception{
  Path run=run(),state=state();byte[] note=failure(reason),log=("ordinary_save SQL observed; "+reason).getBytes(StandardCharsets.UTF_8);
  Files.write(state.resolve("latest-report.json"),("{\"passed\":false,\"failure\":\""+reason+"\"}").getBytes(StandardCharsets.UTF_8));
  Files.write(state.resolve("report.zip"),new byte[]{9,8,7});Files.write(state.resolve("character-logout.json"),"{\"delivered\":true}".getBytes(StandardCharsets.UTF_8));
  ClientReports.checkpoint(run.toFile(),"{\"save_logout_requested\":true,\"passed\":false}".getBytes(StandardCharsets.UTF_8));
  ClientReports.png(run.toFile(),"android-character/capture-1.png",png);
  File retained=ClientReports.retainTerminalFailure(root.toFile(),run.toFile(),note,log);
  Map<String,byte[]> carrier=unzip(retained);need(Arrays.equals(carrier.get("android-client-report.json"),note)&&Arrays.equals(carrier.get("operation.log"),log));
  need(carrier.containsKey("guest-report.zip")&&carrier.containsKey("guest-output/latest-report.json")&&carrier.containsKey("guest-output/character-logout.json")&&carrier.containsKey("android-recovery-checkpoint.json")&&carrier.containsKey("android-character/capture-1.png"));
  need(new String(carrier.get("recovery-manifest.json"),StandardCharsets.UTF_8).contains("\"passed\":false"));
  need(ClientReports.reports(root.toFile(),8).contains(retained));
  ByteArrayOutputStream exported=new ByteArrayOutputStream();need(ClientReports.export(root.toFile(),retained,exported)==Files.size(retained.toPath()));need(Arrays.equals(exported.toByteArray(),Files.readAllBytes(retained.toPath())));
  for(int n=0;n<3;n++){ClientReports.recoverAll(root.toFile());need(ClientReports.reports(root.toFile(),8).size()==1);}need(Files.exists(state.resolve("report.zip")));
 }
 static void terminalUnsafe()throws Exception{
  Path run=run(),state=state(),outside=root.resolve("credentials.json");Files.write(outside,"DO_NOT_EXPORT".getBytes(StandardCharsets.UTF_8));
  Files.createSymbolicLink(state.resolve("latest-report.json"),outside);Files.write(state.resolve("character-logout.json"),new byte[]{1});
  Path capture=Files.createDirectories(run.resolve("android-character")).resolve("capture-1.png");Files.createSymbolicLink(capture,outside);
  try(RandomAccessFile huge=new RandomAccessFile(state.resolve("report.zip").toFile(),"rw")){huge.setLength(260L*1024*1024+1);}
  File retained=ClientReports.retainTerminalFailure(root.toFile(),run.toFile(),failure("copy_failed"),new byte[]{2});Map<String,byte[]> carrier=unzip(retained);
  need(!carrier.containsKey("guest-output/latest-report.json")&&!carrier.containsKey("guest-report.zip")&&!carrier.containsKey("android-character/capture-1.png"));
  need(carrier.containsKey("guest-output/character-logout.json"));String manifest=new String(carrier.get("recovery-manifest.json"),StandardCharsets.UTF_8);need(manifest.contains("omitted_sources")&&manifest.contains("guest-report.zip"));
  for(byte[] bytes:carrier.values())need(!new String(bytes,StandardCharsets.UTF_8).contains("DO_NOT_EXPORT"));need(Files.exists(state.resolve("report.zip"),LinkOption.NOFOLLOW_LINKS));
 }
 static void corruptedCompleted()throws Exception{
  Path run=run();ClientReports.checkpoint(run.toFile(),"{\"phase\":\"save\"}".getBytes(StandardCharsets.UTF_8));Path old=completed(run);
  byte[] original=Files.readAllBytes(old);Files.write(old,Arrays.copyOf(original,original.length-16));need(ClientReports.reports(root.toFile(),8).isEmpty());
  ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1&&!reports.get(0).toPath().equals(old));need(Files.size(old)==original.length-16);
 }
 static void terminalRestart()throws Exception{
  Path run=run();byte[] note=failure("timeout"),log="timeout native startup; no save inferred".getBytes(StandardCharsets.UTF_8);
  Files.write(run.resolve("terminal-failure.json"),note);Files.write(run.resolve("operation.log"),log);
  Files.write(run.resolve("support.zip.part"),new byte[]{1,2});ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1);
  Map<String,byte[]> carrier=unzip(reports.get(0));need(Arrays.equals(carrier.get("android-client-report.json"),note)&&Arrays.equals(carrier.get("operation.log"),log));need(Files.size(run.resolve("support.zip.part"))==2);
 }

 static void corruptedTerminal()throws Exception{
  Path run=run();byte[] note=failure("export_failed"),log=new byte[]{1,2};File initial=ClientReports.retainTerminalFailure(root.toFile(),run.toFile(),note,log);
  Files.write(initial.toPath(),new byte[]{9,8,7});ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1&&!reports.get(0).equals(initial));
  File repaired=reports.get(0);for(int n=0;n<3;n++){ClientReports.recoverAll(root.toFile());reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1&&reports.get(0).equals(repaired));}need(Files.size(initial.toPath())==3);
 }


 static void foreignTerminal()throws Exception{
  Path run=run();byte[] note=failure("current_failure"),log=new byte[]{1,2};Path foreign=run.resolve("coh-interrupted-"+run.getFileName()+".zip");
  try(ZipOutputStream zip=new ZipOutputStream(Files.newOutputStream(foreign))){
    for(String name:new String[]{"android-client-report.json","operation.log","recovery-manifest.json"}){zip.putNextEntry(new ZipEntry(name));zip.write(name.equals("android-client-report.json")?note:name.equals("operation.log")?log:"{\"passed\":true,\"status\":\"passed\"}".getBytes(StandardCharsets.UTF_8));zip.closeEntry();}
  }
  byte[] old=Files.readAllBytes(foreign);File retained=ClientReports.retainTerminalFailure(root.toFile(),run.toFile(),note,log);need(!retained.toPath().equals(foreign)&&Arrays.equals(old,Files.readAllBytes(foreign)));
  need(new String(unzip(retained).get("recovery-manifest.json"),StandardCharsets.UTF_8).contains("\"passed\":false"));
  for(int n=0;n<3;n++)need(retained.equals(ClientReports.retainTerminalFailure(root.toFile(),run.toFile(),note,log)));
 }
 static void optionalFault(String mode)throws Exception{
  Path run=run(),state=state();byte[] note=failure("report_qualification_failed"),log="CURRENT_SESSION ordinary save observed; Android capture incomplete".getBytes(StandardCharsets.UTF_8);
  byte[] checkpoint="{\"session_id\":\"11112222333344445555666677778888\",\"passed\":false,\"save_logout_requested\":true}".getBytes(StandardCharsets.UTF_8);
  ClientReports.checkpoint(run.toFile(),checkpoint);Path source=state.resolve("report.zip");byte[] nativeBytes=new byte[300000];new Random(7).nextBytes(nativeBytes);Files.write(source,nativeBytes);
  Files.write(state.resolve("latest-report.json"),"{\"passed\":false,\"session_id\":\"11112222333344445555666677778888\"}".getBytes(StandardCharsets.UTF_8));
  Path outside=root.resolve("untouched-receipt.txt");Files.write(outside,new byte[]{9});Files.createSymbolicLink(run.resolve("terminal-carrier.txt"),outside);
  Path original=run.resolve("coh-interrupted-"+run.getFileName()+".zip");Files.write(original,new byte[]{7,7});
  final int[] sourceIdentities={0},opened={0};final boolean[] committedBeforeOptional={false};
  if(mode.equals("optional_identity"))ClientReports.setIdentityReader(file->{
    Path path=file.toPath();if(path.equals(source)&&++sourceIdentities[0]>=2)throw new IOException("lstat succeeded initially; later identity failed");
    return new ClientReports.FileIdentity(((Number)Files.getAttribute(path,"unix:nlink",LinkOption.NOFOLLOW_LINKS)).longValue(),Files.getAttribute(path,"unix:dev",LinkOption.NOFOLLOW_LINKS)+":"+Files.getAttribute(path,"unix:ino",LinkOption.NOFOLLOW_LINKS));
  });
  ClientReports.setSourceOpener(path->{
    if(!path.equals(source))return Files.newByteChannel(path,StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS);
    opened[0]++;List<File> compact=ClientReports.reports(root.toFile(),8);need(compact.size()==1);
    Map<String,byte[]> current=unzip(compact.get(0));need(Arrays.equals(current.get("android-client-report.json"),note)&&Arrays.equals(current.get("operation.log"),log)&&Arrays.equals(current.get("android-recovery-checkpoint.json"),checkpoint));committedBeforeOptional[0]=true;
    if(mode.equals("optional_open"))throw new IOException("optional open failed after lstat");
    SeekableByteChannel actual=Files.newByteChannel(path,StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS);
    return new SeekableByteChannel(){int reads;boolean changed;
      public int read(ByteBuffer data)throws IOException{
        reads++;if(mode.equals("optional_read"))throw new IOException("optional read failed after open");
        int n=actual.read(data);
        if(n>0&&!changed){changed=true;if(mode.equals("optional_mutation"))Files.write(path,new byte[]{5});
          if(mode.equals("optional_enrichment"))try(java.util.stream.Stream<Path> directories=Files.list(root.resolve("client/reports"))){
            for(Path directory:(Iterable<Path>)directories::iterator)if(Files.isDirectory(directory))try(java.util.stream.Stream<Path> files=Files.list(directory)){
              for(Path file:(Iterable<Path>)files::iterator)if(file.getFileName().toString().startsWith(".coh-interrupted-")&&file.getFileName().toString().endsWith(".part"))Files.delete(file);
            }
          }
        }return n;
      }
      public int write(ByteBuffer data)throws IOException{return actual.write(data);}public long position()throws IOException{return actual.position();}public SeekableByteChannel position(long at)throws IOException{actual.position(at);return this;}public long size()throws IOException{return actual.size();}public SeekableByteChannel truncate(long count)throws IOException{actual.truncate(count);return this;}public boolean isOpen(){return actual.isOpen();}public void close()throws IOException{actual.close();}
    };
  });
  File carrier=ClientReports.retainTerminalFailure(root.toFile(),run.toFile(),note,log);Map<String,byte[]> retained=unzip(carrier);
  if(!mode.equals("optional_identity"))need(committedBeforeOptional[0]&&opened[0]==1);else need(sourceIdentities[0]>=2);
  need(Arrays.equals(retained.get("android-client-report.json"),note)&&Arrays.equals(retained.get("operation.log"),log)&&Arrays.equals(retained.get("android-recovery-checkpoint.json"),checkpoint));
  String manifest=new String(retained.get("recovery-manifest.json"),StandardCharsets.UTF_8);need(manifest.contains("\"passed\":false")&&manifest.contains("\"enrichment_status\":\"failed\"")&&manifest.contains("guest-report.zip"));need(!retained.containsKey("guest-report.zip"));
  ByteArrayOutputStream export=new ByteArrayOutputStream();need(ClientReports.export(root.toFile(),carrier,export)==Files.size(carrier.toPath()));need(Arrays.equals(export.toByteArray(),Files.readAllBytes(carrier.toPath())));
  byte[] stable=Files.readAllBytes(carrier.toPath());for(int n=0;n<3;n++){ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1&&reports.get(0).equals(carrier)&&Arrays.equals(stable,Files.readAllBytes(carrier.toPath())));}
  need(Arrays.equals(Files.readAllBytes(original),new byte[]{7,7})&&Files.readAllBytes(outside)[0]==9);need(Files.isSymbolicLink(run.resolve("terminal-carrier.txt")));
 }
 static void interruptedOptional(String mode)throws Exception {
  Path run=run();byte[] checkpoint="{\"session_id\":\"11112222333344445555666677778888\",\"phase\":\"saved_kings_row\"}".getBytes(StandardCharsets.UTF_8);ClientReports.checkpoint(run.toFile(),checkpoint);
  Path capture=Files.createDirectories(run.resolve("android-character")).resolve("capture-1.png");Files.write(capture,png);
  Path outside=root.resolve("secret.txt");Files.write(outside,"DO_NOT_EXPORT".getBytes(StandardCharsets.UTF_8));
  if(mode.equals("interrupted_link")){Files.delete(capture);Files.createSymbolicLink(capture,outside);}
  else if(mode.equals("interrupted_oversize")){try(RandomAccessFile huge=new RandomAccessFile(capture.toFile(),"rw")){huge.setLength(4L*1024*1024+1);}}
  else ClientReports.setSourceOpener(path->{
   if(path.equals(capture)){
    List<File> compact=ClientReports.reports(root.toFile(),8);need(compact.size()==1&&Arrays.equals(unzip(compact.get(0)).get("android-recovery-checkpoint.json"),checkpoint));
    throw new IOException("optional capture failed after compact commit");
   }return Files.newByteChannel(path,StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS);
  });
  ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1);Map<String,byte[]> carrier=unzip(reports.get(0));
  need(Arrays.equals(carrier.get("android-recovery-checkpoint.json"),checkpoint)&&!carrier.containsKey("android-character/capture-1.png"));
  String manifest=new String(carrier.get("recovery-manifest.json"),StandardCharsets.UTF_8);need(manifest.contains("interrupted_unverified")&&manifest.contains("omitted_sources")&&manifest.contains("android-character/capture-1.png"));
  for(byte[] bytes:carrier.values())need(!new String(bytes,StandardCharsets.UTF_8).contains("DO_NOT_EXPORT"));
  ByteArrayOutputStream export=new ByteArrayOutputStream();need(ClientReports.export(root.toFile(),reports.get(0),export)>0);
  byte[] stable=Files.readAllBytes(reports.get(0).toPath());ClientReports.recoverAll(root.toFile());need(ClientReports.reports(root.toFile(),8).size()==1&&Arrays.equals(stable,Files.readAllBytes(reports.get(0).toPath())));
  need(Files.exists(capture,LinkOption.NOFOLLOW_LINKS)&&Files.readAllBytes(outside).length==13);
 }
 static void historicalInventory()throws Exception {
  Path old=run();for(int n=0;n<2049;n++)Files.write(old.resolve("unrelated-"+n),new byte[0]);Path current=Files.createDirectory(old.getParent().resolve("1760222000000-0123456789ab"));Path report=completed(current);
  need(ClientReports.reports(root.toFile(),8).size()==1&&ClientReports.reports(root.toFile(),8).get(0).toPath().equals(report));ByteArrayOutputStream exported=new ByteArrayOutputStream();need(ClientReports.export(root.toFile(),report.toFile(),exported)>0);need(Files.exists(old.resolve("unrelated-2048")));
 }
 static void omissionBound()throws Exception {
  Path run=run(),outside=root.resolve("secret.txt");Files.write(outside,"DO_NOT_EXPORT".getBytes());ClientReports.checkpoint(run.toFile(),"{\"phase\":\"saved\"}".getBytes());
  for(String name:new String[]{"android-surface","android-login","android-connected"}){Path dir=Files.createDirectories(run.resolve(name));for(int n=1;n<=256;n++)Files.createSymbolicLink(dir.resolve("capture-"+n+".png"),outside);}
  ClientReports.recoverAll(root.toFile());File report=ClientReports.reports(root.toFile(),8).get(0);Map<String,byte[]> carrier=unzip(report);String manifest=new String(carrier.get("recovery-manifest.json"));need(manifest.contains("additional_sources_omitted")&&manifest.length()<16384&&carrier.size()==2);need(ClientReports.reportStatus(report).equals("recovered"));
 }
 static void provenance()throws Exception {
  Path old=run(),current=Files.createDirectory(old.getParent().resolve("1760222000000-0123456789ab"));Path newer=completed(current);
  String session="11112222333344445555666677778888";byte[] note=("{\"run_id\":\""+old.getFileName()+"\",\"session_id\":\""+session+"\",\"status\":\"failed_report_assembly\",\"passed\":false}").getBytes(StandardCharsets.UTF_8);
  Files.write(old.resolve("coh-interrupted-"+old.getFileName()+".zip"),new byte[]{8});Path guest=state();Files.write(guest.resolve("latest-report.json"),"{\"session_id\":\"99992222333344445555666677778888\"}".getBytes());Files.write(guest.resolve("report.zip"),"FOREIGN_NEW_SESSION".getBytes());
  File repaired=ClientReports.retainTerminalFailure(root.toFile(),old.toFile(),note,new byte[]{1});Map<String,byte[]> carrier=unzip(repaired);need(!carrier.containsKey("guest-report.zip")&&!carrier.containsKey("guest-output/latest-report.json"));
  need(new String(carrier.get("recovery-manifest.json")).contains("guest-report.zip"));List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.get(0).toPath().equals(newer));need(ClientReports.reportStartedUtc(repaired)==1760111000000L);
  for(byte[] bytes:carrier.values())need(!new String(bytes).contains("FOREIGN_NEW_SESSION"));need(Files.readAllBytes(guest.resolve("report.zip")).length==19);
 }
 static void corruptedInterrupted()throws Exception {
  Path run=run();byte[] checkpoint="{\"phase\":\"save\"}".getBytes(StandardCharsets.UTF_8);ClientReports.checkpoint(run.toFile(),checkpoint);
  Path corrupt=run.resolve("coh-interrupted-"+run.getFileName()+".zip");Files.write(corrupt,new byte[]{8,8});ClientReports.recoverAll(root.toFile());
  List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1&&!reports.get(0).toPath().equals(corrupt));File repaired=reports.get(0);byte[] stable=Files.readAllBytes(repaired.toPath());
  for(int i=0;i<3;i++){ClientReports.recoverAll(root.toFile());need(ClientReports.reports(root.toFile(),8).size()==1&&Arrays.equals(stable,Files.readAllBytes(repaired.toPath())));}need(Arrays.equals(Files.readAllBytes(corrupt),new byte[]{8,8}));
 }
 static void partialHistory()throws Exception {
  Path old=run(),outside=root.resolve("foreign.json");Files.write(outside,new byte[]{9});Files.createSymbolicLink(old.resolve("checkpoint.json"),outside);
  Path current=Files.createDirectory(old.getParent().resolve("1760222000000-0123456789ab"));byte[] checkpoint="{\"phase\":\"current\"}".getBytes(StandardCharsets.UTF_8);ClientReports.checkpoint(current.toFile(),checkpoint);
  fails(()->ClientReports.recoverAll(root.toFile()));List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1&&reports.get(0).getParentFile().equals(current.toFile()));need(Arrays.equals(unzip(reports.get(0)).get("android-recovery-checkpoint.json"),checkpoint));need(Files.readAllBytes(outside)[0]==9);
 }
 static void status(String mode)throws Exception {
  Path run=run();Path target=run.resolve("coh-character-reopen-"+run.getFileName()+".zip");String wrapper;
  switch(mode){
   case "status_successful":wrapper="{\"status\":\"passed\",\"passed\":true,\"session_id\":\"11112222333344445555666677778888\"}";break;
   case "status_incomplete":wrapper="{\"status\":\"client_incomplete\",\"passed\":false,\"committed_save_observed\":true}";break;
   case "status_failed":wrapper="{\"status\":\"cleanup_failed\",\"passed\":false}";break;
   case "status_interrupted":wrapper="{\"status\":\"cancelled\",\"passed\":false}";break;
   case "status_finalization_failed":wrapper="{\"status\":\"failed_report_assembly\",\"passed\":false}";break;
   case "status_false_pass":wrapper="{\"status\":\"passed\",\"passed\":false}";break;
   default:wrapper="{\"nested\":{\"status\":\"passed\",\"passed\":true}}";break;
  }
  try(ZipOutputStream zip=new ZipOutputStream(Files.newOutputStream(target))){zip.putNextEntry(new ZipEntry("android-client-report.json"));zip.write(wrapper.getBytes(StandardCharsets.UTF_8));zip.closeEntry();}
  String expected=mode.substring("status_".length());if(expected.equals("false_pass")||expected.equals("nested"))expected="unknown";need(ClientReports.reportStatus(target.toFile()).equals(expected));
 }
 // 0.13.90: what ended the process travels in the recovered export, once, and is never required.
 static void interruptionEvidence()throws Exception{
  Path run=run();ClientReports.checkpoint(run.toFile(),"{\"phase\":\"login\"}".getBytes(StandardCharsets.UTF_8));
  Files.write(run.resolve("operation.log"),"last line the guest said\n".getBytes(StandardCharsets.UTF_8));
  final int[] calls={0};final byte[] evidence="{\"format\":1,\"exit_history\":{\"records\":[{\"reason\":4}]}}".getBytes(StandardCharsets.UTF_8);
  ClientReports.setInterruptionEvidence(()->{calls[0]++;return evidence;});
  ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1&&calls[0]==1);
  Map<String,byte[]> zip=unzip(reports.get(0));
  need(zip.size()==4&&Arrays.equals(zip.get("android-interruption.json"),evidence)
    &&new String(zip.get("operation.log"),StandardCharsets.UTF_8).contains("last line the guest said")
    &&new String(zip.get("recovery-manifest.json"),StandardCharsets.UTF_8).contains("\"enrichment_status\":\"complete\"")
    &&new String(zip.get("android-recovery-checkpoint.json"),StandardCharsets.UTF_8).contains("login"));
  // A second recovery asks nothing again and makes no second carrier.
  ClientReports.recoverAll(root.toFile());need(ClientReports.reports(root.toFile(),8).size()==1&&calls[0]==1);
 }
 static void interruptionEvidenceOptional()throws Exception{
  Path run=run();ClientReports.checkpoint(run.toFile(),"{\"phase\":\"login\"}".getBytes(StandardCharsets.UTF_8));
  ClientReports.setInterruptionEvidence(()->{throw new IllegalStateException("no exit records");});
  ClientReports.recoverAll(root.toFile());List<File> reports=ClientReports.reports(root.toFile(),8);need(reports.size()==1);
  Map<String,byte[]> zip=unzip(reports.get(0));
  need(zip.size()==2&&!zip.containsKey("android-interruption.json")
    &&new String(zip.get("recovery-manifest.json"),StandardCharsets.UTF_8).contains("\"enrichment_status\":\"complete\""));
  // Too large or empty evidence is left out the same way.
  id="1760111000001-0123456789ab";run=run();ClientReports.checkpoint(run.toFile(),"{\"phase\":\"world\"}".getBytes(StandardCharsets.UTF_8));
  ClientReports.setInterruptionEvidence(()->new byte[ClientReports.MAX_INTERRUPTION_BYTES+1]);
  ClientReports.recoverAll(root.toFile());reports=ClientReports.reports(root.toFile(),8);need(reports.size()==2);
  for(File report:reports)need(!unzip(report).containsKey("android-interruption.json"));
  need(!Files.exists(run.resolve("android-interruption.json")));
 }
 // 14.0.16 (Thor 14.0.15): an oversized previous guest report is set aside, recorded, and Play can start again.
 static void huge(Path p,long n)throws Exception{try(RandomAccessFile f=new RandomAccessFile(p.toFile(),"rw")){f.setLength(n);}}
 static void setAside(String mode)throws Exception{
  Path state=state();Path latest=state.resolve("latest-report.json"),aside=state.resolve("oversized-latest-report.json"),record=state.resolve("oversized-guest-output.json");
  byte[] receipt="{\"format\":1,\"action\":\"quittologin\"}".getBytes(StandardCharsets.UTF_8);
  Files.write(state.resolve("character-logout.json"),receipt);
  Files.write(state.resolve("secret-profile.json"),"password".getBytes(StandardCharsets.UTF_8));Files.createDirectories(state.resolve("diagnostic/android-local-login"));
  Files.write(state.resolve("diagnostic/android-local-login/PG_VERSION"),"18".getBytes(StandardCharsets.UTF_8));
  long limit=2L*1024*1024;
  if(mode.equals("setAside")){
   huge(latest,limit+1);
   File report=ClientReports.preservePrevious(root.toFile());Map<String,byte[]> zip=unzip(report);
   need(!Files.exists(latest,LinkOption.NOFOLLOW_LINKS)&&Files.size(aside)==limit+1);
   String text=read(record);need(text.contains("\"name\":\"latest-report.json\"")&&text.contains("\"size_bytes\":"+(limit+1))&&text.contains("\"limit_bytes\":"+limit)&&text.contains("\"session_attribution_verified\":false"));
   need(zip.containsKey("previous-guest/oversized-guest-output.json")&&Arrays.equals(zip.get("previous-guest/character-logout.json"),receipt)
     &&!zip.containsKey("previous-guest/latest-report.json")&&!zip.containsKey("previous-guest/oversized-latest-report.json")&&zip.size()==3);
   // Repeatable: the same carrier, nothing moved again; the profile is untouched.
   need(report.equals(ClientReports.preservePrevious(root.toFile()))&&Files.size(aside)==limit+1);
   need(read(state.resolve("secret-profile.json")).equals("password")&&read(state.resolve("diagnostic/android-local-login/PG_VERSION")).equals("18"));
   // The next session's ordinary report is preserved as before, and a second oversized one takes the one slot.
   Files.delete(state.resolve("oversized-guest-output.json"));Files.delete(state.resolve("character-logout.json"));
   huge(latest,limit+7);File next=ClientReports.preservePrevious(root.toFile());
   need(!next.equals(report)&&Files.size(aside)==limit+7&&read(record).contains("\"size_bytes\":"+(limit+7)));
  } else if(mode.equals("setAsideExact")){
   huge(latest,limit);File report=ClientReports.preservePrevious(root.toFile());
   need(Files.size(latest)==limit&&!Files.exists(aside)&&!Files.exists(record)&&unzip(report).get("previous-guest/latest-report.json").length==limit);
  } else if(mode.equals("setAsideInterrupted")){
   // Interrupted after the record and before the move: the file is still there and still oversized; both are done again.
   huge(latest,limit+3);Files.write(record,"{\"format\":1,\"files\":[]}".getBytes(StandardCharsets.UTF_8));
   File report=ClientReports.preservePrevious(root.toFile());
   need(read(record).contains("\"size_bytes\":"+(limit+3))&&unzip(report).containsKey("previous-guest/oversized-guest-output.json")&&Files.size(aside)==limit+3&&!Files.exists(latest));
   // The second Play: its outputs were retired (the record with them); the set-aside file alone makes no record and no carrier.
   Files.delete(record);Files.delete(state.resolve("character-logout.json"));
   need(ClientReports.preservePrevious(root.toFile())==null&&!Files.exists(record)&&Files.size(aside)==limit+3);
   // ... and the session after that is preserved like any other.
   Files.write(latest,"{\"passed\":true}".getBytes(StandardCharsets.UTF_8));
   Map<String,byte[]> later=unzip(ClientReports.preservePrevious(root.toFile()));
   need(later.containsKey("previous-guest/latest-report.json")&&!later.containsKey("previous-guest/oversized-guest-output.json"));
  } else if(mode.equals("setAsideLink")){
   Path target=root.resolve("elsewhere.json");huge(target,limit+1);Files.createSymbolicLink(latest,target);
   fails(()->ClientReports.preservePrevious(root.toFile()));
   need(Files.isSymbolicLink(latest)&&Files.size(target)==limit+1&&!Files.exists(aside)&&!Files.exists(record));
  } else if(mode.equals("setAsideHardlink")){
   huge(latest,limit+1);Files.createLink(root.resolve("second-name.json"),latest);
   fails(()->ClientReports.preservePrevious(root.toFile()));
   need(Files.exists(latest)&&!Files.exists(aside)&&!Files.exists(record));
  } else if(mode.equals("setAsideDirectory")){
   Files.createDirectories(latest);fails(()->ClientReports.preservePrevious(root.toFile()));need(Files.isDirectory(latest)&&!Files.exists(aside));
  } else {
   // An unsafe thing already in the slot is never replaced.
   huge(latest,limit+1);Files.createSymbolicLink(aside,root.resolve("nowhere"));
   fails(()->ClientReports.preservePrevious(root.toFile()));need(Files.size(latest)==limit+1&&Files.isSymbolicLink(aside));
  }
 }
 public static void main(String[] a)throws Exception {
  root=Paths.get(a[1]);if(a[0].startsWith("setAside"))setAside(a[0]);else if(a[0].equals("interruptionEvidence"))interruptionEvidence();else if(a[0].equals("interruptionEvidenceOptional"))interruptionEvidenceOptional();else if(a[0].startsWith("interrupted_"))interruptedOptional(a[0]);else if(a[0].equals("historicalInventory"))historicalInventory();else if(a[0].equals("omissionBound"))omissionBound();else if(a[0].equals("provenance"))provenance();else if(a[0].equals("corruptedInterrupted"))corruptedInterrupted();else if(a[0].equals("partialHistory"))partialHistory();else if(a[0].startsWith("status_"))status(a[0]);else switch(a[0]){case "foreignTerminal":foreignTerminal();break;case "optional_open":case "optional_read":case "optional_mutation":case "optional_identity":case "optional_enrichment":optionalFault(a[0]);break;case "corruptedTerminal":corruptedTerminal();break;case "terminalRestart":terminalRestart();break;case "corruptedCompleted":corruptedCompleted();break;case "terminalUnsafe":terminalUnsafe();break;case "timeout":case "capture_failure":case "failed_validation":terminal(a[0]);break;case "checkpoint":checkpoint();break;case "preserve":preserve();break;case "empty":empty();break;case "inventory":inventory();break;case "export":export();break;case "stream":stream();break;case "changed":changed();break;case "ancestor":ancestor();break;case "pngs":pngs();break;case "bounds":bounds();break;case "completed":completed();break;case "captureLimit":captureLimit();break;case "checkpointLink":checkpointLink();break;case "injected":injected();break;case "badIdentity":badIdentity();break;case "cancelled":cancelled();break;case "outputFailure":outputFailure();break;case "captureBytes":captureBytes();break;case "excessiveInventory":excessiveInventory();break;default:links(a[0]);}System.out.println("PASS");
 }
}
'''

class ClientReportRecoveryJavaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build=tempfile.TemporaryDirectory(prefix='coh-recovery-java-')
        cls.addClassCleanup(cls.build.cleanup)
        host=Path(cls.build.name)/'ReportsHost.java'
        host.write_text(HARNESS)
        subprocess.run(['java','-m','jdk.compiler/com.sun.tools.javac.Main','--release','8','-d',cls.build.name,str(JAVA),str(host)],check=True,capture_output=True,text=True)

    def scenario(self, name):
        with tempfile.TemporaryDirectory(prefix='coh-report-case-') as case:
            result=subprocess.run(['java','-cp',self.build.name,'io.github.russianranger.cohclientinteractive.ReportsHost',name,case],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('PASS',result.stdout)

for _name in ('setAside','setAsideExact','setAsideInterrupted','setAsideLink','setAsideHardlink','setAsideDirectory','setAsideSlot','interruptionEvidence','interruptionEvidenceOptional','interrupted_link','interrupted_oversize','interrupted_open','partialHistory','corruptedInterrupted','provenance','historicalInventory','omissionBound','status_successful','status_incomplete','status_failed','status_interrupted','status_finalization_failed','status_false_pass','status_nested','foreignTerminal','optional_open','optional_read','optional_mutation','optional_identity','optional_enrichment','corruptedTerminal','timeout','capture_failure','failed_validation','terminalUnsafe','corruptedCompleted','terminalRestart','checkpoint','preserve','empty','inventory','export','stream','changed','symlink','hardlink','directory','fifo','ancestor','pngs','bounds','completed','captureLimit','checkpointLink','injected','badIdentity','cancelled','outputFailure','captureBytes','excessiveInventory'):
    setattr(ClientReportRecoveryJavaTests,'test_'+_name,lambda self,name=_name:self.scenario(name))

if __name__=='__main__':unittest.main()
