#!/usr/bin/env python3
"""Client patch 0152 (14.0.21): the merit vendor's click box.

Owner, 2026-12-23: "reduce the click box for the traditional merit vendor menu by 75% so I can
click on these vendors easier". The VIP Vendor is a merit vendor NPC, and it stands in an unseen
box whose click opens the merit window. The patch lets an NPC within that box be picked first and
makes the box answer only in the middle half of the width and of the height of the face a click
meets. The two helper functions are compiled here and tried on a box; the rest is read.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / 'armport/patches/0152-armport-merit-vendor-click-box.patch'
MAPS = ROOT / 'upstream/i24/data/maps/city_zones'

HARNESS = r'''
#include <stdio.h>
#include <string.h>
#include <strings.h>
typedef float F32;
typedef F32 Vec3[3];
typedef F32 Mat4[4][3];
#define stricmp strcasecmp
typedef struct GroupDef { Vec3 min, max; const char *workshop; } GroupDef;
typedef struct DefTracker { Mat4 mat; GroupDef *def; F32 radius; } DefTracker;
static char *groupDefFindPropertyValue(GroupDef *def, char *name) { return strcmp(name, "Workshop") == 0 ? (char *)def->workshop : NULL; }
/* The engine's own two (mathutil): the inverse of a rotation and a move, and a point through a matrix. */
static void invertMat4Copy(Mat4 mat, Mat4 inv)
{
    int i, j;
    for (i = 0; i < 3; i++) for (j = 0; j < 3; j++) inv[i][j] = mat[j][i];
    for (i = 0; i < 3; i++) inv[3][i] = -(mat[3][0] * inv[0][i] + mat[3][1] * inv[1][i] + mat[3][2] * inv[2][i]);
}
static void mulVecMat4(Vec3 in, Mat4 m, Vec3 out)
{
    int i;
    for (i = 0; i < 3; i++) out[i] = in[0] * m[0][i] + in[1] * m[1][i] + in[2] * m[2][i] + m[3][i];
}
@BLOCK@
static int failures;
#define CHECK(condition) do { if (!(condition)) { failures++; printf("FAIL line %d: %s\n", __LINE__, #condition); } } while (0)
static int middle(DefTracker *tracker, F32 x, F32 y, F32 z)
{
    Vec3 local, world;
    local[0] = x; local[1] = y; local[2] = z;
    mulVecMat4(local, tracker->mat, world);
    return armportMeritBoxMiddle(tracker, world);
}
int main(void)
{
    /* a box 8 wide (x: -4..4), 10 high (y: 0..10) and 2 deep (z: -1..1) */
    GroupDef box = { { -4, 0, -1 }, { 4, 10, 1 }, "Worktable_Merit" }, table = { { -4, 0, -1 }, { 4, 10, 1 }, "Worktable_Invention" };
    GroupDef plain = { { -4, 0, -1 }, { 4, 10, 1 }, NULL };
    DefTracker tracker, other;
    F32 x, y;
    int inside = 0, all = 0, turn;
    memset(&tracker, 0, sizeof(tracker));
    tracker.mat[0][0] = tracker.mat[1][1] = tracker.mat[2][2] = 1;
    tracker.def = &box; tracker.radius = 6;
    other = tracker;
    CHECK(armportMeritBox(&tracker) == 1);
    other.def = &table; CHECK(armportMeritBox(&other) == 0);       /* another worktable is as it was */
    other.def = &plain; CHECK(armportMeritBox(&other) == 0);
    other.def = NULL; CHECK(armportMeritBox(&other) == 0 && armportMeritBox(NULL) == 0);
    for (turn = 0; turn < 3; turn++)
    {
        if (turn == 1)          /* turned a quarter about the upright axis and moved, as a group in a map is */
        {
            memset(tracker.mat, 0, sizeof(tracker.mat));
            tracker.mat[0][2] = -1; tracker.mat[1][1] = 1; tracker.mat[2][0] = 1;
            tracker.mat[3][0] = 263; tracker.mat[3][1] = 175.45f; tracker.mat[3][2] = 555.9f;
        }
        if (turn == 2)          /* half a turn */
        {
            memset(tracker.mat, 0, sizeof(tracker.mat));
            tracker.mat[0][0] = -1; tracker.mat[1][1] = 1; tracker.mat[2][2] = -1;
            tracker.mat[3][0] = -613.5f; tracker.mat[3][1] = 167; tracker.mat[3][2] = -188.6f;
        }
        /* the front face (z = 1): its middle half answers, the rest does not */
        CHECK(middle(&tracker, 0, 5, 1) == 1);
        CHECK(middle(&tracker, 1.9f, 5, 1) == 1 && middle(&tracker, -1.9f, 5, 1) == 1);
        CHECK(middle(&tracker, 2.1f, 5, 1) == 0 && middle(&tracker, -2.1f, 5, 1) == 0);
        CHECK(middle(&tracker, 0, 7.4f, 1) == 1 && middle(&tracker, 0, 2.6f, 1) == 1);
        CHECK(middle(&tracker, 0, 7.6f, 1) == 0 && middle(&tracker, 0, 2.4f, 1) == 0);
        CHECK(middle(&tracker, 3.9f, 9.9f, 1) == 0);
        CHECK(middle(&tracker, 0, 5, -1) == 1 && middle(&tracker, 3, 5, -1) == 0);          /* the back face alike */
        /* a side face (x = 4): the middle half of the depth and of the height */
        CHECK(middle(&tracker, 4, 5, 0) == 1 && middle(&tracker, 4, 5, 0.4f) == 1);
        CHECK(middle(&tracker, 4, 5, 0.6f) == 0 && middle(&tracker, 4, 9, 0) == 0);
        /* the top (y = 10) */
        CHECK(middle(&tracker, 0, 10, 0) == 1 && middle(&tracker, 3, 10, 0) == 0);
        /* a quarter of the front face answers */
        for (x = -3.95f; x < 4; x += 0.1f) for (y = 0.05f; y < 10; y += 0.1f) { all++; inside += middle(&tracker, x, y, 1); }
    }
    printf("QUARTER %d of %d\n", inside, all);
    CHECK(inside * 100 / all >= 24 && inside * 100 / all <= 26);
    /* a box with no depth at all on one axis (a flat panel) still answers in its middle */
    box.min[2] = box.max[2] = 0;
    CHECK(middle(&tracker, 0, 5, 0) == 1 && middle(&tracker, 3, 5, 0) == 0 && middle(&tracker, 0, 9, 0) == 0);
    printf(failures ? "FAILED\n" : "OK\n");
    return failures != 0;
}
'''


class TheClickBox(unittest.TestCase):
    def setUp(self):
        self.text = PATCH.read_text()
        self.added = '\n'.join(line[1:] for line in self.text.splitlines() if line.startswith('+') and not line.startswith('+++'))

    def test_one_client_file_nothing_removed_and_only_the_merit_worktable(self):
        self.assertEqual([line[6:] for line in self.text.splitlines() if line.startswith('+++ b/')], ['Game/src/gameComm/itemselect.c'])
        self.assertEqual([line for line in self.text.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        self.assertEqual((ROOT / 'armport/patches/series').read_text().split()[151], PATCH.name)   # the 152nd patch; later ones follow it
        self.assertIn('return workshop && stricmp(workshop, "Worktable_Merit") == 0;', self.added)
        self.assertEqual(self.added.count('"Workshop"'), 1)
        self.assertNotIn('getenv', self.added)
        # Everything the patch does in the pick is inside "this is the merit vendor's box".
        pick = self.added[self.added.index('    // ArmPort 14.0.21: the merit vendor\'s box (see above).'):]
        self.assertTrue(pick.splitlines()[1].startswith('    if (armportMeritBox(tracker))'))
        self.assertEqual(pick.count('\n    }\n'), 1)
        self.assertTrue(pick.rstrip().endswith('    }'))

    def test_the_npc_in_the_box_comes_first_and_the_box_answers_in_its_middle(self):
        part = self.text
        # After the game's own pick of an entity, before what was hit is handed on.
        own = part.index('     item_sel->ent_id = entCursorFind(start,end,mouseCursor,tracker);')
        mine = part.index('+    if (armportMeritBox(tracker))')
        handed = part.index('     if (tracker)\n     {\n         copyMat4(tracker->mat, item_sel->mat);')
        self.assertLess(own, mine)
        self.assertLess(mine, handed)
        self.assertIn('        if (item_sel->ent_id <= 0)\n        {\n            Vec3 direction, beyond;\n            subVec3(end, start, direction);\n'
                      '            if (normalVec3(direction) > 0.001f)\n            {\n'
                      '                scaleAddVec3(direction, tracker->radius * 2 + 1, end, beyond);\n'
                      '                item_sel->ent_id = entCursorFind(start, beyond, mouseCursor, NULL);', self.added)
        self.assertIn('        if (item_sel->ent_id <= 0 && !armportMeritBoxMiddle(tracker, end))\n            tracker = NULL;', self.added)
        self.assertIn('if (i != face && offset[i] > 0.5f)\n            return 0;', self.added)
        source = ROOT / 'upstream/ouroboros/Game/src'
        if (source / 'gameComm/itemselect.c').is_file():
            select = (source / 'gameComm/itemselect.c').read_text(errors='replace')
            # Why the NPC could not be picked: an entity past the point the ray met is left out.
            self.assertIn('if (z > endLen + cap.radius )', select)
            self.assertIn('if( !tracker || tracker->ent_id != e->svr_idx ) \n                continue;', select.replace('\r', ''))
            cursor = (source / 'UI/uiCursor.c').read_text(errors='replace')
            # An entity under the pointer is handled before a group that can be clicked.
            self.assertLess(cursor.index('else if( item_sel->ent_id ) // The cursor is over an entity'),
                            cursor.index('else if( item_sel->def ) // The cursor is over a door black poly or other GroupDef that can be clicked on'))
            self.assertIn('if((groupName = groupDefFindPropertyValue(def, "Workshop"))!=NULL)', cursor)
            group = (source.parent.parent / 'Common/group/group.h').read_text(errors='replace')
            self.assertIn('#define GroupBoundsMembers \\\n    Vec3 min;\\\n    Vec3 max;\\\n', group.replace('\r', ''))

    @unittest.skipUnless((MAPS / 'city_01_01/city_01_01_layer_persistentnpc.txt').is_file(), 'the maps are not checked out here')
    def test_the_vip_vendors_stand_in_merit_worktable_boxes(self):
        # The three merit vendors the server names "VIP Vendor": each is grouped with a box whose
        # property is the merit worktable, at the same place.
        found = {}
        for path, names in ((MAPS / 'city_01_01/city_01_01_layer_persistentnpc.txt', ('Merit_Vendor_Atlas_Female', 'Merit_Vendor_Atlas_Male')),):
            text = path.read_text(errors='replace')
            groups = dict(re.findall(r'(?ms)^Def (\S+)\n(.*?)^End\n', text))
            for name in names:
                npc = next(key for key, body in groups.items() if 'StoreNPCs/%s.npc' % name in body)
                holder = next(body for key, body in groups.items() if re.search(r'(?m)^\tGroup %s\n' % re.escape(npc), body))
                boxes = [key for key in re.findall(r'(?m)^\tGroup (\S+)\n', holder) if key != npc]
                self.assertEqual(len(boxes), 1, name)
                self.assertIn('Property\t"Workshop"\t"Worktable_Merit"', groups[boxes[0]])
                self.assertIn('Group Omni/Door_Boxes/', groups[boxes[0]])
                # The box is not moved from the group's own place; the NPC is only turned there.
                self.assertNotIn('Pos ', holder)
                found[name] = boxes[0]
        self.assertEqual(len(found), 2)

    @unittest.skipUnless(shutil.which('cc'), 'no C compiler here')
    def test_the_middle_is_a_quarter_of_a_face_however_the_box_is_turned(self):
        start = self.added.index('static int armportMeritBox(DefTracker *tracker)')
        block = self.added[start:self.added.index('    // ArmPort 14.0.21: the merit vendor\'s box (see above).')]
        with tempfile.TemporaryDirectory(prefix='coh-merit-box-') as folder:
            source = Path(folder) / 'harness.c'
            source.write_text(HARNESS.replace('@BLOCK@', block))
            done = subprocess.run(['cc', '-std=gnu89', '-Wall', '-Wextra', '-Werror=declaration-after-statement', '-Werror=implicit-function-declaration',
                                   '-Wno-unused-parameter', '-g', '-fsanitize=address,undefined', '-o', str(Path(folder) / 'harness'), str(source)],
                                  capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stderr.strip()), (0, ''), done.stderr[-3000:])
            ran = subprocess.run([str(Path(folder) / 'harness')], capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stdout[-3000:] + ran.stderr[-2000:])
        self.assertEqual(ran.stdout.strip().splitlines()[-1], 'OK')
        self.assertRegex(ran.stdout, r'QUARTER \d+ of 24000')


if __name__ == '__main__':
    unittest.main()
