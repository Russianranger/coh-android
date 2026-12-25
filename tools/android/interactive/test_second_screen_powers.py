#!/usr/bin/env python3
"""14.0.21: the second screen's Powers page, and the Keyboard box's two ways of sending.

Owner, 2026-12-23: "for the second screen and powers, would like to be able to manually add the
powers I want, up to 20, all on the same screen without having to scroll." The page shows the
powers the player chose for the hero as one grid that fills the panel; the rules of the choice
are plain Java (CpCompanionPowers) and are run here on a desktop.

Thor, 2026-12-23: the Keyboard box typed Enter, the text, Enter, and in the auction window's
price field the first Enter placed a bid without a price. A number is never sent that way now
(ClientInput.keyboardSendsChatLine); the same desktop run tries the rule.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'

DRIVER = r'''
package io.github.russianranger.cohclientinteractive;
import java.util.*;
public final class Driver {
    static int failures;
    static void check(boolean condition, String what){ if(!condition){ failures++; System.out.println("FAIL " + what); } }
    static List<String[]> powers(int count){
        List<String[]> out=new ArrayList<>();
        for(int i=0;i<count;i++)out.add(new String[]{"Power "+i,"icon"+i,i<10?"Primary":"Pool"});
        return out;
    }
    public static void main(String[] args){
        // ---- the choice
        List<String> chosen=CpCompanionPowers.parse("");
        check(chosen.isEmpty(),"nothing chosen at first");
        check(CpCompanionPowers.shown(chosen,powers(40)).size()==20,"the first twenty until the player chooses");
        check(CpCompanionPowers.shown(chosen,powers(7)).size()==7,"all of them when there are fewer");
        chosen=CpCompanionPowers.toggle(chosen,"Power 30");
        chosen=CpCompanionPowers.toggle(chosen,"Power 2");
        chosen=CpCompanionPowers.toggle(chosen,"Power 11");
        check(chosen.equals(Arrays.asList("Power 30","Power 2","Power 11")),"in the order they were tapped");
        List<String[]> shown=CpCompanionPowers.shown(chosen,powers(40));
        check(shown.size()==3&&shown.get(0)[0].equals("Power 30")&&shown.get(0)[1].equals("icon30")&&shown.get(2)[0].equals("Power 11"),"only the chosen ones, with their icons");
        check(CpCompanionPowers.shown(chosen,powers(20)).size()==2,"a power the hero does not have now is not shown");
        check(CpCompanionPowers.toggle(chosen,"power 2").equals(Arrays.asList("Power 30","Power 11")),"a second tap takes it off, whatever the case");
        check(CpCompanionPowers.has(chosen,"POWER 11")&&!CpCompanionPowers.has(chosen,"Power 1"),"has");
        List<String> full=new ArrayList<>();
        for(int i=0;i<25;i++)full=CpCompanionPowers.toggle(full,"Power "+i);
        check(full.size()==CpCompanionPowers.MAX&&CpCompanionPowers.MAX==20&&full.get(19).equals("Power 19"),"twenty at the most");
        check(CpCompanionPowers.toggle(full,"Power 24").equals(full),"a twenty-first changes nothing");
        check(CpCompanionPowers.toggle(full,"Power 3").size()==19,"one can still be taken off");
        check(CpCompanionPowers.shown(full,powers(40)).size()==20,"twenty are shown");
        // ---- what is stored
        String text=CpCompanionPowers.text(chosen);
        check(text.equals("Power 30\nPower 2\nPower 11\n")&&CpCompanionPowers.parse(text).equals(chosen),"stored one name a line");
        check(CpCompanionPowers.parse("A\n\n  B  \nA\na\n"+"x".repeat(65)+"\nbad\u0007name\nC").equals(Arrays.asList("A","B","C")),"only plain names, each once");
        StringBuilder many=new StringBuilder();
        for(int i=0;i<60;i++)many.append("P").append(i).append('\n');
        check(CpCompanionPowers.parse(many.toString()).size()==20&&CpCompanionPowers.parse(null).isEmpty(),"never more than twenty from a file");
        check(CpCompanionPowers.toggle(chosen,"").equals(chosen)&&CpCompanionPowers.toggle(chosen,null).equals(chosen),"nothing for no name");
        check(CpCompanionPowers.key(12).equals("hero-12")&&CpCompanionPowers.key(-3).equals("hero-0"),"kept by the hero's ID");
        check(CpCompanionPowers.chooseLabel(CpCompanionPowers.none()).equals("Choose the powers shown here (up to 20)")
                &&CpCompanionPowers.chooseLabel(chosen).equals("Change powers (3 of 20 chosen)"),"the button says how many");
        // ---- the grid: every tile on one screen
        for(int wide=0;wide<2;wide++)for(int tiles=0;tiles<=20;tiles++){
            int columns=CpCompanionPowers.columns(tiles,wide==1),rows=CpCompanionPowers.rows(tiles,wide==1);
            check(columns>=1&&columns<=6&&rows<=5&&columns*rows>=tiles&&(tiles==0||columns*(rows-1)<tiles),"grid "+wide+" "+tiles+": "+columns+"x"+rows);
        }
        check(CpCompanionPowers.columns(20,true)==5&&CpCompanionPowers.rows(20,true)==4,"twenty on a wide screen: five by four");
        check(CpCompanionPowers.columns(20,false)==4&&CpCompanionPowers.rows(20,false)==5,"twenty on a narrow screen: four by five");
        check(CpCompanionPowers.rows(0,true)==0,"no rows for no tiles");
        // ---- the Keyboard box
        String[] numbers={"500","1,000","1 000 000","12.5","  42  ","0"};
        String[] lines={"hello","/ah","5 gold","1,","a1","","  ","1,,2",".5","/levelup_xp 20","500 inf"};
        for(String value:numbers){
            check(ClientInput.keyboardNumber(value),"a number: "+value);
            check(!ClientInput.keyboardSendsChatLine(value,true)&&!ClientInput.keyboardSendsChatLine(value,false),"a number never gets an Enter: "+value);
        }
        for(String value:lines){
            check(!ClientInput.keyboardNumber(value),"not a number: "+value);
            check(ClientInput.keyboardSendsChatLine(value,true)&&!ClientInput.keyboardSendsChatLine(value,false),"as the button says: "+value);
        }
        check(!ClientInput.keyboardNumber(null)&&ClientInput.keyboardSendsChatLine(null,true),"null is not a number");
        System.out.println(failures==0?"OK":"FAILED "+failures);
        System.exit(failures==0?0:1);
    }
}
'''


class TheRules(unittest.TestCase):
    @unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no Java here')
    def test_the_choice_the_grid_and_the_keyboard_rule_on_a_desktop(self):
        with tempfile.TemporaryDirectory(prefix='coh-second-screen-') as folder:
            root = Path(folder)
            (root / 'Driver.java').write_text(DRIVER)
            done = subprocess.run(['javac', '-nowarn', '-Xlint:none', '-proc:none', '-d', str(root / 'out'), str(JAVA / 'CpCompanionPowers.java'),
                                   str(JAVA / 'ClientInput.java'), str(root / 'Driver.java')], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-3000:])
            ran = subprocess.run(['java', '-cp', str(root / 'out'), 'io.github.russianranger.cohclientinteractive.Driver'],
                                 capture_output=True, text=True, timeout=120)
        self.assertEqual((ran.returncode, ran.stdout.strip().splitlines()[-1]), (0, 'OK'), ran.stdout[-3000:] + ran.stderr[-2000:])

    def test_neither_class_needs_android(self):
        for name in ('CpCompanionPowers.java', 'ClientInput.java'):
            self.assertNotRegex((JAVA / name).read_text(), r'import android\.')


class ThePage(unittest.TestCase):
    def setUp(self):
        self.panel = (JAVA / 'CpCompanion.java').read_text()
        start = self.panel.index('                case 0:{\n                    boolean wide=')
        self.page = self.panel[start:self.panel.index('                case 1:{', start)]

    def test_the_page_is_a_grid_that_fills_the_panel_and_never_scrolls(self):
        # The grid is a sibling of the scrolling list, not inside it, and takes the panel's height.
        self.assertIn('grid=new LinearLayout(c);grid.setOrientation(LinearLayout.VERTICAL);grid.setVisibility(View.GONE);'
                      'root.addView(grid,new LinearLayout.LayoutParams(-1,0,1));', self.panel)
        self.assertIn('boolean powersGrid=tab==0&&!choosing;', self.panel)
        self.assertIn('((View)content.getParent()).setVisibility(tab==2||powersGrid?View.GONE:View.VISIBLE);', self.panel)
        self.assertIn('grid.setVisibility(powersGrid?View.VISIBLE:View.GONE);', self.panel)
        grid = self.page[self.page.index('List<String[]> shown=CpCompanionPowers.shown(chosen,hud.powers());'):]
        # Every row has the same share of the height and every tile the same share of its row.
        self.assertIn('LinearLayout row=new LinearLayout(getContext());grid.addView(row,new LinearLayout.LayoutParams(-1,0,1));', grid)
        self.assertIn('LinearLayout.LayoutParams layout=new LinearLayout.LayoutParams(0,-1,1);', grid)
        self.assertIn('row.addView(fitTile(power[0],power[1],()->use(ClientCommands.Command.USE_POWER,power[0])),layout);', grid)
        self.assertNotIn('content.addView', grid)                    # nothing of the page goes into the scrolling list
        self.assertNotIn('ScrollView', grid)
        # A tile's picture takes what height its row has.
        tile = self.panel[self.panel.index('private View fitTile('):self.panel.index('private View tile(String name,String key,boolean lit')]
        self.assertIn('image.setScaleType(ImageView.ScaleType.FIT_CENTER);', tile)
        self.assertIn('box.addView(image,new LinearLayout.LayoutParams(-1,0,1));', tile)
        self.assertIn('text.setMaxLines(2);text.setEllipsize(android.text.TextUtils.TruncateAt.END);', tile)

    def test_the_player_chooses_the_powers_and_the_choice_is_kept_by_hero(self):
        self.assertIn('grid.addView(bubble(CpCompanionPowers.chooseLabel(chosen),()->{choosing=true;note="";update(true);}),'
                      'new LinearLayout.LayoutParams(-1,-2));', self.page)
        chooser = self.page[self.page.index('if(choosing){'):self.page.index('List<String[]> shown=')]
        self.assertIn('content.addView(bubble("Done ("+chosen.size()+" of "+CpCompanionPowers.MAX+" chosen)",()->{choosing=false;update(true);}));', chooser)
        self.assertIn('tile(power[0],power[1],CpCompanionPowers.has(chosen,power[0]),()->{', chooser)
        self.assertIn('togglePower(heroId,power[0]);', chooser)
        self.assertIn('note=CpCompanionPowers.MAX+" powers are chosen. Take one off first.";', chooser)
        self.assertIn('getSharedPreferences(POWERS_PREFERENCES,Context.MODE_PRIVATE).getString(CpCompanionPowers.key(heroId),"")', self.panel)
        self.assertIn('.edit().putString(CpCompanionPowers.key(heroId),CpCompanionPowers.text(next)).apply();', self.panel)
        # The page is built again when the choice, the hero or the mode changes, and another tab leaves the chooser.
        self.assertIn('out.append(choosing).append(hud.heroId).append(String.join(",",chosenPowers(hud.heroId))).append(\'|\');', self.panel)
        self.assertIn('tabs[i]=bubble(TABS[i],()->{tab=index;note="";choosing=false;update(true);});', self.panel)


class TheKeyboardBox(unittest.TestCase):
    def test_two_buttons_say_what_is_sent_and_nothing_is_ticked_for_the_player(self):
        activity = (JAVA / 'ClientActivity.java').read_text()
        box = activity[activity.index('    private void showChatInput(){'):]
        box = box[:box.index('    private void pressKey(')]
        self.assertNotIn('CheckBox', box)
        self.assertIn('.setNegativeButton("Cancel",null).setPositiveButton("Chat line",(d,w)->send[0].run())', box)
        self.assertIn('.setNeutralButton("Into a field",(d,w)->send[1].run()).create();', box)
        self.assertIn('boolean line=ClientInput.keyboardSendsChatLine(value,asChat);', box)
        self.assertIn('boolean queued=line?service.sendChatLine(targetSession,value):service.sendText(targetSession,value,false);', box)
        self.assertEqual(box.count('service.sendChatLine('), 1)
        # What a chat line is: Enter, the text, Enter (the first Enter is what placed the bid).
        client = (JAVA / 'InteractiveRfbClient.java').read_text()
        command = client[client.index('    private void sendChatCommand(String command, long expectedEpoch) throws IOException {'):]
        self.assertRegex(command[:700], r'(?s)tapCommandKey\(0xff0d, expectedEpoch\);.*command\.charAt\(i\).*tapCommandKey\(0xff0d, expectedEpoch\);')
        game = ROOT / 'upstream/ouroboros/Game/src/UI/uiAuction.c'
        if game.is_file():
            # The game's side: Enter in the price field sends the bid whatever the price is; only the button is greyed for none.
            source = game.read_text(errors='replace')
            enter = source.index('// if enter is pressed, send bid')
            self.assertIn('auction_addItem( pItem->pchIdentifier, 0, amount, bid, AuctionInvItemStatus_Bidding, pItem->id );', source[enter:enter + 900])
            self.assertIn('if( (INT64)bid*(INT64)amount <= 0 ||', source[enter - 600:enter])


class TheHeroToGetReady(unittest.TestCase):
    """14.0.21 (Thor, 2026-12-23: the zone made ready while the game started was another hero's in
    four sessions of four). The guest's side is tried in test_several_heroes.py."""
    def test_the_app_keeps_the_saved_heroes_and_sends_the_players_choice(self):
        runtime = (JAVA / 'ClientRuntime.java').read_text()
        activity = (JAVA / 'ClientActivity.java').read_text()
        self.assertIn('if ("saved_heroes".equals(event.optString("type")) && session.equals(event.optString("session_id"))) {', runtime)
        self.assertIn('rememberSavedHeroes(context, event.optJSONArray("heroes"));', runtime)
        self.assertIn('"COH_EXPECTED_HERO="+expectedHeroRequested,', runtime)
        self.assertIn('expectedHeroRequested=expectedHero(context);', runtime)
        # Only a hero the last session found is ever sent; anything else is "the one played last" (0).
        choice = runtime[runtime.index('    public static int expectedHero(Context context) {'):runtime.index('    public static synchronized void setExpectedHero(')]
        self.assertIn('for(String[] hero:savedHeroes(context))if(hero[0].equals(Integer.toString(id)))return id;\n        return 0;', choice)
        listed = runtime[runtime.index('    public static List<String[]> savedHeroes(Context context) {'):runtime.index('    static String savedHeroesText(')]
        self.assertIn('if(id.matches("[1-9][0-9]{0,9}")&&ClientAcceptance.characterName(name))heroes.add(new String[]{id,name});', listed)
        self.assertIn('if(operationInProgress())return;', runtime[runtime.index('    public static synchronized void setExpectedHero('):][:200])
        # The Play tab: a button that names the choice and a list to pick from.
        self.assertIn('expectedHeroButton=button("",this::chooseExpectedHero);controls.addView(expectedHeroButton);refreshExpectedHero();', activity)
        self.assertIn('expectedHeroButton.setText("Hero to get ready: "+(name!=null?name:"the one played last"));', activity)
        self.assertIn('labels[0]="The hero played last";', activity)
        self.assertIn('ClientRuntime.setExpectedHero(this,which==0?0:Integer.parseInt(heroes.get(which-1)[0]));', activity)
        guest = (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn("EXPECTED_HERO_ENV = 'COH_EXPECTED_HERO'", guest)
        self.assertIn("return int(value) if re.fullmatch(r'[1-9][0-9]{0,9}', value) else None", guest)
        self.assertIn("self.ctx.event('saved_heroes', session_id=self.owner.args.session_id,", guest)


if __name__ == '__main__':
    unittest.main()
