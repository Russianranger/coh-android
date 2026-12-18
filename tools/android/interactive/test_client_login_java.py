"""0.13.94: the launcher's own login and quick login, app side (the shipped ClientLogin and
ClientZoning.plainStatus run for real; the wiring in ClientRuntime and ClientActivity read as text).

Owner, 2026-11-29: "a launcher ability to create a login that is not COHLOCAL/offline for the
username/password, and ... a quick login that will take you straight to the character screen".
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
ZONING_JAVA = ROOT / 'android/zoning/src/main/java/io/github/russianranger/cohclientinteractive/ClientZoning.java'
sys.path.insert(0, str(ROOT / 'armport/app'))
sys.path.insert(0, str(ROOT / 'android/guest'))
HARNESS = r'''
package io.github.russianranger.cohclientinteractive;
public final class LoginHost {
 static void need(boolean value,String what){if(!value)throw new AssertionError(what);}
 public static void main(String[] args){
  if(args[0].equals("key")){
   byte[] salt=new byte[16];for(int i=0;i<16;i++)salt[i]=(byte)Integer.parseInt(args[2].substring(i*2,i*2+2),16);
   System.out.println(ClientLogin.hex(ClientLogin.key(args[1],salt)));return;
  }
  need(ClientLogin.nameProblem("Ranger")==null&&ClientLogin.nameProblem("abc")==null&&ClientLogin.nameProblem("Fourteen123456")==null,"names");
  for(String bad:new String[]{null,"","ab","Fifteen12345678","Ran ger","Ranger!","Ränger","Ran_ger"})need(ClientLogin.nameProblem(bad)!=null,"name "+bad);
  need(ClientLogin.passwordProblem("Thor!2026")==null&&ClientLogin.passwordProblem("abcd")==null&&ClientLogin.passwordProblem("sixteen-chars-pw")==null,"passwords");
  for(String bad:new String[]{null,"","abc","seventeen-chars-pw","with space","quote\"d","tag<b>","amp&ersand","back\\slash","per%cent","ünicode1"})
   need(ClientLogin.passwordProblem(bad)!=null,"password "+bad);
  byte[] one=ClientLogin.newSalt(),two=ClientLogin.newSalt();
  need(one.length==16&&two.length==16&&!java.util.Arrays.equals(one,two),"salt");
  String salt=ClientLogin.hex(one),key=ClientLogin.hex(ClientLogin.key("Thor!2026",one));
  need(salt.length()==32&&key.length()==128&&ClientLogin.hexOf(salt,16)&&ClientLogin.hexOf(key,64)&&!ClientLogin.hexOf(salt.toUpperCase(),16)&&!ClientLogin.hexOf(key,63),"hex");
  need(ClientLogin.stored("Ranger",salt,key)&&!ClientLogin.stored("",salt,key)&&!ClientLogin.stored("Ranger","",key)&&!ClientLogin.stored("Ranger",salt,""),"stored");
  String[] env=ClientLogin.environment("Ranger",salt,key);
  need(env.length==3&&env[0].equals("COH_LOGIN_NAME=Ranger")&&env[1].equals("COH_LOGIN_SALT="+salt)&&env[2].equals("COH_LOGIN_KEY="+key),"environment");
  need(ClientLogin.environment("Ranger",salt,"").length==0&&ClientLogin.environment("","","").length==0,"no environment");
  need(ClientLogin.instruction("",false).equals("Log in with COHLOCAL / offline."),"default");
  need(ClientLogin.instruction("Ranger",false).equals("Log in with your launcher login (Ranger)."),"launcher");
  need(ClientLogin.instruction("Ranger",true).equals("The game logs in by itself (quick login)."),"quick");
  need(ClientLogin.summary("",false).equals("Login: COHLOCAL / offline (the default)."),"summary");
  need(ClientLogin.summary("Ranger",true).equals("Login: Ranger, with the password you set here. Quick login is on: the game goes straight to the character list."),"summary quick");
  // The plain status line follows the login in use.
  String tail=" Select a character and click Enter Game, or make a new one in an empty slot.";
  need(ClientZoning.plainStatus("Client ready for input",ClientLogin.instruction("",false)+tail)[1]
    .equals("Log in as COHLOCAL (offline), then choose a hero and click Enter Game, or make a new one in an empty slot."),"plain default");
  need(ClientZoning.plainStatus("Client ready for input",ClientLogin.instruction("Ranger",false)+tail)[1]
    .equals("Log in with your launcher login (Ranger), then choose a hero and click Enter Game, or make a new one in an empty slot."),"plain launcher");
  need(ClientZoning.plainStatus("Client ready for input",ClientLogin.instruction("Ranger",true)+tail)[1]
    .equals("The game logs in by itself. Then choose a hero and click Enter Game, or make a new one in an empty slot."),"plain quick");
  need(ClientZoning.plainStatus("Client ready for input",ClientLogin.instruction("",true)+" Create your character (any name).")[1]
    .startsWith("The game logs in by itself. Then create your hero."),"plain quick creation");
  System.out.println("login ok");
 }
}
'''


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK here')
class ClientLoginJava(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        source = work / 'io/github/russianranger/cohclientinteractive'
        source.mkdir(parents=True)
        shutil.copy(ZONING_JAVA, source / 'ClientZoning.java')
        shutil.copy(JAVA / 'ClientLogin.java', source / 'ClientLogin.java')
        (source / 'LoginHost.java').write_text(HARNESS)
        subprocess.run(['javac', '-d', str(work / 'out'), *[str(source / name) for name in
                        ('ClientZoning.java', 'ClientLogin.java', 'LoginHost.java')]],
                       check=True, capture_output=True, text=True)
        cls.out = str(work / 'out')

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def host(self, *arguments):
        done = subprocess.run(['java', '-cp', self.out, 'io.github.russianranger.cohclientinteractive.LoginHost',
                               *arguments], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_the_rules_the_settings_and_the_status_lines(self):
        self.assertEqual(self.host('rules'), 'login ok')

    def test_the_key_is_the_one_the_game_client_derives(self):
        # The client's side of the same key is run by armport/tests/test_single_player_login.py.
        for password, salt in (('offline', '00' * 16), ('Thor!2026', '0123456789abcdef0123456789abcdef'),
                               ('sixteen-chars-pw', '9f' * 16)):
            self.assertEqual(self.host('key', password, salt),
                             hashlib.pbkdf2_hmac('sha512', password.encode(), bytes.fromhex(salt), 10000, 64).hex())

    def test_the_guest_takes_what_the_app_sends_and_nothing_malformed(self):
        import armport_interactive as guest
        salt = '5a' * 16
        key = hashlib.pbkdf2_hmac('sha512', b'Thor!2026', bytes.fromhex(salt), 10000, 64).hex()
        report, variables = guest.client_login_environment(
            {'COH_LOGIN_NAME': 'Ranger', 'COH_LOGIN_SALT': salt, 'COH_LOGIN_KEY': key, 'COH_QUICK_LOGIN': '0'})
        self.assertEqual(variables, {'ARMPORT_LOGIN_NAME': 'Ranger', 'ARMPORT_LOGIN_SALT': salt, 'ARMPORT_LOGIN_KEY': key})
        self.assertEqual((report['launcher_login'], report['quick_login'], report['name'], report['account'],
                          report['saved_game_account_changed']), (True, False, 'Ranger', 'COHLOCAL', False))
        self.assertNotIn(salt, str(report))
        self.assertNotIn(key, str(report))
        report, variables = guest.client_login_environment({'COH_QUICK_LOGIN': '1'})
        self.assertEqual((variables, report['launcher_login'], report['quick_login']),
                         ({'ARMPORT_QUICK_LOGIN': '1'}, False, True))
        self.assertEqual(guest.client_login_environment({})[1], {})
        for broken in ({'COH_LOGIN_NAME': 'Ranger'}, {'COH_LOGIN_NAME': 'Ranger', 'COH_LOGIN_SALT': salt},
                       {'COH_LOGIN_NAME': 'Ran ger', 'COH_LOGIN_SALT': salt, 'COH_LOGIN_KEY': key},
                       {'COH_LOGIN_NAME': 'Ranger', 'COH_LOGIN_SALT': salt.upper(), 'COH_LOGIN_KEY': key},
                       {'COH_LOGIN_SALT': salt, 'COH_LOGIN_KEY': key}, {'COH_QUICK_LOGIN': 'yes'}):
            with self.assertRaises(guest.base.DiagnosticError, msg=str(broken)):
                guest.client_login_environment(broken)

    def test_the_client_s_lines_are_counted_once(self):
        import armport_interactive as guest
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'armport_stdio.txt'
            text = (b'ArmPort login: launcher login set\r\nArmPort login: launcher login refused\r\n'
                    b'ArmPort login: launcher login accepted\r\nother\r\n')
            log.write_bytes(text)
            self.assertEqual(guest.client_login_lines(log, text),
                             {'launcher_login_set': 1, 'launcher_login_malformed': 0, 'launcher_login_accepted': 1,
                              'launcher_login_refused': 1, 'quick_login_submitted': 0, 'quick_login_chose_server': 0})
            self.assertEqual(guest.client_login_lines(Path(directory) / 'missing',
                             b'ArmPort login: quick login submitted\n')['quick_login_submitted'], 1)

    def test_the_app_stores_no_password_and_sends_the_login_to_the_guest(self):
        runtime = (JAVA / 'ClientRuntime.java').read_text()
        self.assertIn('.putString("name",name).putString("salt",ClientLogin.hex(salt)).putString("key",ClientLogin.hex(ClientLogin.key(password,salt))).commit();', runtime)
        self.assertNotIn('putString("password"', runtime)
        self.assertIn('"COH_QUICK_LOGIN="+(quickLoginRequested?"1":"0"),', runtime)
        self.assertIn('command.addAll(command.indexOf("/usr/bin/python3"), Arrays.asList(loginEnvironmentRequested));', runtime)
        # A login setting, not a launch option: not in the table of options off the recommended set.
        self.assertNotIn('{"quick-login"', runtime)
        self.assertIn('.getBoolean("quick-login", false);', runtime)
        self.assertIn('.put("quick_login_requested", quickLoginRequested).put("launcher_login_set", !loginNameRequested.isEmpty())', runtime)
        self.assertIn('String login=ClientLogin.instruction(loginNameRequested,quickLoginRequested);', runtime)
        self.assertNotIn('Do not delete a character', runtime)
        self.assertNotIn('Log in with COHLOCAL / offline', runtime)        # every such line goes through ClientLogin

    def test_the_options_tab_has_the_login_above_the_launch_options(self):
        activity = (JAVA / 'ClientActivity.java').read_text()
        self.assertLess(activity.index('category(controls,"Game login",'), activity.index('category(controls,"Recommended",'))
        self.assertIn('controls.addView(button("Save login",this::saveLogin));', activity)
        self.assertIn('controls.addView(button("Back to COHLOCAL / offline",this::clearLogin));', activity)
        self.assertIn('InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD', activity)
        self.assertIn('loginPasswordField.setText("");', activity)
        self.assertIn('quickLogin.setOnCheckedChangeListener((button,checked)->{ClientRuntime.setQuickLoginEnabled(this,checked);showLogin();});', activity)
        self.assertNotIn('primalist,quickLogin', activity)        # "Restore recommended options" leaves it alone

    def test_the_new_source_is_part_of_the_apk(self):
        sys.path.insert(0, str(ROOT / 'armport/app'))
        import build_thor_apk
        self.assertIn('android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientLogin.java',
                      build_thor_apk.ADDED_JAVA_SOURCES)


if __name__ == '__main__':
    unittest.main()
