package io.github.russianranger.cohclientinteractive;

import java.io.DataInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;

/**
 * ConsolePort controller layer: the game's own pictures for the button HUD (client patch 0142).
 *
 * For each power, inspiration or macro the HUD state names, the client writes one small file
 * beside the state file (the shared socket folder): consoleport-icon-KEY.rgba, holding
 * "COHICON1", the width and the height (16 bits each, low byte first), four zero bytes, then
 * width x height pixels as red, green, blue, alpha bytes, rows from the top. KEY is the
 * sprite's name in lower case (a-z, 0-9, _ and -, at most 40 characters). The client writes a
 * temporary file and renames it, and names the key in the state only afterwards, so a file
 * that can be opened is whole. No Android classes (desktop tests); CpHudView makes the bitmaps.
 */
public final class CpIconStore {
    public static final int MAX_SIDE=128,HEAD=16,KEY_MAX=40;
    private static final byte[] MAGIC={'C','O','H','I','C','O','N','1'};
    private CpIconStore(){}

    /** One picture: ARGB pixels (not premultiplied), rows from the top. */
    public static final class Icon {
        public final int width,height;public final int[] argb;
        Icon(int width,int height,int[] argb){this.width=width;this.height=height;this.argb=argb;}
    }
    public static boolean validKey(String key){
        if(key==null||key.isEmpty()||key.length()>KEY_MAX)return false;
        for(int i=0;i<key.length();i++){char c=key.charAt(i);if(!(c>='a'&&c<='z'||c>='0'&&c<='9'||c=='_'||c=='-'))return false;}
        return true;
    }
    public static String fileName(String key){return "consoleport-icon-"+key+".rgba";}
    /** null when the bytes are not one whole picture. */
    public static Icon parse(byte[] data){return parse(data,MAX_SIDE);}
    /** 14.0.9: a zone map for the second-screen companion is larger than an icon (MAP_SIDE at most). */
    public static final int MAP_SIDE=1024;
    public static Icon parse(byte[] data,int maxSide){
        if(data==null||data.length<HEAD+4||maxSide<1||maxSide>MAP_SIDE)return null;
        for(int i=0;i<MAGIC.length;i++)if(data[i]!=MAGIC[i])return null;
        int width=(data[8]&255)|(data[9]&255)<<8,height=(data[10]&255)|(data[11]&255)<<8;
        if(width<1||height<1||width>maxSide||height>maxSide||data[12]!=0||data[13]!=0||data[14]!=0||data[15]!=0)return null;
        if(data.length!=HEAD+width*height*4)return null;
        int[] argb=new int[width*height];
        for(int i=0,at=HEAD;i<argb.length;i++,at+=4)
            argb[i]=(data[at+3]&255)<<24|(data[at]&255)<<16|(data[at+1]&255)<<8|(data[at+2]&255);
        return new Icon(width,height,argb);
    }
    /** The picture for a key in the folder, or null (absent, not a regular file of a picture's size, unreadable). */
    public static Icon read(File folder,String key){
        if(!validKey(key))return null;
        File file=new File(folder,fileName(key));
        long length=file.length();
        if(!file.isFile()||length<HEAD+4||length>HEAD+MAX_SIDE*MAX_SIDE*4)return null;
        byte[] data=new byte[(int)length];
        try(DataInputStream in=new DataInputStream(new FileInputStream(file))){in.readFully(data);}
        catch(IOException failure){return null;}
        return parse(data);
    }
}
