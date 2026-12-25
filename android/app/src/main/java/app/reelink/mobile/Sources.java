package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.webkit.MimeTypeMap;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;
import org.json.*;

/** System-picked documents are referenced by opaque receipts, never by a JS-provided path. */
final class Sources {
    static final String TYPES="mp4 m4v mov mkv webm avi flv ts mts m2ts mpg mpeg wmv 3gp gif mp3 m4a aac wav flac ogg oga opus wma srt vtt ass ssa txt";
    private final Ink app;
    private final ContentResolver resolver;
    private final SharedPreferences db;
    Sources(Ink app) {
        this.app=app;
        resolver=app.getContentResolver();
        db=app.getSharedPreferences("inputs",Context.MODE_PRIVATE);
    }
    static boolean text(String name) {
        return oneOf(Media.extension(name),"txt","srt","vtt","ssa","ass");
    }
    JSONObject grant(Uri uri, int flags, boolean model) throws Exception {
        if(!"content".equals(uri.getScheme())) throw new IllegalArgumentException("请选择本机文档。");
        String name="";
        long size=0;
        try(Cursor c=resolver.query(uri,new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE},null,null,null)){
            if(c!=null && c.moveToFirst()) {
                name=c.getString(0);
                if (!c.isNull(1)) size=c.getLong(1);
            }
        }
        name=Media.safeName(name==null || name.isEmpty()?"素材":name);
        String ext=Media.extension(name);
        if (ext.isEmpty()) {
            String suffix=MimeTypeMap.getSingleton().getExtensionFromMimeType(resolver.getType(uri));
            if (suffix!=null) { name+="."+suffix;ext=suffix; }
        }
        if (model?!oneOf(ext,"bin","zip"):!Arrays.asList(TYPES.split(" ")).contains(ext))
            throw new IllegalArgumentException(model?"请选择 Whisper small-q5_1 模型或轻存离线组件 ZIP。":"文件类型不支持，请选择音视频、字幕或文本。");
        if ((flags & Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)!=0) {
            try { resolver.takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION); }
            catch(SecurityException ignored) {} // Some providers grant only this foreground session.
        }
        return register(uri,name,size);
    }
    JSONObject register(Uri uri, String name, long size) {
        String key=id();
        JSONObject desc=obj("ref",key,"name",Media.safeName(name),"size",Math.max(0,size));
        db.edit().putString(key,obj("uri",uri.toString(),"file",desc,"created",now()).toString()).apply();
        return desc;
    }
    JSONObject describe(JSONObject request) throws Exception {
        String key=request.optString("ref");
        if (!key.isEmpty()) return record(key).getJSONObject("file");
        String task=request.optString("taskId");
        JSONObject t=app.item(task);
        if (!"completed".equals(t.optString("status")) || "cover".equals(t.optString("format")) || t.optJSONArray("outputs")==null)
            throw new IllegalArgumentException("请选择已完成的音视频或字幕。");
        JSONObject f=t.getJSONArray("outputs").getJSONObject(0);
        return obj("taskId",task,"size",f.optLong("size"),"name",f.getString("name"));
    }
    private JSONObject record(String key) throws Exception {
        String item=db.getString(key,null);
        if(item==null) throw new IllegalArgumentException("该素材已失效，请重新选择。");
        return new JSONObject(item);
    }
    private Uri uri(JSONObject source,int index) throws Exception {
        if(source.has("taskId"))
            return Media.record(app.item(source.getString("taskId")).getJSONArray("outputs").getJSONObject(index));
        return Uri.parse(record(source.getString("ref")).getString("uri"));
    }
    InputStream stream(JSONObject source,int index) throws Exception {
        try {
            InputStream in=resolver.openInputStream(uri(source,index));
            if(in==null) throw new FileNotFoundException();
            return in;
        }catch(FileNotFoundException|SecurityException e) {
            throw new IllegalStateException("找不到原文件，请重新选择素材。");
        }
    }
    private File materialize(JSONObject source,int index,File dir,String name,Engine.Stop flag) throws Exception {
        Engine.mkdir(dir);
        String safe=Media.safeName(name);
        File file=new File(dir,safe);
        if(!dir.getCanonicalFile().equals(file.getCanonicalFile().getParentFile())||Files.isSymbolicLink(file.toPath()))
            throw new IOException("destination");
        long total=0;
        try(InputStream in=stream(source,index);
            OutputStream out=new FileOutputStream(file)){
            flag.setStream(in);
            byte[] b=new byte[131072];
            long limit=text(name)?16L*1024*1024:16L*1024*1024*1024;
            for(int n;(n=in.read(b))!=-1;){
                flag.check();
                total+=n;
                if(total>limit) throw new IllegalArgumentException(text(name)?"字幕或文本超过 16 MB。":"文件超过 16 GB。");
                out.write(b,0,n);
            }
        } finally {flag.setStream(null);}
        if(total==0) throw new IllegalArgumentException("文件为空。");
        return file;
    }
    JSONObject local(JSONObject source, File job, Engine.Stop flag, boolean caption) throws Exception {
        File src=materialize(source,0,new File(job,"source"),source.getString("name"),flag);
        JSONObject result=obj("path",src.getAbsolutePath());
        if(caption && source.has("taskId") && !text(src.getName())) {
            JSONArray files=app.item(source.getString("taskId")).getJSONArray("outputs");
            for(int i=1;i<files.length();i++) {
                String name=files.getJSONObject(i).getString("name");
                if(text(name)){
                    File sub=materialize(source,i,new File(job,"caption"),name,flag);
                    put(result,"subtitle",sub.toString());
                    break;
                }
            }
        }
        return result;
    }
    File subtitle(JSONObject source,File job,Engine.Stop flag) throws Exception {
        if(!text(source.getString("name"))) throw new IllegalArgumentException("请选择字幕或文本文件。");
        return materialize(source,0,new File(job,"caption"),source.getString("name"),flag);
    }
    JSONObject pasted(String text) throws Exception {
        if(text.trim().isEmpty()||text.length()>120000) throw new IllegalArgumentException("请输入不超过 12 万字的文本。");
        String key=id();
        File folder=new File(app.getNoBackupFilesDir(),"pasted");
        Engine.mkdir(folder);
        File target=new File(folder,key+".txt");
        Files.write(target.toPath(),text.getBytes(StandardCharsets.UTF_8));
        return register(Uri.fromFile(target),"粘贴的文字.txt",target.length());
    }
    void cleanup(Set<String> used) {
        Map<String,?> list=db.getAll();
        Map<String,Uri> drop=new HashMap<>();
        Set<Uri> keep=new HashSet<>();
        for(String ref:list.keySet()) try {
            JSONObject row=record(ref);
            Uri uri=Uri.parse(row.getString("uri"));
            if(used.contains(ref) || now()-row.optLong("created")<24*3600) keep.add(uri);
            else drop.put(ref,uri);
        } catch(Exception ignored){}
        for(Map.Entry<String,Uri> pair:drop.entrySet()) {
            Uri uri=pair.getValue();
            if(!keep.contains(uri)) try {
                if("content".equals(uri.getScheme())) resolver.releasePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);
                else if ("file".equals(uri.getScheme())) {
                    File f=new File(uri.getPath());
                    if(f.getCanonicalFile().getParentFile().equals(new File(app.getNoBackupFilesDir(),"pasted").getCanonicalFile())) f.delete();
                }
            } catch(Exception ignored){}
            db.edit().remove(pair.getKey()).apply();
        }
    }
}
