package io.github.russianranger.cohclientinteractive;

import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructStat;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * 14.0.1: StorageSweep's view of the app's files folder on Android. One lstat per entry and
 * one directory read per folder (StorageFiles checks every parent of every path again, which
 * is most of why a scan of 1.1 million entries took minutes). Nothing follows a link: a link is
 * an entry of its own, and only what lstat calls a directory is listed or opened.
 */
public final class StorageSweepFiles implements StorageSweep.Fs {
    private final File root;
    public StorageSweepFiles(File filesDirectory) throws IOException {
        root = filesDirectory.getCanonicalFile();
        if (!root.isDirectory()) throw new IOException("App files directory is unavailable");
    }
    private String path(String relative) throws IOException {
        if (relative == null || relative.startsWith("/") || relative.indexOf('\0') >= 0) throw new IOException("Unsafe storage path");
        if (relative.isEmpty()) return root.getPath();
        for (String part : relative.split("/", -1))
            if (part.isEmpty() || part.equals(".") || part.equals("..")) throw new IOException("Unsafe storage path");
        return root.getPath() + "/" + relative;
    }
    private static IOException failure(String what, ErrnoException error) {
        return new IOException(what + ": " + Os.strerror(error.errno) + " (" + error.errno + ")", error);
    }
    @Override public StorageSweep.Entry stat(String relative) throws IOException {
        StructStat s;
        try { s = Os.lstat(path(relative)); }
        catch (ErrnoException error) {
            if (error.errno == OsConstants.ENOENT || error.errno == OsConstants.ENOTDIR) return null;
            throw failure("Cannot inspect", error);
        }
        StorageSweep.Kind kind = OsConstants.S_ISREG(s.st_mode) ? StorageSweep.Kind.FILE
                : OsConstants.S_ISDIR(s.st_mode) ? StorageSweep.Kind.DIRECTORY
                : OsConstants.S_ISLNK(s.st_mode) ? StorageSweep.Kind.SYMLINK : StorageSweep.Kind.OTHER;
        return new StorageSweep.Entry(kind, s.st_dev, s.st_ino, s.st_nlink, s.st_size, Math.max(0, s.st_blocks) * 512, s.st_mtime * 1000);
    }
    @Override public List<String> list(String relative) throws IOException {
        String path = path(relative);
        StorageSweep.Entry entry = stat(relative);
        if (entry == null || entry.kind != StorageSweep.Kind.DIRECTORY) throw new IOException("Not a folder");
        String[] names = new File(path).list();
        if (names == null) throw new IOException("Cannot open the folder (no permission, or it is gone)");
        return new ArrayList<>(Arrays.asList(names));
    }
    @Override public byte[] read(String relative, int limit) throws IOException {
        StorageSweep.Entry entry = stat(relative);
        if (entry == null || entry.kind != StorageSweep.Kind.FILE || entry.size > limit) return null;
        byte[] data = new byte[(int) entry.size];
        int used = 0;
        try (InputStream in = new FileInputStream(path(relative))) {
            while (used < data.length) {
                int count = in.read(data, used, data.length - used);
                if (count < 0) break;
                used += count;
            }
        }
        return used == data.length ? data : Arrays.copyOf(data, used);
    }
    @Override public boolean open(String relative) {
        try {
            StorageSweep.Entry entry = stat(relative);
            if (entry == null || entry.kind != StorageSweep.Kind.DIRECTORY) return false;
            // A PRoot mount point of an old runtime (rootfs/opt/coh-navigation) and sealed server data folders are ours, without our bits.
            Os.chmod(path(relative), 0700);
            return true;
        } catch (ErrnoException | IOException failed) { return false; }
    }
    @Override public void delete(String relative, boolean directory) throws IOException {
        if (relative == null || relative.isEmpty()) throw new IOException("Cannot remove the app's files folder");
        try { Os.remove(path(relative)); }
        catch (ErrnoException error) {
            if (error.errno == OsConstants.ENOENT) return;
            throw failure("Cannot remove", error);
        }
    }
    @Override public long now() { return System.currentTimeMillis(); }
}
