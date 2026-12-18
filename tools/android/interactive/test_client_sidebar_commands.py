"""Execute shipped sidebar readiness and controller edges against host UI adapters.

Controller buttons reach the game through the shipped ControllerInput model, its default
profile and the activity's ControllerBridge target; only the Android device adapter is a stub.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT/'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
sys.path.insert(0, str(Path(__file__).parent))
from test_storage_ui import production_method

HOST = r'''
import java.util.*;
import io.github.russianranger.cohclientinteractive.ClientCommands;
import io.github.russianranger.cohclientinteractive.ClientInput;
import io.github.russianranger.cohclientinteractive.ControllerBridge;
import io.github.russianranger.cohclientinteractive.ControllerInput;
class SystemClock {static long now=100;static long uptimeMillis(){return now;}}
class Toast {static final int LENGTH_SHORT=0;static Toast makeText(Object owner,String text,int length){return new Toast();}void show(){}}
class Button {
    String label;boolean enabled=true,pressed;Runnable click;
    Button(String value,Runnable action){label=value;click=action;}
    void setEnabled(boolean value){enabled=value;}void setPressed(boolean value){pressed=value;}
    void tap(){if(enabled)click.run();}
}
class LinearLayout {
    List<Object> children=new ArrayList<>();LinearLayout(Object owner){}
    void addView(Object value){children.add(value);}void addView(Object value,Object params){children.add(value);}
    static class LayoutParams {LayoutParams(int x,int y,int weight){}}
}
class InputDevice {static final int SOURCE_GAMEPAD=0x401;}
class KeyEvent {
    static final int ACTION_DOWN=0,ACTION_UP=1;
    static final int KEYCODE_DPAD_LEFT=21,KEYCODE_DPAD_UP=19,KEYCODE_DPAD_RIGHT=22,KEYCODE_DPAD_DOWN=20;
    static final int KEYCODE_ESCAPE=111,KEYCODE_ENTER=66,KEYCODE_NUMPAD_ENTER=160,KEYCODE_TAB=61;
    static final int KEYCODE_DEL=67,KEYCODE_FORWARD_DEL=112,KEYCODE_SHIFT_LEFT=59,KEYCODE_SHIFT_RIGHT=60;
    static final int KEYCODE_CTRL_LEFT=113,KEYCODE_CTRL_RIGHT=114,KEYCODE_ALT_LEFT=57,KEYCODE_ALT_RIGHT=58;
    static final int KEYCODE_BUTTON_A=96,KEYCODE_BUTTON_B=97,KEYCODE_BUTTON_X=99;
    static final int KEYCODE_BUTTON_L1=102,KEYCODE_BUTTON_R1=103,KEYCODE_BUTTON_THUMBL=106,KEYCODE_BUTTON_START=108;
    final int code,action,repeat,source,unicode;
    KeyEvent(int code,int action,int repeat,int source,int unicode){this.code=code;this.action=action;this.repeat=repeat;this.source=source;this.unicode=unicode;}
    int getKeyCode(){return code;}int getAction(){return action;}int getRepeatCount(){return repeat;}
    int getSource(){return source;}int getUnicodeChar(){return unicode;}
}
// The Android adapter's key path: mapped controller buttons only, repeats dropped.
class ControllerManager {
    final ControllerInput input;
    ControllerManager(ControllerInput.Sink sink){input=new ControllerInput(sink);}
    void capture(boolean active){input.activate(false);input.activate(active);}
    int layerCount(){return input.layerCount();}
    boolean key(KeyEvent event){
        if((event.getSource()&InputDevice.SOURCE_GAMEPAD)!=InputDevice.SOURCE_GAMEPAD||!input.active())return false;
        String source=ControllerInput.keySource(event.getKeyCode());
        if(source==null)return false;
        if(event.getAction()==KeyEvent.ACTION_DOWN&&event.getRepeatCount()>0)return true;
        input.value(source,event.getAction()==KeyEvent.ACTION_DOWN?1:0);return true;
    }
}
class BaseActivity {
    boolean focus=true;boolean hasWindowFocus(){return focus;}
    public boolean dispatchKeyEvent(KeyEvent event){return false;}
    public void onWindowFocusChanged(boolean value){focus=value;}
    public void onReleaseAll(String session){}
}
class ClientService {
    static class State {
        boolean busy=true,inputReady=true,finishing,blocked,characterSaved,canSaveLogout=true;
        String session="0123456789abcdef0123456789abcdef",sessionPhase="connected";
        long movementDeadlineUptimeMillis=10000,saveDeadlineUptimeMillis=15000;
    }
    boolean allow=true,pending,reject,enterReject;
    int enterRequests,cancellations,orderedReleases;
    List<ClientInput.PerformanceCommand> commands=new ArrayList<>();
    List<String> keys=new ArrayList<>();Set<Integer> held=new LinkedHashSet<>();
    boolean canSendPerformanceCommand(){return allow&&!pending;}
    boolean isPerformanceCommandPending(){return pending;}
    boolean requestPerformanceCommand(ClientInput.PerformanceCommand command){
        if(!canSendPerformanceCommand()||reject)return false;commands.add(command);pending=true;return true;
    }
    // 0.13.95, the Commands tab: the runtime's gate (the FPS buttons' gate; Enter base needs the launch's option).
    boolean bases=true;List<String> gameCommands=new ArrayList<>();
    boolean canSendGameCommand(ClientCommands.Command command){return canSendPerformanceCommand()&&ClientCommands.unavailable(command,bases)==null;}
    boolean requestGameCommand(ClientCommands.Command command,String name){
        String line=ClientCommands.line(command,name);
        if(line==null||!canSendGameCommand(command)||reject)return false;gameCommands.add(line);pending=true;return true;
    }
    boolean requestEnter(){if(pending||enterReject)return false;++enterRequests;return true;}
    boolean sendKey(String session,int key,boolean down){
        if(pending)return false;keys.add(key+":"+down);if(down)held.add(key);else held.remove(key);return true;
    }
    void releaseAllInputs(String session){++cancellations;pending=false;for(int key:held)keys.add(key+":false");held.clear();}
    void releaseInput(String session){++orderedReleases;}
    boolean canCaptureContact(){return !pending;}boolean canOpenTaskContact(){return !pending;}
    boolean canCaptureTask(boolean done){return !pending;}boolean canCompleteAcceptedTask(){return !pending;}
    boolean canRequestSaveLogout(){return !pending;}
}
class Surface {
    final HostActivity ui;boolean enabled=true;int buttons;
    Surface(HostActivity value){ui=value;}
    void setControllerButtons(int value){buttons=value;}
    void movePointer(float dx,float dy){}void wheel(int amount){}
    void setInputEnabled(boolean value){if(enabled&&!value)releaseInput();enabled=value;}
    void releaseInput(){ui.onReleaseAll(ui.shownSession);}
}
class HostActivity extends BaseActivity {
    ClientService service=new ClientService();ClientService.State state=new ClientService.State();
    Surface display=new Surface(this);
    Button enterKey,showFps,fps10,fps30,fps60,typeText;
    Button createSupergroup,enterBase,exitBase,setLevel;int nameRequests;
    void showSupergroupName(){++nameRequests;}void refreshCommandsNote(){}
    Button captureContact=new Button("",()->{}),openTaskContact=new Button("",()->{}),captureAcceptedTask=new Button("",()->{});
    Button completeTask=new Button("",()->{}),captureCompletedTask=new Button("",()->{}),saveLogout=new Button("",()->{});
    boolean inputActive=true,textDialogVisible,movementSuppressed,deadlineMovementSuppressed,orderedInputRelease;
    String shownSession=state.session;float rightX,rightY;int textRequests,chatRequests;
    final ClientInput.KeyOwners heldKeys=new ClientInput.KeyOwners();
    final ClientInput.WalkingKeys walkingKeys=new ClientInput.WalkingKeys();
    final ClientInput.StartButton startButton=new ClientInput.StartButton();
    final Set<Integer> heldButtons=new HashSet<>();
    final List<Button> movementButtons=new ArrayList<>();
    ControllerManager controller;final ControllerBridge controllerOutput=new ControllerBridge(controllerTarget());
    boolean controllerCapturing,mappingsOpen,menuOpen,controlsDragging;
    void ui(String event){}void setMenuOpen(boolean open){menuOpen=open;}void immersive(){}void cancelControlsGesture(){}void showLayer(int index,String name){}
    Button button(String name,Runnable action){return new Button(name,action);}
    void showTextInput(){++textRequests;}
    void showChatInput(){++chatRequests;}
    void refreshZoningControls(){}
    HostActivity(){LinearLayout controls=new LinearLayout(this);BUILD_CONTROLS controller=new ControllerManager(controllerOutput);refreshControllerCapture();}
    PRODUCTION_METHODS
    void refresh(){refreshDeadlineControls();}
    void command(ClientInput.PerformanceCommand value){sendPerformanceCommand(value);}
    void enter(){sendEnter();}
    void gameCommand(ClientCommands.Command value,String name){sendGameCommand(value,name);}
    boolean commandButtons(boolean create,boolean enter,boolean exit){return createSupergroup.enabled==create&&enterBase.enabled==enter&&exitBase.enabled==exit;}
    void holdKey(){heldKeys.press(21,'w',this::sendOwnedKey);}
    void key(int code,int action,int repeat){dispatchKeyEvent(new KeyEvent(code,action,repeat,InputDevice.SOURCE_GAMEPAD,0));}
}
public class SidebarHost {
    static void need(boolean value){if(!value)throw new AssertionError();}
    static void noCommands(HostActivity ui){need(ui.service==null||ui.service.commands.isEmpty());}
    public static void main(String[] args){
        HostActivity ui=new HostActivity();ui.refresh();
        switch(args[0]) {
        case "buttons":
            need(ui.enterKey.label.equals("Enter / Start")&&ui.showFps.label.equals("Show FPS"));
            need(ui.fps10.label.equals("10 FPS")&&ui.fps30.label.equals("30 FPS")&&ui.fps60.label.equals("60 FPS"));
            ui.showFps.tap();need(ui.service.commands.equals(Arrays.asList(ClientInput.PerformanceCommand.SHOW_FPS)));
            ui.service.pending=false;ui.refresh();ui.fps10.tap();
            ui.service.pending=false;ui.refresh();ui.fps30.tap();
            ui.service.pending=false;ui.refresh();ui.fps60.tap();
            need(ui.service.commands.equals(Arrays.asList(ClientInput.PerformanceCommand.SHOW_FPS,
                ClientInput.PerformanceCommand.FPS_10,ClientInput.PerformanceCommand.FPS_30,ClientInput.PerformanceCommand.FPS_60)));break;
        case "login":
            ui.state.sessionPhase="menu";ui.state.canSaveLogout=false;ui.refresh();
            need(!ui.showFps.enabled&&!ui.fps10.enabled&&!ui.fps30.enabled&&!ui.fps60.enabled&&ui.enterKey.enabled);
            ui.command(ClientInput.PerformanceCommand.FPS_30);noCommands(ui);
            ui.enterKey.tap();need(ui.service.enterRequests==1);break;
        case "world_capability":
            ui.state.canSaveLogout=false;ui.refresh();need(ui.showFps.enabled&&ui.fps10.enabled&&ui.fps30.enabled&&ui.fps60.enabled);
            ui.state.sessionPhase="grounded";ui.refresh();need(ui.showFps.enabled);break;
        case "gates":
            for(int flag=0;flag<13;++flag){ui=new HostActivity();
                if(flag==0)ui.inputActive=false;if(flag==1)ui.state.inputReady=false;
                if(flag==2)ui.state.busy=false;if(flag==3)ui.state.finishing=true;
                if(flag==4)ui.state.blocked=true;if(flag==5)ui.state.characterSaved=true;
                if(flag==6)ui.shownSession="";if(flag==7)ui.shownSession="foreign";
                if(flag==8)ui.textDialogVisible=true;if(flag==9)ui.movementSuppressed=true;
                if(flag==10)ui.state.movementDeadlineUptimeMillis=SystemClock.now;
                if(flag==11)ui.focus=false;if(flag==12)ui.service=null;
                ui.refresh();need(!ui.showFps.enabled&&!ui.fps10.enabled&&!ui.fps30.enabled&&!ui.enterKey.enabled);
                ui.command(ClientInput.PerformanceCommand.FPS_30);ui.enter();noCommands(ui);
            }break;
        case "native_rejection":
            ui.service.allow=false;ui.refresh();need(!ui.showFps.enabled);ui.command(ClientInput.PerformanceCommand.FPS_30);noCommands(ui);
            ui.service.allow=true;ui.service.reject=true;ui.command(ClientInput.PerformanceCommand.FPS_30);noCommands(ui);
            ui.command(null);noCommands(ui);break;
        case "owned_command": {
            ui.holdKey();ui.heldButtons.add(KeyEvent.KEYCODE_BUTTON_A);
            ui.command(ClientInput.PerformanceCommand.FPS_30);need(ui.service.pending&&ui.service.held.isEmpty());
            need(!ui.heldKeys.contains(21)&&ui.heldButtons.isEmpty());
            int discarded=ui.service.cancellations;
            ui.refresh();need(ui.service.pending&&ui.service.cancellations==discarded);
            need(!ui.showFps.enabled&&!ui.fps10.enabled&&!ui.fps30.enabled&&!ui.enterKey.enabled&&!ui.typeText.enabled);
            ui.command(ClientInput.PerformanceCommand.FPS_10);ui.enter();
            need(ui.service.commands.size()==1&&ui.service.enterRequests==0);
            need(ui.dispatchKeyEvent(new KeyEvent(KeyEvent.KEYCODE_ENTER,0,0,0x101,0))==false);
            ui.service.pending=false;ui.refresh();need(ui.showFps.enabled&&ui.enterKey.enabled);break;
        }
        case "focus_cancel":
            ui.command(ClientInput.PerformanceCommand.FPS_30);need(ui.service.pending);
            ui.onWindowFocusChanged(false);need(!ui.service.pending&&!ui.showFps.enabled&&!ui.enterKey.enabled);
            ui.onWindowFocusChanged(true);ui.refresh();need(ui.showFps.enabled);break;
        case "start_once":
            ui.key(KeyEvent.KEYCODE_BUTTON_START,0,0);need(ui.service.enterRequests==1);
            ui.key(KeyEvent.KEYCODE_BUTTON_START,0,0);ui.key(KeyEvent.KEYCODE_BUTTON_START,0,1);
            ui.key(KeyEvent.KEYCODE_BUTTON_START,0,2);need(ui.service.enterRequests==1);
            ui.key(KeyEvent.KEYCODE_BUTTON_START,1,0);need(ui.service.enterRequests==1);
            ui.key(KeyEvent.KEYCODE_BUTTON_START,0,0);need(ui.service.enterRequests==2);break;
        case "start_login":
            ui.state.sessionPhase="menu";ui.state.canSaveLogout=false;ui.refresh();
            ui.key(KeyEvent.KEYCODE_BUTTON_START,0,0);ui.key(KeyEvent.KEYCODE_BUTTON_START,1,0);
            need(ui.service.enterRequests==1&&ui.service.cancellations==0&&ui.service.orderedReleases>0);noCommands(ui);break;
        case "start_transition":
            ui.inputActive=false;ui.key(KeyEvent.KEYCODE_BUTTON_START,0,0);
            ui.inputActive=true;ui.key(KeyEvent.KEYCODE_BUTTON_START,0,1);need(ui.service.enterRequests==0);
            ui.key(KeyEvent.KEYCODE_BUTTON_START,1,0);ui.key(KeyEvent.KEYCODE_BUTTON_START,0,0);
            need(ui.service.enterRequests==1);
            ui.onWindowFocusChanged(false);ui.onWindowFocusChanged(true);
            ui.key(KeyEvent.KEYCODE_BUTTON_START,0,3);need(ui.service.enterRequests==1);
            ui.key(KeyEvent.KEYCODE_BUTTON_START,1,0);ui.key(KeyEvent.KEYCODE_BUTTON_START,0,0);
            need(ui.service.enterRequests==2);break;
        case "other_controls":
            ui.key(KeyEvent.KEYCODE_BUTTON_A,0,0);need(ui.display.buttons==1);
            ui.key(KeyEvent.KEYCODE_BUTTON_L1,0,0);need(ui.display.buttons==5);
            ui.key(KeyEvent.KEYCODE_BUTTON_A,1,0);need(ui.display.buttons==4);
            ui.key(KeyEvent.KEYCODE_BUTTON_L1,1,0);need(ui.display.buttons==0);
            ui.key(KeyEvent.KEYCODE_BUTTON_B,0,0);ui.key(KeyEvent.KEYCODE_BUTTON_B,1,0);
            ui.key(KeyEvent.KEYCODE_BUTTON_X,0,0);ui.key(KeyEvent.KEYCODE_BUTTON_X,1,0);
            need(ui.service.keys.equals(Arrays.asList("65307:true","65307:false","32:true","32:false")));
            ui.key(KeyEvent.KEYCODE_BUTTON_THUMBL,0,0);need(ui.textRequests==1);break;
        case "keyboard_enter":
            ui.dispatchKeyEvent(new KeyEvent(KeyEvent.KEYCODE_ENTER,0,0,0x101,0));
            ui.dispatchKeyEvent(new KeyEvent(KeyEvent.KEYCODE_ENTER,1,0,0x101,0));
            need(ui.service.keys.equals(Arrays.asList("65293:true","65293:false")));
            need(ui.service.enterRequests==0);break;
        case "commands":
            // 0.13.95 (owner, 2026-11-30): the Commands tab's three buttons.
            need(ui.createSupergroup.label.equals("Create supergroup…")&&ui.enterBase.label.equals("Enter base")&&ui.exitBase.label.equals("Exit base"));
            need(ui.commandButtons(true,true,true));
            ui.enterBase.tap();need(ui.service.gameCommands.equals(Arrays.asList("/enterbase")));
            // While a command is being typed, nothing else can be asked for.
            ui.refresh();need(ui.commandButtons(false,false,false));
            ui.exitBase.tap();ui.gameCommand(ClientCommands.Command.EXIT_BASE,null);need(ui.service.gameCommands.size()==1);
            ui.service.pending=false;ui.refresh();ui.exitBase.tap();
            need(ui.service.gameCommands.equals(Arrays.asList("/enterbase","/exitbase")));
            // Create supergroup asks for the name first; the name dialog then sends the line.
            ui.service.pending=false;ui.refresh();ui.createSupergroup.tap();
            need(ui.nameRequests==1&&ui.service.gameCommands.size()==2);
            ui.gameCommand(ClientCommands.Command.CREATE_SUPERGROUP,"Thor Testers");
            need(ui.service.gameCommands.get(2).equals("/sgcreate Thor Testers"));
            ui.service.pending=false;ui.refresh();
            ui.gameCommand(ClientCommands.Command.CREATE_SUPERGROUP,"x");ui.gameCommand(ClientCommands.Command.CREATE_SUPERGROUP,null);
            ui.gameCommand(ClientCommands.Command.ENTER_BASE,"a name");ui.gameCommand(null,null);
            need(ui.service.gameCommands.size()==3&&!ui.service.pending);
            // A launch without "Supergroup bases": Enter base is off, the other two stay.
            ui.service.bases=false;ui.refresh();need(ui.commandButtons(true,false,true));
            ui.enterBase.tap();ui.gameCommand(ClientCommands.Command.ENTER_BASE,null);need(ui.service.gameCommands.size()==3);
            ui.service.bases=true;ui.refresh();need(ui.commandButtons(true,true,true));
            // The FPS buttons' gates: not at the login screen, not after the save, not behind a dialog, not without focus.
            ui.state.sessionPhase="login";ui.refresh();need(ui.commandButtons(false,false,false));
            ui.gameCommand(ClientCommands.Command.EXIT_BASE,null);need(ui.service.gameCommands.size()==3);
            ui.state.sessionPhase="grounded";ui.refresh();need(ui.commandButtons(true,true,true));
            ui.state.characterSaved=true;ui.refresh();need(ui.commandButtons(false,false,false));
            ui.state.characterSaved=false;ui.textDialogVisible=true;ui.refresh();need(ui.commandButtons(false,false,false));
            ui.gameCommand(ClientCommands.Command.EXIT_BASE,null);need(ui.service.gameCommands.size()==3);
            ui.textDialogVisible=false;ui.refresh();need(ui.commandButtons(true,true,true));
            ui.service.allow=false;ui.refresh();need(ui.commandButtons(false,false,false));
            ui.service.allow=true;ui.service.reject=true;ui.refresh();ui.exitBase.tap();need(ui.service.gameCommands.size()==3);
            noCommands(ui);break;
        case "allowlist":
            need(ClientInput.PerformanceCommand.values().length==4);
            need(ClientInput.PerformanceCommand.SHOW_FPS.safeName.equals("show_fps"));
            need(ClientInput.PerformanceCommand.FPS_10.safeName.equals("cap_10"));
            need(ClientInput.PerformanceCommand.FPS_30.safeName.equals("cap_30"));
            need(ClientInput.PerformanceCommand.FPS_60.safeName.equals("cap_60"));
            ClientInput.StartButton start=new ClientInput.StartButton();need(!start.press(1)&&!start.press(0));
            start.release();need(start.press(0)&&!start.press(0));start.reset();need(!start.press(2));break;
        default:throw new AssertionError("Unknown sidebar scenario");
        }
    }
}
'''


class SidebarCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        text = (JAVA/'ClientActivity.java').read_text()
        methods = [production_method(text, signature) for signature in (
            'private boolean commandInputBusy(', 'private boolean gameInputOpen(',
            'private boolean ownedInputOpen(', 'private boolean canSendPerformanceCommand(',
            'private void refreshPerformanceControls(', 'private void sendPerformanceCommand(',
            'private void refreshCommandControls(', 'private void sendGameCommand(',
            'private void sendEnter(', 'private boolean canWalk(', 'private boolean movementWindowOpen(',
            'private void refreshDeadlineControls(', 'private void refreshMovementControls(',
            'private void pressKey(', 'private void releaseKey(', 'private boolean sendOwnedKey(',
            'private void releaseRemoteInputs(', 'private void resetLocalInputs(',
            'private void releaseControls()', 'private void releaseControls(boolean',
            '@Override public boolean dispatchKeyEvent(', '@Override public void onWindowFocusChanged(',
            '@Override public void onReleaseAll(String session)', 'private ControllerBridge.Target controllerTarget(',
            'private void controllerCommand(', 'private boolean controllerCaptures(', 'private void refreshControllerCapture(',
            'private boolean controllerKey(')]
        start = text.index('        typeText=button("Send text / L3"')
        # 0.13.83: the commands sit on the Play tab. 0.13.86: Show FPS and the caps are built for the Options tab.
        end = text.index('        saveLogout=button("Save character / log out"', start)
        fps = text.index('        showFps=button("Show FPS"')
        fps_end = text.index('\n    }\n', fps)
        # 0.13.95: the Commands tab's three buttons (the line under them needs Android views and is left out).
        commands = text.index('        createSupergroup=button("Create supergroup…"')
        commands_end = text.index('        commandsNote=text(', commands)
        cls.directory = tempfile.TemporaryDirectory(prefix='coh-sidebar-ui-')
        cls.path = Path(cls.directory.name)
        host = cls.path/'SidebarHost.java'
        host.write_text(HOST.replace('PRODUCTION_METHODS', '\n'.join(methods))
            .replace('BUILD_CONTROLS', text[start:end] + text[fps:fps_end] + text[commands:commands_end]))
        subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8',
            '-d', str(cls.path), str(JAVA/'ClientInput.java'), str(JAVA/'ClientCommands.java'), str(JAVA/'CpAction.java'), str(JAVA/'ControllerInput.java'),
            str(JAVA/'ControllerBridge.java'), str(host)],
            check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def scenario(self, name):
        subprocess.run(['java', '-cp', str(self.path), 'SidebarHost', name],
            check=True, capture_output=True, text=True, timeout=10)

    def test_sidebar_buttons_request_only_the_three_fixed_native_actions(self): self.scenario('buttons')
    def test_login_has_enter_without_performance_command_or_credential_submission(self): self.scenario('login')
    def test_connected_and_grounded_performance_actions_use_the_runtime_capability(self): self.scenario('world_capability')
    def test_unready_foreign_saved_paused_dialog_and_expired_sessions_cannot_send(self): self.scenario('gates')
    def test_invalid_and_rejected_requests_cannot_queue_commands(self): self.scenario('native_rejection')
    def test_pending_command_releases_old_input_and_survives_its_automatic_surface_disable(self): self.scenario('owned_command')
    def test_explicit_focus_loss_cancels_the_command_and_allows_a_fresh_request(self): self.scenario('focus_cancel')
    def test_short_start_press_queues_one_enter_and_repeats_or_release_do_not_duplicate_it(self): self.scenario('start_once')
    def test_start_can_submit_the_native_login_field_without_typing_a_command(self): self.scenario('start_login')
    def test_held_start_cannot_submit_after_input_readiness_or_focus_changes(self): self.scenario('start_transition')
    def test_click_shoulders_escape_jump_and_text_controller_mappings_are_preserved(self): self.scenario('other_controls')
    def test_hardware_keyboard_enter_preserves_ordinary_key_ownership(self): self.scenario('keyboard_enter')
    def test_enum_allowlist_and_start_latch_reject_replayed_edges(self): self.scenario('allowlist')
    def test_the_commands_tab_buttons_type_only_their_own_lines_under_the_fps_buttons_gate(self): self.scenario('commands')


if __name__ == '__main__':
    unittest.main()
