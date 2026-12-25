package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.util.AtomicFile;
import android.util.Base64;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;
import org.json.*;

/** Avoid Android's cursor window limits by keeping full transcripts in atomic private files. */
final class Notebook {
    private final SQLiteDatabase db;
    private final File root;
    private final Ink app;
    static final String META="id title createdAt updatedAt source duration model provider style language tags favorite origin remoteId remoteAt sourceTitle peer pictured";
    Notebook(Ink app, SQLiteDatabase db) {
        this.app=app;
        this.db=db;
        root=new File(app.getNoBackupFilesDir(),"notes");
        db.execSQL("CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, meta TEXT NOT NULL, words TEXT NOT NULL)");
    }
    private File folder(String key) {
        if (!key.matches("[a-f0-9]{32}")) throw new IllegalArgumentException("笔记编号无效。");
        return new File(root,key);
    }
    private AtomicFile document(String key) { return new AtomicFile(new File(folder(key),"note.json")); }
    synchronized JSONObject get(String key) throws Exception {
        try { return new JSONObject(new String(document(key).readFully(),StandardCharsets.UTF_8)); }
        catch(FileNotFoundException e) {throw new IllegalArgumentException("笔记已移除。");}
    }
    synchronized JSONArray list(String query) throws Exception {
        String q=query.trim().toLowerCase(Locale.ROOT);
        if (q.length()>200) throw new IllegalArgumentException("请缩短搜索内容。");
        JSONArray rows=new JSONArray();
        try(Cursor c=db.rawQuery("SELECT meta FROM notes WHERE instr(words,?)>0 ORDER BY rowid DESC",new String[]{q})){
            while(c.moveToNext()) rows.put(new JSONObject(c.getString(0)));
        }
        return rows;
    }
    private static String clipped(String text,int max) {
        if(text.length()<=max) return text;
        return text.substring(0,Character.isHighSurrogate(text.charAt(max-1))?max-1:max);
    }
    private static void index(Object value, StringBuilder out) {
        if (value instanceof String) out.append((String)value).append('\n');
        if (value instanceof JSONArray a) for (int i=0;i<a.length();i++) index(a.opt(i),out);
        if (value instanceof JSONObject o) for(Iterator<String> i=o.keys();i.hasNext();) index(o.opt(i.next()),out);
    }
    synchronized JSONObject save(JSONObject n, File pictures) throws Exception {
        String key=n.getString("id");
        File folder=folder(key);
        Engine.mkdir(folder);
        put(n,"updatedAt",Math.max(System.currentTimeMillis(),n.optLong("updatedAt")+1));
        if(!n.has("createdAt"))put(n,"createdAt",now());
        if(!n.has("favorite"))put(n,"favorite",false);
        if(!n.has("chat"))put(n,"chat",new JSONArray());
        if(!n.has("memo"))put(n,"memo","");
        if(!n.has("title")||n.optString("title").trim().isEmpty())put(n,"title","未命名笔记");
        byte[] bytes=n.toString().getBytes(StandardCharsets.UTF_8);
        if(bytes.length>12*1024*1024) throw new IllegalStateException("笔记超过 12 MB，请分段总结。");
        if(pictures!=null) {
            JSONArray frames=n.optJSONArray("frames");
            if(frames!=null) for(int i=0;i<Math.min(20,frames.length());i++) {
                String name=frames.getJSONObject(i).optString("file","");
                if(!name.matches("frame-[0-9]{2}\\.jpg")) continue;
                File f=new File(pictures,name);
                if(f.isFile() && !Files.isSymbolicLink(f.toPath()) && f.length()<2097152L) {
                    File dest=new File(folder,name);
                    if(!dest.exists()) Files.copy(f.toPath(),dest.toPath());
                }
            }
        }
        JSONObject meta=pick(n,META);
        put(meta,"snippet",clipped(n.optString("summary"),150));
        StringBuilder words=new StringBuilder();
        index(pick(n,"title sourceTitle summary tags points chapters actions mindmap frames segments memo"),words);
        AtomicFile file=document(key);
        FileOutputStream out=file.startWrite();
        try {out.write(bytes);file.finishWrite(out);}
        catch(IOException e) {file.failWrite(out);throw e;}
        db.execSQL("INSERT OR REPLACE INTO notes VALUES(?,?,?)",new Object[]{key,meta.toString(),words.toString().toLowerCase(Locale.ROOT)});
        return n;
    }
    synchronized String image(String key,String name) throws Exception {
        if(!name.matches("frame-[0-9]{2}\\.jpg")) throw new IllegalArgumentException("画面不可用。");
        File file=new File(folder(key),name);
        if(!file.isFile()||file.length()>2097152 || Files.isSymbolicLink(file.toPath()))return "";
        return "data:image/jpeg;base64,"+Base64.encodeToString(Files.readAllBytes(file.toPath()),Base64.NO_WRAP);
    }
    synchronized void delete(String key) {
        File dir=folder(key);
        db.delete("notes","id=?",new String[]{key});
        Engine.remove(dir);
    }
    synchronized JSONObject edit(JSONObject req) throws Exception {
        JSONObject note=get(req.getString("id"));
        if (req.has("updatedAt") && req.optLong("updatedAt")!=note.optLong("updatedAt"))
            throw new IllegalStateException("笔记已更新，请重新打开后修改。");
        if(req.has("memo") && req.getString("memo").length()>50000) throw new IllegalArgumentException("个人笔记最多 5 万字。");
        if(req.has("title") && (req.getString("title").trim().isEmpty()||req.getString("title").length()>180))
            throw new IllegalArgumentException("请填写 1 至 180 字的标题。");
        merge(note,pick(req,"memo title favorite"));
        return save(note,null);
    }
    synchronized JSONObject reply(String key,String question,JSONObject answer) throws Exception {
        JSONObject n=get(key);
        JSONArray chat=n.getJSONArray("chat");
        chat.put(obj("role","user","content",question));
        chat.put(obj("role","assistant","content",answer.optString("answer"),"citations",answer.optJSONArray("citations")));
        return save(n,null);
    }
    synchronized String localCopy(String peer,String remote,double version,boolean pictures) throws Exception {
        try(Cursor c=db.rawQuery("SELECT meta FROM notes ORDER BY rowid DESC",null)){
            while(c.moveToNext()){
                JSONObject item=new JSONObject(c.getString(0));
                if(peer.equals(item.optString("peer")) && remote.equals(item.optString("remoteId"))
                    && Math.abs(item.optDouble("remoteAt")-version)<0.000001 && (!pictures || item.optBoolean("pictured")))
                    return item.getString("id");
            }
        }
        return "";
    }

