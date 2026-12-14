package io.github.russianranger.cohdiagnostic;

import android.app.ActivityManager;
import android.content.Context;
import android.os.SystemClock;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.security.MessageDigest;
import java.util.*;

/** Android adapter for an independently versioned, APK-pinned pack release (the asset pack, the navigation maps). */
public final class AssetPackStore {
    /** One kind of pack: its runtime-manifest record, the APK's copy of its descriptor, its id and private folder. */
    public static final class Kind {
        public final String runtimeKey,descriptorAsset,id,directory,label;
        /** Whether its runtime/ files are also runtime inventory files (installed by runtime setup). */
        public final boolean runtimeFiles;
        Kind(String runtimeKey,String descriptorAsset,String id,String directory,String label,boolean runtimeFiles){
            this.runtimeKey=runtimeKey;this.descriptorAsset=descriptorAsset;this.id=id;this.directory=directory;
            this.label=label;this.runtimeFiles=runtimeFiles;
        }
    }
    public static final Kind ASSETS=new Kind("external_asset_pack","runtime/asset-pack-manifest.json","coh-assets","asset-packs","Assets",true);
    /** Owner, 2026-11-09: every zone's navigation map (native beacon graph), imported like the asset pack.
     *  Optional: a session binds its verified objects for the guest, which installs each zone's map when it starts. */
    public static final Kind NAVIGATION_MAPS=new Kind("navigation_map_pack","runtime/navigation-maps-manifest.json",
            "coh-navigation-maps","navigation-packs","Navigation maps",false);
    private final AssetPackArchive archive;
    private final SetupMemoryGuard guard;
    private final File base;
    private final int volumeCount;
    public final Kind kind;
    public final String version;
    public AssetPackStore(Context context,JSONObject runtime,AssetPackArchive.Check check,
            AssetPackArchive.Progress progress) throws Exception {
        this(context,runtime,ASSETS,check,progress);
    }
    public AssetPackStore(Context context,JSONObject runtime,Kind kind,AssetPackArchive.Check check,
            AssetPackArchive.Progress progress) throws Exception {
        this.kind=kind;
        JSONObject expected=runtime.getJSONObject(kind.runtimeKey);
        byte[] raw;
        try(InputStream input=context.getAssets().open(kind.descriptorAsset)){raw=bounded(input,1024*1024);}
        JSONObject descriptor=new JSONObject(new String(raw,StandardCharsets.UTF_8));
        version=descriptor.getString("version");
        if(descriptor.getInt("format")!=1||!kind.id.equals(descriptor.getString("id"))
                ||!version.matches("[0-9]+\\.[0-9]+\\.[0-9]+")||expected.getInt("format")!=1
                ||!expected.getString("id").equals(descriptor.getString("id"))
                ||!expected.getString("version").equals(version)||expected.getLong("manifest_bytes")!=raw.length
                ||!expected.getString("manifest_sha256").equals(hex(MessageDigest.getInstance("SHA-256").digest(raw))))
            throw new IOException("The APK asset pack descriptor is inconsistent");
        Map<String,AssetPackArchive.Pin> files=new TreeMap<>();JSONObject manifestFiles=descriptor.getJSONObject("files");
        for(Iterator<String> names=manifestFiles.keys();names.hasNext();) {
            String name=names.next();JSONObject pin=manifestFiles.getJSONObject(name);
            files.put(name,new AssetPackArchive.Pin(pin.getLong("bytes"),pin.getString("sha256")));
            if(kind.runtimeFiles&&name.startsWith("runtime/")) {
                JSONObject runtimeFiles=runtime.getJSONObject("files");String runtimeName=name.substring(8);
                if(!runtimeFiles.has(runtimeName))throw new IOException("Asset is absent from runtime inventory: "+name);
                JSONObject runtimePin=runtimeFiles.getJSONObject(runtimeName);
                if(runtimePin.getLong("bytes")!=pin.getLong("bytes")||!runtimePin.getString("sha256").equals(pin.getString("sha256")))
                    throw new IOException("Asset and runtime pins differ: "+name);
            }
        }
        Map<String,Set<String>> volumes=new TreeMap<>();JSONObject entries=descriptor.getJSONObject("volumes");
        for(Iterator<String> names=entries.keys();names.hasNext();) {
            String name=names.next();JSONArray array=entries.getJSONArray(name);Set<String> members=new TreeSet<>();
            for(int i=0;i<array.length();i++)if(!members.add(array.getString(i)))throw new IOException("Duplicate asset volume member");
            volumes.put(name,members);
        }
        volumeCount=volumes.size();
        ActivityManager manager=(ActivityManager)context.getSystemService(Context.ACTIVITY_SERVICE);
        ActivityManager.MemoryInfo memory=new ActivityManager.MemoryInfo();Runtime vm=Runtime.getRuntime();
        guard=new SetupMemoryGuard(()->{
            if(manager==null)throw new IOException("Android memory service is unavailable");
            manager.getMemoryInfo(memory);
            return new SetupMemoryGuard.Sample(memory.availMem,memory.totalMem,memory.threshold,memory.lowMemory,vm.totalMemory()-vm.freeMemory(),vm.maxMemory());
        },SystemClock::uptimeMillis,Thread::sleep,check::check,paused->{if(paused)progress.update("Waiting for memory; previous assets are preserved",0,0);});
        base=new File(context.getFilesDir().getCanonicalFile(),kind.directory);
        archive=new AssetPackArchive(base,raw,files,volumes,check,
                new AssetPackArchive.Io(){
                    public void before()throws IOException{guard.beforeIo();}
                    public void read(long bytes)throws IOException{guard.read(bytes);}
                    public void written(long bytes,AssetPackArchive.Sync sync)throws IOException{guard.written(bytes,sync::sync);}
                    public void synced(){guard.synced();}
                },progress);
    }
    public boolean contains(String path){return archive.contains(path);}
    /** The verified objects, named by SHA-256 (the guest checks each against the APK's descriptor before use). */
    public File objects()throws IOException{if(!isAccepted())throw new IOException(status());return new File(base,"objects");}
    /** 0.13.96: the objects of a pack some of whose parts are imported, or null when none is. A pack that
     *  gains parts in a new version (mission maps beside the zones') keeps the parts of the version before:
     *  objects are named by SHA-256 and were verified when they were imported. The guest checks every
     *  object it uses against the APK's descriptor again, so a session may bind them before the rest arrives. */
    public File objectsOfImportedParts()throws IOException{
        if(isAccepted())return new File(base,"objects");
        return archive.missingVolumes().size()<volumeCount?new File(base,"objects"):null;
    }
    public boolean isAccepted()throws IOException{return archive.isAccepted();}
    public List<String> missingVolumes()throws IOException{return archive.missingVolumes();}
    public File resolve(String path)throws IOException{return archive.resolve(path);}
    public InputStream open(String path)throws IOException{return archive.open(path);}
    public String importVolume(InputStream input)throws IOException{String volume=archive.importVolume(input,guard::admit);guard.finishWrites();return volume;}
    public JSONObject receipt()throws Exception {
        return new JSONObject().put("format",1).put("id",kind.id).put("version",version).put("manifest_sha256",archive.descriptorHash())
                .put("complete",archive.isAccepted()).put("missing_parts",new JSONArray(archive.missingVolumes()))
                .put("memory_control",new JSONObject(guard.receipt()));
    }
    public String status()throws IOException {
        return kind.label+" "+version+(isAccepted()?" verified; reusable with this APK":" — import "+String.join(", ",missingVolumes())+" part(s)");
    }
    /** Small receipt and size checks only; callers keep this off the UI thread. */
    public static String status(Context context) {
        return status(context,ASSETS);
    }
    /** As status(Context), for any pack kind. */
    public static String status(Context context,Kind kind) {
        try {
            byte[] raw;
            try(InputStream in=context.getAssets().open(kind.descriptorAsset)){raw=bounded(in,1024*1024);}
            JSONObject descriptor=new JSONObject(new String(raw,StandardCharsets.UTF_8));
            String version=descriptor.getString("version"),hash=hex(MessageDigest.getInstance("SHA-256").digest(raw));
            File base=new File(context.getFilesDir().getCanonicalFile(),kind.directory);
            if(!base.getCanonicalFile().equals(base.getAbsoluteFile()))throw new IOException("Unsafe asset storage path");
            File receipt=new File(base,"accepted/"+hash+".json");
            JSONObject files=descriptor.getJSONObject("files"),volumes=descriptor.getJSONObject("volumes");
            List<String> missing=new ArrayList<>();
            for(Iterator<String> names=volumes.keys();names.hasNext();) {
                String name=names.next();JSONArray members=volumes.getJSONArray(name);
                for(int i=0;i<members.length();i++) {
                    JSONObject pin=files.getJSONObject(members.getString(i));String digest=pin.getString("sha256");
                    if(!digest.matches("[0-9a-f]{64}"))throw new IOException("Invalid asset identity");
                    File object=new File(base,"objects/"+digest);
                    if(!object.getCanonicalFile().equals(object.getAbsoluteFile())||!Files.isRegularFile(object.toPath(),LinkOption.NOFOLLOW_LINKS)||object.length()!=pin.getLong("bytes")){missing.add(name);break;}
                }
            }
            boolean accepted=false;
            if(missing.isEmpty()&&receipt.getCanonicalFile().equals(receipt.getAbsoluteFile())&&Files.isRegularFile(receipt.toPath(),LinkOption.NOFOLLOW_LINKS)&&receipt.length()==raw.length)
                try(InputStream in=Files.newInputStream(receipt.toPath(),LinkOption.NOFOLLOW_LINKS)){accepted=Arrays.equals(raw,bounded(in,1024*1024));}
            if(!accepted&&!missing.isEmpty()&&missing.size()<volumes.length()){
                // 0.13.96: a pack that gained parts keeps the ones already imported (the zone maps) in use.
                List<String> parts=new ArrayList<>();for(String name:missing)parts.add(partFile(kind,version,name));
                return kind.label+" "+version+" · imported parts are in use; still to import: "+String.join(", ",parts);
            }
            return kind.label+" "+version+(accepted?" · verified; reusable with this APK":missing.isEmpty()?" · import a compatible part to finish verification":" · import "+String.join(", ",missing)+" part(s)");
        } catch(FileNotFoundException absent){return kind==ASSETS?"Assets are bundled in this APK":kind.label+": none in this APK";}
        catch(Exception failure){return "Asset pack status unavailable: "+failure.getMessage();}
    }
    /**
     * 14.0.8 (owner, 2026-12-13): every part of a pack on a line of its own, by the file name it has on
     * the GitHub release, marked imported or not. Starts with a newline; empty when the APK has no
     * such pack or the list cannot be made. The same small checks as status(); off the UI thread.
     */
    public static String checklist(Context context,Kind kind) {
        try {
            byte[] raw;
            try(InputStream in=context.getAssets().open(kind.descriptorAsset)){raw=bounded(in,1024*1024);}
            JSONObject descriptor=new JSONObject(new String(raw,StandardCharsets.UTF_8));
            String version=descriptor.getString("version");
            File base=new File(context.getFilesDir().getCanonicalFile(),kind.directory);
            if(!base.getCanonicalFile().equals(base.getAbsoluteFile()))return "";
            JSONObject files=descriptor.getJSONObject("files"),volumes=descriptor.getJSONObject("volumes");
            List<String> names=new ArrayList<>();for(Iterator<String> keys=volumes.keys();keys.hasNext();)names.add(keys.next());
            names.sort((a,b)->{int x=volumeRank(a),y=volumeRank(b);return x!=y?Integer.compare(x,y):a.compareTo(b);});
            StringBuilder out=new StringBuilder();int have=0;
            for(String name:names){
                JSONArray members=volumes.getJSONArray(name);boolean present=true;
                for(int i=0;i<members.length()&&present;i++){
                    JSONObject pin=files.getJSONObject(members.getString(i));String digest=pin.getString("sha256");
                    if(!digest.matches("[0-9a-f]{64}"))return "";
                    File object=new File(base,"objects/"+digest);
                    present=object.getCanonicalFile().equals(object.getAbsoluteFile())&&Files.isRegularFile(object.toPath(),LinkOption.NOFOLLOW_LINKS)&&object.length()==pin.getLong("bytes");
                }
                if(present)have++;
                out.append("\n").append(checklistLine(releaseFile(kind,version,name),present));
            }
            return "\n"+have+" of "+names.size()+" parts imported:"+out;
        } catch(Exception failure){return "";}
    }
    static String checklistLine(String file,boolean imported){return (imported?"  \u2714 ":"  \u2718 ")+file+(imported?" · imported":" · NOT imported yet");}
    /** Base, Audio, Zones, Reference; then anything else (the navigation parts) by name. */
    static int volumeRank(String volume){
        switch(volume){case "base":return 0;case "audio":return 1;case "zones":return 2;case "reference":return 3;default:return 4;}
    }
    /** A volume's file name on its GitHub release: COH-Assets-1.0.0-Base.zip, COH-Navigation-Maps-1.2.0-Part-1.zip. */
    static String releaseFile(Kind kind,String version,String volume){
        if(kind==NAVIGATION_MAPS)return partFile(kind,version,volume);
        if(!volume.matches("[a-z][a-z0-9]{0,30}"))return volume;
        return "COH-Assets-"+version+"-"+Character.toUpperCase(volume.charAt(0))+volume.substring(1)+".zip";
    }
    /** A navigation map volume's release file name (package_navigation_maps.volume_filename); any other volume's own name. */
    static String partFile(Kind kind,String version,String volume){
        if(kind!=NAVIGATION_MAPS)return volume;
        if(volume.equals("maps"))return "COH-Navigation-Maps-"+version+".zip";
        return volume.matches("maps-[1-9][0-9]?")?"COH-Navigation-Maps-"+version+"-Part-"+volume.substring(5)+".zip":volume;
    }
    private static byte[] bounded(InputStream in,int limit)throws IOException {
        ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] buffer=new byte[8192];int n;
        while((n=in.read(buffer))!=-1){if(out.size()+n>limit)throw new IOException("Asset metadata exceeds its bound");out.write(buffer,0,n);}return out.toByteArray();
    }
    private static String hex(byte[] bytes){StringBuilder out=new StringBuilder();for(byte b:bytes){out.append(Character.forDigit((b>>>4)&15,16));out.append(Character.forDigit(b&15,16));}return out.toString();}
}
