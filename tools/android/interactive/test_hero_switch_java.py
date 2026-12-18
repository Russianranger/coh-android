"""14.0.16: the app follows a verified hero switch as one change (real ClientAcceptance and ClientZoning).

Thor 14.0.15, 2026-12-18: Prima -> Trallen -> Ralakar -> base -> Mercy Island -> Save character / log
out. The app's zone tracker stayed on the first hero and refused zone events 3 to 6; the connection it
kept said "Ralakar, ID 1, map 71" with baseline ID 2 and map name Atlas Park, which its own baseline
check refuses. The events below have the shape of that session's (operation log of export 133238).
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
ZONING = ROOT / 'android/zoning/src/main/java/io/github/russianranger/cohclientinteractive/ClientZoning.java'
HARNESS = r'''
package io.github.russianranger.cohclientinteractive;
import java.util.*;
public final class SwitchHost {
 static final String S="06d8a4a338084ff18b51b9767f8e06c1";static final long PID=616;
 static void need(boolean b,String what){if(!b)throw new AssertionError(what);}
 static Map<String,Object> zone(String status,long id,int epoch,int map,int from,long utc,boolean mission,String name){
  Map<String,Object> e=new LinkedHashMap<>();e.put("type","character_zoning");e.put("format",1);e.put("session_id",S);
  e.put("client_pid",(int)PID);e.put("character_id",(int)id);e.put("epoch",epoch);e.put("status",status);
  e.put("current_map_id",map);e.put("target_map_id",map);e.put("current_map_name",name);e.put("target_map_name",name);
  e.put("generated_utc_ms",utc);e.put("epoch_limit",0);e.put("current_map_verified",true);e.put("travel_method","stock_travel");
  if(status.equals("enabled"))e.put("zoning_enabled",true);
  else{e.put("destination_ready",true);e.put("character_identity_preserved",true);e.put("from_map_id",from);if(mission)e.put("mission_map",true);}
  return e;
 }
 static Map<String,Object> connected(){
  Map<String,Object> e=new LinkedHashMap<>();e.put("type","character_connected");e.put("session_id",S);e.put("client_pid",(int)PID);
  e.put("character_id",2);e.put("name","Prima");e.put("account","COHLOCAL");e.put("map_id",1);e.put("reopen_verified",true);
  e.put("baseline_character_id",2);e.put("existing_character_verified",true);e.put("preserved_existing_identity",true);
  e.put("native_client_ready_observed",true);e.put("zoning_enabled",true);e.put("connected_on_supported_map",true);
  e.put("monorail_enabled",false);e.put("stock_travel",true);e.put("map_name","Atlas Park");e.put("time_utc","2026-12-18T12:56:03.940720+00:00");
  return e;
 }
 static Map<String,Object> sw(long id,String name,int map,String mapName,long from,int switches,long utc){
  Map<String,Object> e=new LinkedHashMap<>();e.put("type","hero_switch_verified");e.put("format",1);e.put("session_id",S);e.put("client_pid",(int)PID);
  e.put("character_id",(int)id);e.put("name",name);e.put("account","COHLOCAL");e.put("map_id",map);e.put("map_name",mapName);
  e.put("from_character_id",(int)from);e.put("from_map_id",1);e.put("same_map",false);e.put("baseline_character_id",(int)id);
  e.put("created_in_session",false);e.put("made_in_session",false);e.put("from_rows_verified",true);e.put("switches",switches);
  e.put("entry_utc_ms",utc);e.put("generated_utc_ms",utc);return e;
 }
 static boolean take(ClientZoning z,Map<String,Object> e,long utc,long seq){return z.accept(e,S,PID,1,utc+5,seq*10,seq,true);}
 public static void main(String[] a){
  long t=1797598566524L;
  if(a[0].equals("replay")||a[0].equals("unfollowed")){
   boolean follow=a[0].equals("replay");
   ClientZoning z=new ClientZoning();z.character(2);Map<String,Object> c=connected();
   need(ClientAcceptance.characterReopenConnectedEvent(c,S,PID,true),"first connection");
   need(take(z,zone("enabled",2,0,1,0,t,false,"Atlas Park"),t,1),"event 0");
   need(take(z,zone("arrived",2,1,915,1,t+54000,true,"Supergroup base"),t+54000,2),"event 1");
   need(take(z,zone("arrived",2,2,1,915,t+715000,false,"Atlas Park"),t+715000,3),"event 2");
   // Trallen (4) enters Nova Praetoria (36): the switch first, then the arrival it causes.
   Map<String,Object> first=sw(4,"Trallen",36,"Nova Praetoria",2,1,t+1482000);
   Map<String,Object> c1=ClientAcceptance.switchedConnection(c,first,S,PID);need(c1!=null,"switch 1");
   if(follow)z.character(4);
   boolean third=take(z,zone("arrived",4,3,36,1,t+1482800,false,"Nova Praetoria"),t+1482800,4);
   if(!follow){
    // What 14.0.15 did: the tracker kept the first hero, and every later arrival was a gap.
    need(!third,"an arrival of another hero is refused");z.character(4);
    need(!take(z,zone("arrived",1,4,71,36,t+1720600,false,"Mercy Island"),t+1720600,5),"gap");
    need(z.currentMap()==1&&z.epoch()==2,"stuck in Atlas Park");System.out.println("PASS");return;
   }
   need(third,"event 3");
   need(Integer.valueOf(4).equals(c1.get("character_id"))&&Integer.valueOf(4).equals(c1.get("baseline_character_id"))
     &&"Trallen".equals(c1.get("name"))&&Integer.valueOf(36).equals(c1.get("map_id"))&&"Nova Praetoria".equals(c1.get("map_name"))
     &&Integer.valueOf(1).equals(c1.get("hero_switches"))&&Integer.valueOf(2).equals(c1.get("switched_from_character_id")),"connection 1");
   need(ClientAcceptance.characterReopenConnectedEvent(c1,S,PID,true),"connection 1 acceptable");
   need(Integer.valueOf(2).equals(c.get("character_id"))&&"Atlas Park".equals(c.get("map_name")),"the first connection is history, untouched");
   // Ralakar (1) enters Mercy Island (71), then the base and back.
   Map<String,Object> second=sw(1,"Ralakar",71,"Mercy Island",4,2,t+1720000);
   Map<String,Object> c2=ClientAcceptance.switchedConnection(c1,second,S,PID);need(c2!=null,"switch 2");z.character(1);
   need(take(z,zone("arrived",1,4,71,36,t+1720600,false,"Mercy Island"),t+1720600,5),"event 4");
   need(take(z,zone("arrived",1,5,915,71,t+1806300,true,"Supergroup base"),t+1806300,6),"event 5");
   need(take(z,zone("arrived",1,6,71,915,t+1867600,false,"Mercy Island"),t+1867600,7),"event 6");
   need(z.epoch()==6&&z.currentMap()==71,"final zone");
   need(Integer.valueOf(1).equals(c2.get("character_id"))&&Integer.valueOf(1).equals(c2.get("baseline_character_id"))
     &&Integer.valueOf(71).equals(c2.get("map_id"))&&"Mercy Island".equals(c2.get("map_name"))
     &&ClientAcceptance.characterReopenConnectedEvent(c2,S,PID,true),"final connection");
   // A stale arrival of an earlier hero, and a replay of an old event, are refused.
   need(!take(z,zone("arrived",2,7,1,71,t+1900000,false,"Atlas Park"),t+1900000,8),"stale hero");
   need(!take(z,zone("arrived",1,6,71,915,t+1867600,false,"Mercy Island"),t+1867600,9),"replay");
   // A switch back to the first hero is one more switch.
   Map<String,Object> back=sw(2,"Prima",1,"Atlas Park",1,3,t+1950000);
   need(ClientAcceptance.switchedConnection(c2,back,S,PID)!=null,"switch back");
  } else if(a[0].equals("refused")){
   Map<String,Object> c=connected();long t2=t+1482000;
   Map<String,Object> good=sw(4,"Trallen",36,"Nova Praetoria",2,1,t2);need(ClientAcceptance.switchedConnection(c,good,S,PID)!=null,"good");
   String[] cases={"session","pid","account","same","left","switches","baseline","type","name","format","map","created"};
   for(String k:cases){
    Map<String,Object> e=sw(4,"Trallen",36,"Nova Praetoria",2,1,t2);
    switch(k){
     case "session":e.put("session_id","f"+S.substring(1));break;
     case "pid":e.put("client_pid",617);break;
     case "account":e.put("account","OTHER");break;
     case "same":e.put("character_id",2);e.put("baseline_character_id",2);break;
     case "left":e.put("from_character_id",3);break;       // not the hero of the kept connection
     case "switches":e.put("switches",2);break;            // out of order
     case "baseline":e.put("baseline_character_id",2);break; // the old baseline is never copied over
     case "type":e.put("type","hero_switched");break;
     case "name":e.put("name","");break;
     case "format":e.put("format",2);break;
     case "map":e.put("map_id",0);break;
     default:e.remove("created_in_session");
    }
    need(ClientAcceptance.switchedConnection(c,e,S,PID)==null,k);
   }
   need(ClientAcceptance.switchedConnection(c,good,S,PID+1)==null,"another client");
   need(ClientAcceptance.switchedConnection(null,good,S,PID)==null&&ClientAcceptance.switchedConnection(c,null,S,PID)==null,"missing");
  } else if(a[0].equals("sameMap")){
   // Both heroes in Atlas Park: no arrival is emitted; the tracker stays where it is and takes the new hero's next trip.
   ClientZoning z=new ClientZoning();z.character(2);need(take(z,zone("enabled",2,0,1,0,t,false,"Atlas Park"),t,1),"enabled");
   Map<String,Object> e=sw(4,"Trallen",1,"Atlas Park",2,1,t+1000);e.put("same_map",true);
   Map<String,Object> c1=ClientAcceptance.switchedConnection(connected(),e,S,PID);need(c1!=null&&Integer.valueOf(1).equals(c1.get("map_id")),"same map switch");
   z.character(4);need(z.currentMap()==1&&z.epoch()==0,"unchanged");
   need(take(z,zone("arrived",4,1,5,1,t+60000,false,"Kings Row"),t+60000,2),"the new hero's first trip");
  } else {
   // A session that began in the creator: its hero's connection has the creation form, and so has the one switched to.
   Map<String,Object> c=connected();for(String k:new String[]{"reopen_verified","baseline_character_id","existing_character_verified","preserved_existing_identity"})c.remove(k);
   c.put("created_in_session",true);need(ClientAcceptance.heroCreatedConnectedEvent(c,S,PID),"created form");
   Map<String,Object> e=sw(4,"Trallen",36,"Nova Praetoria",2,1,t+1000);e.put("created_in_session",true);e.remove("baseline_character_id");
   Map<String,Object> c1=ClientAcceptance.switchedConnection(c,e,S,PID);
   need(c1!=null&&ClientAcceptance.heroCreatedConnectedEvent(c1,S,PID)&&!c1.containsKey("baseline_character_id"),"created switch");
   // And from a creation back to a saved hero: the reopen form, with the guest's baseline for that hero.
   Map<String,Object> saved=sw(2,"Prima",1,"Atlas Park",4,2,t+2000);
   Map<String,Object> c2=ClientAcceptance.switchedConnection(c1,saved,S,PID);
   need(c2!=null&&ClientAcceptance.characterReopenConnectedEvent(c2,S,PID,true)&&!c2.containsKey("created_in_session"),"back to a saved hero");
  }
  System.out.println("PASS");
 }
}
'''


class HeroSwitchJava(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix='coh-switch-java-')
        cls.addClassCleanup(cls.build.cleanup)
        host = Path(cls.build.name) / 'SwitchHost.java'
        host.write_text(HARNESS)
        subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8', '-d', cls.build.name,
                        str(JAVA / 'ClientAcceptance.java'), str(ZONING), str(host)], check=True, capture_output=True, text=True)

    def case(self, name):
        result = subprocess.run(['java', '-cp', self.build.name, 'io.github.russianranger.cohclientinteractive.SwitchHost', name],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PASS', result.stdout)

    def test_the_thor_session_is_followed_through_events_0_to_6(self):
        self.case('replay')

    def test_without_the_switch_the_tracker_sticks_as_it_did_on_the_thor(self):
        self.case('unfollowed')

    def test_a_switch_that_is_stale_foreign_or_out_of_order_is_refused(self):
        self.case('refused')

    def test_a_switch_between_two_heroes_in_the_same_zone(self):
        self.case('sameMap')

    def test_a_session_that_began_in_the_creator(self):
        self.case('created')

    def test_the_runtime_changes_hero_baseline_tracker_budget_and_views_together(self):
        source = (JAVA / 'ClientRuntime.java').read_text()
        start = source.index('"hero_switch_verified".equals(event.optString("type"))')
        block = source[start:source.index('if (reopen && "hero_switched".equals(event.optString("type"))', start)]
        for needle in ('ClientAcceptance.switchedConnection(jsonValue(characterConnectedEvent)', 'connectionHistory.add(characterConnectedEvent)',
                       'characterConnectedEvent = new JSONObject(followed)', 'sessionBudget.character(switchedCharacterId)',
                       'zoning.character(switchedCharacterId)', 'connectedSamples.clear()', 'connectedCapturedReady = false',
                       'connectedFrameWatermark = decodedFrames', 'heroCreatedInSession = Boolean.TRUE.equals(followed.get("created_in_session"))',
                       'recordLifecycle("hero_switch_rejected'):
            self.assertIn(needle, block)
        # The later hero_switched record changes nothing any more.
        late = source[source.index('if (reopen && "hero_switched".equals(event.optString("type"))'):]
        late = late[:late.index('if ("character_initial_zone"')]
        self.assertNotIn('characterConnectedEvent =', late)
        self.assertIn('.put("connection_history",new JSONArray(connectionHistory))', source)


if __name__ == '__main__':
    unittest.main()
