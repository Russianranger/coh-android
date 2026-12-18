"""0.13.95: the Commands tab (the shipped ClientCommands rules and the transport's own copy of them
run for real; the wiring in ClientRuntime, ClientService and ClientActivity read as text).

Owner, 2026-11-30: "could you create a command that can be activated with a tappable button so one
for /sgcreate but with one additional feature - before the command is entered, the user enters a
name for the supergroup ... Same for Enter Base and Exit Base ... it should be a 'Commands' tab,
and we will put any text based input commands into that tab".

The buttons themselves run in test_client_sidebar_commands.py (scenario "commands"), the typed
keys in test_input.py (game_command_*).
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
HARNESS = r'''
package io.github.russianranger.cohclientinteractive;
public final class CommandsHost {
 static void need(boolean value,String what){if(!value)throw new AssertionError(what);}
 public static void main(String[] args){
  ClientCommands.Command create=ClientCommands.Command.CREATE_SUPERGROUP,enter=ClientCommands.Command.ENTER_BASE,exit=ClientCommands.Command.EXIT_BASE;
  ClientCommands.Command binds=ClientCommands.Command.LOAD_BINDS;
  need(ClientCommands.Command.values().length==7,"seven commands");
  // 14.0.9 (the second-screen companion): a power or an inspiration by the name the game shows.
  for(ClientCommands.Command use:new ClientCommands.Command[]{ClientCommands.Command.USE_POWER,ClientCommands.Command.USE_INSPIRATION}){
    need(use.takesName&&use.chat.equals(use==ClientCommands.Command.USE_POWER?"/powexec_name":"/inspexec_name"),"use");
    for(String good:new String[]{"Fly","Fire Blast","Mark of the Beast","O2 Boost","Dr. Q's Aid","Rise & Shine!","Break Free","A234567890123456789012345678901234567890".substring(0,40)})
      need((use.chat+" "+good).equals(ClientCommands.line(use,good))&&ClientCommands.allowed(use.chat+" "+good)&&InteractiveRfbClient.gameCommandAllowed(use.chat+" "+good),"use "+good);
    for(String bad:new String[]{null,""," Fly","Fly ","Fire  Blast","Fly;quit","Fly\n","Fly$","Fly/","Fly\"x","A2345678901234567890123456789012345678901"})
      need(ClientCommands.line(use,bad)==null&&(bad==null||!ClientCommands.allowed(use.chat+" "+bad)&&!InteractiveRfbClient.gameCommandAllowed(use.chat+" "+bad)),"no use "+bad);
    need(!ClientCommands.allowed(use.chat)&&!InteractiveRfbClient.gameCommandAllowed(use.chat),"use bare");
  }
  need(!InteractiveRfbClient.gameCommandAllowed("/powexec_slot 1")&&!InteractiveRfbClient.gameCommandAllowed("/powexec_name"),"other exec");
  ClientCommands.Command level=ClientCommands.Command.SET_LEVEL;
  need(level.chat.equals("/levelup_xp")&&level.takesName&&level.safeName.equals("set_level"),"level");
  for(String good:new String[]{"2","9","10","49","50"})need(("/levelup_xp "+good).equals(ClientCommands.line(level,good))&&ClientCommands.allowed("/levelup_xp "+good)&&InteractiveRfbClient.gameCommandAllowed("/levelup_xp "+good),"level "+good);
  for(String bad:new String[]{null,"","0","1","51","99","100","05","-5","5 ","1e1","ten","5;quit","5\n"})need(ClientCommands.line(level,bad)==null&&(bad==null||!ClientCommands.allowed("/levelup_xp "+bad)&&!InteractiveRfbClient.gameCommandAllowed("/levelup_xp "+bad)),"no level "+bad);
  need(!ClientCommands.allowed("/levelup_xp")&&!InteractiveRfbClient.gameCommandAllowed("/levelup_xp")&&!InteractiveRfbClient.gameCommandAllowed("/levelup_wisdom 5"),"level bare");
  need(binds.chat.equals("/bind_load")&&!binds.takesName&&binds.safeName.equals("load_binds"),"binds");
  need(create.chat.equals("/sgcreate")&&create.takesName&&create.safeName.equals("create_supergroup"),"create");
  need(enter.chat.equals("/enterbase")&&!enter.takesName&&enter.safeName.equals("enter_base"),"enter");
  need(exit.chat.equals("/exitbase")&&!exit.takesName&&exit.safeName.equals("exit_base"),"exit");
  String longest="Thirty Two Characters Is The Max";need(longest.length()==32,"length");
  String[] good={"abc","Thor Testers","The 2nd-Wave","A-1",longest,"x y z"};
  String[] bad={null,"","ab",longest+"s"," abc","abc ","a  bc","Thor_Testers","Thor's","Thor!","Thor/x","Thor;quit","Thor\"","Thör","Thor\nx","Thor\tx"};
  for(String name:good){
   need(ClientCommands.supergroupNameProblem(name)==null,"good "+name);
   need(("/sgcreate "+name).equals(ClientCommands.line(create,name)),"line "+name);
  }
  for(String name:bad){
   need(ClientCommands.supergroupNameProblem(name)!=null,"bad "+name);
   need(ClientCommands.line(create,name)==null,"no line "+name);
  }
  need(ClientCommands.supergroupNameProblem("ab").equals("The supergroup name needs 3 to 32 characters."),"short");
  need(ClientCommands.supergroupNameProblem("Thor's").equals("The supergroup name can hold letters, digits, spaces and hyphens."),"characters");
  need(ClientCommands.supergroupNameProblem("a  bc").equals("The supergroup name cannot start or end with a space, or hold two spaces in a row."),"spaces");
  need("/enterbase".equals(ClientCommands.line(enter,null))&&"/enterbase".equals(ClientCommands.line(enter,"")),"enter line");
  need("/exitbase".equals(ClientCommands.line(exit,null)),"exit line");
  need(ClientCommands.line(enter,"abc")==null&&ClientCommands.line(exit,"abc")==null&&ClientCommands.line(null,"abc")==null,"no name for these");
  // The transport keeps its own copy of the rule (it has standalone users); the two must agree.
  java.util.List<String> lines=new java.util.ArrayList<>(java.util.Arrays.asList(null,"","/enterbase","/exitbase","/sgcreate","/sgcreate ",
    "/enterbase ","/enterbase now","/exitbase 1","/ENTERBASE","enterbase","/quit","/quittologin","/mapmove 1","/sgcreate\tabc","/sgcreateabc",
    "/bind_load","/bind_load keybinds.txt","/bind_load_file x","/bind_save","/bind_load "));
  for(String name:good)lines.add("/sgcreate "+name);
  for(String name:bad)if(name!=null)lines.add("/sgcreate "+name);        // "/sgcreate "+null would spell a name
  int allowed=0;
  for(String line:lines){
   need(ClientCommands.allowed(line)==InteractiveRfbClient.gameCommandAllowed(line),"agree "+line);
   if(ClientCommands.allowed(line))++allowed;
  }
  need(allowed==3+good.length,"allowed "+allowed);
  for(ClientCommands.Command command:ClientCommands.Command.values()){
   String[] sent=ClientCommands.sent(command,"Thor Testers");
   need(sent.length==2&&sent[1].startsWith(command.chat+(command.takesName?" Thor Testers":"")+" was typed into the game."),"sent "+command);
  }
  need(ClientCommands.sent(create,"Thor Testers")[0].equals("Supergroup command sent")&&ClientCommands.sent(enter,null)[0].equals("Enter base sent")
    &&ClientCommands.sent(exit,null)[0].equals("Exit base sent"),"headings");
  need(ClientCommands.unavailable(enter,false).equals("Enter base needs the Test option \"Supergroup bases\" ticked before Play."),"reason");
  need(ClientCommands.unavailable(enter,true)==null&&ClientCommands.unavailable(create,false)==null&&ClientCommands.unavailable(exit,false)==null,"no reason");
  need(ClientCommands.unavailable(binds,false)==null&&"/bind_load".equals(ClientCommands.line(binds,null))&&ClientCommands.sent(binds,null)[0].equals("Controller binds loaded"),"binds line");
  System.out.println("commands ok");
 }
}
'''


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK here')
class ClientCommandsJava(unittest.TestCase):
    def test_the_rules_the_lines_and_the_transport_s_copy_of_them(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source = work / 'io/github/russianranger/cohclientinteractive'
            source.mkdir(parents=True)
            (source / 'CommandsHost.java').write_text(HARNESS)
            subprocess.run(['javac', '-encoding', 'UTF-8', '-d', str(work / 'out'), str(JAVA / 'ClientCommands.java'), str(JAVA / 'CpAction.java'),
                            str(JAVA / 'InteractiveRfbClient.java'), str(source / 'CommandsHost.java')],
                           check=True, capture_output=True, text=True)
            done = subprocess.run(['java', '-cp', str(work / 'out'), 'io.github.russianranger.cohclientinteractive.CommandsHost'],
                                  capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout.strip()), (0, 'commands ok'), done.stderr)

    def test_the_transport_types_only_a_line_its_own_rule_accepts(self):
        transport = (JAVA / 'InteractiveRfbClient.java').read_text()
        self.assertIn('''    public synchronized void sendGameCommand(String line, long expectedEpoch) throws IOException {
        if (!gameCommandAllowed(line)) throw new IOException("Game command is unavailable");
        sendChatCommand(line, expectedEpoch);
    }''', transport)
        self.assertNotIn('ClientCommands.', transport)        # standalone users compile it without that class

    def test_the_runtime_sends_a_command_on_the_fps_buttons_route_and_gate(self):
        runtime = (JAVA / 'ClientRuntime.java').read_text()
        start = runtime.index('    public synchronized boolean requestGameCommand(ClientCommands.Command command, String name) {')
        body = runtime[start:runtime.index('    private boolean zoningEnabled() {', start)]
        self.assertIn('final String line = ClientCommands.line(command, name);\n        if (line == null || !canSendGameCommand(command)) return false;', body)
        self.assertIn('final long token = ++performanceCommandGeneration;\n        performanceCommandPending = true;', body)
        self.assertIn('|| observedClientPid != selectedPid || !performanceCommandInputAllowed())', body)
        self.assertIn('active.sendGameCommand(line, epoch);', body)
        self.assertIn('}, true, token);\n        if (!queued) { performanceCommandPending = false; return false; }', body)
        # The report's log names the command, never an effect the launcher cannot see.
        self.assertIn('recordLifecycle("game_command_submitted name=" + command.safeName', body)
        self.assertIn('" native_effect_verified=false");', body)
        self.assertIn('''    public synchronized boolean canSendGameCommand(ClientCommands.Command command) {
        return command != null && canSendPerformanceCommand()
                && ClientCommands.unavailable(command, supergroupBasesActive()) == null;
    }''', runtime)
        self.assertIn('public boolean supergroupBasesActive() { return supergroupBasesRequested && stockTravelRequested; }', runtime)
        service = (JAVA / 'ClientService.java').read_text()
        self.assertIn('return command!=null&&busy&&uiVisible&&inputReady&&!stopping&&!finishing&&!blocked&&active!=null\n'
                      '                &&active.canSendGameCommand(command);', service)
        self.assertIn('return canSendGameCommand(command)&&active!=null&&active.requestGameCommand(command,name);', service)

    def test_the_commands_tab_is_the_fourth_tab_and_asks_for_the_name_first(self):
        activity = (JAVA / 'ClientActivity.java').read_text()
        self.assertIn('String[] tabNames={"Play","Options","Setup","Commands","Controller"};', activity)   # 14.0.8: five tabs
        self.assertIn('buildSetupPage(menuPages[2]);buildCommandsPage(menuPages[3]);buildControllerPage(menuPages[4]);', activity)
        page = activity[activity.index('    private void buildCommandsPage(LinearLayout controls){'):
                        activity.index('    /** 0.13.86 (owner, 2026-11-25): Show FPS')]
        self.assertLess(page.index('controls.addView(text("Supergroup base",15,true));'),
                        page.index('createSupergroup=button("Create supergroup…",this::showSupergroupName);'))
        self.assertIn('enterBase=button("Enter base",()->sendGameCommand(ClientCommands.Command.ENTER_BASE,null));', page)
        self.assertIn('exitBase=button("Exit base",()->sendGameCommand(ClientCommands.Command.EXIT_BASE,null));', page)
        dialog = activity[activity.index('    private void showSupergroupName(){'):activity.index('    private void sendEnter(){')]
        self.assertIn('new InputFilter.LengthFilter(ClientCommands.NAME_MAX)', dialog)
        self.assertIn('String value=field.getText().toString().trim();', dialog)
        self.assertIn('String problem=ClientCommands.supergroupNameProblem(value);\n'
                      '                    if(problem!=null){Toast.makeText(this,problem,Toast.LENGTH_LONG).show();return;}', dialog)
        self.assertIn('if(!service.requestGameCommand(ClientCommands.Command.CREATE_SUPERGROUP,value))', dialog)
        self.assertIn('dialog.setOnDismissListener(d->{textDialogVisible=false;activeTextDialog=null;', dialog)
        # The option's own text points at the tab.
        self.assertIn('Supergroup bases (test; create a supergroup and enter its base from the Commands tab;', activity)

    def test_the_new_source_is_part_of_the_apk(self):
        sys.path.insert(0, str(ROOT / 'armport/app'))
        import build_thor_apk
        self.assertIn('android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientCommands.java',
                      build_thor_apk.ADDED_JAVA_SOURCES)
        self.assertGreaterEqual(build_thor_apk.VERSION_CODE, 110)      # the Commands tab arrived in 0.13.95 (110)


if __name__ == '__main__':
    unittest.main()
