#!/usr/bin/env python3
"""Exercise shipped input mapping and serialized RFB events without an Android device."""
from pathlib import Path
import importlib.util
import os
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
HARNESS = r'''
import io.github.russianranger.cohclientinteractive.*;
import java.io.*;
import java.nio.file.*;
public class InputHarness {
  static void check(boolean ok) { if (!ok) throw new AssertionError(); }
  public static void main(String[] args) throws Exception {
    if (args[0].equals("mapping")) {
      check(ClientInput.map(99,300,1000,600,800,600,false)==null);
      ClientInput.Point left=ClientInput.map(100,0,1000,600,800,600,false);
      check(left.x==0 && left.y==0);
      ClientInput.Point center=ClientInput.map(500,300,1000,600,800,600,false);
      check(center.x==400 && center.y==300);
      check(ClientInput.map(900,300,1000,600,800,600,false)==null);
      ClientInput.Point drag=ClientInput.map(2000,-100,1000,600,800,600,true);
      check(drag.x==799 && drag.y==0);
      check(ClientInput.map(100,99,800,800,800,600,false)==null);
      check(ClientInput.map(100,100,800,800,800,600,false).y==0);
      check(ClientInput.map(Float.NaN,100,800,600,800,600,true)==null);
      check(ClientInput.map(100,100,800,600,5000,600,true)==null);
      check(ClientInput.map(1023.9f,767.9f,1024,768,1024,768,false).x==1023);
      // 14.0.1: the game's screen may be any of the offered sizes; a touch maps onto each of them.
      check(ClientInput.map(1919.9f,1079.9f,1920,1080,1920,1080,false).x==1919);
      check(ClientInput.map(960,540,1920,1080,1280,720,false).x==640 && ClientInput.map(960,540,1920,1080,1280,720,false).y==360);
      check(ClientInput.map(100,100,800,600,1921,600,true)==null && ClientInput.map(100,100,800,600,800,1201,true)==null);
      check(ClientInput.SCREENS.length==6 && ClientInput.SCREENS[0][0]==800 && ClientInput.SCREENS[0][1]==600);
      for(int[] size:ClientInput.SCREENS){
        String name=size[0]+"x"+size[1];
        check(ClientInput.screen(name).equals(name) && ClientInput.frameSize(size[0],size[1]));
        check(ClientInput.map(size[0]-.5f,size[1]-.5f,size[0],size[1],size[0],size[1],false).x==size[0]-1);
      }
      for(String bad:new String[]{null,"","1280x721","1280X720","1280x720 ","640x480","2560x1440","800x600x1","x","1280"}){
        check(ClientInput.screen(bad).equals("800x600"));
        check(ClientInput.offeredScreen(bad)==null);           // 14.0.2: a size the game was asked for that the app does not offer
      }
      check("1280x720".equals(ClientInput.offeredScreen("1280x720")) && "800x600".equals(ClientInput.offeredScreen("800x600"))
          && ClientInput.offeredScreen("1366x768")==null);
      check(ClientInput.frameSize(320,200) && ClientInput.frameSize(1920,1200) && ClientInput.frameSize(1280,720));
      check(!ClientInput.frameSize(319,200) && !ClientInput.frameSize(320,199) && !ClientInput.frameSize(1921,1200)
          && !ClientInput.frameSize(1920,1201) && !ClientInput.frameSize(-1,-1) && !ClientInput.frameSize(1L<<40,600));
      check(ClientInput.axis(0.1f)==0 && ClientInput.axis(-0.18f)==0);
      check(ClientInput.axis(1)==1 && ClientInput.axis(-1)==-1 && ClientInput.axis(Float.NaN)==0);
      check(ClientInput.validText("COHINPUT") && !ClientInput.validText("login\n"));
      check(!ClientInput.validText(new String(new char[33]).replace('\0','a')));
      check(!ClientInput.validText("") && !ClientInput.validText("\u00e9"));
      check(ClientInput.unicodeKeysym('A')==65 && ClientInput.unicodeKeysym(0x20ac)==0x010020ac);
      check(ClientInput.unicodeKeysym(0xd800)==0 && ClientInput.unicodeKeysym('\n')==0);
      System.out.println("mapping passed"); return;
    }
    final java.util.concurrent.CountDownLatch neutralSent=new java.util.concurrent.CountDownLatch(1);
    final java.util.concurrent.CountDownLatch commandKeySent=new java.util.concurrent.CountDownLatch(1);
    final java.util.List<Long> keyTimes=new java.util.ArrayList<>();
    ByteArrayOutputStream output=new ByteArrayOutputStream(){
      private int flushed;
      @Override public void write(int value){super.write(value);Thread.yield();}
      @Override public synchronized void flush(){
        byte[] bytes=toByteArray();
        if(bytes.length-flushed==6 && bytes[flushed]==5 && bytes[flushed+1]==0)neutralSent.countDown();
        if(bytes.length-flushed==8 && bytes[flushed]==4){keyTimes.add(System.nanoTime());if(bytes[flushed+1]==1)commandKeySent.countDown();}
        flushed=bytes.length;
      }
    };
    final InteractiveRfbClient[] ref=new InteractiveRfbClient[1];
    final String mode=args[0];
    InteractiveRfbClient client=new InteractiveRfbClient(new ByteArrayInputStream(Files.readAllBytes(Paths.get(args[1]))),output,(pixels,w,h,seq)->{
      try {
        if(mode.equals("basic")){
          ref[0].sendPointer(-5,900,1);ref[0].sendPointer(1,0,4);
          ref[0].sendKey('A',true);ref[0].sendKey(0xff52,true);ref[0].releaseAllInputs();
          ref[0].releaseAllInputs(); // A second release must not invent held keys/buttons.
        } else if(mode.startsWith("walking_")) {
          ClientInput.KeyOwners owners=new ClientInput.KeyOwners();
          ClientInput.WalkingKeys walking=new ClientInput.WalkingKeys();
          ClientInput.KeySender sender=(key,down)->{try{ref[0].sendKey(key,down);return true;}
            catch(IOException failure){throw new IllegalStateException(failure);}};
          if(mode.equals("walking_hysteresis")) {
            walking.update(1,-1,false,owners,sender); // Menu/recovery does not move the character.
            walking.update(0,-0.34f,true,owners,sender);
            walking.update(0,-0.35f,true,owners,sender);
            walking.update(0,-1,true,owners,sender);
            walking.update(0,-0.25f,true,owners,sender);
            walking.update(0,-0.19f,true,owners,sender);
            walking.update(0.5f,-0.5f,true,owners,sender);
            walking.update(-0.5f,0.5f,true,owners,sender); // Opposites release before replacement.
            walking.update(Float.NaN,Float.POSITIVE_INFINITY,true,owners,sender);
          } else if(mode.equals("walking_shared_owners")) {
            owners.press(42,'w',sender); // Hardware keyboard and stick share one remote W.
            walking.update(0,-1,true,owners,sender);
            owners.press(120001,'w',sender); // Touch pad becomes its third owner.
            owners.press(120001,'w',sender); // Holding a control does not repeat key-down.
            owners.release(42,sender);walking.update(0,0,true,owners,sender);
            owners.release(120001,sender);
            owners.press(99,' ',sender);owners.press(120005,' ',sender);
            owners.release(99,sender);owners.release(120005,sender);
          } else if(mode.equals("walking_disable_and_reset")) {
            walking.update(1,-1,true,owners,sender);
            walking.update(1,-1,false,owners,sender); // Save/recovery/focus gate releases both keys.
            walking.update(1,-1,false,owners,sender);
            walking.update(1,-1,true,owners,sender);
            walking.reset();owners.clear();ref[0].releaseAllInputs(); // Activity lifecycle release.
            walking.update(1,-1,true,owners,sender); // Fresh ownership after focus/session restart.
            walking.update(0,0,true,owners,sender);
          } else if(mode.equals("walking_rejected_press")) {
            ClientInput.KeySender rejected=(key,down)->false;
            owners.press(42,'w',rejected);check(!owners.contains(42));
            owners.press(42,'w',sender);check(owners.contains(42));owners.release(42,sender);
          } else if(mode.equals("walking_rejected_stick_retry")) {
            final int[] attempts={0};
            ClientInput.KeySender rejectFirst=(key,down)->{
              attempts[0]++;return attempts[0]>1 && sender.send(key,down);
            };
            walking.update(0,-1,true,owners,rejectFirst);check(!owners.contains(110001));
            walking.update(0,-1,true,owners,rejectFirst);check(owners.contains(110001));
            walking.update(0,-1,true,owners,rejectFirst);check(attempts[0]==2);
            walking.update(0,0,true,owners,rejectFirst);check(!owners.contains(110001));
            check(attempts[0]==3);
          }
        } else if(mode.equals("text_replace") || mode.equals("text_append")) {
          ref[0].sendKey(0xffe1,true); // A held modifier must be released first.
          ref[0].sendText("CoH 1!",mode.equals("text_replace"),ref[0].inputEpoch());
          for(int i=2;i<keyTimes.size();i++)check(keyTimes.get(i)-keyTimes.get(i-1)>=110_000_000L);
        } else if(mode.equals("text_max")) {
          ref[0].sendText("12345678901234567890123456789012",false,ref[0].inputEpoch());
        } else if(mode.equals("text_invalid")) {
          int before=output.size(),rejected=0;
          for(String value:new String[]{null,"","\n","\t","\u00e9","\u007f",new String(new char[33]).replace('\0','a')}) {
            try{ref[0].sendText(value,true,ref[0].inputEpoch());}catch(IOException expected){rejected++;}
          }
          long stale=ref[0].inputEpoch();ref[0].cancelPendingInput();
          try{ref[0].sendText("secret",true,stale);}catch(InteractiveRfbClient.InputCancelledException expected){rejected++;}
          check(rejected==8&&output.size()==before);
        } else if(mode.equals("text_cancel") || mode.equals("text_cancel_replace")) {
          final long epoch=ref[0].inputEpoch();final boolean[] cancelled={false};
          Thread pending=new Thread(()->{try{ref[0].sendText("secret",mode.equals("text_cancel_replace"),epoch);}
            catch(InteractiveRfbClient.InputCancelledException expected){cancelled[0]=true;}
            catch(IOException error){throw new IllegalStateException(error);}});
          pending.start();check(commandKeySent.await(1,java.util.concurrent.TimeUnit.SECONDS));
          ref[0].cancelPendingInput();pending.join(1000);check(!pending.isAlive()&&cancelled[0]);
          int after=output.size();ref[0].releaseAllInputs();check(output.size()==after);
        } else if(mode.equals("text_atomic")) {
          final long epoch=ref[0].inputEpoch();
          Thread pending=new Thread(()->{try{ref[0].sendText("abc",false,epoch);}
            catch(IOException error){throw new IllegalStateException(error);}});
          pending.start();check(commandKeySent.await(1,java.util.concurrent.TimeUnit.SECONDS));
          ref[0].sendEnter(epoch);pending.join(2000);check(!pending.isAlive());
        } else if(mode.equals("enter")) {
          long before=System.nanoTime();ref[0].sendEnter(ref[0].inputEpoch());
          check(System.nanoTime()-before>=220_000_000L);
        } else if(mode.startsWith("performance_")) {
          String name=mode.substring("performance_".length());
          ref[0].sendKey(0xffe3,true);
          ref[0].sendPerformanceCommand(name,ref[0].inputEpoch());
        } else if(mode.equals("reject_performance")) {
          int before=output.size(),rejected=0;
          for(String name:new String[]{null,"","showfps","/maxfps 30","cap_120","CAP_60","cap_60\n","CAP_30","cap_30\n"}) {
            try{ref[0].sendPerformanceCommand(name,ref[0].inputEpoch());}
            catch(IOException expected){rejected++;}
          }
          check(rejected==9&&output.size()==before);
          long stale=ref[0].inputEpoch();ref[0].cancelPendingInput();
          try{ref[0].sendPerformanceCommand("cap_30",stale);throw new AssertionError();}
          catch(InteractiveRfbClient.InputCancelledException expected){}
          try{ref[0].sendEnter(stale);throw new AssertionError();}
          catch(InteractiveRfbClient.InputCancelledException expected){}
          check(output.size()==before);
        } else if(mode.equals("cancel_performance") || mode.equals("cancel_enter")) {
          final long epoch=ref[0].inputEpoch();final boolean[] cancelled={false};
          Thread pending=new Thread(()->{try{
            if(mode.equals("cancel_enter"))ref[0].sendEnter(epoch);else ref[0].sendPerformanceCommand("cap_30",epoch);
          }catch(InteractiveRfbClient.InputCancelledException expected){cancelled[0]=true;}
           catch(IOException error){throw new IllegalStateException(error);}});
          pending.start();check(commandKeySent.await(1,java.util.concurrent.TimeUnit.SECONDS));
          ref[0].cancelPendingInput();pending.join(1000);check(!pending.isAlive()&&cancelled[0]);
          ref[0].releaseAllInputs();
        } else if(mode.equals("game_command_create")) {
          // 0.13.95, the Commands tab: one chat line, typed like the logout command.
          ref[0].sendGameCommand("/sgcreate Thor 1-A",ref[0].inputEpoch());
        } else if(mode.equals("game_command_base")) {
          ref[0].sendGameCommand("/enterbase",ref[0].inputEpoch());ref[0].sendGameCommand("/exitbase",ref[0].inputEpoch());
        } else if(mode.equals("game_command_refused")) {
          for(String line:new String[]{null,"","/quit","/sgcreate","/sgcreate ","/sgcreate ab","/sgcreate  abc","/sgcreate abc ","/sgcreate a  bc",
              "/sgcreate Thor;quit","/sgcreate Thor/x","/sgcreate \"Thor\"","/sgcreate 0123456789012345678901234567890123","/enterbase now",
              "/exitbase 1","/ENTERBASE","enterbase","/mapmove 1","/sgcreate Thor\n/quit"}){
            boolean refused=false;
            try{ref[0].sendGameCommand(line,ref[0].inputEpoch());}catch(IOException expected){refused=expected.getMessage().equals("Game command is unavailable");}
            check(refused);
          }
        } else if(mode.equals("save_logout")) {
          long before=System.nanoTime();ref[0].sendSaveLogout(ref[0].inputEpoch());
          check(System.nanoTime()-before>=3_000_000_000L);
        } else if(mode.equals("return_ground") || mode.equals("return_ground_held")) {
          if(mode.equals("return_ground_held")) ref[0].sendKey(0xffe3,true);
          long before=System.nanoTime();ref[0].sendReturnToSafeGround(ref[0].inputEpoch());
          check(System.nanoTime()-before>=2_000_000_000L);
        } else if(mode.equals("cancel_logout") || mode.equals("cancel_return_ground")) {
          final long epoch=ref[0].inputEpoch();final boolean[] cancelled={false};
          Thread pending=new Thread(()->{try{if(mode.equals("cancel_return_ground"))ref[0].sendReturnToSafeGround(epoch);else ref[0].sendSaveLogout(epoch);}
            catch(InteractiveRfbClient.InputCancelledException expected){cancelled[0]=true;}
            catch(IOException error){throw new IllegalStateException(error);}});
          pending.start();check(commandKeySent.await(1,java.util.concurrent.TimeUnit.SECONDS));
          ref[0].cancelPendingInput();pending.join(1000);check(!pending.isAlive()&&cancelled[0]);
          ref[0].releaseAllInputs();
        } else if(mode.equals("concurrent")) {
          Thread[] writers=new Thread[4];
          for(int i=0;i<4;i++){final int id=i;writers[i]=new Thread(()->{
            for(int n=0;n<8;n++)try{
              if(id==0)ref[0].requestFullUpdate();
              else if(id==1){ref[0].sendKey('X',true);ref[0].sendKey('X',false);}
              else ref[0].sendPointer(id,0,n%2==0?1:0);
            }catch(IOException e){throw new IllegalStateException(e);}
          });writers[i].start();}
          for(Thread thread:writers)thread.join();ref[0].releaseAllInputs();
        } else if(mode.equals("settle")){
          long before=System.nanoTime();ref[0].sendPointer(1,1,1);
          check(System.nanoTime()-before>=280_000_000L);
          long pressed=System.nanoTime();ref[0].sendPointer(1,1,0);
          check(System.nanoTime()-pressed<200_000_000L); // queued touch-up never inherits the prepress wait
          before=System.nanoTime();ref[0].sendKey('A',true);
          check(System.nanoTime()-before>=280_000_000L);
          ref[0].sendKey('A',false);
          ref[0].sendPointer(1,1,1);before=System.nanoTime();
          ref[0].sendPointer(0,1,1);ref[0].sendPointer(0,1,0);
          check(System.nanoTime()-before<200_000_000L); // drag and release stay immediate
        } else if(mode.equals("ordered_dialog")){
          java.util.concurrent.ExecutorService worker=java.util.concurrent.Executors.newSingleThreadExecutor();
          try{
            worker.submit(()->{try{ref[0].sendPointer(1,1,1);}catch(IOException e){throw new IllegalStateException(e);}});
            worker.submit(()->{try{ref[0].sendPointer(1,1,0);}catch(IOException e){throw new IllegalStateException(e);}});
            // App-owned dialog focus loss orders its release after the valid target tap.
            worker.submit(()->{try{ref[0].releaseAllInputs();}catch(IOException e){throw new IllegalStateException(e);}});
            worker.submit(()->{try{ref[0].sendText("A",false,ref[0].inputEpoch());}
              catch(IOException e){throw new IllegalStateException(e);}}).get(3,java.util.concurrent.TimeUnit.SECONDS);
          }finally{worker.shutdownNow();}
        } else if(mode.equals("cancel")){
          final long epoch=ref[0].inputEpoch();final boolean[] cancelled={false};
          Thread pending=new Thread(()->{try{ref[0].sendPointer(1,1,1,epoch);}
            catch(InteractiveRfbClient.InputCancelledException expected){cancelled[0]=true;}
            catch(IOException error){throw new IllegalStateException(error);}});
          pending.start();check(neutralSent.await(1,java.util.concurrent.TimeUnit.SECONDS));
          ref[0].cancelPendingInput();pending.join(1000);check(!pending.isAlive()&&cancelled[0]);
          ref[0].releaseAllInputs();
        } else if(mode.equals("stale")){
          long epoch=ref[0].inputEpoch();ref[0].cancelPendingInput();int cancelled=0;
          try{ref[0].sendPointer(1,1,1,epoch);}catch(InteractiveRfbClient.InputCancelledException expected){cancelled++;}
          try{ref[0].sendKey('A',true,epoch);}catch(InteractiveRfbClient.InputCancelledException expected){cancelled++;}
          check(cancelled==2);ref[0].sendKey('B',true);ref[0].cancelPendingInput();ref[0].releaseAllInputs();
        } else if(mode.equals("cancel_key")){
          ref[0].sendPointer(1,1,1);ref[0].sendPointer(1,1,0);
          final long epoch=ref[0].inputEpoch();final boolean[] cancelled={false};
          Thread pending=new Thread(()->{try{ref[0].sendKey('A',true,epoch);}
            catch(InteractiveRfbClient.InputCancelledException expected){cancelled[0]=true;}
            catch(IOException error){throw new IllegalStateException(error);}});
          pending.start();Thread.sleep(40);ref[0].cancelPendingInput();pending.join(1000);
          check(!pending.isAlive()&&cancelled[0]);ref[0].releaseAllInputs();
        } else if(mode.equals("bounds")){
          int rejected=0;
          try{ref[0].sendPointer(0,0,8);}catch(IOException expected){rejected++;}
          try{ref[0].sendKey(0,true);}catch(IOException expected){rejected++;}
          for(int i=0;i<64;i++)ref[0].sendKey(32+i,true);
          try{ref[0].sendKey(200,true);}catch(IOException expected){rejected++;}
          check(rejected==3);ref[0].releaseAllInputs();
        }
      }catch(Exception e){throw new IllegalStateException(e);}
    });ref[0]=client;
    int early=0;try{client.sendKey('A',true);}catch(IOException expected){early++;}
    try{client.sendPointer(0,0,0);}catch(IOException expected){early++;}check(early==2&&output.size()==0);
    try{client.run();}catch(EOFException expected){}
    client.close();
    try{client.sendKey('B',true);throw new AssertionError();}catch(IOException expected){}
    Files.write(Paths.get(args[2]),output.toByteArray());System.out.println("wire passed");
  }
}
'''


class InputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.java = shutil.which('java') or os.environ.get('ATLAS_JAVA')
        if not cls.java:
            raise unittest.SkipTest('JDK required')
        javac = shutil.which('javac') or os.environ.get('ATLAS_JAVAC')
        compiler = [javac] if javac else [cls.java, '-m', 'jdk.compiler/com.sun.tools.javac.Main']
        cls.tmp = tempfile.TemporaryDirectory(prefix='coh-interaction-input-')
        cls.path = Path(cls.tmp.name)
        harness = cls.path / 'InputHarness.java'
        harness.write_text(HARNESS)
        subprocess.run(compiler + ['--release', '8', '-d', str(cls.path), str(SOURCE / 'ClientInput.java'),
                                  str(SOURCE / 'InteractiveRfbClient.java'), str(harness)],
                       check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, 'tmp'):
            cls.tmp.cleanup()

    def run_harness(self, mode):
        fixture, response = self.path / 'fixture', self.path / 'response'
        fixture.write_bytes(b'RFB 003.008\n\1\1' + bytes(4) + struct.pack('>HH', 2, 2)
                            + bytes(16) + bytes(4) + b'\0\0\0\1' + struct.pack('>HHHHi', 0, 0, 2, 2, 0)
                            + bytes(16))
        result = subprocess.run([self.java, '-cp', str(self.path), 'InputHarness', mode,
                                 str(fixture), str(response)], check=True, capture_output=True, text=True, timeout=10)
        return response.read_bytes()[46:] if mode != 'mapping' else result.stdout

    @staticmethod
    def messages(wire):
        sizes = {3: 10, 4: 8, 5: 6}
        result = []
        while wire:
            size = sizes[wire[0]]
            if len(wire) < size:
                raise AssertionError('Truncated/interleaved RFB input')
            result.append(wire[:size])
            wire = wire[size:]
        return result

    def test_letterbox_edges_resize_drag_and_text_bounds(self):
        self.assertIn('mapping passed', self.run_harness('mapping'))

    def test_exact_network_order_pointer_keyboard_and_release(self):
        messages = self.messages(self.run_harness('basic'))
        key = lambda code, down: struct.pack('>BBHI', 4, down, 0, code)
        pointer = lambda mask, x, y: struct.pack('>BBHH', 5, mask, x, y)
        self.assertEqual([struct.pack('>BBHHHH', 3, 0, 0, 0, 2, 2), pointer(0, 0, 1), pointer(1, 0, 1),
                          pointer(4, 1, 0), key(65, 1), key(0xff52, 1), key(65, 0),
                          key(0xff52, 0), pointer(0, 1, 0), struct.pack('>BBHHHH', 3, 1, 0, 0, 2, 2)], messages)

    def walking_keys(self, mode):
        messages = self.messages(self.run_harness(mode))
        return [(struct.unpack('>I', message[4:])[0], message[1]) for message in messages if message[0] == 4]

    def test_walking_deadzone_hysteresis_diagonal_reversal_and_nonfinite_release(self):
        self.assertEqual([(ord(key), down) for key, down in
            [('w',1),('w',0),('w',1),('d',1),('w',0),('d',0),('s',1),('a',1),('s',0),('a',0)]],
            self.walking_keys('walking_hysteresis'))

    def test_stick_touch_keyboard_and_jump_share_keys_without_duplicates_or_early_release(self):
        self.assertEqual([(ord('w'),1),(ord('w'),0),(ord(' '),1),(ord(' '),0)],
                         self.walking_keys('walking_shared_owners'))

    def test_walking_disable_and_lifecycle_reset_release_keys_and_allow_fresh_ownership(self):
        self.assertEqual([(ord(key), down) for _ in range(3) for key, down in
                         [('w',1),('d',1),('w',0),('d',0)]],
                         self.walking_keys('walking_disable_and_reset'))

    def test_rejected_key_press_does_not_leave_an_unsent_local_owner(self):
        self.assertEqual([(ord('w'),1),(ord('w'),0)], self.walking_keys('walking_rejected_press'))

    def test_rejected_stick_press_retries_on_same_sample_without_repeating_accepted_press(self):
        self.assertEqual([(ord('w'),1),(ord('w'),0)], self.walking_keys('walking_rejected_stick_retry'))

    def test_save_logout_sends_exact_ordinary_chat_command_without_ctrl_a(self):
        messages = self.messages(self.run_harness('save_logout'))
        keys = [0xff0d] + list(map(ord, '/quittologin')) + [0xff0d]
        self.assertEqual([struct.pack('>BBHI', 4, down, 0, key) for key in keys for down in (1, 0)],
                         messages[1:-1])

    def chat_command_keys(self, *lines):
        return [struct.pack('>BBHI', 4, down, 0, key) for line in lines
                for key in [0xff0d] + list(map(ord, line)) + [0xff0d] for down in (1, 0)]

    def test_commands_tab_create_supergroup_types_the_command_with_the_name_between_two_enters(self):
        # 0.13.95 (owner, 2026-11-30): Enter, "/sgcreate <name>", Enter; capitals, a digit, a space and a hyphen as typed.
        self.assertEqual(self.chat_command_keys('/sgcreate Thor 1-A'),
                         self.messages(self.run_harness('game_command_create'))[1:-1])

    def test_commands_tab_enter_base_and_exit_base_type_their_fixed_commands(self):
        self.assertEqual(self.chat_command_keys('/enterbase', '/exitbase'),
                         self.messages(self.run_harness('game_command_base'))[1:-1])

    def test_commands_tab_transport_refuses_every_other_line_and_types_nothing(self):
        self.assertEqual([], self.messages(self.run_harness('game_command_refused'))[1:-1])

    def test_sidebar_enter_sends_one_settled_pair_without_chat_or_text(self):
        self.assertEqual([struct.pack('>BBHI',4,down,0,0xff0d) for down in (1,0)],
                         self.messages(self.run_harness('enter'))[1:-1])

    def test_text_replace_paces_ctrl_a_then_each_character_and_releases_old_modifiers(self):
        keys=[(0xffe1,1),(0xffe1,0),(0xffe3,1),(ord('a'),1),(ord('a'),0),(0xffe3,0)]
        keys += [(ord(char),down) for char in 'CoH 1!' for down in (1,0)]
        self.assertEqual(keys,self.walking_keys('text_replace'))

    def test_text_append_paces_printable_login_text_without_replacing_or_submitting(self):
        self.assertEqual([(0xffe1,1),(0xffe1,0)] + [(ord(char),down) for char in 'CoH 1!' for down in (1,0)],
                         self.walking_keys('text_append'))

    def test_text_maximum_32_characters_arrive_without_queue_splitting_or_loss(self):
        self.assertEqual([(ord(char),down) for char in '12345678901234567890123456789012' for down in (1,0)],
                         self.walking_keys('text_max'))

    def test_invalid_and_stale_text_write_nothing(self):
        self.assertEqual([],self.walking_keys('text_invalid'))

    def test_text_cancellation_releases_character_and_control_without_external_release(self):
        self.assertEqual([(ord('s'),1),(ord('s'),0)],self.walking_keys('text_cancel'))
        self.assertEqual([(0xffe3,1),(0xffe3,0)],self.walking_keys('text_cancel_replace'))

    def test_enter_cannot_interleave_with_atomic_text_transaction(self):
        self.assertEqual([(key,down) for key in [ord('a'),ord('b'),ord('c'),0xff0d] for down in (1,0)],
                         self.walking_keys('text_atomic'))

    def test_fixed_performance_commands_release_held_control_then_type_atomic_chat(self):
        control=[struct.pack('>BBHI',4,down,0,0xffe3) for down in (1,0)]
        for name,command in [('show_fps','/showfps 1'),('cap_10','/maxfps 10'),('cap_30','/maxfps 30'),('cap_60','/maxfps 60')]:
            with self.subTest(name=name):
                keys=[0xff0d]+list(map(ord,command))+[0xff0d]
                expected=control+[struct.pack('>BBHI',4,down,0,key) for key in keys for down in (1,0)]
                self.assertEqual(expected,self.messages(self.run_harness('performance_'+name))[1:-1])

    def test_performance_unknown_identifier_and_stale_command_epoch_write_nothing(self):
        self.assertEqual([],self.messages(self.run_harness('reject_performance'))[1:-1])

    def test_focus_stop_cancellation_interrupts_enter_and_performance_and_releases_key(self):
        expected=[struct.pack('>BBHI',4,down,0,0xff0d) for down in (1,0)]
        for mode in ('cancel_performance','cancel_enter'):
            with self.subTest(mode=mode):
                self.assertEqual(expected,self.messages(self.run_harness(mode))[1:-1])

    def test_save_logout_cancellation_releases_partial_command_key(self):
        messages = self.messages(self.run_harness('cancel_logout'))
        self.assertEqual([struct.pack('>BBHI', 4, down, 0, 0xff0d) for down in (1, 0)], messages[1:-1])

    def test_return_to_safe_ground_sends_exact_access_zero_stuck_command(self):
        keys = [0xff0d] + list(map(ord, '/stuck')) + [0xff0d]
        expected = [struct.pack('>BBHI', 4, down, 0, key) for key in keys for down in (1, 0)]
        self.assertEqual(expected, self.messages(self.run_harness('return_ground'))[1:-1])
        held = self.messages(self.run_harness('return_ground_held'))[1:-1]
        self.assertEqual([struct.pack('>BBHI', 4, down, 0, 0xffe3) for down in (1, 0)] + expected, held)

    def test_return_to_safe_ground_cancellation_releases_partial_command_key(self):
        messages = self.messages(self.run_harness('cancel_return_ground'))
        self.assertEqual([struct.pack('>BBHI', 4, down, 0, 0xff0d) for down in (1, 0)], messages[1:-1])

    def test_input_and_refresh_writes_do_not_interleave(self):
        messages = self.messages(self.run_harness('concurrent'))
        self.assertEqual(10, sum(m[0] == 3 for m in messages))
        self.assertEqual(16, sum(m[0] == 4 for m in messages))
        self.assertEqual(17, sum(m[0] == 5 for m in messages))
        for message in messages:
            if message[0] == 4:
                self.assertIn(message, [struct.pack('>BBHI', 4, x, 0, 88) for x in (0, 1)])
            if message[0] == 5:
                self.assertIn(message, [struct.pack('>BBHH', 5, x, 1, 0) for x in (0, 1)])

    def test_preposition_then_short_click_focus_settle_and_drag(self):
        messages = self.messages(self.run_harness('settle'))
        pointer = lambda mask, x, y: struct.pack('>BBHH', 5, mask, x, y)
        self.assertEqual([pointer(0, 1, 1), pointer(1, 1, 1), pointer(0, 1, 1)], messages[1:4])
        self.assertEqual([pointer(1, 1, 1), pointer(1, 0, 1), pointer(0, 0, 1)], messages[-4:-1])

    def test_own_text_dialog_ordered_release_preserves_queued_focus_tap(self):
        messages = self.messages(self.run_harness('ordered_dialog'))
        self.assertEqual([struct.pack('>BBHH', 5, mask, 1, 1) for mask in (0, 1, 0)]
                         + [struct.pack('>BBHI', 4, down, 0, 65) for down in (1, 0)], messages[1:-1])

    def test_finish_cancels_delayed_press_after_neutral_move(self):
        messages = self.messages(self.run_harness('cancel'))
        self.assertEqual([struct.pack('>BBHH', 5, 0, 1, 1)], messages[1:-1])

    def test_queued_stale_epoch_writes_nothing_and_emergency_release_bypasses_epoch(self):
        messages = self.messages(self.run_harness('stale'))
        self.assertEqual([struct.pack('>BBHI', 4, 1, 0, 66), struct.pack('>BBHI', 4, 0, 0, 66)], messages[1:-1])

    def test_focus_settle_can_cancel_before_first_character(self):
        messages = self.messages(self.run_harness('cancel_key'))
        self.assertFalse(any(message[0] == 4 for message in messages))
        self.assertEqual([0, 1, 0], [message[1] for message in messages if message[0] == 5])

    def test_invalid_inputs_and_held_key_limit_fail_without_writes(self):
        messages = self.messages(self.run_harness('bounds'))
        self.assertEqual(130, len(messages))
        self.assertEqual(64, sum(m[0] == 4 and m[1] == 1 for m in messages))
        self.assertEqual(64, sum(m[0] == 4 and m[1] == 0 for m in messages))


