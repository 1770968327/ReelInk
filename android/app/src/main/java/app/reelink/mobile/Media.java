package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;

import java.io.*;
import java.nio.file.Files;
import java.util.*;
import org.json.*;

/** Use scoped storage. Only URIs recorded by this application are deletable. */
final class Media {
    private final Context app;
    Media(Context ctx) { app=ctx; }
    static String extension(String name) {
        int p=name.lastIndexOf('.');
        return p<0?"":name.substring(p+1).toLowerCase(Locale.ROOT);
    }
    static String type(String name) {
        String ext=extension(name);
        if ("srt".equals(ext)) return "application/x-subrip";
        if ("md".equals(ext)) return "text/markdown";
        String mime=MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext);
        return mime==null?"application/octet-stream":mime;
    }
    static String safeName(String name) {
        String clean=name.replaceAll("[\\p{Cntrl}\\\\/:*?\"<>|\\p{Cf}]","_").trim();
        if (clean.length()==0 || clean.startsWith(".")) clean="轻存"+clean;
        String ext=extension(clean);
        int end=clean.lastIndexOf('.');
        String base=end>0?clean.substring(0,end):clean;
        if (base.codePointCount(0,base.length())>52) base=base.substring(0,base.offsetByCodePoints(0,52));
        return base + (ext.isEmpty()?"":"."+ext);
    }
    File folder(String id) {
        if (!id.matches("[0-9a-f]{32}")) throw new IllegalArgumentException("无效任务。");
        return new File(app.getNoBackupFilesDir(),"jobs/"+id);
    }
    private JSONObject save(File dir, String path, Engine.Stop stop) throws Exception {
        File from=new File(path);
        if (!from.isFile() || Files.isSymbolicLink(from.toPath()) ||
            !dir.getCanonicalFile().equals(from.getCanonicalFile().getParentFile()) || from.length()==0)
            throw new IllegalStateException("没有找到已完成的文件。");
        String name=safeName(from.getName());
        String mime=type(name);
        String album="Download";
        Uri collection=MediaStore.Downloads.EXTERNAL_CONTENT_URI;
        if (mime.startsWith("video/")) {
            album="Movies";
            collection=MediaStore.Video.Media.EXTERNAL_CONTENT_URI;
        } else if (mime.startsWith("audio/")) {
            album="Music";
            collection=MediaStore.Audio.Media.EXTERNAL_CONTENT_URI;
        } else if (mime.startsWith("image/")) {
            album="Pictures";
            collection=MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
        } else if (oneOf(extension(name),"srt","vtt")) {
            // Android 11 MediaProvider only accepts subtitles in Music or Movies.
            album="Movies";
            collection=MediaStore.Files.getContentUri("external");
        } else if (!oneOf(extension(name),"txt","md")) {
            throw new IllegalStateException("不支持的成品类型。");
        }
        ContentResolver cr=app.getContentResolver();
        ContentValues row=new ContentValues();
        row.put(MediaStore.MediaColumns.DISPLAY_NAME,name);
        row.put(MediaStore.MediaColumns.MIME_TYPE,mime);
        row.put(MediaStore.MediaColumns.RELATIVE_PATH,album+"/LiteSave");
        row.put(MediaStore.MediaColumns.IS_PENDING,1);
        Uri uri=cr.insert(collection,row);
        if (uri==null) throw new IOException("MediaStore");
        boolean ok=false;
        try {
            try (InputStream in=new BufferedInputStream(new FileInputStream(from));
                 OutputStream out=cr.openOutputStream(uri,"w")) {
                if (out==null) throw new IOException("MediaStore");
                byte[] b=new byte[131072];
                for (int n; (n=in.read(b))!=-1;) { stop.check(); out.write(b,0,n); }
            }
            stop.check();
            row.clear();
            row.put(MediaStore.MediaColumns.IS_PENDING,0);
            if (cr.update(uri,row,null,null)!=1) throw new IOException("publish");
            // The provider may have assigned a suffix for a duplicate display name.
            try (Cursor cursor=cr.query(uri,new String[]{MediaStore.MediaColumns.DISPLAY_NAME},null,null,null)) {
                if (cursor!=null && cursor.moveToFirst() && !cursor.isNull(0) && !cursor.getString(0).isEmpty())
                    name=cursor.getString(0);
            } catch (RuntimeException ignored) { /* The export is already complete. */ }
            ok=true;
            return obj("uri",uri.toString(),"type",mime,"name",name,"location",album+"/LiteSave","size",from.length());
        } finally {
            if (!ok) try { cr.delete(uri,null,null); } catch (Exception ignored) {}
        }
    }
    JSONArray publish(String id, JSONObject output, Engine.Stop flag) throws Exception {
        File dir=folder(id);
        JSONArray results=new JSONArray();
        try {
            results.put(save(dir,output.getString("path"),flag));
            JSONArray extras=output.optJSONArray("extras");
            if (extras!=null) for(int i=0;i<extras.length();i++) results.put(save(dir,extras.getString(i),flag));
            flag.check();
            return results;
        } catch(Exception e) {
            delete(results);
            throw e;
        }
    }
    boolean delete(JSONArray outputs) {
        if (outputs==null) return true;
        boolean ok=true;
        for(int i=0;i<outputs.length();i++) try {
            Uri u=record(outputs.getJSONObject(i));
            app.getContentResolver().delete(u,null,null);
        } catch(Exception e) { ok=false; }
        return ok;
    }
    static Uri record(JSONObject file) {
        Uri uri=Uri.parse(file.optString("uri"));
        if (!"content".equals(uri.getScheme()) || !MediaStore.AUTHORITY.equals(uri.getAuthority()))
            throw new IllegalArgumentException("文件记录无效。");
        return uri;
    }
    Intent view(JSONObject t, int index, boolean share) throws Exception {
        JSONObject output=t.getJSONArray("outputs").getJSONObject(index);
        Uri uri=record(output);
        try (InputStream in=app.getContentResolver().openInputStream(uri)) {
            if (in==null) throw new IOException("missing");
        } catch(Exception e) { throw new IllegalStateException("文件已移动或删除。"); }
        Intent intent=new Intent(share?Intent.ACTION_SEND:Intent.ACTION_VIEW);
        if (share) {
            intent.setType(output.getString("type"));
            intent.putExtra(Intent.EXTRA_STREAM,uri);
            intent.setClipData(ClipData.newRawUri("轻存",uri));
        } else intent.setDataAndType(uri,output.getString("type"));
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        return share?Intent.createChooser(intent,"分享文件"):intent;
    }
}
