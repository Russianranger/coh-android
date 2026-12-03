"""0.13.94: the launcher's own login, quick login and the last-hero guard (client patch
armport/patches/0137). The patch's helper functions are taken from the patch text and run on the
host with stand-ins for the client around them; the password key is checked against Python's
PBKDF2. The ARM64 client itself is compiled in CI."""
import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / 'armport/patches/0137-armport-single-player-login.patch'
FIRST, AFTER = '+// ArmPort single-player login (0.13.94).', ' static void deleteCharacterCancel(void * data)'
ROUNDS = 10000

# A plain SHA-512 behind the client's crypt interface (cryptSHA512Final gives eight words, each
# the big-endian value of eight digest bytes), and the few client names the helpers touch.
STANDINS = r'''
#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef uint8_t U8; typedef uint64_t U64;
#define stricmp strcasecmp
#define DIALOG_OK 1
#define SOUND_GAME 1
static const U64 K[80] = {
0x428a2f98d728ae22ULL,0x7137449123ef65cdULL,0xb5c0fbcfec4d3b2fULL,0xe9b5dba58189dbbcULL,0x3956c25bf348b538ULL,
0x59f111f1b605d019ULL,0x923f82a4af194f9bULL,0xab1c5ed5da6d8118ULL,0xd807aa98a3030242ULL,0x12835b0145706fbeULL,
0x243185be4ee4b28cULL,0x550c7dc3d5ffb4e2ULL,0x72be5d74f27b896fULL,0x80deb1fe3b1696b1ULL,0x9bdc06a725c71235ULL,
0xc19bf174cf692694ULL,0xe49b69c19ef14ad2ULL,0xefbe4786384f25e3ULL,0x0fc19dc68b8cd5b5ULL,0x240ca1cc77ac9c65ULL,
0x2de92c6f592b0275ULL,0x4a7484aa6ea6e483ULL,0x5cb0a9dcbd41fbd4ULL,0x76f988da831153b5ULL,0x983e5152ee66dfabULL,
0xa831c66d2db43210ULL,0xb00327c898fb213fULL,0xbf597fc7beef0ee4ULL,0xc6e00bf33da88fc2ULL,0xd5a79147930aa725ULL,
0x06ca6351e003826fULL,0x142929670a0e6e70ULL,0x27b70a8546d22ffcULL,0x2e1b21385c26c926ULL,0x4d2c6dfc5ac42aedULL,
0x53380d139d95b3dfULL,0x650a73548baf63deULL,0x766a0abb3c77b2a8ULL,0x81c2c92e47edaee6ULL,0x92722c851482353bULL,
0xa2bfe8a14cf10364ULL,0xa81a664bbc423001ULL,0xc24b8b70d0f89791ULL,0xc76c51a30654be30ULL,0xd192e819d6ef5218ULL,
0xd69906245565a910ULL,0xf40e35855771202aULL,0x106aa07032bbd1b8ULL,0x19a4c116b8d2d0c8ULL,0x1e376c085141ab53ULL,
0x2748774cdf8eeb99ULL,0x34b0bcb5e19b48a8ULL,0x391c0cb3c5c95a63ULL,0x4ed8aa4ae3418acbULL,0x5b9cca4f7763e373ULL,
0x682e6ff3d6b2b8a3ULL,0x748f82ee5defb2fcULL,0x78a5636f43172f60ULL,0x84c87814a1f0ab72ULL,0x8cc702081a6439ecULL,
0x90befffa23631e28ULL,0xa4506cebde82bde9ULL,0xbef9a3f7b2c67915ULL,0xc67178f2e372532bULL,0xca273eceea26619cULL,
0xd186b8c721c0c207ULL,0xeada7dd6cde0eb1eULL,0xf57d4f7fee6ed178ULL,0x06f067aa72176fbaULL,0x0a637dc5a2c898a6ULL,
0x113f9804bef90daeULL,0x1b710b35131c471bULL,0x28db77f523047d84ULL,0x32caab7b40c72493ULL,0x3c9ebe0a15c9bebcULL,
0x431d67c49c100d4cULL,0x4cc5d4becb3e42b6ULL,0x597f299cfc657e2aULL,0x5fcb6fab3ad6faecULL,0x6c44198c4a475817ULL};
static U8 buffer[4096]; static int buffered;
#define ROTR(x,n) (((x) >> (n)) | ((x) << (64 - (n))))
void cryptSHA512Init(void) { }
void cryptSHA512Update(const U8 *data, int len) { memcpy(buffer + buffered, data, len); buffered += len; }
void cryptSHA512Final(U64 hash[8])
{
    U64 h[8] = {0x6a09e667f3bcc908ULL,0xbb67ae8584caa73bULL,0x3c6ef372fe94f82bULL,0xa54ff53a5f1d36f1ULL,
                0x510e527fade682d1ULL,0x9b05688c2b3e6c1fULL,0x1f83d9abfb41bd6bULL,0x5be0cd19137e2179ULL};
    U64 bits = (U64)buffered * 8; int total, block, i;
    buffer[buffered++] = 0x80;
    while (buffered % 128 != 112) buffer[buffered++] = 0;
    for (i = 0; i < 8; i++) buffer[buffered++] = 0;
    for (i = 7; i >= 0; i--) buffer[buffered++] = (U8)(bits >> (8 * i));
    total = buffered; buffered = 0;
    for (block = 0; block < total; block += 128)
    {
        U64 w[80], a[8], t1, t2;
        for (i = 0; i < 16; i++) { int j; w[i] = 0; for (j = 0; j < 8; j++) w[i] = (w[i] << 8) | buffer[block + i * 8 + j]; }
        for (i = 16; i < 80; i++)
            w[i] = (ROTR(w[i-2],19) ^ ROTR(w[i-2],61) ^ (w[i-2] >> 6)) + w[i-7]
                 + (ROTR(w[i-15],1) ^ ROTR(w[i-15],8) ^ (w[i-15] >> 7)) + w[i-16];
        memcpy(a, h, sizeof(a));
        for (i = 0; i < 80; i++)
        {
            t1 = a[7] + (ROTR(a[4],14) ^ ROTR(a[4],18) ^ ROTR(a[4],41)) + ((a[4] & a[5]) ^ (~a[4] & a[6])) + K[i] + w[i];
            t2 = (ROTR(a[0],28) ^ ROTR(a[0],34) ^ ROTR(a[0],39)) + ((a[0] & a[1]) ^ (a[0] & a[2]) ^ (a[1] & a[2]));
            a[7] = a[6]; a[6] = a[5]; a[5] = a[4]; a[4] = a[3] + t1; a[3] = a[2]; a[2] = a[1]; a[1] = a[0]; a[0] = t1 + t2;
        }
        for (i = 0; i < 8; i++) h[i] += a[i];
    }
    memcpy(hash, h, sizeof(h));
}
char g_achAccountName[32]; U8 g_achPassword[32];
static int stored, dialogs, sounds;
void cryptStore(U8 *dst, const U8 *src, size_t len) { (void)dst; (void)src; (void)len; stored++; }
static void dialogStd(int type, const char *text, void *a, void *b, void *c, void *d, int e)
{ (void)type; (void)a; (void)b; (void)c; (void)d; (void)e; dialogs++; printf("dialog: %s\n", text); }
static void sndPlay(const char *name, int kind) { (void)name; (void)kind; sounds++; }
typedef struct { char name[64]; } PlayerSlot;
static struct { PlayerSlot *players; int player_count; int max_slots; } db_info;
'''