# The new input sender must also preserve the accepted decoder's hostile-wire bounds.
_spec = importlib.util.spec_from_file_location('interactive_decoder_regression',
                                             ROOT / 'tools/android/presentation/test_rfb.py')
_decoder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_decoder)
_decoder.CORE = SOURCE / 'InteractiveRfbClient.java'
_decoder.HARNESS = _decoder.HARNESS.replace('io.github.russianranger.cohpresentation',
                                           'io.github.russianranger.cohclientinteractive').replace(
                                               'RfbClient', 'InteractiveRfbClient')


class InteractiveDecoderTests(_decoder.RfbDecoderTests):
    def test_rectangle_count_unknown_encoding_and_server_message_rejected(self):
        """0.13.64: every U16 rectangle count is a valid update (Thor 0.13.63's fast camera turns
        exceeded the presentation decoder's 1024); unknown encodings and messages still fail."""
        init, update, rect = _decoder.init, _decoder.update, _decoder.rect
        for suffix in [update(rect(0, 0, 1, 1, encoding=5)), b'\1', b'\xff']:
            frames, end, _ = self.decode(init() + suffix)
            self.assertEqual([], frames)
            self.assertIn('IOException', end)
        # 1025 rectangles over the 2x2 desktop: one frame, each pixel from its last rectangle.
        frames, end, _ = self.decode(init() + update(*[rect(i % 2, (i // 2) % 2, 1, 1, [i]) for i in range(1025)]))
        self.assertEqual([(1, 2, 2, [0xff000000 | 1024, 0xff000000 | 1021, 0xff000000 | 1022, 0xff000000 | 1023])], frames)
        self.assertIn('EOFException', end)
        # The same count without its rectangles publishes nothing.
        frames, end, _ = self.decode(init() + update(count=1025))
        self.assertEqual([], frames)
        self.assertIn('EOFException', end)

    # 14.0.1. Thor 0.13.100 (export 20261207-060612): the owner chose 1280x720 in the game's options, the
    # display followed, and the session ended with "RFB framebuffer size exceeds bounds: 1280x720". The
    # interactive receiver now takes any size up to 1920x1200, at the start and while the game runs.
    def test_initial_dimensions_and_name_lengths_bounded_before_allocation(self):
        init = _decoder.init
        for stream in [init(0, 1), init(1, 0), init(1921, 1), init(1, 1201), init(65535, 65535),
                       init(name=b'', name_length=4097), init(name=b'', name_length=0xffffffff)]:
            with self.subTest(stream=stream[:24]):
                frames, end, _ = self.decode(stream)
                self.assertEqual([], frames)
                self.assertIn('IOException', end)
                self.assertNotIn('EOFException', end)
        for width, height in ((1280, 720), (1920, 1080), (1920, 1200), (1025, 769)):
            with self.subTest(size=(width, height)):
                frames, end, _ = self.decode(init(width, height))
                self.assertIn('EOFException', end)             # accepted: the stream simply ends after the handshake

    def test_desktop_resize_bounds_and_position_rejected(self):
        init, update, rect = _decoder.init, _decoder.update, _decoder.rect
        for invalid in [rect(1, 0, 2, 2, encoding=-223), rect(0, 0, 0, 1, encoding=-223), rect(0, 0, 1921, 1, encoding=-223),
                        rect(0, 0, 1, 1201, encoding=-223)]:
            frames, end, _ = self.decode(init() + update(invalid))
            self.assertEqual([], frames)
            self.assertIn('IOException', end)
            self.assertNotIn('EOFException', end)
        frames, end, _ = self.decode(init() + update(rect(0, 0, 1, 1, encoding=-223), rect(0, 0, 1, 1, [0])))
        self.assertEqual([], frames)
        self.assertIn('Invalid RFB desktop-size rectangle', end)

    def test_the_game_may_switch_to_1280_by_720_while_it_runs(self):
        init, update, rect = _decoder.init, _decoder.update, _decoder.rect
        # The 2x2 desktop becomes 1280x720 (what the Thor's display did); the next update paints one pixel of it,
        # at a place the old size did not have. The receiver goes on: one frame at the new size.
        frames, end, _ = self.decode(init() + update(rect(0, 0, 1280, 720, encoding=-223)) + update(rect(1279, 719, 1, 1, [7])))
        self.assertIn('EOFException', end)
        self.assertEqual([(frame[1], frame[2]) for frame in frames], [(1280, 720)])
        self.assertEqual(frames[0][3][-1], 0xff000007)
        self.assertEqual(len(frames[0][3]), 1280 * 720)
        source = (ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/InteractiveRfbClient.java').read_text()
        self.assertIn('public static final int MAX_WIDTH = 1920;', source)
        self.assertIn('public static final int MAX_HEIGHT = 1200;', source)


if __name__ == '__main__':
    unittest.main()
