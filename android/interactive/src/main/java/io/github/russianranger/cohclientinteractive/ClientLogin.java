package io.github.russianranger.cohclientinteractive;

import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * 0.13.94 (owner, 2026-11-29): a login of the player's own for the game's login screen, and quick
 * login. The local game has one account, COHLOCAL, whose DbServer accepts any password. The
 * launcher keeps a name and, of the password, only a salt and its PBKDF2-HMAC-SHA512 key; the game
 * client (patch 0137) compares what is typed with them and then continues as COHLOCAL, so the saved
 * heroes are the same under any login. A lock on the login screen, not encryption of the saved game.
 * No Android classes here: the rules and the key are run on a desktop JVM by the tests.
 */
final class ClientLogin {
    static final String ACCOUNT="COHLOCAL",DEFAULT_PASSWORD="offline";
    static final int ROUNDS=10000,KEY_BYTES=64,SALT_BYTES=16,NAME_MIN=3,NAME_MAX=14,PASSWORD_MIN=4,PASSWORD_MAX=16;
    /** Characters the game's password field takes as typed (no space, no quotes, no markup characters). */
    private static final String PASSWORD_PUNCTUATION="!#$()*+,-./:;=?@[]^_{}~";
    private ClientLogin(){}

    /** null when the name fits the game's account field (letters and digits), else what is wrong. */
    static String nameProblem(String name){
        if(name==null||name.length()<NAME_MIN||name.length()>NAME_MAX)return "The login name needs "+NAME_MIN+" to "+NAME_MAX+" characters.";
        for(int i=0;i<name.length();i++){char c=name.charAt(i);
            if(!(c>='A'&&c<='Z'||c>='a'&&c<='z'||c>='0'&&c<='9'))return "The login name can hold letters and digits only.";}
        return null;
    }
    /** null when the game's password field can take it, else what is wrong. */
    static String passwordProblem(String password){
        if(password==null||password.length()<PASSWORD_MIN||password.length()>PASSWORD_MAX)return "The password needs "+PASSWORD_MIN+" to "+PASSWORD_MAX+" characters.";
        for(int i=0;i<password.length();i++){char c=password.charAt(i);
            if(!(c>='A'&&c<='Z'||c>='a'&&c<='z'||c>='0'&&c<='9'||PASSWORD_PUNCTUATION.indexOf(c)>=0))
                return "The password can hold letters, digits and "+PASSWORD_PUNCTUATION+" (no spaces or quotes).";}
        return null;
    }
    static byte[] newSalt(){byte[] salt=new byte[SALT_BYTES];new SecureRandom().nextBytes(salt);return salt;}
    /** The first block of PBKDF2-HMAC-SHA512 (RFC 8018), ROUNDS rounds: the same key the game client derives. */
    static byte[] key(String password,byte[] salt){
        try{
            Mac mac=Mac.getInstance("HmacSHA512");mac.init(new SecretKeySpec(password.getBytes(StandardCharsets.US_ASCII),"HmacSHA512"));
            mac.update(salt);mac.update(new byte[]{0,0,0,1});
            byte[] round=mac.doFinal(),out=round.clone();
            for(int i=1;i<ROUNDS;i++){round=mac.doFinal(round);for(int j=0;j<out.length;j++)out[j]^=round[j];}
            return out;
        }catch(java.security.GeneralSecurityException failure){throw new IllegalStateException(failure);}
    }
    static String hex(byte[] bytes){StringBuilder out=new StringBuilder();for(byte b:bytes)out.append(Character.forDigit((b>>4)&15,16)).append(Character.forDigit(b&15,16));return out.toString();}
    static boolean hexOf(String value,int bytes){
        if(value==null||value.length()!=bytes*2)return false;
        for(int i=0;i<value.length();i++){char c=value.charAt(i);if(!(c>='0'&&c<='9'||c>='a'&&c<='f'))return false;}
        return true;
    }
    /** Whether a stored login is whole: a name with its salt and key. Anything else counts as no login. */
    static boolean stored(String name,String salt,String key){return nameProblem(name)==null&&hexOf(salt,SALT_BYTES)&&hexOf(key,KEY_BYTES);}
    /** The three settings the guest hands to the game client, or none without a stored login. */
    static String[] environment(String name,String salt,String key){
        return stored(name,salt,key)?new String[]{"COH_LOGIN_NAME="+name,"COH_LOGIN_SALT="+salt,"COH_LOGIN_KEY="+key}:new String[0];
    }
    /** The first sentence of the status line when the game is ready for input. */
    static String instruction(String name,boolean quick){
        if(quick)return "The game logs in by itself (quick login).";
        return name==null||name.isEmpty()?"Log in with "+ACCOUNT+" / "+DEFAULT_PASSWORD+".":"Log in with your launcher login ("+name+").";
    }
    /** The line on the Options tab. */
    static String summary(String name,boolean quick){
        String login=name==null||name.isEmpty()?"Login: "+ACCOUNT+" / "+DEFAULT_PASSWORD+" (the default).":"Login: "+name+", with the password you set here.";
        return quick?login+" Quick login is on: the game goes straight to the character list.":login;
    }
}
