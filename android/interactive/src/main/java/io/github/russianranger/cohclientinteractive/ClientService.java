package io.github.russianranger.cohclientinteractive;

import android.app.*;
import android.content.*;
import android.os.*;
import java.io.File;
import java.io.IOException;
import java.io.InterruptedIOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;
import org.json.JSONArray;
import org.json.JSONObject;

/** Foreground ownership for runtime setup, verified asset import and bounded client startup. */
public final class ClientService extends Service {
    public static final String SETUP="coh.client.SETUP", RUN="coh.client.RUN", CREATE="coh.client.CREATE", RESUME_FIRST_CREATION="coh.client.RESUME_FIRST_CREATION", IMPORT="coh.client.IMPORT", STOP="coh.client.STOP", FINISH="coh.client.FINISH", STORAGE_SCAN="coh.client.STORAGE_SCAN", STORAGE_CLEAN="coh.client.STORAGE_CLEAN", EXPORT_REPORT="coh.client.EXPORT_REPORT", RECOVER_REPORTS="coh.client.RECOVER_REPORTS";
    public static final String EXTRA_STARTUP_UI_ACTION_ELAPSED_REALTIME="coh.client.STARTUP_UI_ACTION_ELAPSED_REALTIME";
    /** 14.0.1 (StorageSweep): one scan, then the removal of the ticked items of that scan ("sweep_plan", "sweep_items"). */
    public static final String STORAGE_SWEEP="coh.client.STORAGE_SWEEP", STORAGE_SWEEP_REMOVE="coh.client.STORAGE_SWEEP_REMOVE";
    private volatile StorageSweep.Plan sweepPlan;
    private volatile List<String> sweepFailures=Collections.emptyList();
    /** The last scan's plan (less what has been removed since), or null: scan first. */
    public StorageSweep.Plan sweepPlan(){return sweepPlan;}
    /** What the last removal could not remove (empty after a scan). */
    public List<String> sweepFailures(){return sweepFailures;}
    private static final String CHANNEL="client", PREFS="client_ui";
    private static final int NOTICE=61;
    public interface Listener { void onState(State state); void onFrame(int[] pixels,int width,int height,long sequence); }
    public static final class State {
        public final boolean busy, blocked, inputReady, finishing, characterSaved, canReturnGround, canSaveLogout;
        public final long inputSent, inputFailed, readyDeadlineUptimeMillis, saveDeadlineUptimeMillis, movementDeadlineUptimeMillis;
        public final String stage, detail, session, log, sessionPhase;
        public final File report;
        public final int certified;
        public final boolean storageBusy, reportExporting;
        public final StorageAudit.Plan storagePlan;
        public final String storageStatus;
        public final File storageReport;
        public final ClientRuntime.ProfileState profileState;
        public final String profileNote;
        State(boolean busy,boolean blocked,String stage,String detail,String session,String log,File report,int certified,boolean inputReady,boolean finishing,boolean characterSaved,boolean canReturnGround,boolean canSaveLogout,long inputSent,long inputFailed,long deadline,String phase,long saveDeadline,long movementDeadline,boolean storageBusy,boolean reportExporting,StorageAudit.Plan storagePlan,String storageStatus,File storageReport,ClientRuntime.ProfileState profileState,String profileNote) {
            this.busy=busy;this.blocked=blocked;this.stage=stage;this.detail=detail;this.session=session;this.log=log;this.report=report;this.certified=certified;this.inputReady=inputReady;this.finishing=finishing;
            this.characterSaved=characterSaved;this.canReturnGround=canReturnGround;this.canSaveLogout=canSaveLogout;this.inputSent=inputSent;this.inputFailed=inputFailed;this.readyDeadlineUptimeMillis=deadline;this.sessionPhase=phase;this.saveDeadlineUptimeMillis=saveDeadline;this.movementDeadlineUptimeMillis=movementDeadline;
            this.storageBusy=storageBusy;this.reportExporting=reportExporting;this.storagePlan=storagePlan;this.storageStatus=storageStatus;this.storageReport=storageReport;
            this.profileState=profileState;this.profileNote=profileNote;
        }
    }
    public final class LocalBinder extends Binder { public ClientService service(){return ClientService.this;} }
    private final LocalBinder binder=new LocalBinder();
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Runnable sessionDeadlineTick=new Runnable(){@Override public void run(){
        if(destroyed)return;
        refreshFinishedSetup();
        ClientRuntime active=runtime;if(busy&&active!=null)active.enforceSessionDeadlines();
        main.postDelayed(this,1000);
    }};
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final List<Listener> listeners=new ArrayList<>();
    private final AtomicBoolean framePending=new AtomicBoolean();
    private final StringBuilder logs=new StringBuilder();
    private volatile ClientRuntime runtime;
    private volatile boolean busy, stopping, destroyed;
    /** Android 15 ended the foreground state of the operation that is running (onTimeout). */
    private volatile boolean timedOut;
    private boolean storageBusy, reportExporting;
    private Object exportOwner;
    private static final AtomicBoolean reportProviderOpening=new AtomicBoolean();
    private StorageAudit.Plan storagePlan;
    private String storageStatus="Scan storage after the current test has finished.";
    private File storageReport;
    private final AtomicBoolean storageStopRequested=new AtomicBoolean();
    private volatile byte[] storageRecoveryReserve;
    private volatile byte[] setupRecoveryReserve;
    private volatile boolean setupWorkerOwnsWake;
    private boolean waitingForSetupFinalization;
    private volatile File setupFailureReport;
    private long setupStartedUtc, lastSetupCheckpointUptime;
    private String lastSetupPhase="";
    private String setupAppVersion="unknown",setupAppId="";
    private static final String SETUP_PREFS="runtime_setup_ui";
    private static final int MAX_SETUP_EVIDENCE=16384;
    private ClientRuntime.ProfileState profileState=ClientRuntime.ProfileState.PRESERVE;
    private String profileNote="Checking the saved profile…";
    private boolean blocked, uiVisible, inputReady, finishing, characterSaved, canReturnGround, canSaveLogout;
    private long inputSent, inputFailed, readyDeadlineUptimeMillis, saveDeadlineUptimeMillis, movementDeadlineUptimeMillis;
    private String sessionPhase="menu";
    private String stage="Ready", detail="Set up the runtime, import the reviewed assets, then launch CoH.", session="";
    private File report;
    private int certified;
    private static final class Frame {
        final int[] pixels; final int width, height; final long sequence;
        Frame(int[] pixels,int width,int height,long sequence){this.pixels=pixels;this.width=width;this.height=height;this.sequence=sequence;}
    }
    private volatile Frame frame;
    private final Map<String,Integer> certificationErrors=new LinkedHashMap<>();
    private PowerManager.WakeLock wake;
    private final BroadcastReceiver screenReceiver=new BroadcastReceiver(){
        @Override public void onReceive(Context context,Intent intent){ lifecycle("screen_event="+intent.getAction()); if(Intent.ACTION_SCREEN_OFF.equals(intent.getAction()))discardPendingInputs(); }
    };
    @Override public void onCreate(){
        super.onCreate();ClientCrash.install(this);main.post(sessionDeadlineTick);
        // odin3: the device's own facts, once per service start, where adb can read them without an export.
        try{android.util.Log.i("CohDevice",ClientDevice.readings(this).toString());}catch(RuntimeException ignored){}
        NotificationManager manager=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL,"CoH saved character",NotificationManager.IMPORTANCE_LOW));
        ClientRuntime.initializeReportStorage();
        blocked=ClientRuntime.cleanupBlocked(this);
        SharedPreferences p=getSharedPreferences(PREFS,MODE_PRIVATE);
        if(p.getBoolean("was_busy",false)){stage="Previous test interrupted";detail="The previous operation did not complete. Review its report before starting another test.";}
        else {stage=p.getString("stage",stage);detail=p.getString("detail",detail);
            certified=p.getInt("certified",0);inputSent=p.getLong("input_sent",0);inputFailed=p.getLong("input_failed",0);}
        String saved=p.getString("report",null);
        if(saved!=null){try{File f=new File(saved).getCanonicalFile();if(f.isFile()&&f.getPath().startsWith(getFilesDir().getCanonicalPath()+File.separator))report=f;}catch(Exception ignored){}}
        try{List<File> retained=retainedReports();if(!retained.isEmpty())report=retained.get(0);}catch(IOException ignored){}
        if(p.getBoolean("export_busy",false)){stage="Report export interrupted";detail="The private report is retained. Choose it in Reports and export again.";p.edit().putBoolean("export_busy",false).commit();}
        recoverSetupOperation();
        SharedPreferences storage=getSharedPreferences("storage_ui",MODE_PRIVATE);
        String storagePath=storage.getString("report",null);
        if(storagePath!=null)try{File f=new File(storagePath);File parent=new File(getCacheDir().getCanonicalFile(),"storage-tools");if(Files.isRegularFile(f.toPath(),LinkOption.NOFOLLOW_LINKS)&&f.getCanonicalFile().getParentFile().equals(parent))storageReport=f;}catch(Exception ignored){}
        storageStatus=storage.getString("status",storageStatus);
        recoverStorageOperation(storage);
        refreshProfileState();
        if(blocked){stage="Cleanup needs attention";detail="Force-stop COH Character Reopen in Android settings, then reopen it before starting more work.";}
        IntentFilter f=new IntentFilter();f.addAction(Intent.ACTION_SCREEN_OFF);f.addAction(Intent.ACTION_SCREEN_ON);
        if(Build.VERSION.SDK_INT>=33)registerReceiver(screenReceiver,f,Context.RECEIVER_NOT_EXPORTED);else registerReceiver(screenReceiver,f);
    }
    @Override public IBinder onBind(Intent intent){return binder;}
    public void addListener(Listener listener){listeners.add(listener);listener.onState(snapshot());deliverFrame(listener);}
    public void removeListener(Listener listener){listeners.remove(listener);}
    public void setUiVisible(boolean visible){uiVisible=visible;ClientRuntime active=runtime;if(active!=null){active.setUiVisible(visible);active.noteAppVisibility(visible);}if(visible&&active!=null)active.appSeen();if(!visible)discardPendingInputs();lifecycle("activity_visible="+visible);}
    private void discardPendingInputs(){ClientRuntime active=runtime;if(active!=null)active.discardPendingInputs(session);}
    public boolean sendKey(String selectedSession,int keysym,boolean down){
        ClientRuntime active=runtime;return busy&&uiVisible&&inputReady&&active!=null&&session.equals(selectedSession)
                &&active.sendKey(selectedSession,keysym,down);
    }
    public boolean sendText(String selectedSession,String value,boolean replace){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null
                &&session.equals(selectedSession)&&ClientInput.validText(value)&&active.sendText(selectedSession,value,replace);
    }
    public boolean sendPointer(String selectedSession,int x,int y,int mask){
        ClientRuntime active=runtime;return busy&&uiVisible&&inputReady&&active!=null&&session.equals(selectedSession)
                &&active.sendPointer(selectedSession,x,y,mask);
    }
    public boolean sendWheel(String selectedSession,int x,int y,boolean up){
        ClientRuntime active=runtime;return busy&&uiVisible&&inputReady&&active!=null&&session.equals(selectedSession)
                &&active.sendWheel(selectedSession,x,y,up);
    }
    /** Keyboard dialog, chat mode (0.13.99). */
    public boolean sendChatLine(String selectedSession,String line){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null
                &&session.equals(selectedSession)&&ClientInput.validChatLine(line)&&active.sendChatLine(selectedSession,line);
    }
    public boolean requestEnter(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null
                &&active.requestEnter(session);
    }
    public boolean isPerformanceCommandPending(){
        ClientRuntime active=runtime;return active!=null&&active.isPerformanceCommandPending();
    }
    public boolean canSendPerformanceCommand(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null
                &&active.canSendPerformanceCommand();
    }
    public boolean requestPerformanceCommand(ClientInput.PerformanceCommand command){
        ClientRuntime active=runtime;
        return command!=null&&canSendPerformanceCommand()&&active!=null&&active.requestPerformanceCommand(command);
    }
    /** Commands tab (0.13.95). */
    public boolean canSendGameCommand(ClientCommands.Command command){
        ClientRuntime active=runtime;
        return command!=null&&busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null
                &&active.canSendGameCommand(command);
    }
    public boolean requestGameCommand(ClientCommands.Command command,String name){
        ClientRuntime active=runtime;
        return canSendGameCommand(command)&&active!=null&&active.requestGameCommand(command,name);
    }
    public boolean supergroupBasesActive(){ClientRuntime active=runtime;return active!=null&&active.supergroupBasesActive();}
    public String zoningStatus(){ClientRuntime active=runtime;return active==null?"Start Play to begin in your saved zone.":active.zoningStatus();}
    public int zoningCurrentMap(){ClientRuntime active=runtime;return active==null?0:active.zoningCurrentMap();}
    public boolean canPrepareZoning(){ClientRuntime active=runtime;return busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null&&active.canPrepareZoning();}
    public boolean canTravelZoning(){ClientRuntime active=runtime;return busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null&&active.canTravelZoning();}
    public boolean canRequestZoning(){ClientRuntime active=runtime;return busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null&&active.canRequestZoning();}
    public boolean requestZoning(){ClientRuntime active=runtime;return canRequestZoning()&&active!=null&&active.requestZoning();}
    public boolean requestPrepareZoning(){ClientRuntime active=runtime;return canPrepareZoning()&&active!=null&&active.requestPrepareZoning();}
    public boolean requestTravelZoning(){ClientRuntime active=runtime;return canTravelZoning()&&active!=null&&active.requestTravelZoning();}
    public void releaseAllInputs(String selectedSession){ClientRuntime active=runtime;if(active!=null)active.discardPendingInputs(selectedSession);}
    /** Our own text dialog keeps the queued target-field tap before releasing held input. */
    public void releaseInput(String selectedSession){ClientRuntime active=runtime;if(active!=null)active.releaseAllInputs(selectedSession);}
    public boolean requestReturnToSafeGround(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&canReturnGround&&active!=null&&active.requestReturnToSafeGround();
    }
    public boolean requestSaveLogout(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&canSaveLogout&&active!=null&&active.requestSaveLogout();
    }
    public boolean canRequestSaveLogout(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&canSaveLogout&&active!=null&&active.canRequestSaveLogout();
    }
    public boolean canCaptureContact(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.canCaptureContact();
    }
    public boolean canStartManualTest(){ClientRuntime r=runtime;return busy&&uiVisible&&r!=null&&r.canStartManualTest();}
    public boolean manualTestActive(){ClientRuntime r=runtime;return busy&&r!=null&&r.manualTestActive();}
    public boolean startManualTest(){ClientRuntime r=runtime;return busy&&uiVisible&&r!=null&&r.startManualTest();}
    public boolean stopManualTest(){ClientRuntime r=runtime;return busy&&r!=null&&r.stopManualTest();}
    public boolean needsSurfaceCapture(){ClientRuntime r=runtime;return busy&&r!=null&&r.needsSurfaceCapture();}
    public boolean requestContactCapture(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.requestContactCapture();
    }
    public boolean canCaptureTask(boolean completed){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.canCaptureTask(completed);
    }
    public boolean canOpenTaskContact(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.canOpenTaskContact();
    }
    public boolean requestOpenTaskContact(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.requestOpenTaskContact();
    }
    public boolean requestTaskCapture(boolean completed){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.requestTaskCapture(completed);
    }
    public boolean canCompleteAcceptedTask(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.canCompleteAcceptedTask();
    }
    public boolean requestCompleteAcceptedTask(){
        ClientRuntime active=runtime;
        return busy&&uiVisible&&inputReady&&active!=null&&active.requestCompleteAcceptedTask();
    }
    public boolean finish(String selectedSession){return session.equals(selectedSession)&&requestFinish();}
    public boolean requestFinish(){
        ClientRuntime active=runtime;
        if(!busy||stopping||finishing||active==null||!active.requestFinish())return false;
        inputReady=false;finishing=true;stage="Finishing session";
        detail="Releasing input and closing the saved client. Cleanup and evidence export follow.";
        publish();notifyStatus();return true;
    }
    private void lifecycle(String event){ClientRuntime r=runtime;if(r!=null&&busy)r.recordLifecycle(event);}
    /**
     * Android 15 lets a dataSync foreground service of an app that targets it run six hours in 24 while
     * the app is in the background. Then the system calls this, and ends the app some seconds later if
     * the service is still in the foreground state. The Thor's Android 13 never calls it. (No @Override:
     * the method exists from API 35 on, and this source is also compiled against older API levels.)
     *
     * What is done in those seconds: the event is recorded, the session is asked to stop the orderly way
     * (as the Stop button does), and the service leaves the foreground state at once. It stays a started
     * service, with its wake lock, so the stop runs on for as long as Android lets the process live; the
     * operation's own end then stops the service as after any stop.
     */
    public void onTimeout(int startId,int fgsType){
        android.util.Log.w("CohClient","foreground_service_timeout type="+fgsType+" start_id="+startId+" busy="+busy+" ui_visible="+uiVisible);
        try{
            lifecycle("foreground_service_timeout type="+fgsType+" ui_visible="+uiVisible);
            if(storageBusy)storageStopRequested.set(true);
            ClientRuntime r=runtime;
            if(busy&&!stopping&&r!=null&&r.requestStop())stopping=true;
            if(busy||storageBusy||reportExporting){timedOut=true;stage="Stopped by Android";detail=timeoutDetail(busy&&!session.isEmpty(),storageBusy);}
        }catch(RuntimeException ignored){ /* Leaving the foreground state must still happen. */ }
        try{stopForeground(STOP_FOREGROUND_REMOVE);}catch(RuntimeException ignored){}
        try{publish();}catch(RuntimeException ignored){}
        if(!busy&&!storageBusy&&!reportExporting)stopSelf();
    }
    /** odin3 (owner, 2026-12-26). Every start but Stop and Finish reaches this service through
     *  startForegroundService, and Android ends the app unless the service then enters the foreground state
     *  (seen on Android 15, run 51960167180: "did not then call Service.startForeground()", an ANR and the end
     *  of the process 41 s after a refused start). This runs on the main thread right after each such start has
     *  been handled. When none of this service's own work is running then (the start was refused, failed at
     *  once, or had nothing to do), it enters that state, leaves it, and ends the started service. A start
     *  that began work has entered the state itself and is left alone. */
    private void settleStart(){
        if(destroyed||busy||storageBusy||reportExporting)return;
        try{startForeground(NOTICE,notification());}catch(RuntimeException ignored){}
        try{stopForeground(STOP_FOREGROUND_REMOVE);}catch(RuntimeException ignored){}
        stopSelf();
    }
    static String timeoutDetail(boolean session,boolean storage){
        return (session?"Android ended the session":storage?"Android ended the storage work":"Android ended the operation")
                +" after six hours of running in the background, its daily limit for this kind of app. "
                +(session?"The game was asked to stop the orderly way. ":"")+"Open the app to start again.";
    }
    /** 14.0.15: what the player did in the app's own menu, and what the window did, kept at once. Thor 14.0.14
     *  (2026-12-18): the app was ended ten seconds after a hero entered Atlas Park, just after the gear was
     *  opened and the tab changed, and the last 6.7 s before it were on no record. Words only; no screenshot. */
    public void recordUi(String event){lifecycle("ui_"+event);}
    /** 0.13.90: Android's memory warnings go into the launch record with the device's free memory, so a
     *  launch that Android ends shows whether Android had asked for memory first. The same level is
     *  recorded at most every ten seconds. */
    private int lastTrimLevel=-1;private long lastTrimUptime;
    @Override public void onTrimMemory(int level){
        super.onTrimMemory(level);
        try{
            long now=android.os.SystemClock.uptimeMillis();
            if(level==lastTrimLevel&&now-lastTrimUptime<10000)return;
            lastTrimLevel=level;lastTrimUptime=now;
            ClientRuntime seen=runtime;if(seen!=null)seen.noteTrim(level,now);
            lifecycle(trimMemoryEvent(level,ClientRuntime.systemMemorySample(this)));
            ClientRuntime active=runtime;if(active!=null)active.noteMemoryPressure(level);   // 14.0.11: the guest answers it
        }catch(RuntimeException ignored){ /* Evidence only. */ }
    }
    static String trimMemoryEvent(int level,java.util.Map<String,Object> memory){
        Object available=memory.get("system_memory_available_bytes");
        return "trim_memory level="+level+" available_mib="
                +(available instanceof Number?String.valueOf(((Number)available).longValue()>>20):"unknown")
                +" low="+memory.get("system_memory_low");
    }
    private void refreshProfileState(){profileState=ClientRuntime.characterProfileState(this);profileNote=ClientRuntime.profileRecoveryMessage(profileState);}
    /** 0.13.85: swap the saved hero with the other hero slot (folder renames only), then show the new state. */
    public String switchHero(){
        if(busy||storageBusy||reportExporting||blocked)return "Finish the current operation first.";
        String message;
        try{message=ClientRuntime.switchHero(this);}catch(IOException failure){message=String.valueOf(failure.getMessage());}
        refreshProfileState();publish();return message;
    }
    private State snapshot(){return new State(busy,blocked,stage,detail,session,logs.toString(),report,certified,inputReady,finishing,characterSaved,canReturnGround,canSaveLogout,inputSent,inputFailed,readyDeadlineUptimeMillis,sessionPhase,saveDeadlineUptimeMillis,movementDeadlineUptimeMillis,storageBusy,reportExporting,storagePlan,storageStatus,storageReport,profileState,profileNote);}
    private void publish(){if(destroyed)return;State s=snapshot();for(Listener l:new ArrayList<>(listeners))l.onState(s);}
    private void deliverFrame(Listener l){Frame value=frame;if(value!=null)l.onFrame(value.pixels,value.width,value.height,value.sequence);}
    private void queueFrame(int[] pixels,int width,int height,long sequence){
        frame=new Frame(pixels,width,height,sequence);
        if(framePending.compareAndSet(false,true))main.post(()->{framePending.set(false);if(!destroyed)for(Listener l:new ArrayList<>(listeners))deliverFrame(l);});
    }
    public void recordCapture(ClientSurface.Capture c){
        ClientRuntime r=runtime;if(!busy||r==null||!session.equals(c.session))return;
        Map<String,Object> record=new LinkedHashMap<>();
        record.put("session_id",c.session);record.put("pixel_copy_success",true);
        record.put("captured_elapsed_ms",c.capturedAtUptimeMillis);record.put("sequence",c.sequence);record.put("surface_generation",c.surfaceGeneration);
        record.put("source_width",c.width);record.put("source_height",c.height);record.put("surface_width",c.surfaceWidth);record.put("surface_height",c.surfaceHeight);
        record.put("sha256",c.sha256);record.put("non_uniform",c.nonUniform);
        record.put("pixel_copy_wall_ms",c.pixelCopyWallMs);record.put("encoding_wall_ms",c.encodingWallMs);
        record.put("encoding_cpu_ms",c.encodingCpuMs);record.put("presentation_freeze_ms",c.presentationFreezeMs);
        record.put("encode_queue_wall_ms",c.encodeQueueWallMs);record.put("encoding_on_ui_thread",c.encodingOnUiThread);
        record.put("pending_frames_peak",c.pendingFramesPeak);record.put("frames_coalesced_during_copy",c.framesCoalescedDuringCopy);
        record.put("rendered_frames",c.renderedFrames);record.put("render_ms_sum",c.renderMsSum);record.put("render_ms_max",c.renderMsMax);record.put("hardware_canvas",c.hardwareCanvas);
        r.recordCaptureTiming(record);
        r.recordSurfaceCapture(record,c.png);if(c.nonUniform)certified++;publish();
    }
    public void recordCertificationError(String error){
        ClientRuntime r=runtime;if(!busy||r==null)return;
        String key=error==null?"unknown":error.substring(0,Math.min(160,error.length()));
        if(!certificationErrors.containsKey(key)&&certificationErrors.size()>=16)return;
        int count=certificationErrors.getOrDefault(key,0)+1;certificationErrors.put(key,count);
        if(count==1||(count&(count-1))==0)r.recordLifecycle("surface_certification_error count="+count+" message="+key);
    }
    /** Reserve the same process-wide ownership while a SAF export stream is open. */
    public Object beginReportExport(File selected) throws IOException {
        if(destroyed||busy||storageBusy||reportExporting||selected==null)throw new IOException("Wait for the current operation to finish");
        boolean retained=retainedReports().contains(selected);
        boolean storageSelected=storageReport!=null&&storageReport.equals(selected);
        if((!retained&&!storageSelected)||!Files.isRegularFile(selected.toPath(),LinkOption.NOFOLLOW_LINKS))throw new IOException("Select a retained report again");
        Object owner=ClientRuntime.acquireReportExport(this);exportOwner=owner;reportExporting=true;
        try { publish();return owner; }
        catch(RuntimeException | OutOfMemoryError failure) {
            ClientRuntime.releaseStorage(owner);exportOwner=null;reportExporting=false;throw failure;
        }
    }
    public void endReportExport(Object owner){
        ClientRuntime.releaseStorage(owner);
        main.post(()->{if(owner==exportOwner){exportOwner=null;reportExporting=false;publish();}});
    }
    public List<File> retainedReports() throws IOException {
        return ClientReports.reports(getFilesDir().getCanonicalFile(),8);
    }
    /** A provider ignoring cancellation must not occupy the service worker indefinitely. */
    private android.content.res.AssetFileDescriptor openReportDestination(android.net.Uri uri,android.os.CancellationSignal cancellation,AtomicBoolean expired,long deadline) throws IOException {
        if(!reportProviderOpening.compareAndSet(false,true))throw new IOException("The previous document provider is still responding; choose another report after it closes");
        final Object handoff=new Object();final CountDownLatch done=new CountDownLatch(1);
        final java.util.concurrent.atomic.AtomicReference<android.content.res.AssetFileDescriptor> opened=new java.util.concurrent.atomic.AtomicReference<>();
        final java.util.concurrent.atomic.AtomicReference<Exception> failure=new java.util.concurrent.atomic.AtomicReference<>();
        Thread provider=new Thread(()->{
            android.content.res.AssetFileDescriptor descriptor=null;
            try{
                descriptor=getContentResolver().openAssetFileDescriptor(uri,"w",cancellation);
                synchronized(handoff){if(!expired.get()&&System.nanoTime()<deadline){opened.set(descriptor);descriptor=null;}}
            }catch(Exception problem){failure.set(problem);}
            finally{
                if(descriptor!=null)try{descriptor.close();}catch(IOException ignored){}
                reportProviderOpening.set(false);done.countDown();
            }
        },"coh-report-provider");provider.setDaemon(true);provider.start();
        try {
            if(!done.await(Math.max(1,deadline-System.nanoTime()),TimeUnit.NANOSECONDS)) {
                synchronized(handoff){expired.set(true);android.content.res.AssetFileDescriptor late=opened.getAndSet(null);if(late!=null)late.close();}
                throw new IOException("Document provider timed out");
            }
        }catch(InterruptedException interrupted){
            synchronized(handoff){expired.set(true);android.content.res.AssetFileDescriptor cancelled=opened.getAndSet(null);if(cancelled!=null)cancelled.close();}
            Thread.currentThread().interrupt();throw new InterruptedIOException("Report export cancelled");
        }
        synchronized(handoff){
            android.content.res.AssetFileDescriptor descriptor=opened.getAndSet(null);
            if(failure.get()!=null||descriptor==null||expired.get()){
                if(descriptor!=null)descriptor.close();throw new IOException("Document provider could not open the export",failure.get());
            }
            return descriptor;
        }
    }
    /** Nonblocking descriptor writes retain a real deadline even for a stalled SAF pipe. */
    private java.io.OutputStream boundedReportOutput(android.content.res.AssetFileDescriptor asset,AtomicBoolean expired,long deadline) throws IOException {
        if(asset.getStartOffset()!=0 || asset.getDeclaredLength()!=android.content.res.AssetFileDescriptor.UNKNOWN_LENGTH)
            throw new IOException("Report destination is a bounded subsection; choose a whole-file destination");
        final java.io.FileDescriptor descriptor=asset.getParcelFileDescriptor().getFileDescriptor();
        try {
            int flags=android.system.Os.fcntlInt(descriptor,android.system.OsConstants.F_GETFL,0);
            android.system.Os.fcntlInt(descriptor,android.system.OsConstants.F_SETFL,flags|android.system.OsConstants.O_NONBLOCK);
            if((android.system.Os.fcntlInt(descriptor,android.system.OsConstants.F_GETFL,0)&android.system.OsConstants.O_NONBLOCK)==0)throw new IOException("Report destination cannot use bounded writes");
        }catch(android.system.ErrnoException failure){throw new IOException("Report destination cannot use bounded writes",failure);}
        return new java.io.OutputStream(){
            @Override public void write(int value)throws IOException{write(new byte[]{(byte)value},0,1);}
            @Override public void write(byte[] bytes,int offset,int length)throws IOException{
                int copied=0;
                while(copied<length){
                    if(expired.get()||System.nanoTime()>=deadline||Thread.currentThread().isInterrupted())throw new InterruptedIOException("Report export timed out or was cancelled");
                    try{int n=android.system.Os.write(descriptor,bytes,offset+copied,length-copied);if(n<=0)throw new IOException("Report destination stopped accepting data");copied+=n;}
                    catch(android.system.ErrnoException failure){
                        if(failure.errno!=android.system.OsConstants.EAGAIN&&failure.errno!=android.system.OsConstants.EINTR)throw new IOException("Report destination write failed",failure);
                        try{Thread.sleep(10);}catch(InterruptedException interrupted){Thread.currentThread().interrupt();throw new InterruptedIOException("Report export cancelled");}
                    }
                }
            }
        };
    }
    /** Export ownership survives Activity replacement and switching to the document provider. */
    private void failedReportDispatch(Object owner,PowerManager.WakeLock operationWake,Runnable timeout,boolean recovering) {
        try {
            if(timeout!=null)main.removeCallbacks(timeout);
            try { getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("export_busy",false).commit(); }
            catch(RuntimeException unavailable){/* The retained source does not depend on UI preferences. */}
        } finally {
            try { ClientRuntime.releaseStorage(owner); }
            finally {
                if(operationWake!=null&&operationWake.isHeld())operationWake.release();
                if(exportOwner==owner)exportOwner=null;
                reportExporting=false;
                stage=recovering?"Recovery could not start":"Export incomplete";
                detail="The private reports are retained. Retry when this screen is idle.";
                stopForeground(STOP_FOREGROUND_REMOVE);publish();stopSelf();
            }
        }
    }
    private void startReportExport(Intent intent) {
        if(destroyed||busy||storageBusy||reportExporting)return;
        final android.net.Uri destination=intent.getData();final String path=intent.getStringExtra("report_source");
        if(destination==null || !"content".equals(destination.getScheme()) || path==null){stopSelf();return;}
        final File selected=new File(path);final Object owner;
        try{owner=beginReportExport(selected);}catch(IOException failure){stage="Export unavailable";detail=failure.getMessage();publish();stopSelf();return;}
        PowerManager.WakeLock dispatchWake=null;Runnable dispatchTimeout=null;
        try {
            stage="Exporting report";detail="Keep the destination available. The private report remains retained.";
            final PowerManager.WakeLock exportWake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"cohclient:report-export");
            dispatchWake=exportWake;
            startForeground(NOTICE,notification());exportWake.acquire(6*60*1000L);
            getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("export_busy",true).commit();
            final java.util.concurrent.atomic.AtomicReference<java.io.OutputStream> stream=new java.util.concurrent.atomic.AtomicReference<>();
            final AtomicBoolean timedOut=new AtomicBoolean();
            final long exportDeadline=System.nanoTime()+TimeUnit.MILLISECONDS.toNanos(ClientReports.MAX_EXPORT_MILLIS);
            final android.os.CancellationSignal exportCancellation=new android.os.CancellationSignal();
            final Runnable timeout=()->{timedOut.set(true);new Thread(()->{
                exportCancellation.cancel();java.io.OutputStream open=stream.get();if(open!=null)try{open.close();}catch(IOException ignored){}
            },"coh-export-timeout").start();};
            dispatchTimeout=timeout;main.postDelayed(timeout,ClientReports.MAX_EXPORT_MILLIS);publish();
            worker.execute(()->{
                boolean success=false;
                try(android.content.res.AssetFileDescriptor destinationFile=openReportDestination(destination,exportCancellation,timedOut,exportDeadline)){
                    if(destinationFile==null||timedOut.get())throw new IOException("No export stream");
                    try(java.io.OutputStream out=boundedReportOutput(destinationFile,timedOut,exportDeadline)){
                        stream.set(out);
                        if(storageReport!=null&&storageReport.equals(selected)){
                            long bytes=0;byte[] buffer=new byte[65536];
                            try(InputStream in=Files.newInputStream(selected.toPath(),StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS)){
                                int n;while((n=in.read(buffer))!=-1){bytes+=n;if(bytes>8L*1024*1024||timedOut.get())throw new IOException("Storage export limit reached");out.write(buffer,0,n);}
                            }
                        }else ClientReports.export(getFilesDir().getCanonicalFile(),selected,out);
                        out.flush();if(timedOut.get())throw new IOException("Export timed out");success=true;
                    }
                }catch(Exception | OutOfMemoryError failure){success=false;}
                finally{stream.set(null);main.removeCallbacks(timeout);ClientRuntime.releaseStorage(owner);if(exportWake.isHeld())exportWake.release();}
                final boolean completed=success&&!timedOut.get();
                try{getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("export_busy",false).commit();}
                catch(RuntimeException unavailable){/* Finish ownership even if UI preferences are unavailable. */}
                main.post(()->{exportOwner=null;reportExporting=false;if(destroyed)return;stage=completed?"Report exported":"Export incomplete";
                    detail=completed?"The complete report was copied. Its private copy is still available in Reports.":"The private report is retained. Choose a destination and export again; the destination may contain a partial copy.";
                    stopForeground(STOP_FOREGROUND_REMOVE);publish();stopSelf();});
            });
        } catch(RuntimeException | OutOfMemoryError dispatchFailure) { failedReportDispatch(owner,dispatchWake,dispatchTimeout,false); }
    }
    private void recoverReports() {
        if(destroyed||busy||storageBusy||reportExporting)return;
        final Object owner;
        try{owner=ClientRuntime.acquireReportExport(this);}catch(IOException failure){return;}
        exportOwner=owner;reportExporting=true;
        PowerManager.WakeLock dispatchWake=null;
        try {
            stage="Recovering reports";detail="Preserving interrupted observations and previous guest output. Recovery does not certify an incomplete test.";
            final PowerManager.WakeLock recoveryWake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"cohclient:report-recovery");
            dispatchWake=recoveryWake;startForeground(NOTICE,notification());recoveryWake.acquire(6*60*1000L);publish();
            worker.execute(()->{File recovered=null;String failure=null;
                try {
                    File root=getFilesDir().getCanonicalFile();
                    try{ClientReports.recoverAll(root);}catch(Exception problem){failure=problem.getClass().getSimpleName()+": "+problem.getMessage();}
                    try{ClientReports.preservePrevious(root);}catch(Exception problem){failure=(failure==null?"":failure+"; ")+problem.getClass().getSimpleName()+": "+problem.getMessage();}
                    // Partial recovery can have committed the most useful current
                    // carrier. Always discover it, even if an older run failed.
                    List<File> retained=retainedReports();if(!retained.isEmpty())recovered=retained.get(0);
                }catch(Exception | OutOfMemoryError problem){failure=problem.getClass().getSimpleName();}
                finally{ClientRuntime.releaseStorage(owner);if(recoveryWake.isHeld())recoveryWake.release();}
                final File selected=recovered;final String error=failure;
                main.post(()->{exportOwner=null;reportExporting=false;if(destroyed)return;if(selected!=null)report=selected;
                    stage=error==null?"Reports recovered":"Recovery needs attention";detail=error==null?"Choose Reports to export retained evidence. Recovered guest evidence has unverified session attribution; its wrapper does not prove an Android interruption or a passed test.":"Safe retained evidence is available in Reports. "+error;
                    getSharedPreferences(PREFS,MODE_PRIVATE).edit().putString("report",report==null?null:report.getPath()).commit();
                    stopForeground(STOP_FOREGROUND_REMOVE);publish();stopSelf();});
            });
        } catch(RuntimeException | OutOfMemoryError dispatchFailure) { failedReportDispatch(owner,dispatchWake,null,true); }
    }
    private String currentManifestSha() throws Exception {
        MessageDigest digest=MessageDigest.getInstance("SHA-256");
        try(InputStream in=getAssets().open("runtime/runtime-manifest.json")){
            byte[] bytes=new byte[8192];int n;long count=0;
            while((n=in.read(bytes))!=-1){count+=n;if(count>2L*1024*1024)throw new IOException("Runtime manifest exceeds limit");digest.update(bytes,0,n);}
        }
        StringBuilder result=new StringBuilder();for(byte b:digest.digest())result.append(String.format(Locale.ROOT,"%02x",b&255));return result.toString();
    }
    private File writeStorageReport(String json) throws IOException {
        byte[] bytes=json.getBytes(StandardCharsets.UTF_8);if(bytes.length>8*1024*1024)throw new IOException("Storage report exceeds limit");
        // Keep our own report outside the scanned files root so it cannot stale the reviewed plan.
        File base=getCacheDir().getCanonicalFile();
        File directory=new File(base,"storage-tools");
        for(File path:new File[]{directory}){
            if(Files.exists(path.toPath(),LinkOption.NOFOLLOW_LINKS)&&!Files.isDirectory(path.toPath(),LinkOption.NOFOLLOW_LINKS))throw new IOException("Storage report path is linked or invalid");
            if(!Files.exists(path.toPath(),LinkOption.NOFOLLOW_LINKS))Files.createDirectory(path.toPath());
        }
        File target=new File(directory,"storage-"+System.currentTimeMillis()+"-"+UUID.randomUUID().toString()+".json");
        Files.write(target.toPath(),bytes,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS);
        File[] previous=directory.listFiles((dir,name)->name.matches("storage-[0-9]+-[0-9a-f-]{36}\\.json"));
        if(previous!=null){Arrays.sort(previous,(a,b)->Long.compare(b.lastModified(),a.lastModified()));int kept=0;for(File path:previous){if(!Files.isRegularFile(path.toPath(),LinkOption.NOFOLLOW_LINKS))continue;if(path.equals(target)||kept++<2)continue;Files.deleteIfExists(path.toPath());}}
        return target;
    }
    private JSONObject storageProcessExits(){
        JSONObject result=new JSONObject();JSONArray records=new JSONArray();
        try{
            result.put("maximum_records",4).put("own_processes_only",true).put("trace_streams_requested",false).put("records",records);
            if(Build.VERSION.SDK_INT<30)return result.put("status","unsupported_api");
            ActivityManager manager=(ActivityManager)getSystemService(ACTIVITY_SERVICE);
            if(manager==null)return result.put("status","unavailable");
            for(ApplicationExitInfo info:manager.getHistoricalProcessExitReasons(getPackageName(),0,4)){
                String description=info.getDescription();
                if(description!=null&&description.length()>240)description=description.substring(0,240);
                records.put(new JSONObject().put("timestamp_utc_ms",info.getTimestamp()).put("pid",info.getPid())
                        .put("reason",info.getReason()).put("status",info.getStatus()).put("importance",info.getImportance())
                        .put("pss_kib",info.getPss()).put("rss_kib",info.getRss()).put("description",description));
            }
            return result.put("status","available");
        }catch(Exception ignored){try{result.put("status","unavailable");}catch(Exception ignoredAgain){}return result;}
    }
    /** One bounded durable setup checkpoint, also included in ordinary support ZIPs. */
    public static JSONObject setupMemoryEvidence(Context context) {
        try {
            String raw=context.getSharedPreferences(SETUP_PREFS,MODE_PRIVATE).getString("progress",null);
            if(raw==null)return new JSONObject().put("status","not_recorded");
            if(raw.length()>MAX_SETUP_EVIDENCE)return new JSONObject().put("status","checkpoint_exceeded_bound");
            return new JSONObject(raw);
        } catch(Exception ignored) {
            try{return new JSONObject().put("status","unavailable");}catch(Exception impossible){return new JSONObject();}
        }
    }
    private String setupAppVersion() {
        try {
            String version=getPackageManager().getPackageInfo(getPackageName(),0).versionName;
            return version==null?"unknown":version.substring(0,Math.min(80,version.length()));
        } catch(Exception ignored){return "unknown";}
    }
    private JSONObject setupSystemMemory() {
        JSONObject value=new JSONObject();
        try {
            ActivityManager manager=(ActivityManager)getSystemService(ACTIVITY_SERVICE);
            if(manager==null)return value.put("available",false);
            ActivityManager.MemoryInfo memory=new ActivityManager.MemoryInfo();manager.getMemoryInfo(memory);
            return value.put("available",true).put("available_bytes",memory.availMem)
                    .put("total_bytes",memory.totalMem).put("threshold_bytes",memory.threshold).put("low_memory",memory.lowMemory);
        } catch(Exception failure) {
            try {value.put("available",false).put("error",failure.getClass().getSimpleName());}catch(Exception ignored){}
            return value;
        }
    }
    private JSONObject setupProcessMemory() {
        JSONObject value=new JSONObject();
        try(InputStream in=Files.newInputStream(new File("/proc/self/status").toPath())) {
            byte[] bytes=new byte[32768];int used=0,n;
            while(used<bytes.length&&(n=in.read(bytes,used,bytes.length-used))!=-1) {
                if(n==0)throw new IOException("Process memory sample made no progress");
                used+=n;
            }
            if(used==bytes.length&&in.read()!=-1)throw new IOException("Process memory sample exceeds its bound");
            int fields=0;
            for(String line:new String(bytes,0,used,StandardCharsets.US_ASCII).split("\n")) {
                String[] parts=line.trim().split("\\s+");
                if(parts.length!=3||!parts[2].equals("kB"))continue;
                String key=parts[0].equals("VmRSS:")?"rss_bytes":parts[0].equals("RssAnon:")?"anonymous_rss_bytes"
                        :parts[0].equals("RssFile:")?"file_rss_bytes":parts[0].equals("RssShmem:")?"shared_rss_bytes":null;
                if(key!=null) {
                    long kib=Long.parseLong(parts[1]);
                    if(kib<0||kib>Long.MAX_VALUE/1024)throw new IOException("Invalid process memory sample");
                    value.put(key,kib*1024);fields++;
                }
            }
            return value.put("available",fields>0).put("source","bounded_proc_self_status").put("maximum_source_bytes",bytes.length);
        } catch(Exception failure) {
            try {value=new JSONObject().put("available",false).put("error",failure.getClass().getSimpleName());}catch(Exception ignored){}
            return value;
        }
    }
    private synchronized void checkpointSetup(String phase,String text,String status,boolean force) throws IOException {
        long now=SystemClock.uptimeMillis();
        String boundedPhase=phase==null?"":phase.substring(0,Math.min(80,phase.length()));
        if(!force&&boundedPhase.equals(lastSetupPhase)&&now-lastSetupCheckpointUptime<5000)return;
        try {
            Runtime vm=Runtime.getRuntime();
            JSONObject value=new JSONObject().put("format",1).put("scope","runtime_setup_service_diagnostic")
                    .put("application_id",setupAppId).put("app_version",setupAppVersion).put("android_sdk",Build.VERSION.SDK_INT)
                    .put("device",(Build.MANUFACTURER+" "+Build.MODEL).substring(0,Math.min(160,(Build.MANUFACTURER+" "+Build.MODEL).length())))
                    .put("status",status).put("phase",boundedPhase)
                    .put("detail",text==null?"":text.substring(0,Math.min(240,text.length())))
                    .put("started_utc_ms",setupStartedUtc).put("updated_utc_ms",System.currentTimeMillis())
                    .put("elapsed_ms",Math.max(0,System.currentTimeMillis()-setupStartedUtc))
                    .put("pid",android.os.Process.myPid()).put("java_heap_used_bytes",vm.totalMemory()-vm.freeMemory())
                    .put("java_heap_limit_bytes",vm.maxMemory()).put("native_heap_allocated_bytes",Debug.getNativeHeapAllocatedSize())
                    .put("system_memory",setupSystemMemory())
                    .put("process_memory",setupProcessMemory())
                    .put("game_execution_requested",false).put("runtime_cleanup_requested",false);
            ClientRuntime activeRuntime=runtime;
            JSONObject progress=activeRuntime==null?null:activeRuntime.getSetupProgressReceipt();
            if(progress!=null)value.put("runtime_setup_progress",progress);
            String raw=value.toString();
            if(raw.length()>MAX_SETUP_EVIDENCE)throw new IOException("Setup checkpoint exceeded its bound");
            if(!getSharedPreferences(SETUP_PREFS,MODE_PRIVATE).edit().putBoolean("was_busy","running".equals(status))
                    .putString("progress",raw).commit())throw new IOException("Setup checkpoint could not be saved");
            lastSetupCheckpointUptime=now;lastSetupPhase=boundedPhase;
        } catch(IOException failure){throw failure;}
        catch(Exception failure){throw new IOException("Setup checkpoint could not be saved",failure);}
    }
    private File writeSetupRecoveryReport(JSONObject evidence) throws IOException {
        try {
            String raw=evidence.toString();
            if(raw.length()>MAX_SETUP_EVIDENCE)throw new IOException("Setup evidence exceeded its bound");
            File base=getFilesDir().getCanonicalFile(),client=new File(base,"client"),reports=new File(client,"reports");
            File directory=new File(reports,"setup-recovery-"+System.currentTimeMillis()+"-"+UUID.randomUUID().toString());
            for(File path:new File[]{client,reports,directory}) {
                if(Files.exists(path.toPath(),LinkOption.NOFOLLOW_LINKS)&&!Files.isDirectory(path.toPath(),LinkOption.NOFOLLOW_LINKS))
                    throw new IOException("Setup evidence directory is linked or invalid");
                if(!Files.exists(path.toPath(),LinkOption.NOFOLLOW_LINKS))Files.createDirectory(path.toPath());
            }
            File target=new File(directory,"support.zip");
            try(ZipOutputStream out=new ZipOutputStream(Files.newOutputStream(target.toPath(),StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS))) {
                out.putNextEntry(new ZipEntry("runtime-setup-service.json"));out.write(raw.getBytes(StandardCharsets.UTF_8));out.closeEntry();
                JSONObject wrapper=new JSONObject().put("format",1).put("operation","setup_recovery").put("passed",false)
                        .put("app_id",evidence.optString("application_id")).put("app_version",evidence.optString("app_version"))
                        .put("gameplay_validated",false).put("runtime_setup_service",evidence);
                out.putNextEntry(new ZipEntry("wrapper.json"));out.write(wrapper.toString().getBytes(StandardCharsets.UTF_8));out.closeEntry();
            }
            return target;
        } catch(IOException failure){throw failure;}
        catch(Exception failure){throw new IOException("Setup recovery report could not be saved",failure);}
    }
    private void recoverSetupOperation() {
        SharedPreferences preferences=getSharedPreferences(SETUP_PREFS,MODE_PRIVATE);
        if(!preferences.getBoolean("was_busy",false))return;
        if(ClientRuntime.setupFinalizationInProgress()) {
            waitingForSetupFinalization=true;
            stage="Previous runtime setup finishing";
            detail="Waiting for the previous setup worker to stop safely.";
            return;
        }
        stage="Previous runtime setup interrupted";
        detail="Setup did not complete. Export the report for its last phase and this app's Android exit reason.";
        try {
            JSONObject recovered=setupMemoryEvidence(this).put("status","interrupted")
                    .put("recovered_utc_ms",System.currentTimeMillis())
                    .put("android_process_exit_history",ClientRuntime.setupProcessExitHistory(this));
            String raw=recovered.toString();
            if(raw.length()>MAX_SETUP_EVIDENCE)throw new IOException("Recovered setup evidence exceeded its bound");
            report=writeSetupRecoveryReport(recovered);
            preferences.edit().putBoolean("was_busy",false).putString("progress",raw).commit();
            getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("was_busy",false)
                    .putString("stage",stage).putString("detail",detail).putString("report",report.getPath()).commit();
        } catch(Exception ignored) {
            detail="Setup did not complete. Its last checkpoint will be included in the next support report.";
        }
    }
    private ClientRuntime.Result executeSetup(ClientRuntime instance) throws Exception {
        try {
            setupRecoveryReserve=new byte[128*1024];
            checkpointSetup("Starting","Preparing the pinned runtime","running",true);
            ClientRuntime.Result result=instance.setup();
            checkpointSetup("Finished",result.summary,result.passed?"complete":"stopped",true);
            return result;
        } catch(OutOfMemoryError failure) {
            setupRecoveryReserve=null;
            String message="Runtime setup stopped at its Java memory limit. Close other apps and export the report before retrying.";
            try {
                checkpointSetup(lastSetupPhase,message,"java_heap_exhausted",true);
                setupFailureReport=writeSetupRecoveryReport(setupMemoryEvidence(this));
            } catch(Exception|OutOfMemoryError ignored) { /* The last durable phase remains available after restart. */ }
            throw new IOException(message);
        } finally { setupRecoveryReserve=null; }
    }
    private File validSetupReport(String path) throws IOException {
        if(path==null||path.length()>4096)return null;
        File selected=new File(path);
        if(!Files.isRegularFile(selected.toPath(),LinkOption.NOFOLLOW_LINKS))return null;
        File client=new File(getFilesDir().getCanonicalFile(),"client"),reports=new File(client,"reports");
        if(!Files.isDirectory(client.toPath(),LinkOption.NOFOLLOW_LINKS)||!Files.isDirectory(reports.toPath(),LinkOption.NOFOLLOW_LINKS))return null;
        File canonical=selected.getCanonicalFile();
        String prefix=reports.getCanonicalPath()+File.separator;
        return canonical.getPath().startsWith(prefix)?canonical:null;
    }
    private void refreshFinishedSetup() {
        if(!waitingForSetupFinalization||ClientRuntime.setupFinalizationInProgress())return;
        waitingForSetupFinalization=false;
        SharedPreferences preferences=getSharedPreferences(PREFS,MODE_PRIVATE);
        stage=preferences.getString("stage","Runtime setup stopped");
        detail=preferences.getString("detail","Export the latest report before retrying.");
        try{report=validSetupReport(preferences.getString("report",null));}catch(IOException ignored){report=null;}
        publish();
    }
    private void finishSetupWorker(PowerManager.WakeLock operationWake,Exception failure,Object owner,ClientRuntime.Result result,File sourceReport) {
        setupRecoveryReserve=null;
        try {
            if(ClientRuntime.ownsSetupReservation(owner)) {
                if(failure!=null&&"running".equals(setupMemoryEvidence(this).optString("status")))
                    checkpointSetup(lastSetupPhase,failure.getMessage(),"stopped",true);
                String terminalStage=stopping?"Stopped":failure!=null?"Runtime setup stopped":result!=null&&result.passed?"Runtime ready":"Runtime setup incomplete";
                String terminalDetail=stopping?"The operation stopped. Export the latest report to review cleanup.":failure!=null?"Export the latest report. "+(failure.getMessage()==null?failure.getClass().getSimpleName():failure.getMessage()):result==null?"Export the latest report.":result.summary;
                terminalDetail=terminalDetail.substring(0,Math.min(600,terminalDetail.length()));
                File terminalReport=setupFailureReport!=null?setupFailureReport:result!=null?result.report:sourceReport;
                getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("was_busy",false)
                        .putString("stage",terminalStage).putString("detail",terminalDetail)
                        .putString("report",terminalReport==null?null:terminalReport.getPath()).commit();
            }
        } catch(Exception|OutOfMemoryError ignored) { /* Keep the last durable checkpoint. */ }
        finally {
            try { if(operationWake!=null&&operationWake.isHeld())operationWake.release(); }
            finally {
                setupWorkerOwnsWake=false;
                ClientRuntime.releaseSetupReservation(owner);
                // This volatile admission flag is last: a following setup cannot
                // acquire its wake before all of the old owner's writes finish.
                busy=false;
            }
        }
    }
    private void failedOperationDispatch(boolean setup,PowerManager.WakeLock operationWake,Object owner) {
        try {
            busy=false;runtime=null;inputReady=false;finishing=false;
            stage="Operation could not start";detail="Close other apps and export the latest report before retrying.";
            getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("was_busy",false).putString("stage",stage).putString("detail",detail).apply();
            stopForeground(STOP_FOREGROUND_REMOVE);publish();stopSelf();
        } finally {
            if(setup)finishSetupWorker(operationWake,new IOException("Runtime setup could not be dispatched"),owner,null,null);
            else if(operationWake!=null&&operationWake.isHeld())operationWake.release();
        }
    }
    private void recoverStorageOperation(SharedPreferences preferences){
        if(!preferences.getBoolean("was_busy",false))return;
        storagePlan=null;storageBusy=false;
        storageStatus="Previous storage operation was interrupted. Export the storage report for its last progress and Android exit reason.";
        try{
            String checkpoint=preferences.getString("progress","{}");
            if(checkpoint.length()>16384)checkpoint="{}";
            JSONObject recovered=new JSONObject(checkpoint).put("format",2).put("status","interrupted")
                    .put("scope","app_private_storage_operation_diagnostic").put("cleanup_allowed",false)
                    .put("android_process_exit_history",storageProcessExits());
            storageReport=writeStorageReport(recovered.toString());
        }catch(Exception ignored){storageStatus="Previous storage operation was interrupted. Its checkpoint could not be exported; scan again when idle.";}
        preferences.edit().putBoolean("was_busy",false).putString("status",storageStatus)
                .putString("report",storageReport==null?null:storageReport.getPath()).apply();
    }
    private void checkpointStorage(String mode,String phase,int entries,String path,long elapsed) throws IOException {
        if(storageStopRequested.get())throw new InterruptedIOException("Storage operation cancelled");
        try{
            Runtime vm=Runtime.getRuntime();
            String boundedPath=path==null?"":path.substring(0,Math.min(2048,path.length()));
            JSONObject checkpoint=new JSONObject().put("format",2).put("scope","app_private_storage_operation_diagnostic")
                    .put("status","running").put("mode",mode).put("phase",phase).put("entries",entries)
                    .put("last_relative_path",boundedPath).put("elapsed_ms",elapsed).put("updated_utc_ms",System.currentTimeMillis())
                    .put("java_heap_used_bytes",vm.totalMemory()-vm.freeMemory()).put("java_heap_limit_bytes",vm.maxMemory())
                    .put("native_heap_allocated_bytes",Debug.getNativeHeapAllocatedSize()).put("cleanup_allowed",false);
            if(!getSharedPreferences("storage_ui",MODE_PRIVATE).edit().putBoolean("was_busy",true)
                    .putString("progress",checkpoint.toString()).commit())throw new IOException("Storage checkpoint could not be saved");
            String message=phase+" · "+entries+" entries · "+elapsed/1000+"s";
            main.post(()->{if(destroyed)return;storageStatus=message;publish();notifyStatus();});
        }catch(IOException e){throw e;}
        catch(Exception e){throw new IOException("Storage checkpoint could not be saved",e);}
    }
    private File storageFailureReport(String message) throws IOException {
        try{
            String checkpoint=getSharedPreferences("storage_ui",MODE_PRIVATE).getString("progress","{}");
            if(checkpoint.length()>16384)checkpoint="{}";
            return writeStorageReport(new JSONObject(checkpoint).put("format",2).put("status","stopped")
                    .put("error",message.substring(0,Math.min(240,message.length()))).put("cleanup_allowed",false)
                    .put("android_process_exit_history",storageProcessExits()).toString());
        }catch(IOException e){throw e;}
        catch(Exception e){throw new IOException("Storage failure report could not be saved",e);}
    }
    /**
     * 14.0.1: the storage screen's two actions. A scan measures the app's files once and keeps the plan;
     * a removal deletes the ticked items of that plan and keeps the plan without them. Neither runs
     * while a game session, a setup or an export does (the same lock as the earlier cleanup), and the
     * Stop button and the notification cancel either between two files.
     */
    private void startSweep(Intent intent,final boolean removing){
        // A scan only reads; a removal also waits until the last session's cleanup has been proved.
        if(destroyed||busy||storageBusy||reportExporting||ClientRuntime.operationInProgress()||(removing&&ClientRuntime.cleanupBlocked(this)))return;
        final StorageSweep.Plan reviewed=sweepPlan;
        final Set<String> chosen=new LinkedHashSet<>();
        if(removing){
            String[] ids=intent.getStringArrayExtra("sweep_items");
            if(reviewed==null||ids==null||ids.length==0||ids.length>StorageSweep.MAX_ITEMS||!reviewed.id.equals(intent.getStringExtra("sweep_plan")))return;
            for(String id:ids){if(id==null||reviewed.item(id)==null)return;chosen.add(id);}
        }
        final Object owner;
        try{owner=removing?ClientRuntime.acquireStorage(this):ClientRuntime.acquireReportExport(this);}
        catch(IOException e){storageStatus=e.getMessage();publish();return;}
        storageStopRequested.set(false);storageBusy=true;
        storageStatus=removing?"Removing what you ticked…":"Measuring the app's storage. Nothing is removed by this…";
        final PowerManager.WakeLock wake;
        try{wake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"cohclient:storage");}
        catch(RuntimeException e){ClientRuntime.releaseStorage(owner);storageBusy=false;storageStatus="Could not start storage work. Reopen this screen and retry.";publish();return;}
        try{startForeground(NOTICE,notification());wake.acquire(40*60*1000L);publish();worker.execute(()->{
            StorageSweep.Plan plan=reviewed;List<String> failures=Collections.emptyList();File saved=null;String result;
            try{
                StorageSweep.Progress progress=(phase,entries,path)->{
                    if(storageStopRequested.get())throw new InterruptedIOException("Storage work cancelled");
                    final String line=phase+": "+entries+" files and folders"+(path==null||path.isEmpty()?"":" · "+(path.length()<=72?path:"…"+path.substring(path.length()-71)));
                    main.post(()->{if(destroyed||!storageBusy)return;storageStatus=line;publish();notifyStatus();});
                };
                StorageSweepFiles fs=new StorageSweepFiles(getFilesDir());
                if(removing){
                    StorageSweep.Result removed=StorageSweep.remove(fs,reviewed,chosen,currentManifestSha(),progress);
                    plan=removed.plan;failures=removed.failures;result=StorageSweep.summary(removed);
                    try{saved=writeStorageReport(removed.toJson());}catch(Exception ignored){}
                }else{
                    plan=StorageSweep.scan(fs,currentManifestSha(),progress);result=StorageSweep.summary(plan);
                    try{saved=writeStorageReport(plan.toJson());}catch(Exception ignored){}
                }
            }catch(InterruptedIOException cancelled){result=removing?"Removal stopped. Scan again to see what is left.":"Scan stopped.";if(removing)plan=null;}
            catch(OutOfMemoryError e){result="Storage work stopped at its memory limit.";if(removing)plan=null;}
            catch(Exception e){result="Storage work stopped: "+(e.getMessage()==null?e.getClass().getSimpleName():e.getMessage());if(removing)plan=null;}
            finally{ClientRuntime.releaseStorage(owner);if(wake.isHeld())wake.release();}
            final StorageSweep.Plan next=plan;final List<String> failed=failures;final File report=saved;final String message=result;
            main.post(()->{storageBusy=false;if(destroyed)return;sweepPlan=next;sweepFailures=failed;if(report!=null)storageReport=report;storageStatus=message;
                getSharedPreferences("storage_ui",MODE_PRIVATE).edit().putString("status",message).putString("report",storageReport==null?null:storageReport.getPath()).apply();
                stopForeground(STOP_FOREGROUND_REMOVE);publish();stopSelf();});
        });}catch(RuntimeException e){ClientRuntime.releaseStorage(owner);if(wake.isHeld())wake.release();storageBusy=false;storageStatus="Could not start storage work. Reopen this screen and retry.";stopForeground(STOP_FOREGROUND_REMOVE);publish();}
    }
    private void startStorage(Intent intent,boolean cleaning){
        if(destroyed||busy||storageBusy||reportExporting||ClientRuntime.operationInProgress()
                ||(cleaning&&ClientRuntime.cleanupBlocked(this)))return;
        final StorageAudit.Plan reviewed=storagePlan;
        final Set<String> selected=new LinkedHashSet<>();
        if(cleaning){
            String[] ids=intent.getStringArrayExtra("storage_categories");
            if(reviewed==null||!reviewed.cleanupAllowed||!reviewed.snapshotId.equals(intent.getStringExtra("storage_snapshot"))||ids==null||ids.length==0||ids.length>3)return;
            selected.addAll(Arrays.asList(ids));
            if(!new HashSet<>(Arrays.asList("old_runtime","downloads","old_reports")).containsAll(selected))return;
        }
        final Object owner;
        try{owner=cleaning?ClientRuntime.acquireStorage(this):ClientRuntime.acquireReportExport(this);}
        catch(IOException e){storageStatus=e.getMessage();publish();return;}
        storageStopRequested.set(false);storageBusy=true;storageStatus=cleaning?"Cleaning the selected disposable files…":"Scanning private storage. No files are being removed…";
        final PowerManager.WakeLock storageWake;
        try{storageWake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"cohclient:storage");}
        catch(RuntimeException e){ClientRuntime.releaseStorage(owner);storageBusy=false;storageStatus="Could not start storage work. Reopen this screen and retry.";publish();return;}
        try{startForeground(NOTICE,notification());storageWake.acquire(40*60*1000L);publish();worker.execute(()->{
            StorageAudit.Plan plan=null;File saved=null;String result=null;
            try{
                storageRecoveryReserve=new byte[128*1024];
                String mode=cleaning?"cleanup":"scan";checkpointStorage(mode,"Starting",0,"",0);
                StorageAudit.ProgressListener progress=(phase,entries,path,elapsed)->checkpointStorage(mode,phase,entries,path,elapsed);
                StorageFiles fs=new StorageFiles(getFilesDir(),getCacheDir());StorageAudit.Limits limits=StorageAudit.Limits.defaults();
                if(cleaning){StorageAudit.CleanupResult cleanup=StorageAudit.cleanup(fs,reviewed,selected,limits,progress);saved=writeStorageReport(cleanup.toJson());plan=cleanup.afterPlan;result=cleanup.stalePlan?"Storage changed after review. No cleanup was started; review the fresh scan.":cleanup.completed?"Cleanup finished: "+cleanup.deletedCount+" entries removed. Review the fresh totals and export its report.":"Cleanup stopped before all selected files were removed. Review the fresh totals and export its report.";}
                else{int repaired=ClientRuntime.repairRuntimeMountPoints(getFilesDir());plan=StorageAudit.scan(fs,currentManifestSha(),limits,progress);saved=writeStorageReport(new JSONObject(plan.toJson()).put("runtime_mount_points_repaired",repaired).put("android_process_exit_history",storageProcessExits()).toString());result=plan.cleanupAllowed?"Storage scan complete. Select disposable categories to review cleanup.":plan.complete?"Storage scan complete. Cleanup is unavailable; export the report for details.":"Storage scan incomplete. Cleanup is unavailable; export the storage report.";}
            }catch(OutOfMemoryError e){plan=null;storageRecoveryReserve=null;result="Storage operation stopped at its memory limit. Export the storage report.";try{saved=storageFailureReport(result);}catch(Exception ignored){} }
            catch(Exception e){plan=null;result="Storage operation stopped: "+(e.getMessage()==null?e.getClass().getSimpleName():e.getMessage());try{saved=storageFailureReport(result);}catch(Exception ignored){} }
            finally{
                storageRecoveryReserve=null;
                try{if(result!=null)getSharedPreferences("storage_ui",MODE_PRIVATE).edit().putBoolean("was_busy",saved==null).putString("status",result)
                        .putString("report",saved==null?null:saved.getPath()).commit();}
                finally{ClientRuntime.releaseStorage(owner);if(storageWake.isHeld())storageWake.release();}
            }
            final StorageAudit.Plan completed=plan;final File reportFile=saved;final String message=result;
            main.post(()->{storageBusy=false;if(destroyed)return;storagePlan=completed;storageReport=reportFile;storageStatus=message;stopForeground(STOP_FOREGROUND_REMOVE);publish();stopSelf();});
        });}catch(RuntimeException e){ClientRuntime.releaseStorage(owner);if(storageWake.isHeld())storageWake.release();storageBusy=false;storageStatus="Could not start storage work. Reopen this screen and retry.";stopForeground(STOP_FOREGROUND_REMOVE);publish();}
    }
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        final long serviceReceiptElapsedRealtime = SystemClock.elapsedRealtime();
        String action=intent==null?null:intent.getAction();
        // odin3 (owner, 2026-12-26): see settleStart. Stop and Finish come as plain starts, with no promise.
        if(!STOP.equals(action)&&!FINISH.equals(action))main.post(this::settleStart);
        Map<String, Object> serviceThermal = RUN.equals(action)||CREATE.equals(action)||RESUME_FIRST_CREATION.equals(action)
                ? ClientRuntime.startupThermalSnapshot(this) : null;
        if(EXPORT_REPORT.equals(action)){startReportExport(intent);return START_NOT_STICKY;}
        if(RECOVER_REPORTS.equals(action)){recoverReports();return START_NOT_STICKY;}
        if(STORAGE_SCAN.equals(action)||STORAGE_CLEAN.equals(action)){startStorage(intent,STORAGE_CLEAN.equals(action));return START_NOT_STICKY;}
        if(STORAGE_SWEEP.equals(action)||STORAGE_SWEEP_REMOVE.equals(action)){startSweep(intent,STORAGE_SWEEP_REMOVE.equals(action));return START_NOT_STICKY;}
        if(FINISH.equals(action)){requestFinish();return START_NOT_STICKY;}
        if(STOP.equals(action)&&storageBusy){storageStopRequested.set(true);storageStatus="Cancelling storage work; waiting for owned file operations to finish…";publish();notifyStatus();return START_NOT_STICKY;}
        if(STOP.equals(action)){ClientRuntime r=runtime;if(busy&&!stopping&&r!=null&&r.requestStop()){stopping=true;stage="Stopping";detail=setupWorkerOwnsWake?"Waiting for runtime setup to stop safely.":"Waiting for the client and Wine to close.";publish();notifyStatus();}return START_NOT_STICKY;}
        if(!SETUP.equals(action)&&!IMPORT.equals(action)&&!RUN.equals(action)&&!CREATE.equals(action)&&!RESUME_FIRST_CREATION.equals(action))return START_NOT_STICKY;
        if(busy||storageBusy||reportExporting||ClientRuntime.operationInProgress()||ClientRuntime.cleanupBlocked(this)){blocked=ClientRuntime.cleanupBlocked(this);if(blocked){stage="Cleanup needs attention";detail="Export the report, force-stop this app in Android settings, then reopen.";publish();}return START_NOT_STICKY;}
        if(RUN.equals(action)||CREATE.equals(action)||RESUME_FIRST_CREATION.equals(action)){
            refreshProfileState();
            if((CREATE.equals(action)&&profileState!=ClientRuntime.ProfileState.ABSENT)
                    ||((RUN.equals(action)||RESUME_FIRST_CREATION.equals(action))&&profileState!=ClientRuntime.ProfileState.READY)){
                stage=profileState==ClientRuntime.ProfileState.ABSENT?"Saved profile missing":"Saved profile needs attention";
                detail=profileNote;publish();return START_NOT_STICKY;
            }
        }
        final android.net.Uri importUri=intent.getData();
        if(IMPORT.equals(action)&&importUri==null)return START_NOT_STICKY;
        // odin3: a system whose memory pages are not 4 KB cannot run the servers' x86 emulator. Say so
        // before anything starts; the Thor and every device this was built for use 4 KB pages. Nothing
        // is running at this point (the checks above returned otherwise).
        if(RUN.equals(action)||CREATE.equals(action)||RESUME_FIRST_CREATION.equals(action)){
            String unsupported=ClientDevice.unsupportedReason(ClientDevice.pageBytes());
            if(unsupported!=null){stage="This device cannot run the game";detail=unsupported;publish();return START_NOT_STICKY;}
        }
        final boolean setup=SETUP.equals(action), importing=IMPORT.equals(action), resuming=RESUME_FIRST_CREATION.equals(action), creating=CREATE.equals(action)||resuming;final String selectedSession;
        final Object setupOwner;
        try{setupOwner=setup?ClientRuntime.acquireSetupReservation(this):null;}
        catch(IOException failure){stage="Previous operation finishing";detail=failure.getMessage();publish();return START_NOT_STICKY;}
        PowerManager.WakeLock dispatchWake=null;
        try {
        storagePlan=null;
        busy=true;stopping=false;timedOut=false;blocked=false;inputReady=false;finishing=false;characterSaved=false;canReturnGround=false;canSaveLogout=false;inputSent=0;inputFailed=0;readyDeadlineUptimeMillis=0;saveDeadlineUptimeMillis=0;movementDeadlineUptimeMillis=0;sessionPhase="menu";certified=0;logs.setLength(0);frame=null;certificationErrors.clear();
        session=(RUN.equals(action)||creating)?UUID.randomUUID().toString().replace("-",""):"";
        stage=SETUP.equals(action)?"Setting up runtime":IMPORT.equals(action)?"Importing client data":"Starting CoH client";
        detail=SETUP.equals(action)?"Preparing the private runtime. Close other apps; setup pauses if available memory is low.":IMPORT.equals(action)?"Verify and import the reviewed COH asset ZIP.":"Opening the persistent database and verifying the saved character's destination before starting its MapServer and client. Native startup may take up to 40 minutes on the Thor.";
        getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("was_busy",true).commit();
        selectedSession=session;
        if(setup){setupStartedUtc=System.currentTimeMillis();lastSetupCheckpointUptime=0;lastSetupPhase="";setupFailureReport=null;setupWorkerOwnsWake=true;setupAppVersion=setupAppVersion();String appId=getPackageName();setupAppId=appId.substring(0,Math.min(160,appId.length()));}
        startForeground(NOTICE,notification());
        wake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"cohclient:operation");dispatchWake=wake;wake.acquire();
        final PowerManager.WakeLock operationWake=dispatchWake;
        publish();
        ClientRuntime instance=new ClientRuntime(this,new ClientRuntime.Listener(){
            @Override public void onStage(String name,String text){if(setup)try{checkpointSetup(name,text,"running",false);}catch(IOException failure){throw new IllegalStateException("Setup checkpoint could not be saved",failure);}main.post(()->{if(!busy||destroyed)return;if(!stopping&&!finishing){stage=name;detail=text;}publish();notifyStatus();});}
            @Override public void onLog(String text){main.post(()->{if(destroyed)return;logs.append(text).append('\n');if(logs.length()>6000)logs.delete(0,logs.length()-6000);publish();});}
            @Override public void onFrame(int[] pixels,int width,int height,long sequence){queueFrame(pixels,width,height,sequence);}
            @Override public void onInputState(boolean ready,boolean ending,boolean saved,boolean returnAvailable,boolean saveAvailable,long sent,long failed,long deadline,String phase,long saveDeadline,long movementDeadline){main.post(()->{if(!busy||destroyed)return;boolean noticeChanged=inputReady!=ready||finishing!=ending||characterSaved!=saved;inputReady=ready;finishing=ending;characterSaved=saved;canReturnGround=returnAvailable;canSaveLogout=saveAvailable;inputSent=sent;inputFailed=failed;readyDeadlineUptimeMillis=deadline;sessionPhase=phase;saveDeadlineUptimeMillis=saveDeadline;movementDeadlineUptimeMillis=movementDeadline;publish();if(noticeChanged)notifyStatus();});}
        });
        if(setup)instance.attachSetupReservation(setupOwner);
        if(RUN.equals(action)||creating)instance.attachStartupTiming(serviceReceiptElapsedRealtime,
                intent.getLongExtra(EXTRA_STARTUP_UI_ACTION_ELAPSED_REALTIME,-1),serviceThermal);
        runtime=instance;instance.setUiVisible(uiVisible);instance.noteAppVisibility(uiVisible);instance.recordLifecycle("operation_requested setup="+setup+" activity_visible="+uiVisible);
        worker.execute(()->{
            ClientRuntime.Result result=null;Exception failure=null;
            try{result=setup?executeSetup(instance):importing?instance.importAssets(importUri):(resuming?instance.runResumeCreation(selectedSession):creating?instance.runFreshCreation(selectedSession):instance.run(selectedSession));}catch(Exception e){failure=e;}
            catch(OutOfMemoryError heapFailure){failure=new IOException("Character operation stopped at its Java memory limit",heapFailure);}
            finally{if(setup)finishSetupWorker(operationWake,failure,setupOwner,result,instance.getLatestReport());}
            if(failure!=null && !setup) {
                try{instance.preserveFailureReport(failure);}
                catch(Exception | OutOfMemoryError reportFailure){
                    failure.addSuppressed(reportFailure);
                    failure=new IOException("The operation failed and its current-session report could not be saved. Earlier retained reports remain available. "+reportFailure.getClass().getSimpleName(),failure);
                }
            }
            final ClientRuntime.Result outcome=result;final Exception error=failure;
            main.post(()->{
                if(destroyed||runtime!=instance)return;
                blocked=instance.isCleanupBlocked();busy=false;inputReady=false;finishing=false;
                refreshProfileState();
                report=setup&&setupFailureReport!=null?setupFailureReport:outcome!=null?outcome.report:instance.getLatestReport();
                if(blocked){stage="Cleanup needs attention";detail="Export the report, then force-stop COH Character Reopen in Android settings before reopening.";}
                else if(stopping&&timedOut){stage="Stopped by Android";detail=timeoutDetail(!selectedSession.isEmpty(),false);}
                else if(stopping){stage="Stopped";detail="The operation stopped. Export the latest report to review cleanup.";}
                else if(error!=null){stage=setup?"Runtime setup stopped":"Test failed";detail="Export the latest report. "+(error.getMessage()==null?error.getClass().getSimpleName():error.getMessage());}
                else if(outcome!=null&&outcome.passed){stage=setup?"Runtime ready":importing?"Client data ready":creating?"Character creation check complete":"Character reopen check complete";detail=outcome.summary;}
                else {stage=setup?"Runtime setup incomplete":creating?"Character creation check incomplete":"Character reopen check incomplete";detail=outcome==null?"Export the latest report.":outcome.summary;}
                runtime=null;
                getSharedPreferences(PREFS,MODE_PRIVATE).edit().putBoolean("was_busy",false).putString("stage",stage).putString("detail",detail).putString("report",report==null?null:report.getPath()).putInt("certified",certified).putLong("input_sent",inputSent).putLong("input_failed",inputFailed).apply();
                if(operationWake!=null&&operationWake.isHeld())operationWake.release();stopForeground(STOP_FOREGROUND_REMOVE);publish();stopSelf();
            });
        });
        } catch(RuntimeException failure){failedOperationDispatch(setup,dispatchWake,setupOwner);}
        catch(OutOfMemoryError failure){if(!setup)throw failure;setupRecoveryReserve=null;failedOperationDispatch(true,dispatchWake,setupOwner);}
        return START_NOT_STICKY;
    }
    private Notification notification(){
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,ClientActivity.class),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b=new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.ic_menu_view).setContentTitle(storageBusy?"COH storage":"COH Character Reopen · "+stage).setContentText(storageBusy?storageStatus:detail).setContentIntent(open).setOngoing(busy||storageBusy||reportExporting).setOnlyAlertOnce(true);
        if(busy&&inputReady&&characterSaved)b.addAction(new Notification.Action.Builder(null,"Finish",PendingIntent.getService(this,2,new Intent(this,ClientService.class).setAction(FINISH),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE)).build());
        if(busy||storageBusy)b.addAction(new Notification.Action.Builder(null,storageBusy?"Cancel storage work":"Stop",PendingIntent.getService(this,1,new Intent(this,ClientService.class).setAction(STOP),PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE)).build());
        return b.build();
    }
    private void notifyStatus(){if(busy||storageBusy||reportExporting)((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).notify(NOTICE,notification());}
    @Override public void onDestroy(){destroyed=true;if(storageBusy)storageStopRequested.set(true);main.removeCallbacks(sessionDeadlineTick);ClientRuntime r=runtime;if(r!=null)r.requestStop();worker.shutdown();listeners.clear();try{unregisterReceiver(screenReceiver);}catch(Exception ignored){}if(!setupWorkerOwnsWake&&wake!=null&&wake.isHeld())wake.release();super.onDestroy();}
}