MAIN = r'''
int main(int argc, char **argv)
{
    const char *mode = argc > 1 ? argv[1] : "";
    if (!strcmp(mode, "key"))
    {
        U8 salt[16], key[64]; int i;
        if (!armportHexBytes(argv[3], salt, 16)) return 2;
        armportLoginKey(argv[2], salt, key);
        for (i = 0; i < 64; i++) printf("%02x", key[i]);
        printf("\n");
        return 0;
    }
    if (!strcmp(mode, "admit"))
    {
        int quick = atoi(argv[2]), result;
        strcpy(g_achAccountName, argv[3]);
        result = armportLoginAdmit(quick, argv[3], argv[4]);
        printf("result=%d account=%s shown=%s password=%s stored=%d dialogs=%d sounds=%d\n", result,
               g_achAccountName, armportShownAccount(), (char *)g_achPassword, stored, dialogs, sounds);
        return 0;
    }
    if (!strcmp(mode, "quick"))
    {
        int first = armportQuickLoginDue(), second = armportQuickLoginDue(), third = armportQuickLoginDue();
        printf("%d %d %d\n", first, second, third);
        return 0;
    }
    if (!strcmp(mode, "server"))
    {
        /* before a quick login, after it (looked at, other entry, chosen, afterwards) */
        int before = armportQuickServer(0, 1), looked, other, chosen, after;
        armportLoginAdmit(1, "", "");
        looked = armportQuickServer(0, 0); other = armportQuickServer(1, 1);
        chosen = armportQuickServer(0, 1); after = armportQuickServer(0, 0);
        printf("%d %d %d %d %d\n", before, looked, other, chosen, after);
        return 0;
    }
    if (!strcmp(mode, "heroes"))
    {
        PlayerSlot slots[8]; int i, before;
        memset(slots, 0, sizeof(slots));
        before = armportSavedHeroes();
        for (i = 2; i < argc && i < 10; i++) strcpy(slots[i - 2].name, argv[i]);
        db_info.players = slots; db_info.max_slots = argc - 2; db_info.player_count = 1;
        printf("%d %d\n", before, armportSavedHeroes());
        return 0;
    }
    return 3;
}
'''