    synchronized JSONObject associate(String key,long expected,String peer,JSONObject ref) throws Exception {
        JSONObject n=get(key);
        if(n.getLong("updatedAt")!=expected)
            throw new IllegalStateException("已送达电脑，但手机笔记随后有修改。请核对两份笔记，本次未改变手机内容。");
        merge(n,obj("peer",peer,"remoteId",ref.getString("id"),"remoteAt",ref.getDouble("updatedAt")));
        return save(n,null);
    }

    String export(String key,String text,String format) throws Exception {
        return exportNamed(get(key).getString("title"),text,format);
    }
    String exportNamed(String title,String text,String format) throws Exception {
        if(title.trim().isEmpty() || title.length()>500)throw new IllegalArgumentException("导出标题无效。");
        if(!oneOf(format,"txt","md","srt") || text.isEmpty()||text.length()>1600000)throw new IllegalArgumentException("导出内容无效或过长。");
        String job=id();
        File work=app.media.folder(job);
        Engine.mkdir(work);
        try {
            File file=new File(work,Media.safeName(title+"."+format));
            Files.write(file.toPath(),text.getBytes(StandardCharsets.UTF_8));
            JSONArray files=app.media.publish(job,obj("path",file.getAbsolutePath()),new Engine.Stop());
            return files.getJSONObject(0).optString("location");
        } finally {Engine.remove(work);}
    }
}