def helper_source():
    lines = PATCH.read_text().splitlines()
    first = next(index for index, line in enumerate(lines) if line.startswith(FIRST))
    after = lines.index(AFTER)
    assert all(line.startswith('+') for line in lines[first:after]), 'the helpers are one added block'
    return '\n'.join(line[1:] for line in lines[first:after])


def login_key(password, salt_hex):
    return hashlib.pbkdf2_hmac('sha512', password.encode(), bytes.fromhex(salt_hex), ROUNDS, 64).hex()


@unittest.skipUnless(shutil.which('cc'), 'needs a C compiler')
class Login(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        source = Path(cls.work.name) / 'login.c'
        source.write_text(STANDINS + helper_source() + MAIN)
        cls.binary = Path(cls.work.name) / 'login'
        subprocess.run(['cc', '-std=gnu11', '-O1', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function',
                        str(source), '-o', str(cls.binary)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def run_mode(self, *arguments, **environment):
        result = subprocess.run([str(self.binary), *arguments], capture_output=True, text=True, timeout=120,
                                env={'PATH': '/usr/bin:/bin', **environment})
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_the_key_is_pbkdf2_hmac_sha512(self):
        for password, salt in (('offline', '00' * 16), ('Thor!2026', '0123456789abcdef0123456789abcdef'),
                               ('a', 'ff' * 16), ('sixteen-chars-pw', '9f' * 16)):
            self.assertEqual(self.run_mode('key', password, salt), [login_key(password, salt)])
        self.assertIn('#define ARMPORT_LOGIN_ROUNDS %d' % ROUNDS, helper_source())

    def test_the_launcher_login_is_the_only_one_accepted(self):
        salt = '5a' * 16
        environment = {'ARMPORT_LOGIN_NAME': 'Ranger', 'ARMPORT_LOGIN_SALT': salt,
                       'ARMPORT_LOGIN_KEY': login_key('s3cret!', salt)}
        accepted = self.run_mode('admit', '0', 'ranger', 's3cret!', **environment)
        self.assertEqual(accepted, ['ArmPort login: launcher login set', 'ArmPort login: launcher login accepted',
                                    'result=1 account=COHLOCAL shown=Ranger password= stored=0 dialogs=0 sounds=0'])
        for name, password in (('Ranger', 'S3cret!'), ('Ranger', ''), ('COHLOCAL', 'offline'), ('Rangers', 's3cret!')):
            refused = self.run_mode('admit', '0', name, password, **environment)
            self.assertEqual(refused[1:3], ['ArmPort login: launcher login refused',
                'dialog: The login name or password is not the one set in the launcher.'], (name, password))
            self.assertEqual(refused[3], 'result=0 account=%s shown=Ranger password= stored=0 dialogs=1 sounds=1' % name)

    def test_without_a_launcher_login_nothing_changes(self):
        self.assertEqual(self.run_mode('admit', '0', 'COHLOCAL', 'offline'),
                         ['ArmPort login: launcher login not set',
                          'result=1 account=COHLOCAL shown=COHLOCAL password= stored=0 dialogs=0 sounds=0'])
        self.assertEqual(self.run_mode('admit', '0', 'Other', 'x')[-1],
                         'result=1 account=Other shown=Other password= stored=0 dialogs=0 sounds=0')

    def test_a_malformed_launcher_login_is_not_a_login(self):
        salt = '5a' * 16
        good = {'ARMPORT_LOGIN_NAME': 'Ranger', 'ARMPORT_LOGIN_SALT': salt, 'ARMPORT_LOGIN_KEY': login_key('pw', salt)}
        for change in ({'ARMPORT_LOGIN_NAME': 'ab'}, {'ARMPORT_LOGIN_NAME': 'fifteen_chars_x'},
                       {'ARMPORT_LOGIN_NAME': 'Ran ger'}, {'ARMPORT_LOGIN_SALT': salt[:-2]},
                       {'ARMPORT_LOGIN_SALT': salt.upper()}, {'ARMPORT_LOGIN_KEY': 'zz' * 64},
                       {'ARMPORT_LOGIN_KEY': ''}):
            lines = self.run_mode('admit', '0', 'COHLOCAL', 'offline', **{**good, **change})
            self.assertEqual(lines, ['ArmPort login: launcher login malformed',
                'result=1 account=COHLOCAL shown=COHLOCAL password= stored=0 dialogs=0 sounds=0'], change)

    def test_quick_login_submits_once_as_the_local_account(self):
        self.assertEqual(self.run_mode('quick', ARMPORT_QUICK_LOGIN='1'), ['1 0 0'])
        self.assertEqual(self.run_mode('quick'), ['0 0 0'])
        self.assertEqual(self.run_mode('quick', ARMPORT_QUICK_LOGIN='yes'), ['0 0 0'])
        salt = '5a' * 16
        lines = self.run_mode('admit', '1', '', '', ARMPORT_LOGIN_NAME='Ranger', ARMPORT_LOGIN_SALT=salt,
                              ARMPORT_LOGIN_KEY=login_key('pw', salt))
        self.assertEqual(lines[1:], ['ArmPort login: quick login submitted',
                                     'result=1 account=COHLOCAL shown=Ranger password=offline stored=1 dialogs=0 sounds=0'])

    def test_a_quick_login_chooses_the_first_server_once(self):
        # CI run 46336130054: the quick login stopped at "Select a server".
        self.assertEqual(self.run_mode('server', ARMPORT_QUICK_LOGIN='1'),
                         ['ArmPort login: launcher login not set', 'ArmPort login: quick login submitted',
                          'ArmPort login: quick login chose the server', '0 1 0 1 0'])
        text = PATCH.read_text()
        for line in ('+        if( mouseCollision( &box ) || (game_state.editnpc && idx==0) || armportQuickServer(idx, 0) )',
                     '+            if( canClick && (mouseClickHit( &box, MS_LEFT) || (game_state.editnpc && idx==0) || armportQuickServer(idx, 1) ) )'):
            self.assertEqual(text.count(line), 1, line)

    def test_saved_heroes_are_the_slots_that_are_not_empty(self):
        self.assertEqual(self.run_mode('heroes', 'Ralakar', 'EMPTY', 'Prima', 'empty', ''), ['0 2'])
        self.assertEqual(self.run_mode('heroes', 'Ralakar'), ['0 1'])

    def test_the_patch_changes_the_login_screen_in_four_places(self):
        text = PATCH.read_text()
        self.assertEqual([line[6:] for line in text.splitlines() if line.startswith('+++ b/')], ['Game/src/UI/uiLogin.c'])
        for line in ('+        && armportSavedHeroes() > 1;   // ArmPort: the last saved hero stays',
                     '+        || (armportQuick = armportQuickLoginDue()))',
                     '+        if (armportLoginAdmit(armportQuick, s_editAccount->outputString, s_editPassword->outputString)',
                     '+            && loginToAuthServer(0)) {',
                     '+            smf_SetRawText(s_editAccount, armportShownAccount(), false);'):
            self.assertEqual(text.count(line), 1, line)
        self.assertEqual((ROOT / 'armport/patches/series').read_text().split()[136], PATCH.name)   # the 137th patch; later ones follow it


if __name__ == '__main__':
    sys.exit(unittest.main())
